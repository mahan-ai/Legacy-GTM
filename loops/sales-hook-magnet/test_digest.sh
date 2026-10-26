#!/usr/bin/env bash
# Offline, self-contained test for digest.py / digest.sh (F26.1).
#
# Builds a scratch copy of the loop's evidence layout with synthetic
# criteria (one of each status: a repeat that passes, a repeat that
# fails, a recorded one, a waiting one, and a gated one), plus a fake
# `aws` on PATH for the deploy-drift line, and runs digest.py against
# it via the DIGEST_LOOP_DIR override. Writes nothing to the real repo
# or evidence/ (everything lives under a mktemp dir, removed on exit).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT"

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

bash -n loops/sales-hook-magnet/digest.sh || fail "digest.sh fails bash -n"
python3 -c "import ast; ast.parse(open('loops/sales-hook-magnet/digest.py').read())" \
  || fail "digest.py fails to parse"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$TMP/evidence/BASE-0"

# A real sha that is trivially its own ancestor of origin/main, so the
# fake-aws deploy-drift path can reach PASS without touching anything live.
git fetch -q origin >/dev/null 2>&1 || true
DRIFT_SHA="$(git rev-parse origin/main 2>/dev/null || git rev-parse HEAD)"
echo "$DRIFT_SHA  deploy to prod" > "$TMP/evidence/deploys.txt"
echo "$DRIFT_SHA" > "$TMP/evidence/BASE-0/prod-0-sha.txt"

cat > "$TMP/digest_checks.tsv" <<'TSV'
criterion	ds	tag	door	recheck	expect
T1.1	DS1	repeat	-	echo HELLO_PASS	HELLO_PASS
T1.2	DS1	repeat	-	echo NOPE_OUTPUT	WILL_NEVER_MATCH_XYZ
T1.3	DS1	recorded	-	-	-
T1.4	DS1	repeat	-	echo SHOULD_NOT_RUN	x
T1.5	DS1	repeat	D9	echo SHOULD_NOT_RUN	x
TSV

cat > "$TMP/evidence/T1.1.txt" <<'EOF'
VERIFY T1.1 · verifier test-agent (not worker W0) · at 2026-01-01T00:00:00Z
cmd: echo HELLO_PASS
exit: 0
output:
HELLO_PASS
EOF

cat > "$TMP/evidence/T1.2.txt" <<'EOF'
VERIFY T1.2 · verifier test-agent (not worker W0) · at 2026-01-01T00:05:00Z
cmd: echo NOPE_OUTPUT
exit: 0
output:
NOPE_OUTPUT
EOF

cat > "$TMP/evidence/T1.3.txt" <<'EOF'
VERIFY T1.3 · verifier test-agent (not worker W0) · at 2026-02-02T00:00:00Z
cmd: (one-time record, never re-run)
exit: 0
output:
recorded by design
EOF

# T1.4 has no evidence file: it is not flipped, and waits on a vendor
# clock in the future.
cat > "$TMP/evidence/waiting.txt" <<'EOF'
T1.4|TestSystem|2099-01-01T00:00:00Z
EOF

# T1.5 has no evidence file either, and its door (D9) names no approval
# line, so it reads GATED.
cat > "$TMP/evidence/approvals.md" <<'EOF'
# Approvals
(scratch test: no door lines recorded here)
EOF

FAKE_BIN="$TMP/bin"
mkdir -p "$FAKE_BIN"
cat > "$FAKE_BIN/aws" <<EOF
#!/usr/bin/env bash
# fake aws for test_digest.sh: answers only the one read-only call
# digest.py's deploy-drift line makes (get-function-configuration),
# and refuses anything else.
if [[ "\$*" == *"get-function-configuration"* ]]; then
  echo "$DRIFT_SHA"
  exit 0
fi
echo "fake aws: unexpected args: \$*" >&2
exit 1
EOF
chmod +x "$FAKE_BIN/aws"

echo "== running digest.py against the scratch loop dir =="
OUT="$(PATH="$FAKE_BIN:$PATH" DIGEST_LOOP_DIR="$TMP" python3 loops/sales-hook-magnet/digest.py)"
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

echo "$OUT" | grep -qE '^deploy-drift PASS' \
  || fail "deploy-drift line was not PASS against the fake aws"

echo "$OUT" | grep -qE 'PASS 1 .* FAIL 1 .* GATED 1 .* WAITING 1 .* RECORDED 1' \
  || fail "summary line did not read PASS 1 / FAIL 1 / GATED 1 / WAITING 1 / RECORDED 1"

n=$(echo "$OUT" | grep -c -E -- "$P" || true)
[ "$n" = "0" ] || fail "digest.py's own output carries a forbidden string"

echo "digest: all checks passed"
