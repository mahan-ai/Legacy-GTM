#!/usr/bin/env bash
# Offline, self-contained test for digest.py / digest.sh (F26.1).
#
# Everything lives under a mktemp dir and a from-scratch LOCAL git repo
# (never origin, never a `git fetch`, never any network call). Nothing is
# written to the real repo or to loops/sales-hook-magnet/evidence/.
#
# Covers, in order:
#   A. the forbidden-string + syntax checks on all 3 owned files;
#   B. one of each criterion status (PASS/FAIL/RECORDED/WAITING/GATED),
#      plus the negative-expect ('!'), $VAR-expansion, EMPTY-output, and
#      exit-code-aware test-runner rows from the verifier findings;
#   C. the deploy-drift line: a normal PASS, a FAIL-path drift (one
#      function behind), and a rollback PASS (the prod-0/pre-loop-prod
#      case) -- all against a local git fixture, never the real repo;
#   D. 5 mutation tests: each disables one guard in a scratch copy of
#      digest.py and proves the existing fixtures above would have caught
#      it (the mutated run must disagree with the correct answer) --
#      drift sha-equality, drift ancestor check, the WAITING clock
#      (is_future forced True), the withdrawn skip, and the --quick F21.5
#      "new failed" digit-run parsing (a substring-'0' regex misreading
#      '10 new failed' as zero);
#   E. the DIGEST_DEPTH recursion guard in digest.sh itself.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT"

DIGEST_PY="$SCRIPT_DIR/digest.py"
DIGEST_SH="$SCRIPT_DIR/digest.sh"

fail() {
  echo "FAIL: $1" >&2
  exit 1
}

# The same forbidden-string pattern F26.1 greps digest.sh for, built so
# this file itself never carries the literal substrings either.
P='--ap''ply|lambda inv''oke|deploy-cle''an'

echo "== forbidden-string check (digest.sh, digest.py, digest_checks.tsv) =="
for f in loops/sales-hook-magnet/digest.sh loops/sales-hook-magnet/digest.py loops/sales-hook-magnet/digest_checks.tsv; do
  n=$(grep -c -E -- "$P" "$f" || true)
  [ "$n" = "0" ] || fail "$f has $n forbidden-string hit(s)"
  echo "$f: 0 forbidden-string hits"
done

bash -n "$DIGEST_SH" || fail "digest.sh fails bash -n"
python3 -c "import ast; ast.parse(open('$DIGEST_PY').read())" \
  || fail "digest.py fails to parse"

# ---------------------------------------------------------------------------
# F1.2a point-in-time guard (on the REAL digest_checks.tsv, not a fixture).
# F1.2a's check is a snapshot: it diffs the prod zip against the shared
# checkout's working tree at Step 0 (prd-full F1.2a: "run in the shared
# checkout"). The first loop deploy changes the prod zip by design, so a
# live 'repeat' recheck of that same diff fails forever afterwards -- it
# can only ever hold at the one moment it was taken. F1.2a must stay tagged
# 'recorded' (exactly like F1.2b), with recheck/expect left at '-' so it is
# never re-run (F26.1's "recorded criteria ... are never re-run").
#
# F1.10 only diffs two fixed git shas (origin/pre-loop-prod, the committed
# BASE-0/prod-0-sha.txt) -- neither moves after Step 0 -- so today it has
# no live prod-zip comparison and 'repeat' is safe. If a future edit adds
# one to F1.10's recheck (the prd-full "F1.2a diff" step), it must be
# tagged 'recorded' too, or it will hit the exact same bug.
# ---------------------------------------------------------------------------
echo "== F1.2a / F1.10 point-in-time guard (digest_checks.tsv) =="
REAL_TSV="loops/sales-hook-magnet/digest_checks.tsv"

F12A_ROW="$(awk -F'\t' '$1=="F1.2a"' "$REAL_TSV")"
[ -n "$F12A_ROW" ] || fail "F1.2a row missing from $REAL_TSV"
F12A_TAG="$(echo "$F12A_ROW" | cut -f3)"
[ "$F12A_TAG" = "recorded" ] \
  || fail "F1.2a tag is '$F12A_TAG', must be 'recorded' (a live repeat recheck of the prod-zip-vs-tree diff fails forever after the first loop deploy)"
F12A_RECHECK="$(echo "$F12A_ROW" | cut -f5)"
[ "$F12A_RECHECK" = "-" ] \
  || fail "F1.2a recheck is '$F12A_RECHECK', expected '-' (recorded rows are never re-run)"
echo "F1.2a: tagged recorded, recheck '-'"

F110_ROW="$(awk -F'\t' '$1=="F1.10"' "$REAL_TSV")"
[ -n "$F110_ROW" ] || fail "F1.10 row missing from $REAL_TSV"
F110_TAG="$(echo "$F110_ROW" | cut -f3)"
F110_RECHECK="$(echo "$F110_ROW" | cut -f5)"
if echo "$F110_RECHECK" | grep -qE -- 'diff -rq|/tmp/z'; then
  [ "$F110_TAG" = "recorded" ] \
    || fail "F1.10's recheck now carries a live prod-zip diff ('diff -rq'/'/tmp/z') but its tag is '$F110_TAG', not 'recorded' -- same point-in-time bug as F1.2a"
else
  echo "F1.10: recheck has no live zip-diff component (only fixed-sha comparisons) -- 'repeat' is safe"
fi

# ---------------------------------------------------------------------------
# F1.2c point-in-time guard (on the REAL digest_checks.tsv, not a fixture).
# F1.2c's check ("git diff --name-only main origin/main -- tools/ingest
# tools/observe.py tools/finder context/reply-agent") records which WIP
# files the prod Lambda carried that were NOT yet on origin/main at DS1
# verify time (evidence/F1.2c.txt holds the VERIFY at 2026-10-27T08:32:54Z).
# Commit 41fbe892 then committed that WIP to main, and 633f842b merged
# origin/main into the shared checkout's local main, so a live 'repeat'
# recheck of the same diff now legitimately returns a different file list
# and fails forever -- the exact F1.2a bug 5cd908a2 fixed, on the same
# command shape. Tag it 'recorded' with recheck/expect at '-', exactly
# like F1.2a/F1.2b, so F26.1 prints RECORDED <VERIFY time> and never
# re-runs it.
# ---------------------------------------------------------------------------
echo "== F1.2c point-in-time guard (digest_checks.tsv) =="
F12C_ROW="$(awk -F'\t' '$1=="F1.2c"' "$REAL_TSV")"
[ -n "$F12C_ROW" ] || fail "F1.2c row missing from $REAL_TSV"
F12C_TAG="$(echo "$F12C_ROW" | cut -f3)"
[ "$F12C_TAG" = "recorded" ] \
  || fail "F1.2c tag is '$F12C_TAG', must be 'recorded' (origin/main moved past F1.2c's DS1 snapshot once 41fbe892 landed that WIP and 633f842b merged origin/main into main, so a live repeat recheck of the same git diff now returns a different list and fails forever)"
F12C_RECHECK="$(echo "$F12C_ROW" | cut -f5)"
[ "$F12C_RECHECK" = "-" ] \
  || fail "F1.2c recheck is '$F12C_RECHECK', expected '-' (recorded rows are never re-run)"
echo "F1.2c: tagged recorded, recheck '-'"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# ---------------------------------------------------------------------------
# F10.2 / F10.3 hiring-report recheck guard (W0d verifier MEDIUM findings).
#
# Two things the T1.x fixture rows above cannot prove, because they run a
# hand-copied regex against a plain `echo`, never the real TSV row or a
# real hiring-report shape:
#
#   1. That the REAL F10.3 row in digest_checks.tsv (not a copy of it)
#      actually pins checked >= 1 and BOTH canary legs to 'ok' -- so a
#      future edit that re-loosens the real row (drops the [1-9] digit
#      class, or re-admits 'skipped'/'failed') is caught here even if
#      nobody remembers to update the T1.x copy too. This is the exact
#      failure mode the finding names: mutating the real row left the
#      hand-copied T1.x tests silently green.
#   2. That BOTH real recheck commands (extracted from the TSV, not
#      retyped) actually work against a hiring.py-shaped report: a good
#      report (checked>=1, canary ok/ok) reads PASS on both rows, and the
#      exact bad shape a too-low cap / treg refusal / missing TREG_TOKEN
#      produces (checked=0, canary skipped/skipped) reads FAIL on F10.3
#      while still reading PASS on F10.2 (which only bounds spend, not
#      the canary). A facts-file fixture dated a day later than the
#      report (the UTC/local date-mismatch LOW finding) is also thrown
#      in, to prove the '-facts.json' exclusion keeps it from being
#      picked by sorted()[-1].
#   3. That F10.2's real expect actually bounds spend on the OVER-cap
#      side too (the W0d-w3c MEDIUM finding): the two fixtures in (2)
#      are both under the 0.05 cap, so a loosened real F10.2 expect (for
#      example the old '^\d', which still matches the leading digit of
#      "0.09") kept reading PASS on every fixture this guard ran. A
#      third, over-cap fixture (checked>=1, canary ok/ok, total_usd
#      0.09) closes that gap: it must read FAIL on F10.2 and -- because
#      F10.3 only bounds the canary, never spend -- PASS on F10.3, the
#      same independence the low-spend fixture in (2) proves in reverse.
#      A direct static check (no fixture, no subprocess) that F10.2's
#      real expect rejects the literal strings "0.09" and "0.051" backs
#      this up as a second, cheaper line of defense.
# ---------------------------------------------------------------------------
echo "== F10.2 / F10.3 hiring-report recheck guard (real digest_checks.tsv rows) =="

F102_ROW="$(awk -F'\t' '$1=="F10.2"' "$REAL_TSV")"
[ -n "$F102_ROW" ] || fail "F10.2 row missing from $REAL_TSV"
F102_RECHECK="$(echo "$F102_ROW" | cut -f5)"
F102_EXPECT="$(echo "$F102_ROW" | cut -f6)"

F103_ROW="$(awk -F'\t' '$1=="F10.3"' "$REAL_TSV")"
[ -n "$F103_ROW" ] || fail "F10.3 row missing from $REAL_TSV"
F103_RECHECK="$(echo "$F103_ROW" | cut -f5)"
F103_EXPECT="$(echo "$F103_ROW" | cut -f6)"

echo "$F103_EXPECT" | grep -qE 'canary_indeed=ok canary_linkedin=ok\$?$' \
  || fail "F10.3's real expect '$F103_EXPECT' no longer pins canary_indeed/canary_linkedin to 'ok' -- a skipped or failed canary must never read PASS"
echo "$F103_EXPECT" | grep -q 'skipped' \
  && fail "F10.3's real expect '$F103_EXPECT' still accepts 'skipped' -- a cap too low to afford the canary (or a treg refusal / missing TREG_TOKEN) must read FAIL, not PASS"
echo "$F103_EXPECT" | grep -qE '\[1-9\]' \
  || fail "F10.3's real expect '$F103_EXPECT' does not require checked >= 1 (a [1-9]\\d* digit class) -- checked=0 must read FAIL"
echo "F10.3 real expect: pins checked>=1 and canary_indeed/canary_linkedin=ok, rejects 'skipped' -- $F103_EXPECT"

HFIX="$TMP/hiring-fixture"
mkdir -p "$HFIX/tools/research/runs"

# A good report: checked=6, both canary legs ok, spend under the cap.
cat > "$HFIX/tools/research/runs/2026-01-01-digestfix-good-hiring.json" <<'EOF'
{"tool":"research","run_id":"2026-01-01-digestfix-good-hiring","label":"digestfix-good-hiring","started":"2026-01-01T00:00:00+00:00","ended":"2026-01-01T00:05:00+00:00","applied":true,"stages":{},"cost":{"spent_usd":0.0122,"calls":9,"by_endpoint":{},"total_usd":0.0122,"cap_usd":0.05},"timings":{"total_seconds":1.0,"by_stage":{}},"balanced":true,"unbalanced":[],"report":{"today":"2026-01-01","window":{},"config":"ok","canary":{"linkedin":"ok","indeed":"ok"},"counts":{"checked":6,"hiring":2,"none":4,"indeed_unknown":0,"stopped":{},"skipped_canary_failed":0},"facts_path":null,"alarms":[],"notes":[],"accounts":[]}}
EOF

# A facts-only file, dated ONE DAY LATER than the report above (the real
# UTC-vs-local date mismatch: hiring.py's facts file is dated with local
# date.today(), the report with the UTC 'started' field) -- must be
# excluded by the '-facts.json' filter even though it would otherwise be
# picked last by sorted().
cat > "$HFIX/tools/research/runs/2026-01-02-digestfix-good-hiring-facts.json" <<'EOF'
{"not_a_report": true, "no cost or report key here": true}
EOF

# A bad report: checked=0, both canary legs skipped, spend ~0 -- exactly
# what a --cap-usd too low to afford the canary (or a treg refusal /
# missing TREG_TOKEN) produces.
cat > "$HFIX/tools/research/runs/2026-01-03-digestfix-bad-hiring.json" <<'EOF'
{"tool":"research","run_id":"2026-01-03-digestfix-bad-hiring","label":"digestfix-bad-hiring","started":"2026-01-03T00:00:00+00:00","ended":"2026-01-03T00:00:01+00:00","applied":true,"stages":{},"cost":{"spent_usd":0.0,"calls":0,"by_endpoint":{},"total_usd":0.0,"cap_usd":0.001},"timings":{"total_seconds":0.1,"by_stage":{}},"balanced":true,"unbalanced":[],"report":{"today":"2026-01-03","window":{},"config":"ok","canary":{"linkedin":"skipped","indeed":"skipped"},"counts":{"checked":0,"hiring":0,"none":0,"indeed_unknown":0,"stopped":{},"skipped_canary_failed":0},"facts_path":null,"alarms":[],"notes":[],"accounts":[]}}
EOF

run_hiring_recheck() {
  # $1 = L3 label, $2 = the REAL recheck command straight from the TSV
  # (references $L3; expanded here by bash itself, exactly as digest.py's
  # own `bash -c "set -o pipefail; " + cmd` expands it).
  ( cd "$HFIX" && L3="$1" bash -c "set -o pipefail; $2" )
}

expect_matches() {
  # $1 = recheck output, $2 = expect regex -- mirrors digest.py's own
  # re.search(live_expect, out, re.MULTILINE) exactly (same engine, same
  # flag), not a bash/grep re-approximation of it.
  python3 -c '
import re, sys
out, expect = sys.argv[1], sys.argv[2]
sys.exit(0 if re.search(expect, out, re.MULTILINE) else 1)
' "$1" "$2"
}

GOOD_F102_OUT="$(run_hiring_recheck digestfix-good "$F102_RECHECK")"
expect_matches "$GOOD_F102_OUT" "$F102_EXPECT" \
  || fail "F10.2's real recheck command, run against a good hiring-report fixture (output: '$GOOD_F102_OUT'), did not match F10.2's real expect -- the real row is broken against the real report shape"
echo "F10.2 real recheck vs good fixture (facts file present but excluded): PASS ($GOOD_F102_OUT)"

GOOD_F103_OUT="$(run_hiring_recheck digestfix-good "$F103_RECHECK")"
expect_matches "$GOOD_F103_OUT" "$F103_EXPECT" \
  || fail "F10.3's real recheck command, run against a good hiring-report fixture (output: '$GOOD_F103_OUT'), did not match F10.3's real expect -- the real row is broken against the real report shape"
echo "F10.3 real recheck vs good fixture (facts file present but excluded): PASS ($GOOD_F103_OUT)"

BAD_F103_OUT="$(run_hiring_recheck digestfix-bad "$F103_RECHECK")"
if expect_matches "$BAD_F103_OUT" "$F103_EXPECT"; then
  fail "F10.3's real recheck command, run against the checked=0/canary-skipped fixture (output: '$BAD_F103_OUT'), matched F10.3's real expect -- a run where the canary never ran must read FAIL, not PASS"
fi
echo "F10.3 real recheck vs checked=0/skipped-canary fixture: FAIL as required ($BAD_F103_OUT)"

BAD_F102_OUT="$(run_hiring_recheck digestfix-bad "$F102_RECHECK")"
expect_matches "$BAD_F102_OUT" "$F102_EXPECT" \
  || fail "F10.2's real recheck command, run against the near-zero-spend bad fixture (output: '$BAD_F102_OUT'), did not match F10.2's real expect -- F10.2 only bounds cost, so a 0-spend/canary-skipped run must still read PASS on F10.2 even though it reads FAIL on F10.3"
echo "F10.2 real recheck vs checked=0/skipped-canary fixture (0 spend, within cap): PASS ($BAD_F102_OUT)"

# An over-cap report: checked=6, both canary legs ok (the canary DID
# run), but total_usd is 0.09 -- over the 0.05 cap. Without this fixture,
# a future edit that loosens F10.2's real expect (for example back to
# the old '^\d', which still matches the leading digit of "0.09") keeps
# reading PASS on the two fixtures above (0.0122 and 0.0, both under the
# cap) while the real row has silently stopped bounding spend -- the
# exact gap the W0d-w3c MEDIUM finding named.
cat > "$HFIX/tools/research/runs/2026-01-04-digestfix-overcap-hiring.json" <<'EOF'
{"tool":"research","run_id":"2026-01-04-digestfix-overcap-hiring","label":"digestfix-overcap-hiring","started":"2026-01-04T00:00:00+00:00","ended":"2026-01-04T00:05:00+00:00","applied":true,"stages":{},"cost":{"spent_usd":0.09,"calls":9,"by_endpoint":{},"total_usd":0.09,"cap_usd":0.1},"timings":{"total_seconds":1.0,"by_stage":{}},"balanced":true,"unbalanced":[],"report":{"today":"2026-01-04","window":{},"config":"ok","canary":{"linkedin":"ok","indeed":"ok"},"counts":{"checked":6,"hiring":2,"none":4,"indeed_unknown":0,"stopped":{},"skipped_canary_failed":0},"facts_path":null,"alarms":[],"notes":[],"accounts":[]}}
EOF

OVERCAP_F102_OUT="$(run_hiring_recheck digestfix-overcap "$F102_RECHECK")"
if expect_matches "$OVERCAP_F102_OUT" "$F102_EXPECT"; then
  fail "F10.2's real recheck command, run against the over-cap fixture (output: '$OVERCAP_F102_OUT', total_usd 0.09 > the 0.05 cap), matched F10.2's real expect -- a run that spent OVER the cap must read FAIL, not PASS"
fi
echo "F10.2 real recheck vs over-cap fixture (total_usd 0.09 > 0.05 cap): FAIL as required ($OVERCAP_F102_OUT)"

OVERCAP_F103_OUT="$(run_hiring_recheck digestfix-overcap "$F103_RECHECK")"
expect_matches "$OVERCAP_F103_OUT" "$F103_EXPECT" \
  || fail "F10.3's real recheck command, run against the over-cap fixture (output: '$OVERCAP_F103_OUT'), did not match F10.3's real expect -- F10.3 only bounds the canary, so a run that spent over the cap but still ran the canary successfully must still read PASS on F10.3 even though it reads FAIL on F10.2"
echo "F10.3 real recheck vs over-cap fixture (canary ok/ok, checked=6, spend over cap): PASS ($OVERCAP_F103_OUT)"

# Static check (the second half of the MEDIUM fix): with no fixture and
# no subprocess, F10.2's real expect must reject the literal over-cap
# strings "0.09" and "0.051" outright -- a cheaper, fixture-independent
# line of defense on top of the behavior test above.
static_reject() {
  # $1 = expect regex, $2 = value that must NOT match it. Mirrors
  # digest.py's own re.search(expect, out, re.MULTILINE) exactly.
  python3 -c '
import re, sys
expect, val = sys.argv[1], sys.argv[2]
sys.exit(1 if re.search(expect, val, re.MULTILINE) else 0)
' "$1" "$2"
}
for bad in 0.09 0.051; do
  static_reject "$F102_EXPECT" "$bad" \
    || fail "F10.2's real expect '$F102_EXPECT' matches the literal over-cap string '$bad' -- the spend-cap bound must reject it"
done
echo "F10.2 real expect: static-rejects the literal over-cap strings '0.09' and '0.051'"

echo "F10.2 / F10.3 hiring-report recheck guard: all checks passed"

# ---------------------------------------------------------------------------
# Shared fixture: a from-scratch local git repo, no network, ever.
#   BASE_SHA  -- the first commit.
#   MAIN_SHA  -- a child of BASE_SHA; refs/remotes/origin/main points here.
#   PROD0_SHA -- a sibling commit off BASE_SHA (NOT an ancestor of MAIN_SHA);
#                refs/remotes/origin/pre-loop-prod points here, modelling
#                the real prod-0 / pre-loop-prod split.
# Both remote-tracking refs are created with `git update-ref`, never a
# `git fetch` or any other network operation.
# ---------------------------------------------------------------------------
GITROOT="$TMP/gitroot"
mkdir -p "$GITROOT"
git -C "$GITROOT" init -q
git -C "$GITROOT" config user.email test@example.com
git -C "$GITROOT" config user.name test
echo base > "$GITROOT/f.txt"
git -C "$GITROOT" add f.txt
git -C "$GITROOT" commit -q -m base
BASE_SHA="$(git -C "$GITROOT" rev-parse HEAD)"
echo more >> "$GITROOT/f.txt"
git -C "$GITROOT" commit -qam head2
MAIN_SHA="$(git -C "$GITROOT" rev-parse HEAD)"
git -C "$GITROOT" update-ref refs/remotes/origin/main "$MAIN_SHA"

git -C "$GITROOT" checkout -q "$BASE_SHA"
echo other > "$GITROOT/g.txt"
git -C "$GITROOT" add g.txt
git -C "$GITROOT" commit -q -m prod0
PROD0_SHA="$(git -C "$GITROOT" rev-parse HEAD)"
git -C "$GITROOT" update-ref refs/remotes/origin/pre-loop-prod "$PROD0_SHA"
git -C "$GITROOT" checkout -q "$MAIN_SHA"

if git -C "$GITROOT" merge-base --is-ancestor "$PROD0_SHA" "$MAIN_SHA"; then
  fail "fixture bug: PROD0_SHA must NOT be an ancestor of MAIN_SHA"
fi

# A fake `aws` that only ever answers the one read-only call digest.py's
# deploy-drift line makes, keyed by --function-name, reading the two
# commits it should report from the environment. Refuses everything else
# -- it can never touch a real AWS account.
FAKE_BIN="$TMP/bin"
mkdir -p "$FAKE_BIN"
cat > "$FAKE_BIN/aws" <<'FAKEAWS'
#!/usr/bin/env bash
if [[ "$*" == *"get-function-configuration"* ]]; then
  fn=""
  prev=""
  for a in "$@"; do
    if [[ "$prev" == "--function-name" ]]; then fn="$a"; fi
    prev="$a"
  done
  case "$fn" in
    gtm-ingest) echo "${FAKE_INGEST_COMMIT:-}" ;;
    gtm-reply-agent) echo "${FAKE_REPLY_COMMIT:-}" ;;
    *) echo "fake aws: unexpected function $fn" >&2; exit 1 ;;
  esac
  exit 0
fi
echo "fake aws: unexpected args: $*" >&2
exit 1
FAKEAWS
chmod +x "$FAKE_BIN/aws"

# Runs digest.py with cwd = the local git fixture (so every git call in
# deploy-drift resolves against GITROOT's local refs, never the real repo
# or the network) and DIGEST_LOOP_DIR = $1. $2 (optional) overrides which
# digest.py to run, for the mutant tests.
run_digest() {
  local loop_dir="$1"
  local py="${2:-$DIGEST_PY}"
  ( cd "$GITROOT" && DIGEST_LOOP_DIR="$loop_dir" PATH="$FAKE_BIN:$PATH" python3 "$py" )
}

# ---------------------------------------------------------------------------
# Part B: one of each criterion status, plus the verifier-finding rows
# (negative expect, $VAR expansion, EMPTY output, exit-code-aware test
# runner). All evidence/tsv live under $TMP/crit, never the real repo.
# ---------------------------------------------------------------------------
CRIT="$TMP/crit"
mkdir -p "$CRIT/evidence/BASE-0"

echo "$MAIN_SHA  deploy to prod" > "$CRIT/evidence/deploys.txt"
echo "$PROD0_SHA" > "$CRIT/evidence/BASE-0/prod-0-sha.txt"

cat > "$CRIT/digest_checks.tsv" <<'TSV'
criterion	ds	tag	door	recheck	expect
T1.1	DS1	repeat	-	echo HELLO_PASS	HELLO_PASS
T1.2	DS1	repeat	-	echo NOPE_OUTPUT	WILL_NEVER_MATCH_XYZ
T1.3	DS1	recorded	-	-	-
T1.4	DS1	repeat	-	echo SHOULD_NOT_RUN	x
T1.5	DS1	repeat	D9	echo SHOULD_NOT_RUN	x
T1.6	DS1	repeat	-	echo "RESULT-$MYVAR"	RESULT-$MYVAR
T1.7	DS1	repeat	-	echo "nothing bad here"	!bad_pattern_xyz
T1.8	DS1	repeat	-	echo "bad_pattern_xyz is here"	!bad_pattern_xyz
T1.9	DS1	repeat	-	echo "unexpected content"	\A\s*\Z
T1.10	DS1	repeat	-	true	\A\s*\Z
T1.11	DS1	repeat	-	echo "FAIL: hook_id missing"; exit 1	\b(pass|ok|passed)\b
T1.12	DS1	repeat	-	echo "1 ok but exiting nonzero"; exit 1	\b(pass|ok|passed)\b
T1.13	DS1	repeat	-	echo "1 ok"; exit 0	\b(pass|ok|passed)\b
T1.14	DS1	withdrawn	-	-	-
T1.15	DS1	repeat	-	echo '"hello"'	"hello"
T1.16	DS1	repeat	-	echo 0.0122	^0$|^0\.0*$|^0\.0[0-4]\d*$|^0\.05(0*)?$
T1.17	DS1	repeat	-	echo 0.09	^0$|^0\.0*$|^0\.0[0-4]\d*$|^0\.05(0*)?$
T1.18	DS1	repeat	-	echo "checked=6 canary_indeed=ok canary_linkedin=ok"	^checked=[1-9]\d* canary_indeed=ok canary_linkedin=ok$
T1.19	DS1	repeat	-	echo "checked=0 canary_indeed=skipped canary_linkedin=skipped"	^checked=[1-9]\d* canary_indeed=ok canary_linkedin=ok$
TSV

cat > "$CRIT/evidence/T1.1.txt" <<'EOF'
VERIFY T1.1 · verifier test-agent (not worker W0) · at 2026-01-01T00:00:00Z
cmd: echo HELLO_PASS
exit: 0
output:
HELLO_PASS
EOF

cat > "$CRIT/evidence/T1.2.txt" <<'EOF'
VERIFY T1.2 · verifier test-agent (not worker W0) · at 2026-01-01T00:05:00Z
cmd: echo NOPE_OUTPUT
exit: 0
output:
NOPE_OUTPUT
EOF

cat > "$CRIT/evidence/T1.3.txt" <<'EOF'
VERIFY T1.3 · verifier test-agent (not worker W0) · at 2026-02-02T00:00:00Z
cmd: (one-time record, never re-run)
exit: 0
output:
recorded by design
EOF

# T1.4 has no evidence file: it is not flipped, and waits on a vendor
# clock in the future.
cat > "$CRIT/evidence/waiting.txt" <<'EOF'
T1.4|TestSystem|2099-01-01T00:00:00Z
EOF

# T1.5 has no evidence file either, and its door (D9) names no approval
# line, so it reads GATED.
cat > "$CRIT/evidence/approvals.md" <<'EOF'
# Approvals
(scratch test: no door lines recorded here)
EOF

cat > "$CRIT/evidence/vars.env" <<'EOF'
MYVAR=zzz42
EOF

for c in T1.6 T1.7 T1.8 T1.9 T1.10 T1.11 T1.12 T1.13 T1.15 T1.16 T1.17 T1.18 T1.19; do
  cat > "$CRIT/evidence/$c.txt" <<EOF
VERIFY $c · verifier test-agent (not worker W0) · at 2026-01-01T00:10:00Z
cmd: (scratch fixture row)
exit: 0
output:
scratch
EOF
done

export FAKE_INGEST_COMMIT="$MAIN_SHA"
export FAKE_REPLY_COMMIT="$MAIN_SHA"

echo "== running digest.py against the criteria fixture =="
OUT="$(run_digest "$CRIT")"
echo "$OUT"
echo "== end of digest output =="

echo "$OUT" | grep -qE '^# DS1$' || fail "missing '# DS1' group header"

echo "$OUT" | grep -qE '^PASS T1\.1 HELLO_PASS$' \
  || fail "T1.1 (repeat, passing recheck) did not read PASS"

echo "$OUT" | grep -qE '^FAIL T1\.2 NOPE_OUTPUT$' \
  || fail "T1.2 (repeat, failing recheck) did not read FAIL with its mismatching line"

echo "$OUT" | grep -qE '^RECORDED T1\.3 2026-02-02T00:00:00Z$' \
  || fail "T1.3 (recorded) did not read RECORDED with its VERIFY time"

echo "$OUT" | grep -qE '^WAITING T1\.4 TestSystem until 2099-01-01T00:00:00Z$' \
  || fail "T1.4 (not flipped, future waiting.txt entry) did not read WAITING"

echo "$OUT" | grep -qE '^GATED T1\.5 D9$' \
  || fail "T1.5 (not flipped, ungranted door) did not read GATED"

echo "$OUT" | grep -qE '^PASS T1\.6 RESULT-zzz42$' \
  || fail "T1.6 (\$VAR-expansion in expect, F21.8 fix) did not read PASS"

echo "$OUT" | grep -qE '^PASS T1\.7 absent: bad_pattern_xyz$' \
  || fail "T1.7 (negative '!' expect, absent -> PASS, F10.6 fix) did not read PASS"

echo "$OUT" | grep -qE '^FAIL T1\.8 present: bad_pattern_xyz is here$' \
  || fail "T1.8 (negative '!' expect, present -> FAIL) did not read FAIL"

echo "$OUT" | grep -qE '^FAIL T1\.9 unexpected content$' \
  || fail "T1.9 (EMPTY expect, a real hit -> FAIL) did not read FAIL"

echo "$OUT" | grep -qE '^PASS T1\.10' \
  || fail "T1.10 (EMPTY expect, truly empty -> PASS) did not read PASS"

echo "$OUT" | grep -qE '^FAIL T1\.11 FAIL: hook_id missing$' \
  || fail "T1.11 ('FAIL: hook_id missing' exit-1, TEST_RUNNER_EXPECT word-boundary: 'hook_id' must not spuriously match 'ok') did not read FAIL"

echo "$OUT" | grep -qE '^FAIL T1\.12 exit 1: 1 ok but exiting nonzero$' \
  || fail "T1.12 (TEST_RUNNER_EXPECT content matches but exit 1, exit-code-aware fix) did not read FAIL"

echo "$OUT" | grep -qE '^PASS T1\.13 ok$' \
  || fail "T1.13 (TEST_RUNNER_EXPECT content matches and exit 0) did not read PASS"

echo "$OUT" | grep -q 'T1\.14' \
  && fail "T1.14 (withdrawn) must never appear in the output"

# T1.15's expect field starts with a literal '"' (mirrors F21.3's real
# expect). read_tsv's csv.QUOTE_NONE must keep that leading quote verbatim;
# default csv quoting treats a field starting with '"' as the start of a
# quoted field and silently eats that quote (and the next bare '"'), which
# would still match 'hello' inside the real "hello" output -- a looser,
# wrong match that a plain PASS/FAIL check can't tell apart from the fix.
# Asserting the matched key keeps its quotes is what actually catches the
# regression: reverting to default quoting prints 'PASS T1.15 hello'
# (quotes gone), not 'PASS T1.15 "hello"'.
echo "$OUT" | grep -qE '^PASS T1\.15 "hello"$' \
  || fail "T1.15 (expect starting with a literal '\"', read_tsv QUOTE_NONE fix) did not read PASS with the leading quote intact"

# T1.16-T1.19 mirror the two expect forms used by F10.2 and F10.3 (W3/W0d
# verifier findings): a bounded-number regex (several anchored alternatives,
# no numeric comparison the regex engine can't do) and a "checked=N
# canary_indeed=ok canary_linkedin=ok" regex that requires checked >= 1 and
# BOTH canary legs to read 'ok' -- it must never pass on checked=0 or a
# skipped/failed canary (a cap too low to afford the canary, a treg
# refusal, or a missing TREG_TOKEN all produce exactly that shape). Each
# gets one PASS case and one FAIL case through digest.py's own regex
# engine (re.search + MULTILINE), so a future edit that loosens either
# pattern (e.g. drops the 0.05 bound, or re-admits 'skipped'/checked=0) is
# actually caught here, not just "prints a number" / "prints two fields".
# The guard further below additionally asserts these exact properties
# against the REAL digest_checks.tsv row (not a hand-copied regex here),
# and runs the REAL recheck commands against small hiring-report fixtures.
echo "$OUT" | grep -qE '^PASS T1\.16 0\.0122$' \
  || fail "T1.16 (F10.2-style bounded-number expect, value under the 0.05 cap) did not read PASS"

echo "$OUT" | grep -qE '^FAIL T1\.17 0\.09$' \
  || fail "T1.17 (F10.2-style bounded-number expect, value OVER the 0.05 cap) did not read FAIL -- the regex must bound the value, not just check it looks numeric"

echo "$OUT" | grep -qE '^PASS T1\.18 checked=6 canary_indeed=ok canary_linkedin=ok$' \
  || fail "T1.18 (F10.3-style checked+canary expect, checked>=1 and both canary legs ok) did not read PASS"

echo "$OUT" | grep -qE '^FAIL T1\.19 checked=0 canary_indeed=skipped canary_linkedin=skipped$' \
  || fail "T1.19 (F10.3-style checked+canary expect, checked=0 and both canary legs skipped -- the exact shape a too-low cap/treg refusal/missing TREG_TOKEN produces) did not read FAIL -- a run where the canary never ran must never read PASS"

echo "$OUT" | grep -qE '^deploy-drift PASS' \
  || fail "deploy-drift (normal path, local fixture) was not PASS"

echo "$OUT" | grep -qE 'PASS 8 .* FAIL 7 .* GATED 1 .* WAITING 1 .* RECORDED 1' \
  || fail "summary line did not read PASS 8 / FAIL 7 / GATED 1 / WAITING 1 / RECORDED 1 (T1.14 withdrawn must not be counted)"

n=$(echo "$OUT" | grep -c -E -- "$P" || true)
[ "$n" = "0" ] || fail "digest.py's own output carries a forbidden string"

echo "criteria fixture: all checks passed"

# ---------------------------------------------------------------------------
# F1.2c RECORDED-from-evidence proof (pattern of 5cd908a2's F1.2a guard,
# extended with an actual digest.py run against the REAL tracked evidence
# file). The static tag/recheck checks above only prove the real row's
# shape; this proves two things they cannot:
#
#   1. digest.py actually reports "RECORDED F1.2c <time>", with <time>
#      read from the real evidence/F1.2c.txt VERIFY line by digest.py's
#      own find_verify regex (not a hand-copied timestamp in this test).
#   2. even a POISONED recheck command -- a copy of F1.2c's original
#      git-diff command, plus a marker-file write bolted on front -- is
#      never executed for a 'recorded' row. status_for_row returns
#      RECORDED as soon as it sees the tag, before it ever reads the
#      recheck field, so no edit that left a stray command in that
#      column could make F1.2c's dead git diff run again.
#
# Uses the shared git fixture + fake-aws PATH (run_digest, defined above)
# so this never touches the real repo's origin or a live AWS account.
# ---------------------------------------------------------------------------
echo "== F1.2c RECORDED-from-evidence proof (real evidence, poisoned recheck never runs) =="
F12C_FIX="$TMP/f12c-fixture"
mkdir -p "$F12C_FIX/evidence"
POISON_MARK="$TMP/f12c-poison-fired"
cat > "$F12C_FIX/digest_checks.tsv" <<EOF
criterion	ds	tag	door	recheck	expect
F1.2c	DS1	recorded	-	touch "$POISON_MARK"; git diff --name-only main origin/main -- tools/ingest tools/observe.py tools/finder context/reply-agent	NEVER_MATCHED_XYZ
EOF
cp "$REPO_ROOT/loops/sales-hook-magnet/evidence/F1.2c.txt" "$F12C_FIX/evidence/F1.2c.txt"
echo "$MAIN_SHA  deploy to prod" > "$F12C_FIX/evidence/deploys.txt"

F12C_VERIFY_TIME="$(python3 -c '
import re
text = open("'"$REPO_ROOT"'/loops/sales-hook-magnet/evidence/F1.2c.txt", errors="replace").read()
m = re.search(r"^VERIFY F1\.2c\b.*$", text, re.MULTILINE)
line = m.group(0)
t = re.search(r"·\s*at\s+(\S.*)$", line)
print(t.group(1).strip())
')"
[ -n "$F12C_VERIFY_TIME" ] || fail "could not extract F1.2c'\''s VERIFY time from its real (tracked) evidence file"

export FAKE_INGEST_COMMIT="$MAIN_SHA"
export FAKE_REPLY_COMMIT="$MAIN_SHA"
F12C_OUT="$(run_digest "$F12C_FIX")"
echo "$F12C_OUT" | grep -qF "RECORDED F1.2c $F12C_VERIFY_TIME" \
  || fail "F1.2c fixture (real evidence file, tag recorded) did not read 'RECORDED F1.2c $F12C_VERIFY_TIME' (got: $F12C_OUT)"
[ -f "$POISON_MARK" ] \
  && fail "F1.2c's recheck command ran even though its tag is 'recorded' -- a recorded row must never re-run its recheck (this is the exact point-in-time bug: the git diff now returns a different list since 41fbe892 + 633f842b)"
echo "F1.2c: reads RECORDED $F12C_VERIFY_TIME from its real evidence file; poisoned git-diff recheck never executed"

# ---------------------------------------------------------------------------
# Part C: deploy-drift FAIL-path and rollback cases (each its own minimal
# loop dir -- header-only tsv, only the deploy-drift line is under test).
# ---------------------------------------------------------------------------
EMPTY_TSV() {
  mkdir -p "$1/evidence"
  printf 'criterion\tds\ttag\tdoor\trecheck\texpect\n' > "$1/digest_checks.tsv"
}

echo "== deploy-drift: FAIL-path (one function behind) =="
DRIFT_FAIL="$TMP/drift-fail"
EMPTY_TSV "$DRIFT_FAIL"
echo "$MAIN_SHA  deploy to prod" > "$DRIFT_FAIL/evidence/deploys.txt"
export FAKE_INGEST_COMMIT="$BASE_SHA"   # one deploy behind: still an ancestor
export FAKE_REPLY_COMMIT="$MAIN_SHA"    # up to date
OUT_FAIL="$(run_digest "$DRIFT_FAIL")"
echo "$OUT_FAIL" | tail -1
echo "$OUT_FAIL" | grep -qE '^deploy-drift FAIL.*gtm-ingest: .* != ' \
  || fail "FAIL-path drift (ingest one deploy behind) did not read deploy-drift FAIL naming gtm-ingest"
echo "$OUT_FAIL" | grep -qE '^deploy-drift PASS' \
  && fail "FAIL-path drift must never read PASS"

echo "== deploy-drift: rollback (prod-0 checked against pre-loop-prod, not main) =="
DRIFT_ROLLBACK="$TMP/drift-rollback"
EMPTY_TSV "$DRIFT_ROLLBACK"
mkdir -p "$DRIFT_ROLLBACK/evidence/BASE-0"
echo "$MAIN_SHA  rollback to prod-0" > "$DRIFT_ROLLBACK/evidence/deploys.txt"
echo "$PROD0_SHA" > "$DRIFT_ROLLBACK/evidence/BASE-0/prod-0-sha.txt"
export FAKE_INGEST_COMMIT="$PROD0_SHA"
export FAKE_REPLY_COMMIT="$PROD0_SHA"
OUT_ROLLBACK="$(run_digest "$DRIFT_ROLLBACK")"
echo "$OUT_ROLLBACK" | tail -1
echo "$OUT_ROLLBACK" | grep -qF "deploy-drift PASS" \
  || fail "rollback case did not read deploy-drift PASS (prod-0 must be checked against origin/pre-loop-prod, never origin/main)"
echo "$OUT_ROLLBACK" | grep -qF "expected=$PROD0_SHA" \
  || fail "rollback case's deploy-drift line did not name prod-0's own sha as expected"

# Sanity check on the fixture itself: if the rollback ancestor check ran
# against origin/main instead of origin/pre-loop-prod, PROD0_SHA would
# read FAIL ("not an ancestor of origin/main"). Confirm that is in fact
# what the (unfixed) main-ref check would say, so the PASS above is only
# possible because deploy_drift_line really did switch ancestor_ref.
if ( cd "$GITROOT" && git merge-base --is-ancestor "$PROD0_SHA" origin/main ); then
  fail "fixture bug: PROD0_SHA must not be an ancestor of origin/main"
fi

echo "deploy-drift: FAIL-path and rollback cases: all checks passed"

# ---------------------------------------------------------------------------
# Part C.2: the REAL deploys.txt format (the prod deploy script's step 11
# appends '<UTC ts> <env> <sha> <forward|rollback>'), as opposed to the
# single-sha test-fixture format used above. The bug this fixes: the old
# code took line.split()[0] (the timestamp) as the expected sha and used
# the LAST line of any env, so a correct prod deploy with a dev line after
# it read FAIL naming the timestamp as the "expected" sha. Four cases:
#   1. a dev line after the prod line is ignored -> PASS on the prod sha.
#   2. the last prod line's sha really differs from the Lambdas -> FAIL
#      naming both shas.
#   3. the last prod line's mode token is 'rollback' -> the prod-0 sha
#      (not a keyword search over the whole line) is accepted.
#   4. only dev lines (no prod line at all) -> the existing TODO line.
# ---------------------------------------------------------------------------

echo "== deploy-drift (real format): dev line AFTER the prod line, Lambdas on the prod sha -> PASS =="
DRIFT_REAL_PASS="$TMP/drift-real-pass"
EMPTY_TSV "$DRIFT_REAL_PASS"
cat > "$DRIFT_REAL_PASS/evidence/deploys.txt" <<EOF
2026-10-28T14:00:00Z prod $MAIN_SHA forward
2026-10-28T15:00:00Z dev $BASE_SHA forward
EOF
export FAKE_INGEST_COMMIT="$MAIN_SHA"
export FAKE_REPLY_COMMIT="$MAIN_SHA"
OUT_REAL_PASS="$(run_digest "$DRIFT_REAL_PASS")"
echo "$OUT_REAL_PASS" | tail -1
echo "$OUT_REAL_PASS" | grep -qF "deploy-drift PASS gtm-ingest=$MAIN_SHA" \
  || fail "real-format PASS case: a dev line after the prod line must not change the expected sha (the old bug read the dev line's timestamp as the expected sha and FAILed a correct deploy)"
echo "$OUT_REAL_PASS" | grep -qF "expected=$MAIN_SHA" \
  || fail "real-format PASS case: expected sha must be the prod line's sha, not a timestamp"

echo "== deploy-drift (real format): last prod line sha differs from the Lambdas' commit -> FAIL naming both shas =="
DRIFT_REAL_FAIL="$TMP/drift-real-fail"
EMPTY_TSV "$DRIFT_REAL_FAIL"
cat > "$DRIFT_REAL_FAIL/evidence/deploys.txt" <<EOF
2026-10-28T14:00:00Z prod $BASE_SHA forward
EOF
export FAKE_INGEST_COMMIT="$MAIN_SHA"
export FAKE_REPLY_COMMIT="$MAIN_SHA"
OUT_REAL_FAIL="$(run_digest "$DRIFT_REAL_FAIL")"
echo "$OUT_REAL_FAIL" | tail -1
echo "$OUT_REAL_FAIL" | grep -qE "^deploy-drift FAIL.*gtm-ingest: $MAIN_SHA != $BASE_SHA" \
  || fail "real-format FAIL case did not name both the Lambda's sha ($MAIN_SHA) and the expected sha ($BASE_SHA)"

echo "== deploy-drift (real format): last prod line's mode is 'rollback' -> prod-0 sha accepted =="
DRIFT_REAL_ROLLBACK="$TMP/drift-real-rollback"
EMPTY_TSV "$DRIFT_REAL_ROLLBACK"
mkdir -p "$DRIFT_REAL_ROLLBACK/evidence/BASE-0"
cat > "$DRIFT_REAL_ROLLBACK/evidence/deploys.txt" <<EOF
2026-10-28T16:00:00Z prod $PROD0_SHA rollback
EOF
echo "$PROD0_SHA" > "$DRIFT_REAL_ROLLBACK/evidence/BASE-0/prod-0-sha.txt"
export FAKE_INGEST_COMMIT="$PROD0_SHA"
export FAKE_REPLY_COMMIT="$PROD0_SHA"
OUT_REAL_ROLLBACK="$(run_digest "$DRIFT_REAL_ROLLBACK")"
echo "$OUT_REAL_ROLLBACK" | tail -1
echo "$OUT_REAL_ROLLBACK" | grep -qF "deploy-drift PASS" \
  || fail "real-format rollback case did not read deploy-drift PASS (prod-0 must be checked against origin/pre-loop-prod, via the line's mode token, never a 'rollback' keyword search)"
echo "$OUT_REAL_ROLLBACK" | grep -qF "expected=$PROD0_SHA" \
  || fail "real-format rollback case's deploy-drift line did not name prod-0's own sha as expected"

echo "== deploy-drift (real format): only dev lines -> the existing TODO line =="
DRIFT_REAL_DEVONLY="$TMP/drift-real-devonly"
EMPTY_TSV "$DRIFT_REAL_DEVONLY"
cat > "$DRIFT_REAL_DEVONLY/evidence/deploys.txt" <<EOF
2026-10-28T14:00:00Z dev $MAIN_SHA forward
EOF
export FAKE_INGEST_COMMIT="$MAIN_SHA"
export FAKE_REPLY_COMMIT=""
OUT_REAL_DEVONLY="$(run_digest "$DRIFT_REAL_DEVONLY")"
echo "$OUT_REAL_DEVONLY" | tail -1
echo "$OUT_REAL_DEVONLY" | grep -qF "deploy-drift TODO no loop deploy recorded yet (prod GTM_COMMIT $MAIN_SHA)" \
  || fail "dev-only deploys.txt (no prod line at all) must read the existing deploy-drift TODO line, not a PASS/FAIL built from a dev line"

echo "deploy-drift (real format): all 4 cases passed"

# ---------------------------------------------------------------------------
# Part D: mutation tests. Each disables one guard in a scratch copy of
# digest.py (never the real file) and proves a fixture above would have
# caught it -- the mutated run must disagree with the correct answer.
# make_mutant refuses to proceed if its target line is not found exactly
# once, so a future digest.py edit that moves this text fails loudly here
# instead of silently losing coverage.
# ---------------------------------------------------------------------------
MUTATE_PY="$TMP/mutate.py"
cat > "$MUTATE_PY" <<'PYEOF'
import sys
digest_path, out_path, old, new = sys.argv[1:5]
src = open(digest_path).read()
n = src.count(old)
if n != 1:
    sys.stderr.write("MUTATE-ERROR: pattern occurs %d times, expected exactly 1: %r\n" % (n, old))
    sys.exit(1)
open(out_path, "w").write(src.replace(old, new, 1))
PYEOF

make_mutant() {
  # $1 name, $2 old line, $3 new line, $4 outfile
  python3 "$MUTATE_PY" "$DIGEST_PY" "$4" "$2" "$3" \
    || fail "mutant '$1': target line not found exactly once in digest.py -- it may have moved; update this test"
  python3 -c "import ast; ast.parse(open('$4').read())" \
    || fail "mutant '$1' produced invalid Python"
}

echo "== mutant: disable the deploy-drift sha-equality check =="
MUT_A="$TMP/mut-sha-eq.py"
make_mutant "sha-equality" \
  '        if commit != expected_sha:' \
  '        if False and commit != expected_sha:' \
  "$MUT_A"
export FAKE_INGEST_COMMIT="$BASE_SHA"
export FAKE_REPLY_COMMIT="$MAIN_SHA"
MUT_OUT_A="$(run_digest "$DRIFT_FAIL" "$MUT_A")"
if echo "$MUT_OUT_A" | grep -qE '^deploy-drift FAIL'; then
  fail "mutant 'sha-equality' survived: FAIL-path drift still read FAIL with the check disabled"
fi
echo "$MUT_OUT_A" | grep -qF "deploy-drift PASS" \
  || fail "mutant 'sha-equality' produced neither PASS nor FAIL"
echo "mutant 'sha-equality': caught (disabling it flips FAIL-path drift to PASS)"

echo "== mutant: disable the deploy-drift ancestor check =="
DRIFT_ANCESTOR="$TMP/drift-ancestor"
EMPTY_TSV "$DRIFT_ANCESTOR"
echo "$PROD0_SHA  deploy to prod" > "$DRIFT_ANCESTOR/evidence/deploys.txt"
export FAKE_INGEST_COMMIT="$PROD0_SHA"
export FAKE_REPLY_COMMIT="$PROD0_SHA"
CORRECT_ANCESTOR_OUT="$(run_digest "$DRIFT_ANCESTOR")"
echo "$CORRECT_ANCESTOR_OUT" | grep -qE '^deploy-drift FAIL.*not an ancestor of origin/main' \
  || fail "ancestor-check fixture bug: expected deploy-drift FAIL naming 'not an ancestor of origin/main' on the real code"

MUT_B="$TMP/mut-ancestor.py"
make_mutant "ancestor-check" \
  '        if not is_ancestor(commit, repo_cwd, ancestor_ref):' \
  '        if False and not is_ancestor(commit, repo_cwd, ancestor_ref):' \
  "$MUT_B"
MUT_OUT_B="$(run_digest "$DRIFT_ANCESTOR" "$MUT_B")"
if echo "$MUT_OUT_B" | grep -qE '^deploy-drift FAIL'; then
  fail "mutant 'ancestor-check' survived: still read FAIL with the check disabled"
fi
echo "$MUT_OUT_B" | grep -qF "deploy-drift PASS" \
  || fail "mutant 'ancestor-check' produced neither PASS nor FAIL"
echo "mutant 'ancestor-check': caught (disabling it flips an unreachable-commit drift to PASS)"

echo "== mutant: force the WAITING clock (is_future) to always return True =="
WAIT_DIR="$TMP/wait-fixture"
mkdir -p "$WAIT_DIR/evidence"
printf 'criterion\tds\ttag\tdoor\trecheck\texpect\n' > "$WAIT_DIR/digest_checks.tsv"
printf 'M3.1\tDS1\trepeat\t-\techo x\tx\n' >> "$WAIT_DIR/digest_checks.tsv"
cat > "$WAIT_DIR/evidence/waiting.txt" <<'EOF'
M3.1|TestSystem|2000-01-01T00:00:00Z
EOF
echo "$MAIN_SHA  deploy to prod" > "$WAIT_DIR/evidence/deploys.txt"
export FAKE_INGEST_COMMIT="$MAIN_SHA"
export FAKE_REPLY_COMMIT="$MAIN_SHA"

CORRECT_WAIT_OUT="$(run_digest "$WAIT_DIR")"
echo "$CORRECT_WAIT_OUT" | grep -qE '^TODO M3\.1' \
  || fail "WAITING-clock fixture bug: a past waiting.txt entry should read TODO on the real code, not WAITING"

MUT_C="$TMP/mut-isfuture.py"
make_mutant "is_future" \
  '    return dt > now' \
  '    return True' \
  "$MUT_C"
MUT_OUT_C="$(run_digest "$WAIT_DIR" "$MUT_C")"
echo "$MUT_OUT_C" | grep -qE '^WAITING M3\.1' \
  || fail "mutant 'is_future' survived: a past waiting.txt entry still did not read WAITING with the clock forced True"
echo "mutant 'is_future': caught (forcing it True flips a past wait to WAITING)"

echo "== mutant: disable the withdrawn-tag skip =="
WD_DIR="$TMP/withdrawn-fixture"
mkdir -p "$WD_DIR/evidence"
printf 'criterion\tds\ttag\tdoor\trecheck\texpect\n' > "$WD_DIR/digest_checks.tsv"
printf 'M4.1\tDS1\twithdrawn\t-\t-\t-\n' >> "$WD_DIR/digest_checks.tsv"
echo "$MAIN_SHA  deploy to prod" > "$WD_DIR/evidence/deploys.txt"
export FAKE_INGEST_COMMIT="$MAIN_SHA"
export FAKE_REPLY_COMMIT="$MAIN_SHA"

CORRECT_WD_OUT="$(run_digest "$WD_DIR")"
echo "$CORRECT_WD_OUT" | grep -q 'M4\.1' \
  && fail "withdrawn fixture bug: M4.1 (withdrawn) must never appear on the real code"

MUT_D="$TMP/mut-withdrawn.py"
make_mutant "withdrawn-skip" \
  '    if tag == "withdrawn":' \
  '    if tag == "withdrawn_DISABLED":' \
  "$MUT_D"
MUT_OUT_D="$(run_digest "$WD_DIR" "$MUT_D")"
echo "$MUT_OUT_D" | grep -q 'M4\.1' \
  || fail "mutant 'withdrawn-skip' survived: M4.1 still never appeared with the skip disabled"
echo "mutant 'withdrawn-skip': caught (disabling it makes the withdrawn row print)"

# ---------------------------------------------------------------------------
# Part D.5: --quick F21.5 numeric parsing. '_new_failed_from_summary' must
# anchor on the full digit run, never a '0' substring match (a '10 new
# failed' report has a trailing '0' that a naive r"(0)\s+new failed"
# regex would happily match). A fake *-test-all.json report lives under
# the git fixture's own tools/ingest/runs/ (run_digest's cwd), never the
# real repo's.
# ---------------------------------------------------------------------------
echo "== --quick F21.5: '10 new failed' must read FAIL, not a substring-matched PASS =="
QUICK_F215="$TMP/quick-f215"
mkdir -p "$QUICK_F215/evidence"
printf 'criterion\tds\ttag\tdoor\trecheck\texpect\n' > "$QUICK_F215/digest_checks.tsv"
printf 'F21.5\tDS2\trepeat\t-\ttrue\tALL GREEN\n' >> "$QUICK_F215/digest_checks.tsv"
cat > "$QUICK_F215/evidence/F21.5.txt" <<'EOF'
VERIFY F21.5 · verifier test-agent (not worker W0) · at 2026-01-01T00:00:00Z
EOF
echo "$MAIN_SHA  deploy to prod" > "$QUICK_F215/evidence/deploys.txt"

mkdir -p "$GITROOT/tools/ingest/runs"
REPORT="$GITROOT/tools/ingest/runs/2026-01-01-000000-test-all.json"
cat > "$REPORT" <<'EOF'
{"summary": "ALL GREEN: 412 passed, 10 new failed, 3 known (BASE-0 pin) across 9 suites"}
EOF

export FAKE_INGEST_COMMIT="$MAIN_SHA"
export FAKE_REPLY_COMMIT="$MAIN_SHA"

QUICK_OUT="$( ( cd "$GITROOT" && DIGEST_LOOP_DIR="$QUICK_F215" PATH="$FAKE_BIN:$PATH" python3 "$DIGEST_PY" --quick ) )"
echo "$QUICK_OUT" | grep -qE '^FAIL F21\.5 .*10 new failed' \
  || fail "F21.5 --quick with '10 new failed' in the report must read FAIL (current code, substring-'0' bug fixed)"

MUT_E="$TMP/mut-newfailed.py"
make_mutant "new-failed-regex" \
  '    m = re.search(r"(\d+)\s+new failed", summary)' \
  '    m = re.search(r"(0)\s+new failed", summary)' \
  "$MUT_E"
MUT_OUT_E="$( ( cd "$GITROOT" && DIGEST_LOOP_DIR="$QUICK_F215" PATH="$FAKE_BIN:$PATH" python3 "$MUT_E" --quick ) )"
if echo "$MUT_OUT_E" | grep -qE '^FAIL F21\.5'; then
  fail "mutant 'new-failed-regex' survived: --quick still read FAIL for '10 new failed' with the substring-'0' regex restored"
fi
echo "$MUT_OUT_E" | grep -qE '^PASS F21\.5' \
  || fail "mutant 'new-failed-regex' produced neither PASS nor FAIL"
echo "mutant 'new-failed-regex': caught (the substring-'0' regex misreads '10 new failed' as zero new failures)"

# ---------------------------------------------------------------------------
# Part E: the DIGEST_DEPTH recursion guard in digest.sh itself (F26.2).
# A nested invocation must refuse before running anything -- no criterion
# line, no deploy-drift line, non-zero exit.
# ---------------------------------------------------------------------------
echo "== DIGEST_DEPTH recursion guard (digest.sh) =="
set +e
GUARD_OUT="$(DIGEST_DEPTH=1 bash "$DIGEST_SH" --quick 2>&1)"
GUARD_RC=$?
set -e

[ "$GUARD_RC" != "0" ] \
  || fail "DIGEST_DEPTH guard did not refuse: a nested digest.sh exited 0"
echo "$GUARD_OUT" | grep -qi "refusing to start" \
  || fail "DIGEST_DEPTH guard did not print a refusal message"
echo "$GUARD_OUT" | grep -qE '^(PASS|FAIL|GATED|WAITING|RECORDED) ' \
  && fail "DIGEST_DEPTH guard let a nested run print criterion lines -- it must refuse before running anything"
echo "DIGEST_DEPTH recursion guard: caught"

echo "digest: all checks passed"
