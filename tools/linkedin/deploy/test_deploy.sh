#!/usr/bin/env bash
#
# Proves deploy.sh offline (WPU11 U1): a syntax check, a dry plan that makes
# no npx call, five spellings of the production refusal, structural greps
# for the target-bug fix and the --deployment pinning, an unknown-flag
# rejection, the CONVEX_DEPLOY_KEY-in-a-file refusal, and functional checks
# of --backup's F10 refusal, its retention arithmetic, and --release-pause's
# guard. Plain bash, no framework — own pass/fail counters, one line per
# case, exit 1 if any failed. Run from the repo root:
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

VAR_NAMES=(UNIPILE_API_KEY UNIPILE_DSN UNIPILE_WEBHOOK_SECRET ENGINE_FACADE_KEY SLACK_WEBHOOK_URL ATTIO_API_KEY)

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
[ "$case2_ok" -eq 1 ] && pass "dry plan: exit 0, no npx call, all six vars + target deployment + convex dev --once + PLAN ONLY present, no 'convex deploy'"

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
if ! grep -nE '(echo|printf)[^#]*\$\{?(UNIPILE_API_KEY|UNIPILE_DSN|UNIPILE_WEBHOOK_SECRET|ENGINE_FACADE_KEY|SLACK_WEBHOOK_URL|ATTIO_API_KEY)' "$DEPLOY_SH"; then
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

# ── case 9: structural — every real `npx convex env`/`npx convex export`
#    line carries --deployment (comment lines stripped, same as case 8).
case9_ok=1
BAD_LINES="$(echo "$NON_COMMENT" | grep -E 'npx convex (env|export)' | grep -v -- '--deployment' || true)"
if [ -n "$BAD_LINES" ]; then
  fail "line(s) invoke npx convex env/export without --deployment: $BAD_LINES"
  case9_ok=0
fi
if ! echo "$NON_COMMENT" | grep -q 'npx convex env'; then
  fail "no 'npx convex env' invocation found at all — case 9 would pass vacuously"
  case9_ok=0
fi
if ! echo "$NON_COMMENT" | grep -q 'npx convex export'; then
  fail "no 'npx convex export' invocation found at all — case 9 would pass vacuously"
  case9_ok=0
fi
[ "$case9_ok" -eq 1 ] && pass "every npx convex env/export line carries --deployment"

# ── case 10: functional — --backup with LINKEDIN_BACKUP_DIR pointed INSIDE
#    the repo (the mini repo built for case 7) exits 3 and makes no npx call.
cat > "$TMP/bin/npx" <<'STUB'
#!/usr/bin/env bash
touch "$TMP_MARKER"
exit 1
STUB
chmod 755 "$TMP/bin/npx"
BACKUP_MARKER="$TMP/npx-was-called-backup"
INSIDE_DIR="$MINI/backups-inside-repo"

set +e
BACKUP_OUT="$(LINKEDIN_BACKUP_DIR="$INSIDE_DIR" PATH="$TMP/bin:$PATH" TMP_MARKER="$BACKUP_MARKER" bash "$MINI/tools/linkedin/deploy/deploy.sh" --backup 2>&1)"
BACKUP_RC=$?
set -e

case10_ok=1
if [ "$BACKUP_RC" -ne 3 ]; then
  fail "--backup with an in-repo LINKEDIN_BACKUP_DIR exited $BACKUP_RC, expected 3"
  case10_ok=0
fi
if [ -e "$BACKUP_MARKER" ]; then
  fail "--backup with an in-repo LINKEDIN_BACKUP_DIR invoked npx (marker file exists)"
  case10_ok=0
fi
if [[ "$BACKUP_OUT" != *"F10"* ]]; then
  fail "--backup in-repo refusal output does not name F10: $BACKUP_OUT"
  case10_ok=0
fi
[ "$case10_ok" -eq 1 ] && pass "--backup refuses (exit 3, names F10, no npx call) when LINKEDIN_BACKUP_DIR is inside the repo"

# ── case 11: functional — retention arithmetic. Pre-create 10 fake .zip
#    files with dated names, source deploy.sh (sourcing must NOT run main —
#    the bottom guard is what this also proves) and call prune_backups
#    directly, then assert exactly 8 remain and the 2 oldest by name are
#    gone.
RETAIN_DIR="$TMP/retention"
mkdir -p "$RETAIN_DIR"
for i in 01 02 03 04 05 06 07 08 09 10; do
  touch "$RETAIN_DIR/2026-09-$i-fine-ladybug-452.zip"
done

PRUNE_OUT="$(bash -c 'source "$1"; prune_backups "$2"' -- "$ROOT/$DEPLOY_SH" "$RETAIN_DIR" 2>&1)"
REMAINING=$(ls -1 "$RETAIN_DIR"/*.zip 2>/dev/null | wc -l | tr -d ' ')

case11_ok=1
if [ "$REMAINING" -ne 8 ]; then
  fail "prune_backups left $REMAINING files, expected 8"
  case11_ok=0
fi
if [ -e "$RETAIN_DIR/2026-09-01-fine-ladybug-452.zip" ] || [ -e "$RETAIN_DIR/2026-09-02-fine-ladybug-452.zip" ]; then
  fail "prune_backups did not delete the 2 oldest-named files"
  case11_ok=0
fi
if [ ! -e "$RETAIN_DIR/2026-09-10-fine-ladybug-452.zip" ]; then
  fail "prune_backups deleted a file it should have kept"
  case11_ok=0
fi
if [[ "$PRUNE_OUT" != *"deleting old backup"* ]]; then
  fail "prune_backups printed no deletion line: $PRUNE_OUT"
  case11_ok=0
fi
[ "$case11_ok" -eq 1 ] && pass "prune_backups (sourced, no export): 10 files in -> 8 remain, the 2 oldest by name gone"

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


# ── case 14: functional — --backup is re-runnable on the SAME UTC day.
#    Found live on 2026-09-19: the real `npx convex export --path` REFUSES
#    a path that already exists and exits non-zero, so a second --backup on
#    a day that already has a snapshot produced NO file at all (the
#    populated re-export died on an earlier empty one sitting at the target
#    name). The stub below reproduces that CLI behaviour exactly — it
#    refuses an existing --path — so this case fails against the old
#    straight-to-target export and passes only against the staged
#    export-then-move. Both runs must exit 0 and exactly one dated .zip
#    must remain, mode 600, in a 700 directory, OUTSIDE the repo.
cat > "$TMP/bin/npx" <<'STUB'
#!/usr/bin/env bash
# minimal `npx convex export --deployment X --path Y` stand-in
path=""
while [ $# -gt 0 ]; do
  case "$1" in
    --path) path="$2"; shift 2 ;;
    *) shift ;;
  esac
done
if [ -z "$path" ]; then echo "stub npx: no --path" >&2; exit 1; fi
if [ -e "$path" ]; then echo "Error: Path $path already exists." >&2; exit 1; fi
printf 'fake-snapshot-bytes' > "$path"
STUB
chmod 755 "$TMP/bin/npx"

RERUN_DIR="$TMP/backup-rerun"
rm -rf "$RERUN_DIR"

set +e
RERUN_OUT1="$(LINKEDIN_BACKUP_DIR="$RERUN_DIR" PATH="$TMP/bin:$PATH" bash "$MINI/tools/linkedin/deploy/deploy.sh" --backup 2>&1)"
RERUN_RC1=$?
RERUN_OUT2="$(LINKEDIN_BACKUP_DIR="$RERUN_DIR" PATH="$TMP/bin:$PATH" bash "$MINI/tools/linkedin/deploy/deploy.sh" --backup 2>&1)"
RERUN_RC2=$?
set -e

case14_ok=1
if [ "$RERUN_RC1" -ne 0 ]; then
  fail "first --backup exited $RERUN_RC1, expected 0: $RERUN_OUT1"
  case14_ok=0
fi
if [ "$RERUN_RC2" -ne 0 ]; then
  fail "second same-day --backup exited $RERUN_RC2, expected 0 (export must stage-and-move, not write straight to an existing path): $RERUN_OUT2"
  case14_ok=0
fi
RERUN_COUNT=$(ls -1 "$RERUN_DIR"/*.zip 2>/dev/null | wc -l | tr -d ' ')
if [ "$RERUN_COUNT" -ne 1 ]; then
  fail "expected exactly 1 snapshot after two same-day --backup runs, found $RERUN_COUNT"
  case14_ok=0
fi
if [ -n "$(ls -A "$RERUN_DIR" 2>/dev/null | grep '^\.staging-' || true)" ]; then
  fail "--backup left a .staging-* directory behind in $RERUN_DIR"
  case14_ok=0
fi
if [[ "$RERUN_OUT2" != *"retained: 1"* ]]; then
  fail "second --backup did not report 'retained: 1': $RERUN_OUT2"
  case14_ok=0
fi
[ "$case14_ok" -eq 1 ] && pass "--backup is re-runnable on the same UTC day (staged export, moved into place; one snapshot, no staging dir left)"

echo
echo "$PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
