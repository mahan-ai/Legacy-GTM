#!/usr/bin/env bash
#
# Proves deploy.sh offline (WPU11a U1): a syntax check, a dry plan that
# makes no npx call, five spellings of the production refusal, two
# structural greps, and an unknown-flag rejection. Plain bash, no
# framework — own pass/fail counters, one line per case, exit 1 if any
# failed. Run from the repo root: ./tools/linkedin/deploy/test_deploy.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"

DEPLOY_SH="tools/linkedin/deploy/deploy.sh"

PASS=0
FAIL=0

pass() { PASS=$((PASS + 1)); echo "PASS - $1"; }
fail() { FAIL=$((FAIL + 1)); echo "FAIL - $1"; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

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
if [[ "$PLAN_OUT" != *"npx convex deploy"* ]]; then
  fail "dry plan output missing planned 'npx convex deploy' line"
  case2_ok=0
fi
if [[ "$PLAN_OUT" != *"PLAN ONLY"* ]]; then
  fail "dry plan output missing 'PLAN ONLY'"
  case2_ok=0
fi
[ "$case2_ok" -eq 1 ] && pass "dry plan: exit 0, no npx call, all six vars + target deployment + npx convex deploy + PLAN ONLY present"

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
MINI="$(mktemp -d)"
trap 'rm -rf "$TMP" "$MINI"' EXIT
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
# with no CONVEX_DEPLOY_KEY line at all.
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

echo
echo "$PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
