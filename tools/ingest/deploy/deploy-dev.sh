#!/usr/bin/env bash
#
# Deploy the fast-reply DEV environment (2026-10-08). Idempotent: creates
# what's missing, updates what exists. Never touches prod: no gtm-ingest
# Lambda, no gtm-ingest-role, no gtm-ingest Vercel project, no bucket config.
#
#   ./tools/ingest/deploy/deploy-dev.sh              # AWS + Vercel + smoke
#   ./tools/ingest/deploy/deploy-dev.sh --no-vercel  # Lambdas only
#   ./tools/ingest/deploy/deploy-dev.sh --no-smoke
#   ./tools/ingest/deploy/deploy-dev.sh --rotate-web-key   # new Vercel AWS key
#
# What it builds:
#   role      gtm-dev-role       basic logs + S3 get/put/list on $BUCKET/dev/*
#                                + invoke gtm-reply-agent-dev
#   lambda    gtm-ingest-dev     lambda_handler.handler (webhooks, DEV_FIXTURES=1)
#   lambda    gtm-reply-agent-dev reply_handler.handler (300 s, 512 MB, async
#                                retries 0: a reply that sends email runs once)
#   IAM user  gtm-web-dev        the dev Vercel project's AWS identity, allowed
#                                ONLY lambda:InvokeFunction on the two dev
#                                functions (the prod one, gtm-web, is untouched)
#   vercel    gtm-ingest-dev     tools/web-uploader, deployed from a temp copy
#                                so tools/web-uploader/.vercel (prod) is never
#                                read or written
#
# Env: built from .env into a temp JSON file (never printed, removed on
# exit), then dev overrides. Deliberately NOT shipped to dev: ATTIO_API_KEY
# (dev never touches Attio; DEV_FIXTURES=1 serves the CRM from
# fixtures/dev_reply_leads.json), INSTANTLY_API_KEY (no writes ever), and
# SLACK_WEBHOOK_URL (an incoming webhook posts to its own fixed channel).
# The reply sheet's GSHEETS_* values come from ~/.config (see REPLY_SHEET_*).
# WEBHOOK_SECRET is .env's WEBHOOK_SECRET_DEV, generated and appended to
# .env on the first run.
#
# Bucket note: dev shares prod's bucket under the dev/ prefix only. Nothing
# here changes the bucket. Lifecycle is a manual note: dev/webhook-seen/*,
# dev/reply-threads/* and dev/reply-drafts/* are never pruned; add a rule
# expiring dev/ after ~30 days if they grow.
set -euo pipefail

REGION="us-east-1"
ROLE="gtm-dev-role"
INGEST_FN="gtm-ingest-dev"
AGENT_FN="gtm-reply-agent-dev"
WEB_USER="gtm-web-dev"
VERCEL_ORG="team_z31pcdeNECGO3e7DDuIZY8up"
VERCEL_PROJECT_NAME="gtm-ingest-dev"
# The bot's DM with Luka (orchestrator, 2026-10-08: #test C09TG5V2GKV is
# archived). Threads and buttons work in a DM. Never #alerts (asserted below).
DEV_CHANNEL="${DEV_CHANNEL:-D0C49NXN9UL}"
# booking_link and calendar are real and come from context/reply-agent/assets.json;
# dev only fills the tour video, which has no real value yet.
DEV_ASSETS='{"tour_video_url":"https://nairon.ai/dev-test-video"}'
# The reply sheet (Luka, 2026-10-08): dev rows go to the "Dev tests" tab only.
# Its OAuth client and crm@naironai.com's refresh token are read from the
# two local files below inside the env builder, never printed, never written
# to the repo. Missing files leave the sheet off; replies are unaffected.
REPLY_SHEET_ID="1lmqrTyC8lY5zuK_Le3rF7MsioZdEZ6jtYEtHe_fH8fU"
REPLY_SHEET_TAB="Dev tests"
# Referral follow-up (2026-10-08): the four dev-referral/L1..L4 campaigns
# (`python3 -m tools.ingest.referrals campaigns --env dev --apply`).
DEV_REFERRAL_CAMPAIGNS='{"L1":"4103561","L2":"4103565","L3":"4103566","L4":"4103567"}'
GSHEETS_CLIENT_FILE="$HOME/.config/gsheets-oauth.json"
GSHEETS_TOKEN_FILE="$HOME/.config/gcp/crm-bot-token.json"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"

DO_VERCEL=1; DO_SMOKE=1; ROTATE_WEB_KEY=0
for arg in "$@"; do
  case "$arg" in
    --no-vercel) DO_VERCEL=0 ;;
    --no-smoke) DO_SMOKE=0 ;;
    --rotate-web-key) ROTATE_WEB_KEY=1 ;;
    *) echo "unknown argument $arg" >&2; exit 2 ;;
  esac
done

cd "$ROOT"

# ── the dev webhook secret: generated once, appended (never rewrites .env) ──
if ! grep -q '^WEBHOOK_SECRET_DEV=.' .env; then
  [ -n "$(tail -c1 .env)" ] && printf '\n' >> .env
  printf 'WEBHOOK_SECRET_DEV=%s\n' "$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" >> .env
  echo "generated WEBHOOK_SECRET_DEV and appended it to .env"
fi
set -a; . ./.env; set +a
: "${APP_PASSWORD:?missing in .env}"
: "${WEBHOOK_SECRET_DEV:?missing in .env}"
: "${SLACK_BOT_TOKEN:?missing in .env}"
: "${OPENROUTER_API_KEY:?missing in .env}"
: "${SMARTLEAD_API_KEY:?missing in .env}"

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET="gtm-hub-ingest-$ACCOUNT"
echo "account $ACCOUNT · region $REGION · bucket $BUCKET (dev/ prefix only)"
aws s3api head-bucket --bucket "$BUCKET" >/dev/null   # must exist; never created or changed here

WORK=$(mktemp -d -t gtm-dev)
trap 'rm -rf "$WORK"' EXIT

# ── IAM: the dev Lambda role ─────────────────────────────────────────────────
if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  echo "creating role $ROLE"
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
      "Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  sleep 10  # IAM is eventually consistent
fi
# ListBucket on dev/* makes S3 answer a missing key 404 (not 403), so the
# reply agent can tell "no thread yet" from a real access failure.
# FilterLogEvents on the agent's own log group: `reply_agent health --env dev`.
aws iam put-role-policy --role-name "$ROLE" --policy-name gtm-dev-inline \
  --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
    {\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:PutObject\"],
     \"Resource\":\"arn:aws:s3:::$BUCKET/dev/*\"},
    {\"Effect\":\"Allow\",\"Action\":\"s3:ListBucket\",\"Resource\":\"arn:aws:s3:::$BUCKET\",
     \"Condition\":{\"StringLike\":{\"s3:prefix\":[\"dev/*\"]}}},
    {\"Effect\":\"Allow\",\"Action\":\"lambda:InvokeFunction\",
     \"Resource\":\"arn:aws:lambda:$REGION:$ACCOUNT:function:$AGENT_FN\"},
    {\"Effect\":\"Allow\",\"Action\":\"logs:FilterLogEvents\",
     \"Resource\":\"arn:aws:logs:$REGION:$ACCOUNT:log-group:/aws/lambda/$AGENT_FN:*\"}]}" >/dev/null

# ── package: one zip, both handlers, the context pack ────────────────────────
BUILD="$WORK/build"; mkdir -p "$BUILD/reply_context"
cp -R tools/ingest "$BUILD/ingest"
cp tools/ingest/deploy/lambda_handler.py tools/ingest/deploy/reply_handler.py tools/observe.py "$BUILD/"
# The people finder's Apify client + LinkedIn source (the referral title lookup).
mkdir -p "$BUILD/finder" && cp tools/finder/__init__.py tools/finder/apify.py tools/finder/budget.py \
  tools/finder/models.py tools/finder/pulls.py tools/finder/config.json "$BUILD/finder/"
# The state -> time zone table (cal.lead_zone: no time before 8am theirs).
mkdir -p "$BUILD/linkedin" && cp tools/linkedin/__init__.py tools/linkedin/timezones.py "$BUILD/linkedin/"
cp -R context/reply-agent/. "$BUILD/reply_context/"
# runs/ is 40+ MB of reports and fleet_credentials.csv holds mailbox
# passwords: neither belongs in a dev Lambda.
rm -rf "$BUILD/ingest/docs" "$BUILD/ingest/deploy" "$BUILD/ingest/runs" \
       "$BUILD/ingest/fleet_credentials.csv"
find "$BUILD" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$BUILD" -name 'bench_models.py' -delete 2>/dev/null || true
ZIP="$WORK/gtm-dev.zip"
(cd "$BUILD" && zip -qr "$ZIP" .)
echo "package $(du -h "$ZIP" | cut -f1)"

# ── env: .env values + dev overrides, via a JSON file (never printed) ────────
ENVFILE="$WORK/env.json"
INGEST_BUCKET="$BUCKET" \
APP_PASSWORD="$APP_PASSWORD" \
OPENROUTER_API_KEY="${OPENROUTER_API_KEY:-}" \
OPENROUTER_MODEL="${OPENROUTER_MODEL:-qwen/qwen3.7-flash}" \
WEBHOOK_SECRET="$WEBHOOK_SECRET_DEV" \
SMARTLEAD_API_KEY="${SMARTLEAD_API_KEY:-}" \
SMARTLEAD_WEBHOOK_SECRET="${SMARTLEAD_WEBHOOK_SECRET:-}" \
SLACK_BOT_TOKEN="${SLACK_BOT_TOKEN:-}" \
SLACK_ALERTS_CHANNEL="$DEV_CHANNEL" \
TYPESAFE_API_KEY="${TYPESAFE_API_KEY:-}" \
SENDING_PROVIDER="smartlead" \
REPLY_AGENT_FUNCTION="$AGENT_FN" \
REPLY_STATE_PREFIX="dev/" \
WEBHOOK_SEEN_PREFIX="dev/webhook-seen/" \
DEV_FIXTURES="1" \
REPLY_AUTOSEND="${REPLY_AUTOSEND:-on}" \
REPLY_SEND_DELAY_SECONDS="180" \
REPLY_MAX_AUTO_SENDS="2" \
REPLY_AGENT_MODEL="anthropic/claude-opus-5.5" \
REPLY_ASSETS_JSON="$DEV_ASSETS" \
REPLY_SHEET_ID="$REPLY_SHEET_ID" \
REPLY_SHEET_TAB="$REPLY_SHEET_TAB" \
REFERRAL_CAMPAIGNS_JSON="$DEV_REFERRAL_CAMPAIGNS" \
REFERRAL_FIELD_FORMAT="html" \
REFERRAL_LANES="sales" \
EXA_API_KEY="${EXA_API_KEY:-}" \
APIFY_TOKEN="${APIFY_TOKEN:-}" \
REPLY_CC="lukaeric@naironteam.com" \
INBOXKIT_API_KEY="${INBOXKIT_API_KEY:-}" \
INBOX_CHECK_MAILBOXES="luka.e@naironscale.com" \
INBOX_CHECK_CAMPAIGNS="4105368" \
INBOX_CHECK_PREFIX="dev/inbox-check/" \
REPLY_AUTOBOOK="on" \
REPLY_POINTER="on" \
SMARTLEAD_CATEGORY_WRITES="on" \
GTM_COMMIT="${GTM_COMMIT:-}" \
MAGNET_REPLY="${MAGNET_REPLY:-on}" \
DEV_FIXTURES_OVERLAY_KEY="${DEV_FIXTURES_OVERLAY_KEY:-dev/e2e/leads.json}" \
GSHEETS_CLIENT_FILE="$GSHEETS_CLIENT_FILE" \
GSHEETS_TOKEN_FILE="$GSHEETS_TOKEN_FILE" \
python3 -c '
import json, os, sys
keys = ["BETTERSTACK_DSN_PY", "INGEST_BUCKET", "APP_PASSWORD", "OPENROUTER_API_KEY", "OPENROUTER_MODEL",
        "WEBHOOK_SECRET", "SMARTLEAD_API_KEY", "SMARTLEAD_WEBHOOK_SECRET", "SLACK_BOT_TOKEN",
        "SLACK_ALERTS_CHANNEL", "TYPESAFE_API_KEY", "SENDING_PROVIDER", "REPLY_AGENT_FUNCTION",
        "REPLY_STATE_PREFIX", "WEBHOOK_SEEN_PREFIX", "DEV_FIXTURES", "REPLY_AUTOSEND",
        "REPLY_SEND_DELAY_SECONDS", "REPLY_MAX_AUTO_SENDS", "REPLY_AGENT_MODEL", "REPLY_ASSETS_JSON",
        "REPLY_SHEET_ID", "REPLY_SHEET_TAB", "REFERRAL_CAMPAIGNS_JSON", "REFERRAL_FIELD_FORMAT",
        "REFERRAL_LANES", "EXA_API_KEY", "REPLY_AUTOBOOK", "SMARTLEAD_CATEGORY_WRITES",
        "APIFY_TOKEN", "REPLY_CC", "INBOXKIT_API_KEY", "INBOX_CHECK_MAILBOXES",
        "INBOX_CHECK_CAMPAIGNS", "INBOX_CHECK_PREFIX", "REPLY_POINTER",
        "GTM_COMMIT", "MAGNET_REPLY"]
        # DEV_FIXTURES_OVERLAY_KEY is deliberately NOT in this list (RA-6:
        # "on the dev reply Lambda only"): added to a second, agent-only env
        # file below instead, so gtm-ingest-dev never carries it.
env = {k: os.environ.get(k, "") for k in keys}
# Cal.com bookings of the lead (read-only GET /v2/bookings, Bearer CAL_API_KEY):
# booking fixes check them before any auto-booking, the chase before any touch
# (both 2026-10-09). One line, as in deploy.sh.
env["CAL_API_KEY"] = os.environ.get("CAL_API_KEY", "")
try:
    client = json.load(open(os.environ["GSHEETS_CLIENT_FILE"]))
    client = client.get("installed") or client.get("web") or {}
    token = json.load(open(os.environ["GSHEETS_TOKEN_FILE"]))
    env["GSHEETS_CLIENT_ID"] = client.get("client_id", "")
    env["GSHEETS_CLIENT_SECRET"] = client.get("client_secret", "")
    env["GSHEETS_REFRESH_TOKEN"] = token.get("refresh_token", "")
except (OSError, ValueError, KeyError):
    print("NOTE: Google OAuth files unreadable; the reply sheet stays off", file=sys.stderr)
assert env["REPLY_SHEET_TAB"] != "Replies", "dev must never write the prod Replies tab"
assert env["SLACK_ALERTS_CHANNEL"] != "C0C3ZNSAL91", "dev must never post to #alerts"
json.dump({"Variables": env}, sys.stdout)
' > "$ENVFILE"

# DEV_FIXTURES_OVERLAY_KEY, agent-only (RA-6): a copy of ENVFILE's own JSON
# plus that one key, never written into $ENVFILE itself (gtm-ingest-dev's).
AGENT_ENVFILE="$WORK/agent-env.json"
DEV_FIXTURES_OVERLAY_KEY="${DEV_FIXTURES_OVERLAY_KEY:-dev/e2e/leads.json}" \
ENVFILE="$ENVFILE" AGENT_ENVFILE_OUT="$AGENT_ENVFILE" python3 -c '
import json, os
doc = json.load(open(os.environ["ENVFILE"]))
doc["Variables"]["DEV_FIXTURES_OVERLAY_KEY"] = os.environ["DEV_FIXTURES_OVERLAY_KEY"]
json.dump(doc, open(os.environ["AGENT_ENVFILE_OUT"], "w"))
'

deploy_fn() {  # name handler timeout memory envfile
  local name="$1" handler="$2" timeout="$3" memory="$4" envfile="${5:-$ENVFILE}"
  if aws lambda get-function --function-name "$name" --region "$REGION" >/dev/null 2>&1; then
    echo "updating $name"
    aws lambda update-function-code --function-name "$name" --region "$REGION" \
      --zip-file "fileb://$ZIP" >/dev/null
    aws lambda wait function-updated --function-name "$name" --region "$REGION"
    aws lambda update-function-configuration --function-name "$name" --region "$REGION" \
      --role "arn:aws:iam::$ACCOUNT:role/$ROLE" --handler "$handler" --runtime python3.12 \
      --timeout "$timeout" --memory-size "$memory" --environment "file://$envfile" >/dev/null
  else
    echo "creating $name"
    local tries=0
    until aws lambda create-function --function-name "$name" --region "$REGION" \
        --runtime python3.12 --handler "$handler" --role "arn:aws:iam::$ACCOUNT:role/$ROLE" \
        --timeout "$timeout" --memory-size "$memory" \
        --zip-file "fileb://$ZIP" --environment "file://$envfile" >/dev/null 2>"$WORK/create.err"; do
      tries=$((tries + 1))
      # A brand-new role takes a few seconds before Lambda can assume it.
      if [ "$tries" -ge 6 ] || ! grep -q "cannot be assumed" "$WORK/create.err"; then
        cat "$WORK/create.err" >&2; exit 1
      fi
      sleep 5
    done
  fi
  aws lambda wait function-updated --function-name "$name" --region "$REGION"
}

deploy_fn "$INGEST_FN" lambda_handler.handler 120 512 "$ENVFILE"
deploy_fn "$AGENT_FN" reply_handler.handler 300 512 "$AGENT_ENVFILE"
aws lambda put-function-event-invoke-config --function-name "$AGENT_FN" --region "$REGION" \
  --maximum-retry-attempts 0 --maximum-event-age-in-seconds 3600 >/dev/null
echo "lambdas ready: $INGEST_FN, $AGENT_FN (async retries 0)"

[ "$DO_VERCEL" = 1 ] || { echo "skipping Vercel (--no-vercel)"; exit 0; }

# ── IAM: the dev Vercel project's own least-privilege user ───────────────────
if ! aws iam get-user --user-name "$WEB_USER" >/dev/null 2>&1; then
  echo "creating IAM user $WEB_USER"
  aws iam create-user --user-name "$WEB_USER" >/dev/null
fi
aws iam put-user-policy --user-name "$WEB_USER" --policy-name invoke-dev-only \
  --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
    {\"Effect\":\"Allow\",\"Action\":\"lambda:InvokeFunction\",\"Resource\":[
      \"arn:aws:lambda:$REGION:$ACCOUNT:function:$INGEST_FN\",
      \"arn:aws:lambda:$REGION:$ACCOUNT:function:$AGENT_FN\"]}]}" >/dev/null

# Every vercel call targets the dev project by id from a scratch directory,
# so the prod link in tools/web-uploader/.vercel can never be picked up.
VERCEL_PROJECT_ID=$(cd "$WORK" && env -u VERCEL_ORG_ID -u VERCEL_PROJECT_ID \
  vercel project inspect "$VERCEL_PROJECT_NAME" --scope nairon-ai 2>&1 | awk '$1 == "ID" && !id {id = $2} END {print id}')
case "$VERCEL_PROJECT_ID" in prj_*) ;; *) echo "could not resolve the $VERCEL_PROJECT_NAME project id" >&2; exit 1 ;; esac
export VERCEL_ORG_ID="$VERCEL_ORG" VERCEL_PROJECT_ID
echo "vercel project $VERCEL_PROJECT_NAME ($VERCEL_PROJECT_ID)"

vset() {  # name value [--sensitive]; the value goes through stdin, never argv
  printf '%s' "$2" | (cd "$WORK" && vercel env add "$1" production --force --yes ${3:-} >/dev/null 2>&1) \
    || { echo "vercel env add $1 failed" >&2; exit 1; }
}
vset INGEST_FUNCTION "$INGEST_FN"
vset REPLY_AGENT_FUNCTION "$AGENT_FN"
vset AWS_REGION "$REGION"
vset WEBHOOK_SECRET "$WEBHOOK_SECRET_DEV" --sensitive
if [ -n "${SLACK_SIGNING_SECRET:-}" ]; then
  vset SLACK_SIGNING_SECRET "$SLACK_SIGNING_SECRET" --sensitive
else
  echo "NOTE: SLACK_SIGNING_SECRET is not in .env: the Send button route answers 500 until it is"
fi
KEYS=$(aws iam list-access-keys --user-name "$WEB_USER" --query 'length(AccessKeyMetadata)' --output text)
if [ "$KEYS" = "0" ] || [ "$ROTATE_WEB_KEY" = 1 ]; then
  if [ "$ROTATE_WEB_KEY" = 1 ] && [ "$KEYS" != "0" ]; then
    for old in $(aws iam list-access-keys --user-name "$WEB_USER" --query 'AccessKeyMetadata[].AccessKeyId' --output text); do
      aws iam delete-access-key --user-name "$WEB_USER" --access-key-id "$old"
    done
  fi
  KEYJSON=$(aws iam create-access-key --user-name "$WEB_USER" --output json)
  vset AWS_ACCESS_KEY_ID "$(printf '%s' "$KEYJSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["AccessKey"]["AccessKeyId"], end="")')" --sensitive
  vset AWS_SECRET_ACCESS_KEY "$(printf '%s' "$KEYJSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["AccessKey"]["SecretAccessKey"], end="")')" --sensitive
  unset KEYJSON
  echo "set $WEB_USER access key on the Vercel project"
  sleep 10  # a new IAM key takes a moment to work
fi

# Deploy from a clean copy: no node_modules, no dist, no .vercel (prod link).
SRC="$WORK/web"
rsync -a --exclude node_modules --exclude dist --exclude .vercel tools/web-uploader/ "$SRC/"
(cd "$SRC" && vercel deploy --prod --yes >"$WORK/vercel.out" 2>"$WORK/vercel.err") \
  || { cat "$WORK/vercel.err" >&2; exit 1; }
URL=$(python3 -c 'import re, sys; t = open(sys.argv[1]).read() + open(sys.argv[2]).read(); m = re.findall(r"https://[a-z0-9.-]+[.]vercel[.]app", t); print(m[0] if m else "(see vercel output)")' "$WORK/vercel.out" "$WORK/vercel.err")
[ ! -e "$SRC/.vercel" ] || rm -rf "$SRC/.vercel"
echo "vercel deployment: $URL"
BASE="https://$VERCEL_PROJECT_NAME.vercel.app"
echo "dev ingress: $BASE/api/webhook?source=smartlead&k=<WEBHOOK_SECRET_DEV>"
echo "slack interactivity: $BASE/api/slack-action"

[ "$DO_SMOKE" = 1 ] || exit 0

# ── smoke: a synthetic positive EMAIL_REPLY for the smoke persona ────────────
# The fixture's "DEV SMOKE TEST (ignore)" lead, on a fresh +tag address (the
# fixture matches the base address), so every run opens its own clearly
# labelled thread and never leaves state on the real test addresses.
# The campaign and lead ids are fake on purpose: the agent fails at Smartlead
# and must say so in #test, which proves the hand-off and Slack threading
# without the model or any email send.
echo "smoke: POST a synthetic EMAIL_REPLY to the dev webhook"
STAMP=$(date -u +%Y-%m-%dT%H:%M:%S.000Z)
SMOKE_ID="smoke-$(date -u +%s)"
BODY=$(SMOKE_ID="$SMOKE_ID" STAMP="$STAMP" python3 -c '
import json, os
print(json.dumps({"event_type": "EMAIL_REPLY",
  "to_email": "dev-smoke-test+" + os.environ["SMOKE_ID"] + "@naironapp.com",
  "campaign_id": 999000111, "campaign_name": "dev-fastreply/podcast/SMOKE-TEST",
  "stats_id": "smoke-stats", "sl_email_lead_id": 999000222, "time_replied": os.environ["STAMP"],
  "reply_message": {"message_id": "<" + os.environ["SMOKE_ID"] + "@smoke.test>",
                    "html": "<p>Sure, sounds interesting. Happy to do it.</p>",
                    "time": os.environ["STAMP"]},
  "event_timestamp": os.environ["STAMP"], "subject": "[DEV SMOKE TEST] Re: guest on my podcast?"}))')
CODE=$(printf '%s' "$BODY" | curl -s -o "$WORK/smoke.json" -w '%{http_code}' -X POST \
  -H 'Content-Type: application/json' -H "X-Request-Id: $SMOKE_ID" --data-binary @- \
  "$BASE/api/webhook?source=smartlead&k=$WEBHOOK_SECRET_DEV")
echo "smoke: HTTP $CODE · $(python3 -c 'import json,sys; r=json.load(open(sys.argv[1])); print({k: r.get(k) for k in ("ok","event","person","reply_handoff")})' "$WORK/smoke.json" 2>/dev/null || echo unreadable)"
echo "smoke: check logs with"
echo "  aws logs tail /aws/lambda/$INGEST_FN --since 5m --region $REGION"
echo "  aws logs tail /aws/lambda/$AGENT_FN --since 5m --region $REGION"
