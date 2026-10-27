#!/usr/bin/env bash
#
# deploy.sh's own guard (F21.11): it refuses to run except from
# deploy-clean.sh (GTM_COMMIT set, equal to HEAD, and the shipped tree
# clean), with `--unsafe-tree` the one loud escape. Fake `aws` and `git` on
# PATH; never a real AWS call, never touches this checkout's actual git
# state.
#
#   bash tools/ingest/deploy/test_deploy_guard.sh
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
DEPLOY_SH="$ROOT/tools/ingest/deploy/deploy.sh"
FAILURES=0

check() {  # label pass(0)/fail(1)
  if [ "$2" = 0 ]; then
    echo "  PASS  $1"
  else
    echo "  FAIL  $1"
    FAILURES=$((FAILURES + 1))
  fi
}

FAKES="$(mktemp -d)"
trap 'rm -rf "$FAKES"' EXIT

cat > "$FAKES/aws" <<'EOF'
#!/usr/bin/env bash
# Every call is logged, then fails fast: these tests only need to know
# WHETHER the guard let execution reach AWS, never a working deploy.
echo "$*" >> "${FAKE_AWS_LOG:?}"
exit "${FAKE_AWS_EXIT:-99}"
EOF
chmod +x "$FAKES/aws"

cat > "$FAKES/git" <<'EOF'
#!/usr/bin/env bash
# A minimal git: only the two calls deploy.sh's guard makes.
if [ "$1" = "-C" ]; then shift 2; fi
case "$1" in
  rev-parse) echo "${FAKE_GIT_HEAD:-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}"; exit 0 ;;
  status) [ -n "${FAKE_GIT_DIRTY:-}" ] && echo "$FAKE_GIT_DIRTY"; exit 0 ;;
  *) exit 0 ;;
esac
EOF
chmod +x "$FAKES/git"

# Runs "$@" with the fakes first on PATH; $1 after that is the file to
# capture combined output into. Sets AWS_CALL_COUNT.
run_case() {
  local out="$1"; shift
  local log; log="$(mktemp)"
  FAKE_AWS_LOG="$log" PATH="$FAKES:$PATH" "$@" > "$out" 2>&1
  local rc=$?
  AWS_CALL_COUNT=$(wc -l < "$log" | tr -d ' ')
  rm -f "$log"
  return $rc
}

echo "deploy.sh guard: GTM_COMMIT unset"
unset GTM_COMMIT INGEST_BUCKET
export FAKE_GIT_HEAD=sha1 FAKE_GIT_DIRTY=''
OUT="$(mktemp)"
run_case "$OUT" bash "$DEPLOY_SH"
RC=$?
check "exits non-zero" $([ "$RC" -ne 0 ] && echo 0 || echo 1)
check "prints REFUSED naming deploy-clean.sh, 'GTM_COMMIT is not set'" \
  $(grep -q 'REFUSED: deploy.sh runs only from deploy-clean.sh' "$OUT" && grep -q 'GTM_COMMIT is not set' "$OUT" \
    && echo 0 || echo 1)
check "0 aws calls" $([ "$AWS_CALL_COUNT" = 0 ] && echo 0 || echo 1)
rm -f "$OUT"

echo "deploy.sh guard: GTM_COMMIT != HEAD"
unset INGEST_BUCKET
export GTM_COMMIT=wrongsha FAKE_GIT_HEAD=realhead FAKE_GIT_DIRTY=''
OUT="$(mktemp)"
run_case "$OUT" bash "$DEPLOY_SH"
RC=$?
check "exits non-zero" $([ "$RC" -ne 0 ] && echo 0 || echo 1)
check "prints REFUSED naming GTM_COMMIT and HEAD" \
  $(grep -q 'REFUSED: deploy.sh runs only from deploy-clean.sh' "$OUT" && grep -q 'GTM_COMMIT=wrongsha' "$OUT" \
    && grep -q 'HEAD=realhead' "$OUT" && echo 0 || echo 1)
check "0 aws calls" $([ "$AWS_CALL_COUNT" = 0 ] && echo 0 || echo 1)
rm -f "$OUT"

echo "deploy.sh guard: a dirty shipped path"
export GTM_COMMIT=samesha FAKE_GIT_HEAD=samesha FAKE_GIT_DIRTY=' M tools/ingest/chase.py'
OUT="$(mktemp)"
run_case "$OUT" bash "$DEPLOY_SH"
RC=$?
check "exits non-zero" $([ "$RC" -ne 0 ] && echo 0 || echo 1)
check "prints REFUSED naming a dirty shipped tree" \
  $(grep -q 'REFUSED: deploy.sh runs only from deploy-clean.sh' "$OUT" && grep -qi 'dirty' "$OUT" && echo 0 || echo 1)
check "0 aws calls" $([ "$AWS_CALL_COUNT" = 0 ] && echo 0 || echo 1)
rm -f "$OUT"

echo "deploy.sh guard: --unsafe-tree is the one escape"
unset GTM_COMMIT INGEST_BUCKET
export FAST_REPLY=off FAKE_GIT_HEAD=whatever FAKE_GIT_DIRTY='M tools/ingest/x.py'
OUT="$(mktemp)"
run_case "$OUT" bash "$DEPLOY_SH" --unsafe-tree
RC=$?
check "prints the --unsafe-tree banner" $(grep -qi 'unsafe-tree' "$OUT" && echo 0 || echo 1)
check "never prints the GTM_COMMIT/dirty-tree REFUSED line" \
  $(grep -q 'REFUSED: deploy.sh runs only from deploy-clean.sh' "$OUT" && echo 1 || echo 0)
check "execution reached AWS (the guard was skipped, not just silently passed)" \
  $([ "$AWS_CALL_COUNT" -gt 0 ] && echo 0 || echo 1)
rm -f "$OUT"
unset FAST_REPLY

echo
if [ "$FAILURES" = 0 ]; then
  echo "deploy guard: all checks passed"
  exit 0
else
  echo "deploy guard: $FAILURES failing check(s)"
  exit 1
fi
