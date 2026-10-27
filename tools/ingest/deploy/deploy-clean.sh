#!/usr/bin/env bash
#
# The only way this loop deploys (RA-6, F21; prd-full.md D13). Deploys a
# pushed commit's EXACT shipped tree, from a fresh detached worktree, never
# the shared checkout, after dev has proven that same tree, with both
# functions' current zips saved first.
#
#   ./tools/ingest/deploy/deploy-clean.sh <sha> prod|dev [--dry] [--rollback] [--switch-on]
#
# Guards (refuse before any write, all printed with no AWS call made):
#   1. prod: <sha> must be an ancestor of origin/main (`git merge-base
#      --is-ancestor`). dev accepts any sha on a remote branch.
#   2. prod (skipped under --rollback): both gtm-ingest-dev and
#      gtm-reply-agent-dev must already run <sha>, or a shipped-paths-only
#      diff against whatever they do run.
#   3. the shipped tree must carry tools/ingest/call_prep.py and deploy.sh's
#      own CALL_PREP env line (skipped under --rollback).
#   --rollback accepts only the one sha in origin/main's
#      loops/sales-hook-magnet/evidence/BASE-0/prod-0-sha.txt (F1.10).
#
# Switches (MAGNET_REPLY, REPLY_AUTOSEND) survive every deploy: the live
# value is read first and kept unless the caller sets it; off -> on needs
# --switch-on. --rollback additionally forces MAGNET_REPLY=off (F21.9).
#
# --dry runs every guard and prints the NOT SHIPPING list, the resolved
# switch values and the planned steps, with no AWS write at all.
set -euo pipefail

usage() {
  echo "usage: deploy-clean.sh <sha> prod|dev [--dry] [--rollback] [--switch-on]" >&2
  exit 2
}

[ $# -ge 2 ] || usage
SHA="$1"; ENV_NAME="$2"; shift 2
DRY=0; ROLLBACK=0; SWITCH_ON=0
for arg in "$@"; do
  case "$arg" in
    --dry) DRY=1 ;;
    --rollback) ROLLBACK=1 ;;
    --switch-on) SWITCH_ON=1 ;;
    *) echo "unknown argument $arg" >&2; usage ;;
  esac
done
case "$ENV_NAME" in prod|dev) ;; *) usage ;; esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
REGION="${AWS_REGION:-us-east-1}"
SHIPPED_PATHS="tools/ingest tools/observe.py tools/finder context/reply-agent"
LOOP_EVID_PATH="loops/sales-hook-magnet/evidence"
# BUCKET needs one aws call (sts get-caller-identity) when INGEST_BUCKET isn't
# set. It's only used for the prod rollback-zip upload at step 8, so it's
# resolved lazily there, not here: every guard above must refuse with zero
# aws calls.
cd "$ROOT"

echo "deploy-clean: $SHA -> $ENV_NAME" "$([ "$DRY" = 1 ] && echo '(dry)' || true)" \
     "$([ "$ROLLBACK" = 1 ] && echo '(rollback)' || true)"

# ── step 1: prod gate — the sha must be on origin/main; dev gate — the sha
#    must be on SOME remote branch (contract §5.6 step 1 / RA-6: "dev accepts
#    any sha on a remote branch", never an unpushed commit-tree sha a worker
#    built by hand and never pushed) ─────────────────────────────────────────
git fetch --quiet origin >/dev/null 2>&1 || true
if [ "$ENV_NAME" = prod ] && ! git merge-base --is-ancestor "$SHA" origin/main 2>/dev/null; then
  echo "REFUSED: $SHA is not on origin/main" >&2
  exit 2
fi
if [ "$ENV_NAME" = dev ] && [ "$ROLLBACK" != 1 ] && \
   [ -z "$(git branch -r --contains "$SHA" 2>/dev/null)" ]; then
  echo "REFUSED: $SHA is not on any remote branch" >&2
  exit 2
fi

# ── --rollback: resolve and pin the one sha it ever accepts (F1.10) ─────────
PROD0_SHA=""
if [ "$ROLLBACK" = 1 ]; then
  PROD0_SHA="$(git show "origin/main:$LOOP_EVID_PATH/BASE-0/prod-0-sha.txt" 2>/dev/null | tr -d '[:space:]')"
  if [ -z "$PROD0_SHA" ]; then
    echo "REFUSED: --rollback: origin/main has no $LOOP_EVID_PATH/BASE-0/prod-0-sha.txt yet" >&2
    exit 2
  fi
  if [ "$SHA" != "$PROD0_SHA" ]; then
    echo "REFUSED: --rollback only accepts the prod-0 sha ($PROD0_SHA), not $SHA" >&2
    exit 2
  fi
fi

# ── step 3: call-prep kept (skipped under --rollback: prod-0 predates it) ───
if [ "$ROLLBACK" != 1 ]; then
  if ! git cat-file -e "$SHA:tools/ingest/call_prep.py" 2>/dev/null; then
    echo "REFUSED: $SHA has no tools/ingest/call_prep.py" >&2
    exit 2
  fi
  if ! git show "$SHA:tools/ingest/deploy/deploy.sh" 2>/dev/null | grep -q 'CALL_PREP'; then
    echo "REFUSED: $SHA's deploy.sh has no CALL_PREP env line" >&2
    exit 2
  fi
fi

# ── step 2: ran in dev, both functions (prod only, skipped under --rollback,
#    which deliberately goes BACKWARD to a tree dev never ran) ──────────────
if [ "$ENV_NAME" = prod ] && [ "$ROLLBACK" != 1 ]; then
  for fn in gtm-ingest-dev gtm-reply-agent-dev; do
    dev_sha="$(aws lambda get-function-configuration --function-name "$fn" --region "$REGION" \
      --query 'Environment.Variables.GTM_COMMIT' --output text 2>/dev/null || true)"
    [ "$dev_sha" = "None" ] && dev_sha=""
    if [ "$dev_sha" = "$SHA" ]; then
      echo "$fn runs $SHA: ok"
    elif [ -n "$dev_sha" ] && git diff --quiet "$dev_sha" "$SHA" -- $SHIPPED_PATHS 2>/dev/null; then
      echo "$fn runs $SHA: ok (shipped paths unchanged since $dev_sha)"
    else
      echo "REFUSED: $SHA has not run in dev ($fn runs $dev_sha; shipped paths differ)" >&2
      exit 2
    fi
  done
fi

# ── step 5: NOT SHIPPING — a reminder, never a gate ──────────────────────────
# The shared checkout (sibling of this worktree) holds whatever other
# sessions' WIP sits uncommitted; a clean detached worktree of $SHA ships
# none of it. Informational only: missing or unreadable is not a failure.
SHARED_CHECKOUT="$(cd "$ROOT/.." 2>/dev/null && pwd)/gtm-hub" || SHARED_CHECKOUT=""
echo "NOT SHIPPING:"
if [ -n "$SHARED_CHECKOUT" ] && [ -d "$SHARED_CHECKOUT/.git" ]; then
  # shellcheck disable=SC2086
  DIRTY="$(git -C "$SHARED_CHECKOUT" status --porcelain -- $SHIPPED_PATHS 2>/dev/null || true)"
  if [ -n "$DIRTY" ]; then
    echo "$DIRTY" | sed 's/^/  /'
  else
    echo "  (the shared checkout's shipped paths are clean)"
  fi
else
  echo "  (no shared checkout found at $SHARED_CHECKOUT; nothing to report)"
fi

# ── step 9: switches survive — read the live value, keep it unless the
#    caller set it; off -> on needs --switch-on (F21.10) ────────────────────
FN_FOR_SWITCHES="gtm-reply-agent$([ "$ENV_NAME" = dev ] && echo '-dev' || true)"

resolve_switch() {  # name default
  local name="$1" default="$2" live caller_set wanted resolved err
  caller_set=0
  eval "caller_set=\${$name+1}"; [ "$caller_set" = 1 ] || caller_set=0
  # A transient AWS read failure must never be read as "no live value yet"
  # (that silently falls to `default`, which for MAGNET_REPLY/REPLY_AUTOSEND
  # is "on" — flipping a live off switch back on with no caller intent,
  # F21.10). Distinguish the two the same way AwsCliStore does for S3 (chase.py):
  # ResourceNotFoundException (the function doesn't exist yet — a genuinely
  # first-ever deploy, no live value to keep) is fine; any other failure
  # (throttling, a network blip, ...) refuses rather than guess.
  err="$(mktemp -t gtm-switch-err)"
  if live="$(aws lambda get-function-configuration --function-name "$FN_FOR_SWITCHES" --region "$REGION" \
    --query "Environment.Variables.$name" --output text 2>"$err")"; then
    :
  elif grep -qi 'ResourceNotFoundException' "$err"; then
    live=""
  else
    echo "REFUSED: could not read $FN_FOR_SWITCHES's live $name ($(head -c 200 "$err" | tr '\n' ' ')); refusing rather than risk silently flipping it" >&2
    rm -f "$err"
    exit 2
  fi
  rm -f "$err"
  [ "$live" = "None" ] && live=""
  if [ "$caller_set" = 1 ]; then
    eval "wanted=\"\${$name}\""
    if [ "$live" = off ] && [ "$wanted" = on ] && [ "$SWITCH_ON" != 1 ]; then
      echo "REFUSED: $name is off live: pass --switch-on to turn it on" >&2
      exit 2
    fi
    echo "$name $wanted (set on the command line)"
    resolved="$wanted"
  elif [ -n "$live" ]; then
    echo "$name $live (kept: live value)"
    resolved="$live"
  else
    echo "$name $default (default: no live value yet)"
    resolved="$default"
  fi
  eval "export $name=\"\$resolved\""
}

resolve_switch MAGNET_REPLY on
resolve_switch REPLY_AUTOSEND on
if [ "$ROLLBACK" = 1 ]; then
  # The rollback IS the soft-rollback too: the restored pre-loop code must
  # never run with the new magnet content on (frozen, F21.9).
  export MAGNET_REPLY=off
  echo "MAGNET_REPLY off (forced: --rollback)"
fi

if [ "$DRY" = 1 ]; then
  echo "DRY: would run $([ "$ENV_NAME" = prod ] && echo deploy.sh || echo 'deploy-dev.sh --no-vercel') with GTM_COMMIT=$SHA"
  echo "DRY: would save both functions' current zips, build the new one, run the import smoke, deploy, and post-check"
  echo "DRY: no AWS write made"
  exit 0
fi

# ── step 6: a fresh, detached worktree of exactly $SHA ──────────────────────
WT_BASE="${TMPDIR:-/tmp}"
WORKTREE="${WT_BASE%/}/deploy-$SHA"
rm -rf "$WORKTREE" 2>/dev/null || true
git worktree add --detach "$WORKTREE" "$SHA" >/dev/null
cleanup() {
  # An EXIT trap's own exit status becomes the WHOLE script's exit status
  # when the main script already finished successfully (bash gotcha,
  # confirmed 2026-10-27: a trap ending on a false `[ ]` turns a clean
  # `rc=0` run into `rc=1` with no message, which is exactly how the
  # --rollback path broke here) — every statement in this function must
  # therefore never be its last if it can be false, so it always ends
  # with an explicit, unconditional `true`.
  git worktree remove --force "$WORKTREE" >/dev/null 2>&1 || rm -rf "$WORKTREE"
  # EXPECTED_ZIP (forward path only) is this script's own mktemp'd private
  # zip (F21.13); deploy.sh never deletes it (OWN_GTM_ZIP=0, fixed
  # 2026-10-27), so this is the one place it gets cleaned up, after the
  # post-check has hashed it. --rollback's EXPECTED_ZIP is the legacy fixed
  # /tmp/gtm-ingest.zip path, which prod-0's own scripts own; left alone.
  if [ "$ROLLBACK" != 1 ] && [ -n "${EXPECTED_ZIP:-}" ]; then
    rm -f "$EXPECTED_ZIP" 2>/dev/null
  fi
  true
}
trap cleanup EXIT
ln -sf "$ROOT/.env" "$WORKTREE/.env"

# ── step 8: save both functions' CURRENT zips before touching anything ──────
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ROLLBACK_DIR="$HOME/gtm-hub-rollback/$STAMP"
mkdir -p "$ROLLBACK_DIR"
FUNCTIONS=$([ "$ENV_NAME" = prod ] && echo "gtm-ingest gtm-reply-agent" || echo "gtm-ingest-dev gtm-reply-agent-dev")
[ "$ENV_NAME" = prod ] && BUCKET="${INGEST_BUCKET:-gtm-hub-ingest-$(aws sts get-caller-identity --query Account --output text)}"
for fn in $FUNCTIONS; do
  # Same split as resolve_switch (F21 theme, 2026-10-27 fix round): a
  # transient AWS read failure here must never be read as "the function
  # doesn't exist yet, nothing to save" — that silently skips the one
  # rollback-zip save D13 requires before any write. Only a genuine
  # ResourceNotFoundException is a real "no live value to roll back to".
  err="$(mktemp -t gtm-rollback-loc-err)"
  if loc="$(aws lambda get-function --function-name "$fn" --region "$REGION" \
    --query 'Code.Location' --output text 2>"$err")"; then
    :
  elif grep -qi 'ResourceNotFoundException' "$err"; then
    loc=""
  else
    echo "REFUSED: could not read $fn's current code location ($(head -c 200 "$err" | tr '\n' ' ')); refusing rather than skip its rollback-zip save" >&2
    rm -f "$err"
    exit 2
  fi
  rm -f "$err"
  [ "$loc" = "None" ] && loc=""
  if [ -n "$loc" ]; then
    curl -sf -o "$ROLLBACK_DIR/$fn.zip" "$loc"
    [ "$ENV_NAME" = prod ] && aws s3 cp "$ROLLBACK_DIR/$fn.zip" "s3://$BUCKET/rollback/$STAMP/$fn.zip" >/dev/null
    echo "saved $fn's current code to $ROLLBACK_DIR/$fn.zip$([ "$ENV_NAME" = prod ] && echo " and s3://$BUCKET/rollback/$STAMP/$fn.zip" || true)"
  else
    echo "note: $fn does not exist yet; nothing to save"
  fi
done

# The import smoke's stand-in for the two modules the Lambda Python runtime
# ships (boto3, botocore) and nothing else. Inert: no attribute talks to AWS.
# Enough for what the handlers touch at import (boto3.client(...) at module
# level, `from botocore.exceptions import ClientError`), plus Session,
# resource() and botocore.config.Config so an ordinary new use of the
# runtime's own SDK never trips the smoke on a laptop.
write_runtime_stub() {  # dir
  local d="$1"
  mkdir -p "$d/boto3" "$d/botocore"
  cat > "$d/boto3/__init__.py" <<'PY'
"""deploy-clean.sh import-smoke stub; the Lambda runtime ships the real boto3."""


class _Inert:
    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Inert()

    def __call__(self, *args, **kwargs):
        return _Inert()


class Session(_Inert):
    pass


def client(*args, **kwargs):
    return _Inert()


def resource(*args, **kwargs):
    return _Inert()
PY
  cat > "$d/botocore/__init__.py" <<'PY'
"""deploy-clean.sh import-smoke stub; the Lambda runtime ships the real botocore."""
PY
  cat > "$d/botocore/exceptions.py" <<'PY'
class BotoCoreError(Exception):
    pass


class ClientError(Exception):
    def __init__(self, error_response=None, operation_name=None):
        self.response = error_response or {}
        self.operation_name = operation_name
        super().__init__(f"stub ClientError ({operation_name})")


def __getattr__(name):  # any other botocore exception: a BotoCoreError subclass
    if name.startswith("__"):
        raise AttributeError(name)
    cls = type(name, (BotoCoreError,), {})
    globals()[name] = cls
    return cls
PY
  cat > "$d/botocore/config.py" <<'PY'
class Config:
    def __init__(self, *args, **kwargs):
        self.args, self.kwargs = args, kwargs
PY
}

# ── step 7: build the zip from the worktree, smoke-test the import ──────────
# `deploy.sh` rebuilds this same package at step 10 (the forward path; it
# has no standalone "build only" mode), so this pre-build exists only to
# smoke-test the import before any Lambda is touched. For prod, step 10
# reuses this exact file (GTM_ZIP), so the post-check can hash it directly;
# `deploy-dev.sh` builds its own separate zip (never GTM_ZIP), so dev's
# post-check instead checks the two functions report the same CodeSha256 as
# each other (one zip, shipped to both) rather than against this copy.
if [ "$ROLLBACK" = 1 ]; then
  # prod-0's own deploy.sh hard-codes /tmp/gtm-ingest.zip, knows nothing of
  # GTM_ZIP, and `zip -qr`s onto whatever is already there: clear it right
  # before that script runs, and skip the pre-build (prod-0 predates the
  # lead-magnet modules this smoke check would otherwise import).
  EXPECTED_ZIP="/tmp/gtm-ingest.zip"
else
  EXPECTED_ZIP="$(mktemp -d)/gtm-deploy-$SHA.zip"
  export GTM_ZIP="$EXPECTED_ZIP"
  BUILD="$(mktemp -d)"
  (cd "$WORKTREE" && cp -R tools/ingest "$BUILD/ingest" \
    && cp tools/ingest/deploy/lambda_handler.py tools/ingest/deploy/reply_handler.py tools/observe.py "$BUILD/" \
    && mkdir -p "$BUILD/finder" "$BUILD/research" "$BUILD/linkedin" "$BUILD/reply_context" \
    && cp tools/finder/__init__.py tools/finder/apify.py tools/finder/budget.py tools/finder/models.py \
         tools/finder/pulls.py tools/finder/config.json tools/finder/treg.py "$BUILD/finder/" \
    && cp tools/research/__init__.py tools/research/exa.py "$BUILD/research/" \
    && cp tools/linkedin/__init__.py tools/linkedin/timezones.py "$BUILD/linkedin/" \
    && cp -R context/reply-agent/. "$BUILD/reply_context/" \
    && rm -rf "$BUILD/ingest/docs" "$BUILD/ingest/deploy" "$BUILD/ingest/runs" "$BUILD/ingest/fleet_credentials.csv")
  # Same cleanup as deploy.sh's own build (verifier finding, 2026-10-27: this
  # pre-build had drifted from deploy.sh's file list, missing both lines) —
  # this zip is only ever thrown away after the smoke test below, never
  # shipped, but a drifted file list is exactly how the smoke test ends up
  # testing a different package from the one deploy.sh actually ships.
  find "$BUILD" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
  find "$BUILD" -name 'bench_models.py' -delete 2>/dev/null || true
  (cd "$BUILD" && zip -qr "$EXPECTED_ZIP" .)
  rm -rf "$BUILD"
  echo "package $(du -h "$EXPECTED_ZIP" 2>/dev/null | cut -f1)"
  SMOKE_DIR="$(mktemp -d)"
  unzip -q "$EXPECTED_ZIP" -d "$SMOKE_DIR"
  # The smoke proves OUR code and the deps we package import. Two things the
  # Lambda itself provides are not in the zip, so a laptop must not fail the
  # smoke for lacking them (DS5a step 1, 2026-10-27: /opt/homebrew python3
  # had no boto3, and a sound tree was refused with ModuleNotFoundError):
  #   - boto3/botocore ship with the Lambda Python runtime. Stubbed ONLY when
  #     this python can't import them, and nothing else is ever stubbed:
  #     every other missing module or import error still refuses. Nothing is
  #     ever installed.
  #   - lambda_handler.py reads os.environ["INGEST_BUCKET"] and
  #     ["APP_PASSWORD"] at import; deploy.sh sets both on the Lambda on every
  #     deploy (INGEST_BUCKET is computed there, never in .env). Unset here,
  #     they get placeholders, never real values, and are never printed.
  STUB_DIR=""
  SMOKE_PYTHONPATH="${PYTHONPATH:-}"
  if ! (cd "$SMOKE_DIR" && python3 -c 'import boto3, botocore.exceptions') >/dev/null 2>&1; then
    STUB_DIR="$(mktemp -d)"
    write_runtime_stub "$STUB_DIR"
    SMOKE_PYTHONPATH="$STUB_DIR${PYTHONPATH:+:$PYTHONPATH}"
    echo "import smoke: boto3 stubbed (runtime-provided)"
  fi
  PLACEHOLDERED=""
  [ -n "${INGEST_BUCKET:-}" ] || PLACEHOLDERED="$PLACEHOLDERED INGEST_BUCKET"
  [ -n "${APP_PASSWORD:-}" ] || PLACEHOLDERED="$PLACEHOLDERED APP_PASSWORD"
  [ -z "$PLACEHOLDERED" ] || echo "import smoke: placeholder env for${PLACEHOLDERED} (deploy.sh sets them on the Lambda)"
  if (cd "$SMOKE_DIR" && PYTHONPATH="$SMOKE_PYTHONPATH" AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-$REGION}" \
      INGEST_BUCKET="${INGEST_BUCKET:-smoke-placeholder}" APP_PASSWORD="${APP_PASSWORD:-smoke-placeholder}" \
      python3 -c 'import ingest.reply_agent, ingest.events, lambda_handler, reply_handler'); then
    echo "import smoke: ok"
  else
    echo "REFUSED: the zip's import smoke failed" >&2
    rm -rf "$SMOKE_DIR" ${STUB_DIR:+"$STUB_DIR"}
    exit 1
  fi
  rm -rf "$SMOKE_DIR" ${STUB_DIR:+"$STUB_DIR"}
fi

# ── step 10: run the real deploy from the worktree ───────────────────────────
DEPLOY_RC=0
if [ "$ROLLBACK" = 1 ]; then
  rm -f "$EXPECTED_ZIP"  # prod-0's deploy.sh `zip -qr`s onto whatever is already there
fi
if [ "$ENV_NAME" = prod ]; then
  (cd "$WORKTREE" && GTM_COMMIT="$SHA" MAGNET_REPLY="$MAGNET_REPLY" REPLY_AUTOSEND="$REPLY_AUTOSEND" \
    GTM_ZIP="$EXPECTED_ZIP" bash tools/ingest/deploy/deploy.sh) || DEPLOY_RC=$?
else
  (cd "$WORKTREE" && GTM_COMMIT="$SHA" MAGNET_REPLY="$MAGNET_REPLY" REPLY_AUTOSEND="$REPLY_AUTOSEND" \
    bash tools/ingest/deploy/deploy-dev.sh --no-vercel) || DEPLOY_RC=$?
fi
if [ "$DEPLOY_RC" != 0 ]; then
  echo "REFUSED: the deploy itself failed (exit $DEPLOY_RC)" >&2
  echo "re-run: ./tools/ingest/deploy/deploy-clean.sh $SHA $ENV_NAME" >&2
  echo "rollback: REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy-clean.sh <prod-0 sha> prod --rollback" >&2
  exit "$DEPLOY_RC"
fi

# ── step 4 (rollback only): merge GTM_COMMIT/MAGNET_REPLY/REPLY_AUTOSEND into
#    each function's live env (frozen, F21.9/F21.13). prod-0's deploy
#    scripts know nothing of these and REPLACE the whole environment, so
#    this is a separate read-merge-write after that script returns. Values
#    are never printed. ───────────────────────────────────────────────────
if [ "$ROLLBACK" = 1 ]; then
  for fn in $FUNCTIONS; do
    MERGE_FILE="$(mktemp -t gtm-rollback-env)"
    # update-function-configuration REPLACES the whole Environment map, so a
    # failed read here must REFUSE, never fall back to '{}' — that would
    # merge GTM_COMMIT/MAGNET_REPLY/REPLY_AUTOSEND onto an empty map and wipe
    # every other secret on this prod Lambda (verifier finding, 2026-10-27).
    # The deploy itself already succeeded (step 10, above); this merge is a
    # best-effort extra on top of it, so a refusal here does not undo that.
    if ! CUR_JSON="$(aws lambda get-function-configuration --function-name "$fn" --region "$REGION" \
      --query 'Environment.Variables' --output json 2>/dev/null)"; then
      echo "REFUSED: could not read $fn's current env; GTM_COMMIT/MAGNET_REPLY/REPLY_AUTOSEND NOT merged (its old env is untouched)" >&2
      rm -f "$MERGE_FILE"
      DEPLOY_RC=1
      continue
    fi
    # every var the python body reads must be a prefix assignment BEFORE the
    # command name: one placed after `python3 -c '...'` is just another
    # argv entry to python3, never an env var (bug fixed 2026-10-27).
    if ! PROD0_SHA="$PROD0_SHA" MAGNET_REPLY="$MAGNET_REPLY" REPLY_AUTOSEND="$REPLY_AUTOSEND" \
      CUR_JSON="$CUR_JSON" MERGE_FILE_OUT="$MERGE_FILE" \
      python3 -c '
import json, os
current = json.loads(os.environ.get("CUR_JSON") or "{}") or {}
current["GTM_COMMIT"] = os.environ["PROD0_SHA"]
current["MAGNET_REPLY"] = os.environ["MAGNET_REPLY"]
current["REPLY_AUTOSEND"] = os.environ["REPLY_AUTOSEND"]
json.dump({"Variables": current}, open(os.environ["MERGE_FILE_OUT"], "w"))
' 2>/dev/null || [ ! -s "$MERGE_FILE" ]; then
      echo "REFUSED: could not build $fn's merged env; GTM_COMMIT/MAGNET_REPLY/REPLY_AUTOSEND NOT merged" >&2
      rm -f "$MERGE_FILE"
      DEPLOY_RC=1
      continue
    fi
    aws lambda update-function-configuration --function-name "$fn" --region "$REGION" \
      --environment "file://$MERGE_FILE" >/dev/null
    aws lambda wait function-updated --function-name "$fn" --region "$REGION" 2>/dev/null || true
    rm -f "$MERGE_FILE"
  done
  if [ "$DEPLOY_RC" != 0 ]; then
    echo "REFUSED: rollback env merge failed for at least one function" >&2
    exit "$DEPLOY_RC"
  fi
  echo "rollback: GTM_COMMIT, MAGNET_REPLY and REPLY_AUTOSEND merged into both functions' env (values not printed)"
fi

# ── step 11: post-check — both functions on $SHA, both code hashes equal ────
FAIL=0
HASHES=""
for fn in $FUNCTIONS; do
  got_commit="$(aws lambda get-function --function-name "$fn" --region "$REGION" \
    --query 'Configuration.Environment.Variables.GTM_COMMIT' --output text 2>/dev/null || true)"
  if [ "$got_commit" != "$SHA" ]; then
    echo "$fn: MISMATCH (commit $got_commit, want $SHA)" >&2
    FAIL=1
    continue
  fi
  got_hash="$(aws lambda get-function --function-name "$fn" --region "$REGION" \
    --query 'Configuration.CodeSha256' --output text 2>/dev/null || true)"
  [ "$got_hash" = "None" ] && got_hash=""
  # An empty hash means either a failed read or a genuinely blank
  # CodeSha256 — §5.6 step 11 and F21.12 require a non-zero exit unless
  # the hash is CONFIRMED equal to the built zip, so a hash we can't read
  # is a FAIL, never silently skipped from the comparison below (verifier
  # finding, 2026-10-27: both reads failing printed "CodeSha256=" and
  # still exited 0 as "is live on prod").
  if [ -z "$got_hash" ]; then
    echo "$fn: REFUSED could not read CodeSha256 (empty or failed read); refusing rather than skip the hash check" >&2
    FAIL=1
    continue
  fi
  echo "$fn: GTM_COMMIT=$got_commit, CodeSha256=$got_hash"
  HASHES="$HASHES $fn=$got_hash"
done
FIRST_HASH=""
for pair in $HASHES; do
  h="${pair#*=}"
  if [ -z "$FIRST_HASH" ]; then
    FIRST_HASH="$h"
  elif [ "$h" != "$FIRST_HASH" ] || [ -z "$h" ]; then
    echo "REFUSED: functions report different CodeSha256 (one zip must ship to both)" >&2
    FAIL=1
  fi
done
if [ "$ENV_NAME" = prod ] && [ "$ROLLBACK" != 1 ] && [ -n "$FIRST_HASH" ]; then
  WANT_HASH="$(openssl dgst -sha256 -binary "$EXPECTED_ZIP" | openssl base64 -A)"
  if [ "$FIRST_HASH" != "$WANT_HASH" ]; then
    echo "REFUSED: CodeSha256 does not match the built zip ($FIRST_HASH != $WANT_HASH)" >&2
    FAIL=1
  fi
fi
if [ "$FAIL" != 0 ]; then
  echo "REFUSED: post-check failed" >&2
  echo "re-run: ./tools/ingest/deploy/deploy-clean.sh $SHA $ENV_NAME" >&2
  echo "rollback: REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy-clean.sh <prod-0 sha> prod --rollback" >&2
  exit 1
fi

mkdir -p "$(dirname "$ROOT/$LOOP_EVID_PATH/deploys.txt")" 2>/dev/null || true
echo "$(date -u +%FT%TZ) $ENV_NAME $SHA $([ "$ROLLBACK" = 1 ] && echo rollback || echo forward)" \
  >> "$ROOT/$LOOP_EVID_PATH/deploys.txt" 2>/dev/null || true
echo "deploy-clean: $SHA is live on $ENV_NAME"
