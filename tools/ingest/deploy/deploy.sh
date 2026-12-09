#!/usr/bin/env bash
#
# Deploy the ingest Lambda. Idempotent — safe to re-run; it creates what's
# missing and updates what exists.
#
#   ./tools/ingest/deploy/deploy.sh
#
# Reads from .env and sets as Lambda environment variables: INGEST_BUCKET,
# APP_PASSWORD, ATTIO_API_KEY, OPENROUTER_API_KEY, OPENROUTER_MODEL,
# INSTANTLY_API_KEY, WEBHOOK_SECRET, SMARTLEAD_API_KEY,
# SMARTLEAD_WEBHOOK_SECRET, SLACK_WEBHOOK_URL, SLACK_BOT_TOKEN and
# SLACK_ALERTS_CHANNEL (positive-reply alerts to #alerts, 2026-10-07),
# TYPESAFE_API_KEY (Jev reply
# triage, 2026-10-07; unset leaves the classifier uninstalled and every reply
# reads human), and SENDING_PROVIDER (defaults
# to `instantly` when unset, so a deploy run before the cutover carries no
# behaviour change and a deploy run after it carries the flip). Nothing
# secret is written to the repo — the environment is built into a gitignored
# temp file, passed to AWS as `file://`, and removed on exit.
#
# The pipeline has no third-party Python dependencies (stdlib only), so this is a
# plain zip rather than a container image — no ECR, no Docker, ~40KB upload.
#
# Fast reply (2026-10-08; runbook: tools/ingest/docs/fast-reply.md "Fast reply — prod
# rollout"). The same zip also deploys `gtm-reply-agent` (reply_handler.handler,
# role `gtm-reply-agent-role`, S3 `prod/reply-threads/*`, `prod/reply-drafts/*`,
# `prod/referrals/*`, `prod/reply-categories/*`, `prod/reply-edits/*` and `prod/reply-digest/*` only) and points gtm-ingest
# at it with REPLY_AGENT_FUNCTION. Switches, read from the shell or .env, all
# persistent across redeploys:
#   FAST_REPLY=off      rollback: gtm-ingest gets no REPLY_AGENT_FUNCTION, so
#                       replies alert exactly as before (the agent is left
#                       deployed, idle). Default on.
#   REPLY_AUTOSEND=off  the agent drafts everything, sends nothing. Default on.
#   REPLY_AUTOBOOK=on   book a time the lead picks on Luka's Cal.com. Default off.
#   REPLY_POINTER=off   no named pointer ask (pointer.py, 2026-10-12). Default on.
#   SMARTLEAD_CATEGORY_WRITES=off  stop writing Smartlead lead categories. Default on.
#   REFERRAL_LANES      lanes whose referrals are followed up. Default "sales".
#   REPLY_CC            every reply the agent sends CCs this (Luka, 2026-10-08:
#                       "ALL replies!"). Default luka@naironai.com.
#   DIGEST=off          disable the daily 07:00 UTC morning digest rule
#                       (gtm-reply-agent-digest). Default on.
#   CALL_PREP=off       no call-prep block on the reply's Attio task for a
#                       sales-lane yes/later/question (call_prep.py,
#                       2026-10-24). Default on (also needs ATTIO_API_KEY,
#                       same gate as lead_lists). Its phone-find kick-off
#                       (no number on file) is one async invoke of
#                       gtm-ingest's existing phone-find job, never a copy
#                       of phone_find.py's vendor clients in this Lambda —
#                       REPLY_ROLE's policy below grants it that one invoke.
# Referral follow-up rides the same agent and is off until .env carries
# REFERRAL_CAMPAIGNS_JSON (the four referral/Leasing/L1..L4 ids, from
# `referrals campaigns --env prod --apply` with REFERRAL_PROD_GO=1);
# REFERRAL_ATTIO_WRITES (default on, Luka 2026-10-08): Approve banks Y in
# Attio (pipeline write path), Y's enrollment and the notes. APIFY_TOKEN
# (from .env) powers the referral title lookup; never printed.
# Must be a switch in this script, not a hand edit: the whole-environment
# REPLACE below would silently undo a hand-removed REPLY_AGENT_FUNCTION.
#
# ── the deploy.sh guard (RA-6, F21.11) ───────────────────────────────────────
# This script ships whatever tree it is run from. Run from the shared,
# 690-behind, 56-dirty-path checkout, it would ship other sessions'
# uncommitted edits. So it refuses to run except from deploy-clean.sh, which
# sets GTM_COMMIT and runs from a fresh detached worktree of that exact sha:
# GTM_COMMIT must be set, must equal this tree's HEAD, and the shipped paths
# (tools/ingest, tools/observe.py, tools/finder, context/reply-agent) must be
# clean. `--unsafe-tree` is the one loud escape (a banner, no checks): never
# pass it against the shared checkout.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
SHIPPED_PATHS="tools/ingest tools/observe.py tools/finder context/reply-agent"
UNSAFE_TREE=0
for _arg in "$@"; do
  [ "$_arg" = "--unsafe-tree" ] && UNSAFE_TREE=1
done
if [ "$UNSAFE_TREE" = 1 ]; then
  echo "!!! --unsafe-tree: the deploy.sh guard (GTM_COMMIT, clean shipped tree) is SKIPPED. Never pass this "
  echo "!!! against the shared checkout (gtm-hub) — it ships whatever is on disk, other sessions' edits included."
else
  if [ -z "${GTM_COMMIT:-}" ]; then
    echo "REFUSED: deploy.sh runs only from deploy-clean.sh (GTM_COMMIT is not set)" >&2
    exit 1
  fi
  HEAD_SHA="$(git -C "$ROOT" rev-parse HEAD)"
  if [ "$GTM_COMMIT" != "$HEAD_SHA" ]; then
    echo "REFUSED: deploy.sh runs only from deploy-clean.sh (GTM_COMMIT=$GTM_COMMIT, HEAD=$HEAD_SHA)" >&2
    exit 1
  fi
  # shellcheck disable=SC2086
  if [ -n "$(git -C "$ROOT" status --porcelain -- $SHIPPED_PATHS)" ]; then
    echo "REFUSED: deploy.sh runs only from deploy-clean.sh (the shipped tree is dirty: $SHIPPED_PATHS)" >&2
    exit 1
  fi
fi

REGION="${AWS_REGION:-us-east-1}"
FUNCTION="gtm-ingest"
BUCKET="${INGEST_BUCKET:-gtm-hub-ingest-$(aws sts get-caller-identity --query Account --output text)}"
ROLE="gtm-ingest-role"
REPLY_FUNCTION="gtm-reply-agent"
REPLY_ROLE="gtm-reply-agent-role"
# "prod/" mirrors dev's "dev/": one prefix holds all fast-reply state, so the
# agent's role is scoped to it and a lifecycle rule can target it later.
REPLY_STATE_PREFIX="prod/"
REPLY_SHEET_ID="1lmqrTyC8lY5zuK_Le3rF7MsioZdEZ6jtYEtHe_fH8fU"
REPLY_SHEET_TAB="Replies"

cd "$ROOT"
set -a; . ./.env; set +a
: "${ATTIO_API_KEY:?missing in .env}"
: "${APP_PASSWORD:?missing in .env}"
FAST_REPLY="${FAST_REPLY:-on}"
REPLY_AUTOSEND="${REPLY_AUTOSEND:-on}"
# Lead magnets (Luka, 2026-10-25/26): the kill switch for the reply agent's
# magnet-aware content. Default on; `deploy-clean.sh` reads the live value
# first and keeps it unless the caller sets this explicitly (F21.10).
MAGNET_REPLY="${MAGNET_REPLY:-on}"
if [ "$FAST_REPLY" = on ]; then
  # Without these the agent could not post or answer, and gtm-ingest would
  # skip its own alert for every reply it hands off.
  : "${SLACK_BOT_TOKEN:?missing in .env (fast reply posts as the bot)}"
  : "${SLACK_ALERTS_CHANNEL:?missing in .env (fast reply threads live there)}"
  : "${SMARTLEAD_API_KEY:?missing in .env}"
  : "${OPENROUTER_API_KEY:?missing in .env}"
fi

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
echo "account $ACCOUNT · region $REGION · bucket $BUCKET"

# ── S3 ───────────────────────────────────────────────────────────────────────
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "creating bucket"
  if [ "$REGION" = "us-east-1" ]; then
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
  else
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
      --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
  fi
  # Uploads are lead data; nothing here should ever be public.
  aws s3api put-public-access-block --bucket "$BUCKET" \
    --public-access-block-configuration \
    "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true" >/dev/null
  # Uploaded CSVs are disposable once the report exists.
  aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" \
    --lifecycle-configuration '{"Rules":[{"ID":"expire-uploads","Status":"Enabled",
      "Filter":{"Prefix":"uploads/"},"Expiration":{"Days":7}}]}' >/dev/null
fi

# The browser PUTs straight to S3, so the bucket needs to accept that origin.
aws s3api put-bucket-cors --bucket "$BUCKET" --cors-configuration \
  '{"CORSRules":[{"AllowedHeaders":["*"],"AllowedMethods":["PUT","GET"],
    "AllowedOrigins":["*"],"ExposeHeaders":["ETag"],"MaxAgeSeconds":3000}]}' >/dev/null

# ── IAM ──────────────────────────────────────────────────────────────────────
if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  echo "creating role"
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
      "Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  sleep 10  # IAM is eventually consistent; Lambda create fails without this
fi

# S3 for job state, and self-invoke so the API can hand off to the worker.
aws iam put-role-policy --role-name "$ROLE" --policy-name gtm-ingest-inline \
  --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
    {\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:PutObject\"],
     \"Resource\":\"arn:aws:s3:::$BUCKET/*\"},
    {\"Effect\":\"Allow\",\"Action\":\"s3:ListBucket\",\"Resource\":\"arn:aws:s3:::$BUCKET\",
     \"Condition\":{\"StringLike\":{\"s3:prefix\":[\"inbox-check/*\"]}}},
    {\"Effect\":\"Allow\",\"Action\":\"lambda:InvokeFunction\",
     \"Resource\":[\"arn:aws:lambda:$REGION:$ACCOUNT:function:$FUNCTION\",
                   \"arn:aws:lambda:$REGION:$ACCOUNT:function:$REPLY_FUNCTION\"]}]}" >/dev/null

# ── package ──────────────────────────────────────────────────────────────────
# Each deploy builds its own private zip (F21.13): the old fixed
# /tmp/gtm-ingest.zip was `zip -qr`'d onto whatever was already there and
# deleted only on success, so a failed deploy left a stale archive another
# session's deploy could build on top of. `GTM_ZIP` is removed first, built
# fresh, and always removed on exit (success or failure) by the trap below;
# `deploy-clean.sh` hashes this exact file for its CodeSha256 check.
# deploy-clean.sh pre-sets GTM_ZIP (exported) so it can hash the exact zip
# this script ships and save it to the rollback archive; standalone, this
# script makes and owns its own, and only then cleans it up on exit.
if [ -z "${GTM_ZIP:-}" ]; then
  GTM_ZIP="$(mktemp -d)/gtm-ingest.zip"
  export GTM_ZIP
  OWN_GTM_ZIP=1
else
  OWN_GTM_ZIP=0
fi
rm -f "$GTM_ZIP"
# Only clean up GTM_ZIP on exit when THIS script made it. deploy-clean.sh
# pre-sets and exports GTM_ZIP (OWN_GTM_ZIP=0 here) so it can hash the exact
# shipped file after this script returns for its post-check — deleting it
# in this script's trap would pull the file out from under that check
# every forward prod deploy (verifier finding, 2026-10-27: rc=1 on
# `openssl dgst` after a successful deploy, no REFUSED/rollback line, no
# evidence/deploys.txt entry). deploy-clean.sh owns GTM_ZIP's cleanup itself
# in that case.
if [ "$OWN_GTM_ZIP" = 1 ]; then
  trap 'rm -f "$GTM_ZIP"' EXIT
fi
BUILD=$(mktemp -d)
# The zip keeps the package named `ingest` at its root, so lambda_handler's
# imports don't depend on where the tool lives in the repo.
cp -R tools/ingest "$BUILD/ingest"
cp tools/ingest/deploy/lambda_handler.py tools/ingest/deploy/reply_handler.py tools/observe.py "$BUILD/"
# The people finder's Apify client + LinkedIn source (the referral title
# lookup) + treg client (the mobile-number button, phone_find.py), as a
# top-level `finder` package beside `ingest`: code + config only.
mkdir -p "$BUILD/finder" && cp tools/finder/__init__.py tools/finder/apify.py tools/finder/budget.py \
  tools/finder/models.py tools/finder/pulls.py tools/finder/config.json tools/finder/treg.py "$BUILD/finder/"
# The research tool's Exa client (phone_find.py step 5, the manual-search
# fallback), as a top-level `research` package beside `ingest`: this one
# file plus __init__.py, nothing else — exa.py is stdlib-only, no other
# research/ module is needed here.
mkdir -p "$BUILD/research" && cp tools/research/__init__.py tools/research/exa.py "$BUILD/research/"
# The state -> time zone table, as a top-level `linkedin` package (cal.lead_zone:
# never a time before 8am in the lead's zone). Without it every lead reads ET.
mkdir -p "$BUILD/linkedin" && cp tools/linkedin/__init__.py tools/linkedin/timezones.py "$BUILD/linkedin/"
# Fast reply's static context pack, read by reply_agent.context_dir().
mkdir -p "$BUILD/reply_context" && cp -R context/reply-agent/. "$BUILD/reply_context/"
# runs/ (committed run reports) and fleet_credentials.csv (mailbox
# passwords) are never read at runtime; shipping the passwords into a
# Lambda zip was pure exposure (Luka, 2026-10-08). Same list as deploy-dev.sh.
rm -rf "$BUILD/ingest/docs" "$BUILD/ingest/deploy" "$BUILD/ingest/runs" \
       "$BUILD/ingest/fleet_credentials.csv"
find "$BUILD" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$BUILD" -name 'bench_models.py' -delete 2>/dev/null || true
(cd "$BUILD" && zip -qr "$GTM_ZIP" .)
echo "package $(du -h "$GTM_ZIP" | cut -f1)"

# The `Variables={...}` shorthand parser breaks on any value containing `=`
# — this bit live 2026-09-16 when the Instantly key's base64 padding broke
# the deploy, and that deploy was finished by hand with
# `--environment file://env.json`. A JSON file has no such limit, so every
# value is written through a tiny stdlib json.dumps rather than hand-quoted
# into a string — never sed a secret into JSON.
ENVFILE=$(mktemp -t gtm-ingest-env)
if [ "$OWN_GTM_ZIP" = 1 ]; then
  trap 'rm -f "$ENVFILE" "$GTM_ZIP"' EXIT
else
  trap 'rm -f "$ENVFILE"' EXIT
fi
# The KEY="value" lines below must sit BEFORE `python3 -c`, not after it —
# a `command \` continuation followed by `KEY=val \` lines makes those lines
# ARGV to the command that precedes them, not environment assignments, the
# moment they come after it. Review fix, 2026-09-16: they used to trail the
# python3 call, so `os.environ.get(k, "")` never saw them and every key
# not already exported by `set -a; . ./.env` (INGEST_BUCKET is never set in
# .env — it's computed into this script's own $BUCKET above) shipped empty,
# and the next deploy's whole-environment REPLACE would have wiped it.
INGEST_BUCKET="$BUCKET" \
APP_PASSWORD="$APP_PASSWORD" \
ATTIO_API_KEY="$ATTIO_API_KEY" \
OPENROUTER_API_KEY="${OPENROUTER_API_KEY:-}" \
OPENROUTER_MODEL="${OPENROUTER_MODEL:-qwen/qwen3.7-flash}" \
INSTANTLY_API_KEY="${INSTANTLY_API_KEY:-}" \
WEBHOOK_SECRET="${WEBHOOK_SECRET:-}" \
SMARTLEAD_API_KEY="${SMARTLEAD_API_KEY:-}" \
SMARTLEAD_WEBHOOK_SECRET="${SMARTLEAD_WEBHOOK_SECRET:-}" \
SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}" \
SLACK_BOT_TOKEN="${SLACK_BOT_TOKEN:-}" \
SLACK_ALERTS_CHANNEL="${SLACK_ALERTS_CHANNEL:-}" \
RIVERWELL_SLACK_BOT_TOKEN="${RIVERWELL_SLACK_BOT_TOKEN:-}" \
RIVERWELL_SLACK_SELLERS_CHANNEL="${RIVERWELL_SLACK_SELLERS_CHANNEL:-}" \
RIVERWELL_SLACK_BUYERS_CHANNEL="${RIVERWELL_SLACK_BUYERS_CHANNEL:-}" \
RIVERWELL_SLACK_REPORT_CHANNEL="${RIVERWELL_SLACK_REPORT_CHANNEL:-}" \
ENGINE_URL="${ENGINE_URL:-}" \
ENGINE_FACADE_KEY="${ENGINE_FACADE_KEY:-}" \
TYPESAFE_API_KEY="${TYPESAFE_API_KEY:-}" \
SENDING_PROVIDER="${SENDING_PROVIDER:-instantly}" \
REPLY_AGENT_FUNCTION="$([ "$FAST_REPLY" = on ] && echo "$REPLY_FUNCTION" || true)" \
REFERRAL_CAMPAIGNS_JSON="${REFERRAL_CAMPAIGNS_JSON:-}" \
INBOXKIT_API_KEY="${INBOXKIT_API_KEY:-}" \
INBOX_CHECK_PREFIX="inbox-check/" \
APIFY_TOKEN="${APIFY_TOKEN:-}" \
TREG_TOKEN="${TREG_TOKEN:-}" \
TREG_ORG="${TREG_ORG:-}" \
EXA_API_KEY="${EXA_API_KEY:-}" \
GTM_COMMIT="${GTM_COMMIT:-}" \
MAGNET_REPLY="$MAGNET_REPLY" \
python3 -c '
import json, os, sys
keys = ["BETTERSTACK_DSN_PY", "INGEST_BUCKET", "APP_PASSWORD", "ATTIO_API_KEY", "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL", "INSTANTLY_API_KEY", "WEBHOOK_SECRET",
        "SMARTLEAD_API_KEY", "SMARTLEAD_WEBHOOK_SECRET", "SLACK_WEBHOOK_URL",
        "SLACK_BOT_TOKEN", "SLACK_ALERTS_CHANNEL", "RIVERWELL_SLACK_BOT_TOKEN",
        "RIVERWELL_SLACK_SELLERS_CHANNEL", "RIVERWELL_SLACK_BUYERS_CHANNEL",
        "RIVERWELL_SLACK_REPORT_CHANNEL", "ENGINE_URL", "ENGINE_FACADE_KEY",
        "TYPESAFE_API_KEY", "SENDING_PROVIDER",
        "REPLY_AGENT_FUNCTION", "REFERRAL_CAMPAIGNS_JSON", "INBOXKIT_API_KEY",
        "INBOX_CHECK_PREFIX", "APIFY_TOKEN", "TREG_TOKEN", "TREG_ORG", "EXA_API_KEY",
        "GTM_COMMIT", "MAGNET_REPLY"]
out = {k: os.environ.get(k, "") for k in keys}
# Riverwell cards read title and level from the Riverwell sheets (2026-11-16):
# crm@naironai.com OAuth, the same two local files the reply agent reads below,
# never printed. Unreadable files = no title/level on the cards, nothing else.
try:
    client = json.load(open(os.path.expanduser("~/.config/gsheets-oauth.json")))
    client = client.get("installed") or client.get("web") or {}
    token = json.load(open(os.path.expanduser("~/.config/gcp/crm-bot-token.json")))
    out["GSHEETS_CLIENT_ID"] = client.get("client_id", "")
    out["GSHEETS_CLIENT_SECRET"] = client.get("client_secret", "")
    out["GSHEETS_REFRESH_TOKEN"] = token.get("refresh_token", "")
except (OSError, ValueError, KeyError):
    print("NOTE: Google OAuth files unreadable; Riverwell cards post without title/level", file=sys.stderr)
json.dump({"Variables": out}, sys.stdout)
' > "$ENVFILE"

# ── fast reply: the reply-agent Lambda, deployed BEFORE gtm-ingest points at
# it (a hand-off to a missing function would fall back to the old alert, but
# there is no reason to go through that window) ────────────────────────────
if [ "$FAST_REPLY" = on ]; then
  if ! aws iam get-role --role-name "$REPLY_ROLE" >/dev/null 2>&1; then
    echo "creating role $REPLY_ROLE"
    aws iam create-role --role-name "$REPLY_ROLE" --assume-role-policy-document \
      '{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
        "Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
    aws iam attach-role-policy --role-name "$REPLY_ROLE" \
      --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
    sleep 10  # IAM is eventually consistent
  fi
  # Its own state only. ListBucket (prefix-scoped) makes a missing key a 404,
  # so the agent never mistakes "no access" for "no thread yet". Plus a read
  # of its own log group (FilterLogEvents) for `reply_agent health`.
  aws iam put-role-policy --role-name "$REPLY_ROLE" --policy-name gtm-reply-agent-inline \
    --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
      {\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:PutObject\"],
       \"Resource\":[\"arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}reply-threads/*\",
                     \"arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}reply-drafts/*\",
                     \"arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}referrals/*\",
                     \"arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}reply-categories/*\",
                     \"arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}reply-edits/*\",
                     \"arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}reply-digest/*\"]},
      {\"Effect\":\"Allow\",\"Action\":\"s3:GetObject\",
       \"Resource\":\"arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}outreach-copy/*\"},
      {\"Effect\":\"Allow\",\"Action\":\"s3:ListBucket\",\"Resource\":\"arn:aws:s3:::$BUCKET\",
       \"Condition\":{\"StringLike\":{\"s3:prefix\":[\"${REPLY_STATE_PREFIX}reply-threads/*\",
                                                 \"${REPLY_STATE_PREFIX}reply-drafts/*\",
                                                 \"${REPLY_STATE_PREFIX}referrals/*\",
                                                 \"${REPLY_STATE_PREFIX}reply-categories/*\",
                                                 \"${REPLY_STATE_PREFIX}reply-edits/*\",
                                                 \"${REPLY_STATE_PREFIX}outreach-copy/*\"]}}},
      {\"Effect\":\"Allow\",\"Action\":\"logs:FilterLogEvents\",
       \"Resource\":\"arn:aws:logs:$REGION:$ACCOUNT:log-group:/aws/lambda/$REPLY_FUNCTION:*\"},
      {\"Effect\":\"Allow\",\"Action\":\"lambda:InvokeFunction\",
       \"Resource\":\"arn:aws:lambda:$REGION:$ACCOUNT:function:$FUNCTION\"}]}" >/dev/null

  REPLY_ENVFILE=$(mktemp -t gtm-reply-agent-env)
  if [ "$OWN_GTM_ZIP" = 1 ]; then
    trap 'rm -f "$ENVFILE" "$REPLY_ENVFILE" "$GTM_ZIP"' EXIT
  else
    trap 'rm -f "$ENVFILE" "$REPLY_ENVFILE"' EXIT
  fi
  # The reply sheet's OAuth client and crm@naironai.com's refresh token are
  # read from these two local files here, never printed and never in the
  # repo. Missing files leave the sheet off; replies are unaffected.
  INGEST_BUCKET="$BUCKET" \
  REPLY_STATE_PREFIX="$REPLY_STATE_PREFIX" \
  REPLY_AUTOSEND="$REPLY_AUTOSEND" \
  REPLY_SEND_DELAY_SECONDS="180" \
  REPLY_MAX_AUTO_SENDS="2" \
  REPLY_AGENT_MODEL="anthropic/claude-opus-5.5" \
  REPLY_SHEET_ID="$REPLY_SHEET_ID" \
  REPLY_SHEET_TAB="$REPLY_SHEET_TAB" \
  REFERRAL_CAMPAIGNS_JSON="${REFERRAL_CAMPAIGNS_JSON:-}" \
  REFERRAL_FIELD_FORMAT="html" \
  REFERRAL_ATTIO_WRITES="${REFERRAL_ATTIO_WRITES:-on}" \
  APIFY_TOKEN="${APIFY_TOKEN:-}" \
  REPLY_CC="${REPLY_CC:-luka@naironai.com}" \
  REFERRAL_LANES="${REFERRAL_LANES:-sales}" \
  EXA_API_KEY="${EXA_API_KEY:-}" \
  REPLY_AUTOBOOK="${REPLY_AUTOBOOK:-off}" \
  REPLY_POINTER="${REPLY_POINTER:-on}" \
  SMARTLEAD_CATEGORY_WRITES="${SMARTLEAD_CATEGORY_WRITES:-on}" \
  CALL_PREP="${CALL_PREP:-on}" \
  GTM_COMMIT="${GTM_COMMIT:-}" \
  MAGNET_REPLY="$MAGNET_REPLY" \
  GSHEETS_CLIENT_FILE="$HOME/.config/gsheets-oauth.json" \
  GSHEETS_TOKEN_FILE="$HOME/.config/gcp/crm-bot-token.json" \
  python3 -c '
import json, os, sys
keys = ["BETTERSTACK_DSN_PY", "INGEST_BUCKET", "ATTIO_API_KEY", "SMARTLEAD_API_KEY", "OPENROUTER_API_KEY",
        "SLACK_BOT_TOKEN", "SLACK_ALERTS_CHANNEL", "REPLY_STATE_PREFIX", "REPLY_AUTOSEND",
        "REPLY_SEND_DELAY_SECONDS", "REPLY_MAX_AUTO_SENDS", "REPLY_AGENT_MODEL",
        "REPLY_SHEET_ID", "REPLY_SHEET_TAB", "REFERRAL_CAMPAIGNS_JSON", "REFERRAL_FIELD_FORMAT",
        "REFERRAL_ATTIO_WRITES", "REFERRAL_LANES", "EXA_API_KEY", "REPLY_AUTOBOOK",
        "SMARTLEAD_CATEGORY_WRITES", "APIFY_TOKEN", "REPLY_CC", "REPLY_POINTER", "CALL_PREP",
        "GTM_COMMIT", "MAGNET_REPLY"]
env = {k: os.environ.get(k, "") for k in keys}
# Cal.com bookings of the lead (read-only GET /v2/bookings, Bearer CAL_API_KEY):
# booking fixes check them before any auto-booking, the chase before any touch
# (both 2026-10-09).
env["CAL_API_KEY"] = os.environ.get("CAL_API_KEY", "")
if env["REPLY_AUTOBOOK"] == "on" and not env["CAL_API_KEY"]:
    print("NOTE: no CAL_API_KEY in .env: every booking turn drafts for Luka", file=sys.stderr)
try:
    client = json.load(open(os.environ["GSHEETS_CLIENT_FILE"]))
    client = client.get("installed") or client.get("web") or {}
    token = json.load(open(os.environ["GSHEETS_TOKEN_FILE"]))
    env["GSHEETS_CLIENT_ID"] = client.get("client_id", "")
    env["GSHEETS_CLIENT_SECRET"] = client.get("client_secret", "")
    env["GSHEETS_REFRESH_TOKEN"] = token.get("refresh_token", "")
except (OSError, ValueError, KeyError):
    print("NOTE: Google OAuth files unreadable; the reply sheet stays off", file=sys.stderr)
# Prod never runs on fixtures and never logs to the dev tab.
assert "DEV_FIXTURES" not in env and env["REPLY_SHEET_TAB"] == "Replies"
assert env["REPLY_STATE_PREFIX"] == "prod/" and env["SLACK_ALERTS_CHANNEL"]
json.dump({"Variables": env}, sys.stdout)
' > "$REPLY_ENVFILE"

  if aws lambda get-function --function-name "$REPLY_FUNCTION" --region "$REGION" >/dev/null 2>&1; then
    echo "updating function $REPLY_FUNCTION"
    aws lambda update-function-code --function-name "$REPLY_FUNCTION" --region "$REGION" \
      --zip-file "fileb://$GTM_ZIP" >/dev/null
    aws lambda wait function-updated --function-name "$REPLY_FUNCTION" --region "$REGION"
    aws lambda update-function-configuration --function-name "$REPLY_FUNCTION" --region "$REGION" \
      --handler reply_handler.handler --timeout 300 --memory-size 512 \
      --environment "file://$REPLY_ENVFILE" >/dev/null
  else
    echo "creating function $REPLY_FUNCTION"
    for attempt in 1 2 3 4 5 6; do
      # A brand-new role takes a few seconds before Lambda can assume it.
      aws lambda create-function --function-name "$REPLY_FUNCTION" --region "$REGION" \
        --runtime python3.12 --handler reply_handler.handler \
        --role "arn:aws:iam::$ACCOUNT:role/$REPLY_ROLE" --timeout 300 --memory-size 512 \
        --zip-file "fileb://$GTM_ZIP" --environment "file://$REPLY_ENVFILE" \
        >/dev/null && break
      [ "$attempt" = 6 ] && exit 1
      sleep 5
    done
  fi
  aws lambda wait function-updated --function-name "$REPLY_FUNCTION" --region "$REGION"
  # At most once: a reply that may send email is never retried; the agent
  # posts its own failures into Slack instead.
  aws lambda put-function-event-invoke-config --function-name "$REPLY_FUNCTION" --region "$REGION" \
    --maximum-retry-attempts 0 --maximum-event-age-in-seconds 3600 >/dev/null
  # Follow-up dates (2026-10-08): weekdays 13:00 UTC (9am ET), EventBridge
  # invokes the agent with {"kind": "followups", "apply": true}: every
  # thread whose promised follow-up date has come gets a DRAFT in its thread.
  # Since 2026-10-09 that run is the chase (touches 1-4, drafts only).
  # Idempotent: put-rule / put-targets replace, add-permission once.
  FOLLOWUP_RULE="gtm-reply-agent-followups"
  # A rule switched off by hand stays off across deploys (2026-11-16, PM
  # outreach stopped: "clear these drafts and morning follow ups"). A new or
  # enabled rule stays enabled. Turn it back on with
  # `aws events enable-rule --name gtm-reply-agent-followups`.
  FOLLOWUP_STATE=$(aws events describe-rule --name "$FOLLOWUP_RULE" --region "$REGION" \
    --query State --output text 2>/dev/null || true)
  [ "$FOLLOWUP_STATE" = DISABLED ] || FOLLOWUP_STATE=ENABLED
  aws events put-rule --name "$FOLLOWUP_RULE" --region "$REGION" --state "$FOLLOWUP_STATE" \
    --schedule-expression "cron(0 13 ? * MON-FRI *)" >/dev/null
  RULE_ARN=$(aws events describe-rule --name "$FOLLOWUP_RULE" --region "$REGION" --query Arn --output text)
  AGENT_ARN=$(aws lambda get-function --function-name "$REPLY_FUNCTION" --region "$REGION" \
    --query Configuration.FunctionArn --output text)
  aws lambda add-permission --function-name "$REPLY_FUNCTION" --region "$REGION" \
    --statement-id followups-schedule --action lambda:InvokeFunction \
    --principal events.amazonaws.com --source-arn "$RULE_ARN" >/dev/null 2>&1 || true
  TARGETS_FILE=$(mktemp -t gtm-followup-targets)
  AGENT_ARN="$AGENT_ARN" python3 -c '
import json, os, sys
json.dump([{"Id": "reply-agent", "Arn": os.environ["AGENT_ARN"],
            "Input": json.dumps({"kind": "followups", "apply": True})}], sys.stdout)
' > "$TARGETS_FILE"
  aws events put-targets --rule "$FOLLOWUP_RULE" --region "$REGION" \
    --targets "file://$TARGETS_FILE" >/dev/null
  rm -f "$TARGETS_FILE"
  # Morning digest (Luka 2026-10-09): every day 07:00 UTC (8am UK in summer
  # time, 7am after the clocks go back) EventBridge invokes the agent with
  # {"kind": "digest", "apply": true}: ONE #alerts message listing every
  # draft / card waiting on Luka, nothing when none. DIGEST=off disables the
  # rule (it stays, idle). Idempotent: put-rule / put-targets replace,
  # add-permission once.
  DIGEST="${DIGEST:-on}"
  DIGEST_RULE="gtm-reply-agent-digest"
  aws events put-rule --name "$DIGEST_RULE" --region "$REGION" \
    --state "$([ "$DIGEST" = on ] && echo ENABLED || echo DISABLED)" \
    --schedule-expression "cron(0 7 * * ? *)" >/dev/null
  DIGEST_RULE_ARN=$(aws events describe-rule --name "$DIGEST_RULE" --region "$REGION" --query Arn --output text)
  aws lambda add-permission --function-name "$REPLY_FUNCTION" --region "$REGION" \
    --statement-id digest-schedule --action lambda:InvokeFunction \
    --principal events.amazonaws.com --source-arn "$DIGEST_RULE_ARN" >/dev/null 2>&1 || true
  DIGEST_TARGETS=$(mktemp -t gtm-digest-targets)
  AGENT_ARN="$AGENT_ARN" python3 -c '
import json, os, sys
json.dump([{"Id": "reply-agent", "Arn": os.environ["AGENT_ARN"],
            "Input": json.dumps({"kind": "digest", "apply": True})}], sys.stdout)
' > "$DIGEST_TARGETS"
  aws events put-targets --rule "$DIGEST_RULE" --region "$REGION" \
    --targets "file://$DIGEST_TARGETS" >/dev/null
  rm -f "$DIGEST_TARGETS"
  echo "fast reply: $REPLY_FUNCTION ready (autosend $REPLY_AUTOSEND), gtm-ingest hands replies to it"
  echo "follow-ups: $FOLLOWUP_RULE weekdays 13:00 UTC ($FOLLOWUP_STATE)"
  echo "digest: $DIGEST_RULE daily 07:00 UTC ($DIGEST)"
else
  echo "fast reply: OFF (FAST_REPLY=off), gtm-ingest alerts as before"
fi

if aws lambda get-function --function-name "$FUNCTION" --region "$REGION" >/dev/null 2>&1; then
  echo "updating function"
  aws lambda update-function-code --function-name "$FUNCTION" --region "$REGION" \
    --zip-file "fileb://$GTM_ZIP" >/dev/null
  aws lambda wait function-updated --function-name "$FUNCTION" --region "$REGION"
  aws lambda update-function-configuration --function-name "$FUNCTION" --region "$REGION" \
    --timeout 900 --memory-size 2048 --environment "file://$ENVFILE" >/dev/null
else
  echo "creating function"
  # 2 GB because preload holds ~21k companies + 37k people in memory; 15 min
  # because a full run is ~3 and we want headroom, not a cliff.
  aws lambda create-function --function-name "$FUNCTION" --region "$REGION" \
    --runtime python3.12 --handler lambda_handler.handler \
    --role "arn:aws:iam::$ACCOUNT:role/$ROLE" \
    --timeout 900 --memory-size 2048 \
    --zip-file "fileb://$GTM_ZIP" --environment "file://$ENVFILE" >/dev/null
fi
aws lambda wait function-updated --function-name "$FUNCTION" --region "$REGION"

# ── function URL ─────────────────────────────────────────────────────────────
if ! aws lambda get-function-url-config --function-name "$FUNCTION" --region "$REGION" >/dev/null 2>&1; then
  # Auth is the shared password in the x-auth header, checked in the handler —
  # AWS_IAM here would mean signing requests from the browser.
  aws lambda create-function-url-config --function-name "$FUNCTION" --region "$REGION" \
    --auth-type NONE >/dev/null
  aws lambda add-permission --function-name "$FUNCTION" --region "$REGION" \
    --statement-id public-url --action lambda:InvokeFunctionUrl \
    --principal '*' --function-url-auth-type NONE >/dev/null
fi

URL=$(aws lambda get-function-url-config --function-name "$FUNCTION" --region "$REGION" \
      --query FunctionUrl --output text)
# Our 2-minute reply check for Microsoft senders (inbox_check.py, Luka
# 2026-10-08, option (b)): EventBridge every 2 minutes invokes gtm-ingest
# {"kind": "inbox_check", "apply": true}. INBOX_CHECK=off disables the rule
# (it stays, idle). Idempotent: put-rule / put-targets replace, permission once.
INBOX_CHECK="${INBOX_CHECK:-on}"
INBOX_RULE="gtm-ingest-inbox-check"
aws events put-rule --name "$INBOX_RULE" --region "$REGION" \
  --state "$([ "$INBOX_CHECK" = on ] && echo ENABLED || echo DISABLED)" \
  --schedule-expression "rate(2 minutes)" >/dev/null
INBOX_RULE_ARN=$(aws events describe-rule --name "$INBOX_RULE" --region "$REGION" --query Arn --output text)
INGEST_ARN=$(aws lambda get-function --function-name "$FUNCTION" --region "$REGION" \
  --query Configuration.FunctionArn --output text)
aws lambda add-permission --function-name "$FUNCTION" --region "$REGION" \
  --statement-id inbox-check-schedule --action lambda:InvokeFunction \
  --principal events.amazonaws.com --source-arn "$INBOX_RULE_ARN" >/dev/null 2>&1 || true
INBOX_TARGETS=$(mktemp -t gtm-inbox-targets)
INGEST_ARN="$INGEST_ARN" python3 -c '
import json, os, sys
json.dump([{"Id": "gtm-ingest", "Arn": os.environ["INGEST_ARN"],
            "Input": json.dumps({"kind": "inbox_check", "apply": True})}], sys.stdout)
' > "$INBOX_TARGETS"
aws events put-targets --rule "$INBOX_RULE" --region "$REGION" \
  --targets "file://$INBOX_TARGETS" >/dev/null
rm -f "$INBOX_TARGETS"
echo "inbox check: $INBOX_RULE every 2 minutes ($INBOX_CHECK)"

# The Riverwell daily GTM report (riverwell_daily.py, Mahan 2026-12-05): every
# day 00:30 UTC EventBridge invokes gtm-ingest {"kind": "riverwell_daily",
# "apply": true}: one checklist in #daily-gtm-report after the seller window
# closes (18:30 Chicago in winter, 19:30 in summer, 04:30 Dubai). Prod only:
# deploy-dev.sh makes no rules. RIVERWELL_DAILY=off disables the rule (it
# stays, idle). Idempotent: put-rule / put-targets replace, permission once.
RIVERWELL_DAILY="${RIVERWELL_DAILY:-on}"
[ -n "${RIVERWELL_SLACK_REPORT_CHANNEL:-}" ] || RIVERWELL_DAILY=off
DAILY_RULE="gtm-ingest-riverwell-daily"
aws events put-rule --name "$DAILY_RULE" --region "$REGION" \
  --state "$([ "$RIVERWELL_DAILY" = on ] && echo ENABLED || echo DISABLED)" \
  --schedule-expression "cron(30 0 * * ? *)" >/dev/null
DAILY_RULE_ARN=$(aws events describe-rule --name "$DAILY_RULE" --region "$REGION" --query Arn --output text)
aws lambda add-permission --function-name "$FUNCTION" --region "$REGION" \
  --statement-id riverwell-daily-schedule --action lambda:InvokeFunction \
  --principal events.amazonaws.com --source-arn "$DAILY_RULE_ARN" >/dev/null 2>&1 || true
DAILY_TARGETS=$(mktemp -t gtm-riverwell-daily-targets)
INGEST_ARN="$INGEST_ARN" python3 -c '
import json, os, sys
json.dump([{"Id": "gtm-ingest", "Arn": os.environ["INGEST_ARN"],
            "Input": json.dumps({"kind": "riverwell_daily", "apply": True})}], sys.stdout)
' > "$DAILY_TARGETS"
aws events put-targets --rule "$DAILY_RULE" --region "$REGION" \
  --targets "file://$DAILY_TARGETS" >/dev/null
rm -f "$DAILY_TARGETS"
echo "riverwell daily report: $DAILY_RULE daily 00:30 UTC ($RIVERWELL_DAILY)"

# The Riverwell seller send check (riverwell_send_check.py, Mahan 2026-12-06,
# the 40/40/20 rule): 12:30 and 13:30 UTC daily (16:30 and 17:30 Dubai, before
# the seller window opens) EventBridge invokes gtm-ingest {"kind":
# "riverwell_send_check", "apply": true}. It writes Smartlead: both seller
# campaigns' daily caps, and pause/resume of second contacts. Prod only.
# RIVERWELL_SEND_CHECK=off disables the rule (it stays, idle).
RIVERWELL_SEND_CHECK="${RIVERWELL_SEND_CHECK:-on}"
CHECK_RULE="gtm-ingest-riverwell-send-check"
aws events put-rule --name "$CHECK_RULE" --region "$REGION" \
  --state "$([ "$RIVERWELL_SEND_CHECK" = on ] && echo ENABLED || echo DISABLED)" \
  --schedule-expression "cron(30 12,13 * * ? *)" >/dev/null
CHECK_RULE_ARN=$(aws events describe-rule --name "$CHECK_RULE" --region "$REGION" --query Arn --output text)
aws lambda add-permission --function-name "$FUNCTION" --region "$REGION" \
  --statement-id riverwell-send-check-schedule --action lambda:InvokeFunction \
  --principal events.amazonaws.com --source-arn "$CHECK_RULE_ARN" >/dev/null 2>&1 || true
CHECK_TARGETS=$(mktemp -t gtm-riverwell-send-check-targets)
INGEST_ARN="$INGEST_ARN" python3 -c '
import json, os, sys
json.dump([{"Id": "gtm-ingest", "Arn": os.environ["INGEST_ARN"],
            "Input": json.dumps({"kind": "riverwell_send_check", "apply": True})}], sys.stdout)
' > "$CHECK_TARGETS"
aws events put-targets --rule "$CHECK_RULE" --region "$REGION" \
  --targets "file://$CHECK_TARGETS" >/dev/null
rm -f "$CHECK_TARGETS"
echo "riverwell send check: $CHECK_RULE daily 12:30 + 13:30 UTC ($RIVERWELL_SEND_CHECK)"

rm -rf "$BUILD"
echo
echo "deployed: $URL"
echo "set NEXT_PUBLIC_API_URL / VITE_API_URL to that in the frontend."
