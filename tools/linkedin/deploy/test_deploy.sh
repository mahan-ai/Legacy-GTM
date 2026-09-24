#!/usr/bin/env bash
#
# Proves deploy.sh offline (WPU11 U1, updated WPU13 U1): a syntax check, a
# dry plan that makes no npx call, five spellings of the production
# refusal, structural greps for the target-bug fix, the --deployment
# pinning, and the --backup delegation, an unknown-flag rejection, the
# CONVEX_DEPLOY_KEY-in-a-file refusal, and a functional check of
# --release-pause's guard. --backup's own functional behavior (the F10
# refusal, retention arithmetic, same-week re-run) moved to
# tools/linkedin/test_backup.py, which drives the real backup.sh directly —
# deploy.sh's own --backup branch is now proven only structurally, as a
# delegation. Plain bash, no framework — own pass/fail counters, one line
# per case, exit 1 if any failed. Run from the repo root:
# ./tools/linkedin/deploy/test_deploy.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"

DEPLOY_SH="tools/linkedin/deploy/deploy.sh"

PASS=0
FAIL=0

pass() { PASS=$((PASS + 1)); echo "PASS - $1"; }
fail() { FAIL=$((FAIL + 1)); echo "FAIL - $1"; }

TMP="$(mktemp -d)"
MINI="$(mktemp -d)"
trap 'rm -rf "$TMP" "$MINI"' EXIT

# WPU16: the Nairon Slack app's SLACK_BOT_TOKEN + SLACK_ALERTS_CHANNEL
# replace SLACK_WEBHOOK_URL (decisions.md 2026-09-24).
VAR_NAMES=(UNIPILE_API_KEY UNIPILE_DSN UNIPILE_WEBHOOK_SECRET ENGINE_FACADE_KEY SLACK_BOT_TOKEN SLACK_ALERTS_CHANNEL ATTIO_API_KEY)

# ── case 1: bash -n exits 0 ──────────────────────────────────────────────────
if bash -n "$DEPLOY_SH"; then
  pass "bash -n $DEPLOY_SH exits 0"
else
  fail "bash -n $DEPLOY_SH did not exit 0"
fi

# ── case 2: dry plan, proving no npx ran ────────────────────────────────────
mkdir -p "$TMP/bin"
cat > "$TMP/bin/npx" <<'STUB'
#!/usr/bin/env bash
touch "$TMP_MARKER"
exit 1
STUB
chmod 755 "$TMP/bin/npx"
export TMP_MARKER="$TMP/npx-was-called"

set +e
PLAN_OUT="$(PATH="$TMP/bin:$PATH" TMP_MARKER="$TMP_MARKER" "./$DEPLOY_SH" 2>&1)"
PLAN_RC=$?
set -e
unset TMP_MARKER

case2_ok=1
if [ "$PLAN_RC" -ne 0 ]; then
  fail "dry plan exited $PLAN_RC, expected 0"
  case2_ok=0
fi
if [ -e "$TMP/npx-was-called" ]; then
  fail "dry plan invoked npx (marker file exists)"
  case2_ok=0
fi
for name in "${VAR_NAMES[@]}"; do
  if [[ "$PLAN_OUT" != *"$name"* ]]; then
    fail "dry plan output missing variable name $name"
    case2_ok=0
  fi
done
if [[ "$PLAN_OUT" != *"target deployment:"* ]]; then
  fail "dry plan output missing 'target deployment:'"
  case2_ok=0
fi
if [[ "$PLAN_OUT" != *"convex dev --once"* ]]; then
  fail "dry plan output missing planned 'convex dev --once' line"
  case2_ok=0
fi
if [[ "$PLAN_OUT" == *"convex deploy"* ]]; then
  fail "dry plan output still mentions 'convex deploy' (the target bug)"
  case2_ok=0
fi
if [[ "$PLAN_OUT" != *"PLAN ONLY"* ]]; then
  fail "dry plan output missing 'PLAN ONLY'"
  case2_ok=0
fi
[ "$case2_ok" -eq 1 ] && pass "dry plan: exit 0, no npx call, all seven vars + target deployment + convex dev --once + PLAN ONLY present, no 'convex deploy'"

# ── case 3: prod refusal, five spellings ────────────────────────────────────
for flag in --prod --PROD --production -prod --prod=1; do
  set +e
  OUT="$("./$DEPLOY_SH" "$flag" 2>&1)"
  RC=$?
  set -e
  ok=1
  if [ "$RC" -ne 2 ]; then
    fail "flag '$flag' exited $RC, expected 2"
    ok=0
  fi
  if [[ "$OUT" != *"REFUSED"* ]]; then
    fail "flag '$flag' output missing REFUSED mention"
    ok=0
  fi
  for name in "${VAR_NAMES[@]}"; do
    if [[ "$OUT" == *"$name"* ]]; then
      fail "flag '$flag' output leaked variable name $name"
      ok=0
    fi
  done
  if [[ "$OUT" == *"target deployment:"* ]]; then
    fail "flag '$flag' output leaked 'target deployment:' line"
    ok=0
  fi
  [ "$ok" -eq 1 ] && pass "prod refusal for flag '$flag': exit 2, REFUSED, no var names, no target deployment line"
done

# ── case 4: structural — never --from-file ──────────────────────────────────
if ! grep -q -- '--from-file' "$DEPLOY_SH"; then
  pass "deploy.sh never contains --from-file"
else
  fail "deploy.sh contains --from-file"
fi

# ── case 5: structural — no echo/printf of a declared variable's value ──────
if ! grep -nE '(echo|printf)[^#]*\$\{?(UNIPILE_API_KEY|UNIPILE_DSN|UNIPILE_WEBHOOK_SECRET|ENGINE_FACADE_KEY|SLACK_BOT_TOKEN|SLACK_ALERTS_CHANNEL|SLACK_WEBHOOK_URL|ATTIO_API_KEY)' "$DEPLOY_SH"; then
  pass "no echo/printf interpolates a declared variable's value"
else
  fail "an echo/printf line interpolates a declared variable's value"
fi

# ── case 6: unknown flag exits 64 ───────────────────────────────────────────
set +e
"./$DEPLOY_SH" --nope >/dev/null 2>&1
RC=$?
set -e
if [ "$RC" -eq 64 ]; then
  pass "unknown flag --nope exits 64"
else
  fail "unknown flag --nope exited $RC, expected 64"
fi

# ── case 7: a project: or prod: CONVEX_DEPLOY_KEY in .env / .env.local is
#    refused, not only the ambient shell env var (review finding — the
#    guard used to check only the ambient var, and only the literal prefix
#    "prod", so a project key sitting in .env reached every real npx call
#    while this refusal saw nothing wrong). Run against a throwaway mini
#    repo, never this real repo's own .env/.env.local.
mkdir -p "$MINI/tools/linkedin/deploy"
cp "$DEPLOY_SH" "$MINI/tools/linkedin/deploy/deploy.sh"
echo '{}' > "$MINI/package.json"
echo '{}' > "$MINI/convex.json"

run_mini_refusal_case() {
  local desc="$1" env_local_key_line="$2" env_key_line="$3"
  {
    echo "CONVEX_DEPLOYMENT=dev:fine-ladybug-452 # team: nairon, project: gtm-hub"
    [ -n "$env_local_key_line" ] && echo "$env_local_key_line"
  } > "$MINI/.env.local"
  {
    echo "UNIPILE_API_KEY=x"
    [ -n "$env_key_line" ] && echo "$env_key_line"
  } > "$MINI/.env"

  set +e
  OUT="$(bash "$MINI/tools/linkedin/deploy/deploy.sh" 2>&1)"
  RC=$?
  set -e
  if [ "$RC" -eq 2 ] && [[ "$OUT" == *"REFUSED"* ]]; then
    pass "$desc: exit 2, REFUSED"
  else
    fail "$desc: exit $RC, output: $OUT"
  fi
}

run_mini_refusal_case "a project: CONVEX_DEPLOY_KEY in .env" "" "CONVEX_DEPLOY_KEY=project:nairon:gtm-hub|abcdef"
run_mini_refusal_case "a prod: CONVEX_DEPLOY_KEY in .env.local" 'CONVEX_DEPLOY_KEY="prod:something|xyz"' ""

# And the safe case still plans clean: a bare dev-shaped .env/.env.local
# with no CONVEX_DEPLOY_KEY line at all. This leaves $MINI in the "safe"
# state that later cases (10, 12) reuse.
echo "CONVEX_DEPLOYMENT=dev:fine-ladybug-452 # team: nairon, project: gtm-hub" > "$MINI/.env.local"
echo "UNIPILE_API_KEY=x" > "$MINI/.env"
set +e
OUT="$(bash "$MINI/tools/linkedin/deploy/deploy.sh" 2>&1)"
RC=$?
set -e
if [ "$RC" -eq 0 ] && [[ "$OUT" == *"PLAN ONLY"* ]]; then
  pass "no CONVEX_DEPLOY_KEY line anywhere: plan still runs clean"
else
  fail "no CONVEX_DEPLOY_KEY line anywhere: exit $RC, output: $OUT"
fi

# ── case 8: structural — the target-bug fix itself. The script must
#    contain `convex dev --once` and must NOT contain `convex deploy`
#    outside a comment line (comment lines, prose explaining the bug this
#    pass fixed, are fine — a real invocation line is not).
NON_COMMENT="$(grep -v '^[[:space:]]*#' "$DEPLOY_SH")"
case8_ok=1
if [[ "$(cat "$DEPLOY_SH")" != *"convex dev --once"* ]]; then
  fail "deploy.sh does not contain 'convex dev --once'"
  case8_ok=0
fi
if echo "$NON_COMMENT" | grep -q 'convex deploy'; then
  fail "deploy.sh contains 'convex deploy' outside a comment line"
  case8_ok=0
fi
[ "$case8_ok" -eq 1 ] && pass "deploy.sh runs 'convex dev --once' and never 'convex deploy' outside a comment"

# ── case 9: structural — every real `npx convex env` line carries
#    --deployment (comment lines stripped, same as case 8), and deploy.sh
#    itself no longer contains any `npx convex export` invocation at all
#    (WPU13 U1: the export moved to backup.py, which deploy.sh only ever
#    reaches through backup.sh --apply — a subprocess exec, never an npx
#    call deploy.sh makes itself).
case9_ok=1
BAD_LINES="$(echo "$NON_COMMENT" | grep -E 'npx convex env' | grep -v -- '--deployment' || true)"
if [ -n "$BAD_LINES" ]; then
  fail "line(s) invoke npx convex env without --deployment: $BAD_LINES"
  case9_ok=0
fi
if ! echo "$NON_COMMENT" | grep -q 'npx convex env'; then
  fail "no 'npx convex env' invocation found at all — case 9 would pass vacuously"
  case9_ok=0
fi
if echo "$NON_COMMENT" | grep -q 'npx convex export'; then
  fail "deploy.sh still contains 'npx convex export' outside a comment (the export moved to backup.py)"
  case9_ok=0
fi
[ "$case9_ok" -eq 1 ] && pass "every npx convex env line carries --deployment, and deploy.sh contains no npx convex export"

# ── case 10: structural — the --backup branch execs backup.sh --apply
#    (WPU13 U1: --backup is now a pure delegation; its own functional
#    behavior — the F10 dir refusal, retention arithmetic, same-week
#    re-run — is proven against the real backup.sh in test_backup.py, not
#    here). The exec line must appear before .env is sourced, i.e. before
#    the `. ./.env` line in the same file.
case10_ok=1
if ! grep -q 'exec "\$ROOT/tools/linkedin/deploy/backup.sh" --apply' "$DEPLOY_SH"; then
  fail "the --backup branch does not exec backup.sh --apply"
  case10_ok=0
fi
EXEC_LINE_NO="$(grep -n 'exec "\$ROOT/tools/linkedin/deploy/backup.sh" --apply' "$DEPLOY_SH" | head -1 | cut -d: -f1 || true)"
SOURCE_ENV_LINE_NO="$(grep -n '^\s*\. \./\.env' "$DEPLOY_SH" | head -1 | cut -d: -f1 || true)"
if [ -n "$EXEC_LINE_NO" ] && [ -n "$SOURCE_ENV_LINE_NO" ] && [ "$EXEC_LINE_NO" -ge "$SOURCE_ENV_LINE_NO" ]; then
  fail "the --backup delegation happens after .env is sourced (line $EXEC_LINE_NO >= $SOURCE_ENV_LINE_NO)"
  case10_ok=0
fi
[ "$case10_ok" -eq 1 ] && pass "the --backup branch execs backup.sh --apply, before .env is sourced"

# ── case 12: functional — --release-pause. `npx` is PATH-shimmed to stub
#    `env get ENGINE_RESTORED_FROM_SNAPSHOT` and log every invocation, so
#    the test can also assert control:resume is never run.
cat > "$TMP/bin/npx" <<'STUB'
#!/usr/bin/env bash
echo "$*" >> "$NPX_LOG"
if [[ "$*" == *"env get ENGINE_RESTORED_FROM_SNAPSHOT"* ]]; then
  printf '%s' "$NPX_ENV_GET_OUTPUT"
  exit 0
fi
echo "unexpected real npx call in case 12: $*" >&2
exit 1
STUB
chmod 755 "$TMP/bin/npx"

NPX_LOG="$TMP/case12-npx.log"
: > "$NPX_LOG"
set +e
NONEMPTY_OUT="$(PATH="$TMP/bin:$PATH" NPX_LOG="$NPX_LOG" NPX_ENV_GET_OUTPUT="2026-09-01T00:00:00Z" bash "$MINI/tools/linkedin/deploy/deploy.sh" --release-pause 2>&1)"
NONEMPTY_RC=$?
set -e

case12_ok=1
if [ "$NONEMPTY_RC" -ne 3 ]; then
  fail "--release-pause with a non-empty marker exited $NONEMPTY_RC, expected 3"
  case12_ok=0
fi
if [[ "$NONEMPTY_OUT" != *"until WPU13 passes"* ]]; then
  fail "--release-pause with a non-empty marker did not print the F7 text: $NONEMPTY_OUT"
  case12_ok=0
fi
if grep -q 'run control:resume' "$NPX_LOG"; then
  fail "--release-pause with a non-empty marker ran control:resume"
  case12_ok=0
fi

: > "$NPX_LOG"
set +e
EMPTY_OUT="$(PATH="$TMP/bin:$PATH" NPX_LOG="$NPX_LOG" NPX_ENV_GET_OUTPUT="" bash "$MINI/tools/linkedin/deploy/deploy.sh" --release-pause 2>&1)"
EMPTY_RC=$?
set -e

if [ "$EMPTY_RC" -ne 0 ]; then
  fail "--release-pause with an empty marker exited $EMPTY_RC, expected 0"
  case12_ok=0
fi
if [[ "$EMPTY_OUT" != *"control:resume"* ]]; then
  fail "--release-pause with an empty marker did not print the resume command: $EMPTY_OUT"
  case12_ok=0
fi
if grep -q 'run control:resume' "$NPX_LOG"; then
  fail "--release-pause with an empty marker ran control:resume instead of only printing it"
  case12_ok=0
fi
[ "$case12_ok" -eq 1 ] && pass "--release-pause: exit 3 + F7 text on a marker, exit 0 + printed-not-run resume command when empty"

# ── case 13: structural — run_smoke passes the REAL prefixed deployment
#    (review finding: `$DEPLOYMENT` has already had its `dev:`/`local:`
#    prefix stripped by step 4, and smoke.py's own `resolve_deployment_pin`
#    cannot recover a stripped `local:` — it assumes `dev:` for any bare
#    `--deployment` value, so a declared `local:` deployment used to be
#    silently re-pinned to a DIFFERENT `dev:` one in every real npx
#    subprocess). `run_smoke()`'s body must forward `$RAW_VALUE` (the
#    value with its real prefix intact, never stripped) via
#    `--deployment-pin`, not just the bare `$DEPLOYMENT` via `--deployment`.
RUN_SMOKE_BODY="$(sed -n '/^run_smoke() {/,/^}/p' "$DEPLOY_SH")"
case13_ok=1
if [[ "$RUN_SMOKE_BODY" != *'--deployment "$DEPLOYMENT"'* ]]; then
  fail "run_smoke() no longer passes --deployment \"\$DEPLOYMENT\""
  case13_ok=0
fi
if [[ "$RUN_SMOKE_BODY" != *'--deployment-pin "$RAW_VALUE"'* ]]; then
  fail "run_smoke() does not pass --deployment-pin \"\$RAW_VALUE\" — a local:/dev: prefix can be lost (review finding)"
  case13_ok=0
fi
[ "$case13_ok" -eq 1 ] && pass "run_smoke() carries the real prefixed deployment through via --deployment-pin \"\$RAW_VALUE\""

# ── case 14: WPU16 — the declared variables are the Slack app's two, and
#    deploy.sh's VARS equals convex/convex.config.ts's env block exactly
#    (the two lists drifting apart is a push that fails with
#    MissingEnvironmentVariables, or a variable pushed that nothing
#    declares). SLACK_WEBHOOK_URL is retired: never in VARS, never `env
#    set`, listed in the plan only as the manual removal command.
CONFIG_TS="tools/linkedin/convex/convex.config.ts"
CONFIG_VARS="$(sed -n '/env: {/,/}/p' "$CONFIG_TS" | grep -oE '^[[:space:]]+[A-Z_]+:' | tr -d ' :' | sort | tr '\n' ' ')"
DEPLOY_VARS="$(grep -m1 -E '^[[:space:]]*VARS=\(' "$DEPLOY_SH" | sed -E 's/^[^(]*\(//; s/\).*$//' | tr ' ' '\n' | grep -v '^$' | sort | tr '\n' ' ')"
EXPECTED_VARS="$(printf '%s\n' "${VAR_NAMES[@]}" | sort | tr '\n' ' ')"
case14_ok=1
if [ "$CONFIG_VARS" != "$DEPLOY_VARS" ]; then
  fail "deploy.sh VARS ($DEPLOY_VARS) != convex.config.ts env ($CONFIG_VARS)"
  case14_ok=0
fi
if [ "$DEPLOY_VARS" != "$EXPECTED_VARS" ]; then
  fail "deploy.sh VARS ($DEPLOY_VARS) != the seven WPU16 names ($EXPECTED_VARS)"
  case14_ok=0
fi
if [[ " $CONFIG_VARS " == *" SLACK_WEBHOOK_URL "* ]]; then
  fail "convex.config.ts still declares SLACK_WEBHOOK_URL"
  case14_ok=0
fi
if echo "$PLAN_OUT" | grep -qE '^  SLACK_WEBHOOK_URL[[:space:]]+(present|MISSING)$'; then
  fail "dry plan still lists SLACK_WEBHOOK_URL as a declared variable"
  case14_ok=0
fi
if echo "$PLAN_OUT" | grep -q 'env set SLACK_WEBHOOK_URL'; then
  fail "dry plan would still push SLACK_WEBHOOK_URL"
  case14_ok=0
fi
if [[ "$PLAN_OUT" != *"npx convex env remove SLACK_WEBHOOK_URL --deployment"* ]]; then
  fail "dry plan does not print the manual removal command for the retired SLACK_WEBHOOK_URL"
  case14_ok=0
fi
[ "$case14_ok" -eq 1 ] && pass "declared variables are the Slack app's two: deploy.sh VARS == convex.config.ts env, SLACK_WEBHOOK_URL retired (removal printed, never pushed)"

echo
echo "$PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
