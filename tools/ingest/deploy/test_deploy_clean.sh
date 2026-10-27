#!/usr/bin/env bash
#
# deploy-clean.sh's own guards and the mutations it must catch (F21.7,
# F21.9, F21.10, F21.12, F21.13). Fake `aws` on PATH throughout; never a
# real AWS call. Real `git`, `zip`/`unzip`, `openssl` and `python3` run
# against a disposable scratch repo this script builds in $TMPDIR — never
# this checkout, never a remote.
#
#   bash tools/ingest/deploy/test_deploy_clean.sh
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
FAILURES=0

check() {  # label pass(0)/fail(1)
  # ${2-} rather than $2: under set -u, a caller whose command substitution
  # computed no output at all (a crashed helper, never caught by its own
  # && echo 0 || echo 1) must not crash this function too -- a missing or
  # non-numeric rc is a clearly-labeled FAIL, same as rc=1 (2026-10-27: a
  # python3 helper's bare, unguarded output crashed check() under parallel
  # load with 'line 16: $2: unbound variable').
  local rc="${2-}"
  if [ "$rc" = 0 ]; then
    echo "  PASS  $1"
  elif [ "$rc" = 1 ]; then
    echo "  FAIL  $1"
    FAILURES=$((FAILURES + 1))
  else
    echo "  FAIL  $1 (check() got no usable rc; got '${rc}')"
    FAILURES=$((FAILURES + 1))
  fi
}

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"; git worktree prune >/dev/null 2>&1 || true' EXIT
FAKES="$WORK/fakes"
mkdir -p "$FAKES"
# deploy-clean.sh's rollback-zip save (step 8) writes to $HOME/gtm-hub-rollback
# unconditionally, even in a forward (non-rollback) test run, even when there's
# nothing yet to save (an empty stamp dir). Sandbox HOME for every test
# invocation below so a test run never litters the real $HOME (verifier
# finding, 2026-10-27: 25 empty stamp dirs found there).
export HOME="$WORK/home"
mkdir -p "$HOME"
# The "prod0" stand-in deploy.sh/deploy-dev.sh below (lines further down)
# mimic the real pre-loop scripts, which hard-coded /tmp/gtm-ingest.zip and
# /tmp/gtm-ingest-src. That path is sed'd to one under $WORK right after it
# is written (search LEGACY_TMP below), so this whole suite never touches
# the real, shared /tmp/gtm-ingest.zip — a second run at the same time, or a
# real prod-0 rollback in progress, can no longer collide with it (verifier
# finding, 2026-10-27).
LEGACY_TMP="$WORK/legacy-tmp"
mkdir -p "$LEGACY_TMP"
LEGACY_ZIP="$LEGACY_TMP/gtm-ingest.zip"
LEGACY_SRC="$LEGACY_TMP/gtm-ingest-src"

# ── the fake aws: a tiny stateful Lambda simulator (Python, one state file
# per test, path in FAKE_AWS_STATE) ─────────────────────────────────────────
cat > "$FAKES/aws" <<'PYEOF'
#!/usr/bin/env python3
import base64, hashlib, json, os, sys

STATE_PATH = os.environ["FAKE_AWS_STATE"]
LOG_PATH = os.environ.get("FAKE_AWS_LOG")


def load():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"functions": {}}


def save(state):
    with open(STATE_PATH, "w") as f:
        json.dump(state, f)


def get_path(obj, dotted):
    cur = obj
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def opt(args, name):
    return args[args.index(name) + 1] if name in args else None


def main():
    args = sys.argv[1:]
    if LOG_PATH:
        with open(LOG_PATH, "a") as f:
            f.write(" ".join(args) + "\n")
    state = load()
    service = args[0] if args else ""
    op = args[1] if len(args) > 1 else ""
    query = opt(args, "--query")
    output = opt(args, "--output") or "json"
    fn = opt(args, "--function-name")

    def emit(value):
        if output == "text":
            print("None" if value is None else (value if isinstance(value, str) else json.dumps(value)))
        else:
            print(json.dumps(value))

    if service == "sts" and op == "get-caller-identity":
        emit(os.environ.get("FAKE_ACCOUNT_ID", "111111111111")); return 0
    if service == "s3api" and op == "head-bucket":
        return 0
    if service == "s3api":
        return 0
    if service == "s3" and op == "cp":
        src, dst = args[2], args[3]
        if not src.startswith("s3://") and not dst.startswith("s3://"):
            import shutil
            shutil.copyfile(src, dst)
        return 0
    if service == "iam":
        if op in ("get-role", "get-user"):
            return 1  # "not found" -> the real scripts create it
        if op == "list-access-keys":
            emit([]); return 0
        if op == "create-access-key":
            emit({"AccessKey": {"AccessKeyId": "AKIAFAKE", "SecretAccessKey": "fakefakefake"}}); return 0
        return 0
    if service == "events":
        if op == "describe-rule":
            emit("arn:aws:events:us-east-1:111111111111:rule/fake"); return 0
        return 0
    if service == "logs":
        return 0
    if service != "lambda":
        return 0

    functions = state.setdefault("functions", {})
    if op == "get-function-configuration" or op == "get-function":
        # resolve_switch (deploy-clean.sh) distinguishes "the function
        # doesn't exist" (ResourceNotFoundException, fine: no live value
        # yet) from any other read failure (refuse) by grepping stderr, the
        # same way real ClientErrors read. get-function-configuration must
        # therefore actually fail like the real API does for a missing
        # function; get-function (used only for create-vs-update branching,
        # never for a switch read) keeps its existing lenient 0+None.
        fail_switch_read_for = set(filter(None, os.environ.get("FAKE_FAIL_GET_CONFIG_FOR", "").split(",")))
        if op == "get-function-configuration" and fn in fail_switch_read_for:
            sys.stderr.write(
                "An error occurred (ThrottlingException) when calling the "
                "GetFunctionConfiguration operation (reached max retries): Rate exceeded\n")
            return 1
        # get-function's two OTHER real callers (step 8's rollback-zip save,
        # reading Code.Location; the post-check, reading Configuration.
        # CodeSha256/GTM_COMMIT) must fail closed on a transient read error
        # the same way get-function-configuration does (verifier finding,
        # 2026-10-27), so a probe needs to fail ONE specific --query on
        # get-function without touching the lenient create-vs-update check
        # (which passes no --query at all) or the other query on the same
        # function. "fn:query" pairs, comma-separated.
        fail_query_for = {}
        for pair in filter(None, os.environ.get("FAKE_FAIL_GET_FUNCTION_QUERY_FOR", "").split(",")):
            if ":" in pair:
                k, v = pair.split(":", 1)
                fail_query_for.setdefault(k, set()).add(v)
        if op == "get-function" and query in fail_query_for.get(fn, set()):
            sys.stderr.write(
                "An error occurred (ThrottlingException) when calling the "
                "GetFunction operation (reached max retries): Rate exceeded\n")
            return 1
        rec = functions.get(fn)
        if rec is None:
            if op == "get-function-configuration":
                sys.stderr.write(
                    "An error occurred (ResourceNotFoundException) when calling the "
                    f"GetFunctionConfiguration operation: Function not found: "
                    f"arn:aws:lambda:us-east-1:111111111111:function:{fn}\n")
                return 1
            emit(None if output == "text" else {}); return 0
        root = {"Configuration": rec} if op == "get-function" else rec
        if op == "get-function":
            root["Code"] = {"Location": rec.get("CodeLocation")}
        value = get_path(root, query) if query else root
        emit(value); return 0
    if op == "create-function":
        env_file = opt(args, "--environment")
        env = {}
        if env_file and env_file.startswith("file://"):
            with open(env_file[len("file://"):]) as f:
                env = json.load(f).get("Variables", {})
        functions[fn] = {"Environment": {"Variables": env}, "CodeSha256": "", "CodeLocation": None}
        save(state); return 0
    if op == "update-function-configuration":
        env_file = opt(args, "--environment")
        env = {}
        if env_file and env_file.startswith("file://"):
            with open(env_file[len("file://"):]) as f:
                env = json.load(f).get("Variables", {})
        rec = functions.setdefault(fn, {"Environment": {"Variables": {}}, "CodeSha256": "", "CodeLocation": None})
        rec["Environment"] = {"Variables": env}  # a real update REPLACES the whole map
        save(state); return 0
    if op == "update-function-code":
        fail_for = set(filter(None, os.environ.get("FAKE_FAIL_UPDATE_CODE_FOR", "").split(",")))
        if fn in fail_for:
            sys.stderr.write(f"fake aws: simulated failure updating {fn}\n"); return 1
        zip_arg = opt(args, "--zip-file") or ""
        zip_path = zip_arg[len("fileb://"):] if zip_arg.startswith("fileb://") else zip_arg
        with open(zip_path, "rb") as f:
            digest = base64.b64encode(hashlib.sha256(f.read()).digest()).decode()
        corrupt_for = set(filter(None, os.environ.get("FAKE_CORRUPT_SHA256_FOR", "").split(",")))
        rec = functions.setdefault(fn, {"Environment": {"Variables": {}}, "CodeSha256": "", "CodeLocation": None})
        rec["CodeSha256"] = ("corrupt-" + digest[:8]) if fn in corrupt_for else digest
        rec["CodeLocation"] = "file://" + os.path.abspath(zip_path) + ".saved"
        import shutil
        shutil.copyfile(zip_path, zip_path + ".saved")
        save(state); return 0
    if op == "wait":
        return 0
    if op in ("put-function-event-invoke-config", "add-permission", "create-function-url-config",
              "put-targets", "put-rule"):
        return 0
    if op == "get-function-url-config":
        emit("https://fake.lambda-url.us-east-1.on.aws/"); return 0
    return 0


sys.exit(main() or 0)
PYEOF
chmod +x "$FAKES/aws"

cat > "$FAKES/curl" <<'EOF'
#!/usr/bin/env bash
# Only the one shape deploy-clean.sh uses: curl -sf -o OUT file://SRC
out=""; src=""
args=("$@")
for i in "${!args[@]}"; do
  if [ "${args[$i]}" = "-o" ]; then out="${args[$((i + 1))]}"; fi
done
src="${args[-1]}"
case "$src" in
  file://*) cp "${src#file://}" "$out" ;;
  *) exit 1 ;;
esac
EOF
chmod +x "$FAKES/curl"

export PATH="$FAKES:$PATH"

# ── the scratch repo: two commits. "prod0" is a historical stand-in (no
# GTM_COMMIT/MAGNET_REPLY, no call_prep.py, a hard-coded /tmp zip, like
# today's real deploy scripts before this loop); "new" carries this loop's
# real deploy.sh/deploy-clean.sh plus minimal stand-ins for everything they
# cp or import, so the real scripts run unmodified against a tiny tree. ────
REPO="$WORK/repo"
mkdir -p "$REPO"
git -C "$WORK" init -q --bare origin.git
git init -q -b main "$REPO"  # pin the initial branch name regardless of this
                              # machine's init.defaultBranch: every commit
                              # below lands on "main" from the first one
git -C "$REPO" config user.email test@example.com
git -C "$REPO" config user.name test
git -C "$REPO" remote add origin "$WORK/origin.git"

write_common_stubs() {  # into $1 (a tree root)
  local r="$1"
  mkdir -p "$r/tools/ingest/deploy" "$r/tools/finder" "$r/tools/research" "$r/tools/linkedin" \
    "$r/context/reply-agent" "$r/loops/sales-hook-magnet/evidence/BASE-0"
  : > "$r/tools/__init__.py"
  cat > "$r/tools/ingest/__init__.py" <<'EOF'
EOF
  cat > "$r/tools/ingest/reply_agent.py" <<'EOF'
# stand-in for the import smoke test
EOF
  cat > "$r/tools/ingest/events.py" <<'EOF'
EOF
  cat > "$r/tools/ingest/deploy/lambda_handler.py" <<'EOF'
def handler(event, context):
    return {"ok": True}
EOF
  cat > "$r/tools/ingest/deploy/reply_handler.py" <<'EOF'
def handler(event, context):
    return {"ok": True}
EOF
  cat > "$r/tools/observe.py" <<'EOF'
def run(main, *, tool=""):
    return main()
EOF
  : > "$r/tools/finder/__init__.py"
  for f in apify budget models pulls treg; do : > "$r/tools/finder/$f.py"; done
  echo '{}' > "$r/tools/finder/config.json"
  : > "$r/tools/research/__init__.py"
  : > "$r/tools/research/exa.py"
  : > "$r/tools/linkedin/__init__.py"
  : > "$r/tools/linkedin/timezones.py"
  echo '{"calendars": {"sales": {"team": "x", "event": "y", "link": "https://cal.com/x"}}}' \
    > "$r/context/reply-agent/assets.json"
  cat > "$r/.env" <<'EOF'
ATTIO_API_KEY=test-key
APP_PASSWORD=test-pw
FAST_REPLY=off
OPENROUTER_API_KEY=test
SMARTLEAD_API_KEY=test
SLACK_BOT_TOKEN=test
SLACK_ALERTS_CHANNEL=Ctest
EOF
}

write_common_stubs "$REPO"
git -C "$REPO" add -A >/dev/null
git -C "$REPO" commit -q -m "prod0: historical tree, no call_prep, no GTM_COMMIT" --allow-empty

# prod0's own (old-style) deploy scripts: ignore GTM_COMMIT/MAGNET_REPLY,
# always set REPLY_AUTOSEND=on, hard-code /tmp/gtm-ingest.zip.
cat > "$REPO/tools/ingest/deploy/deploy.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
rm -f /tmp/gtm-ingest.zip
mkdir -p /tmp/gtm-ingest-src && echo prod0 > /tmp/gtm-ingest-src/marker.txt
(cd /tmp/gtm-ingest-src && zip -qr /tmp/gtm-ingest.zip .)
for fn in gtm-ingest gtm-reply-agent; do
  ENVFILE=$(mktemp)
  printf '{"Variables": {"REPLY_AUTOSEND": "on"}}' > "$ENVFILE"
  aws lambda create-function --function-name "$fn" --environment "file://$ENVFILE" >/dev/null
  aws lambda update-function-code --function-name "$fn" --zip-file fileb:///tmp/gtm-ingest.zip >/dev/null
  rm -f "$ENVFILE"
done
EOF
cat > "$REPO/tools/ingest/deploy/deploy-dev.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
rm -f /tmp/gtm-ingest.zip
mkdir -p /tmp/gtm-ingest-src && echo prod0-dev > /tmp/gtm-ingest-src/marker.txt
(cd /tmp/gtm-ingest-src && zip -qr /tmp/gtm-ingest.zip .)
for fn in gtm-ingest-dev gtm-reply-agent-dev; do
  ENVFILE=$(mktemp)
  printf '{"Variables": {"REPLY_AUTOSEND": "on"}}' > "$ENVFILE"
  aws lambda create-function --function-name "$fn" --environment "file://$ENVFILE" >/dev/null
  aws lambda update-function-code --function-name "$fn" --zip-file fileb:///tmp/gtm-ingest.zip >/dev/null
  rm -f "$ENVFILE"
done
EOF
# Both heredocs above are single-quoted ('EOF'), so $WORK never expanded
# while they were written; move their hard-coded path onto the sandboxed
# one now, by literal text substitution (never touches the real /tmp).
sed -i '' "s#/tmp/gtm-ingest#${LEGACY_TMP}/gtm-ingest#g" \
  "$REPO/tools/ingest/deploy/deploy.sh" "$REPO/tools/ingest/deploy/deploy-dev.sh"
git -C "$REPO" add -A >/dev/null
git -C "$REPO" commit -q -m "prod0: old-style deploy scripts"
PROD0_SHA="$(git -C "$REPO" rev-parse HEAD)"

# "new": this loop's real deploy.sh / deploy-clean.sh, plus call_prep.py.
cp "$ROOT/tools/ingest/deploy/deploy.sh" "$REPO/tools/ingest/deploy/deploy.sh"
cp "$ROOT/tools/ingest/deploy/deploy-dev.sh" "$REPO/tools/ingest/deploy/deploy-dev.sh"
cp "$ROOT/tools/ingest/deploy/deploy-clean.sh" "$REPO/tools/ingest/deploy/deploy-clean.sh"
echo "CALL_PREP stand-in" > "$REPO/tools/ingest/call_prep.py"
echo "$PROD0_SHA" > "$REPO/loops/sales-hook-magnet/evidence/BASE-0/prod-0-sha.txt"
git -C "$REPO" add -A >/dev/null
git -C "$REPO" commit -q -m "new: this loop's deploy-clean.sh, deploy.sh, call_prep.py"
NEW_SHA="$(git -C "$REPO" rev-parse HEAD)"
git -C "$REPO" push -q origin HEAD:main
# $REPO was `git init -b main`, so every commit above already landed on
# local branch main; no separate `branch -f` is needed (and `-f` on the
# currently checked-out branch is refused by git as "used by worktree").

DEPLOY_CLEAN="$REPO/tools/ingest/deploy/deploy-clean.sh"

run() {  # out_file state_file -- the rest is the command
  local out="$1" state="$2"; shift 2
  FAKE_AWS_STATE="$state" FAKE_AWS_LOG="$state.log" "$@" > "$out" 2>&1
}

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: the prod gate (origin/main ancestry)"
OUT="$(mktemp)"; STATE="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa prod --dry )
RC=$?
check "a sha not on origin/main is refused, non-zero" \
  $([ $RC -ne 0 ] && grep -q 'is not on origin/main' "$OUT" && echo 0 || echo 1)
echo "...a worker-branch sha (never pushed to origin/main at all)"
WORKER_SHA="$(git -C "$REPO" commit-tree -m x "$(git -C "$REPO" write-tree)" -p "$NEW_SHA" 2>/dev/null)"
OUT="$(mktemp)"; STATE="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$WORKER_SHA" prod --dry )
RC=$?
check "refused, non-zero, and no aws call" \
  $([ $RC -ne 0 ] && grep -q 'is not on origin/main' "$OUT" && [ ! -s "$STATE.log" ] && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: the dev gate — any sha on a remote branch, never an unpushed one"
OUT="$(mktemp)"; STATE="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev --dry )
RC=$?
check "a sha pushed to origin/main is accepted for dev" \
  $([ $RC -eq 0 ] && echo 0 || echo 1)
OUT="$(mktemp)"; STATE="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$WORKER_SHA" dev --dry )
RC=$?
check "a commit-tree sha on no remote branch is refused for dev too, non-zero, no aws call" \
  $([ $RC -ne 0 ] && grep -q 'is not on any remote branch' "$OUT" && [ ! -s "$STATE.log" ] && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: --rollback accepts only the prod-0 sha"
OUT="$(mktemp)"; STATE="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" prod --rollback --dry )
RC=$?
check "the 'new' sha is refused under --rollback" \
  $([ $RC -ne 0 ] && grep -q 'only accepts the prod-0 sha' "$OUT" && echo 0 || echo 1)
OUT="$(mktemp)"; STATE="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$PROD0_SHA" prod --rollback --dry )
RC=$?
check "the real prod-0 sha is accepted (reaches the dry exit, not that refusal)" \
  $([ $RC -eq 0 ] && ! grep -q 'only accepts the prod-0 sha' "$OUT" && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: the dev-ran gate, per function"
STATE="$(mktemp)"
FAKE_AWS_STATE="$STATE" FAKE_AWS_LOG=/dev/null python3 - "$NEW_SHA" <<'PYEOF'
import json, os, sys
sha = sys.argv[1]
state = {"functions": {
    "gtm-ingest-dev": {"Environment": {"Variables": {"GTM_COMMIT": sha}}, "CodeSha256": "x"},
    "gtm-reply-agent-dev": {"Environment": {"Variables": {"GTM_COMMIT": sha}}, "CodeSha256": "x"},
}}
json.dump(state, open(os.environ["FAKE_AWS_STATE"], "w"))
PYEOF
OUT="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" prod --dry )
RC=$?
check "both dev functions already run the sha: both print ': ok', no refusal" \
  $([ $RC -eq 0 ] && grep -q 'gtm-ingest-dev runs .*: ok' "$OUT" \
    && grep -q 'gtm-reply-agent-dev runs .*: ok' "$OUT" && echo 0 || echo 1)

STATE2="$(mktemp)"
FAKE_AWS_STATE="$STATE2" FAKE_AWS_LOG=/dev/null python3 - "$NEW_SHA" "$PROD0_SHA" <<'PYEOF'
import json, os, sys
sha, other = sys.argv[1], sys.argv[2]
state = {"functions": {
    "gtm-ingest-dev": {"Environment": {"Variables": {"GTM_COMMIT": sha}}, "CodeSha256": "x"},
    "gtm-reply-agent-dev": {"Environment": {"Variables": {"GTM_COMMIT": other}}, "CodeSha256": "x"},
}}
json.dump(state, open(os.environ["FAKE_AWS_STATE"], "w"))
PYEOF
OUT="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE2" bash "$DEPLOY_CLEAN" "$NEW_SHA" prod --dry )
RC=$?
check "gtm-reply-agent-dev is on a different, actually-differing shipped tree: refused" \
  $([ $RC -ne 0 ] && grep -q 'REFUSED: .* has not run in dev (gtm-reply-agent-dev runs' "$OUT" && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: switches survive (F21.10)"
STATE="$(mktemp)"
FAKE_AWS_STATE="$STATE" FAKE_AWS_LOG=/dev/null python3 - <<'PYEOF'
import json, os
state = {"functions": {"gtm-reply-agent-dev": {"Environment": {"Variables": {"MAGNET_REPLY": "off"}}, "CodeSha256": ""}}}
json.dump(state, open(os.environ["FAKE_AWS_STATE"], "w"))
PYEOF
OUT="$(mktemp)"
( cd "$REPO" && unset MAGNET_REPLY; run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev --dry )
check "off, not set on the command line: kept off, no refusal" \
  $(grep -q 'MAGNET_REPLY off (kept: live value)' "$OUT" && echo 0 || echo 1)
OUT="$(mktemp)"
( cd "$REPO" && export MAGNET_REPLY=on
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev --dry
  rc=$?; unset MAGNET_REPLY; exit $rc )
RC=$?
check "off live, asked to turn on without --switch-on: refused" \
  $([ $RC -ne 0 ] && grep -q 'MAGNET_REPLY is off live: pass --switch-on to turn it on' "$OUT" && echo 0 || echo 1)
OUT="$(mktemp)"
( cd "$REPO" && export MAGNET_REPLY=on
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev --dry --switch-on
  rc=$?; unset MAGNET_REPLY; exit $rc )
RC=$?
check "...with --switch-on: allowed" \
  $([ $RC -eq 0 ] && grep -q 'MAGNET_REPLY on (set on the command line)' "$OUT" && echo 0 || echo 1)

echo "...a transient read failure on an EXISTING function refuses rather than defaulting to on"
OUT="$(mktemp)"
( cd "$REPO" && unset MAGNET_REPLY; export FAKE_FAIL_GET_CONFIG_FOR=gtm-reply-agent-dev
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev --dry
  rc=$?; unset FAKE_FAIL_GET_CONFIG_FOR; exit $rc )
RC=$?
check "refused, non-zero, never silently falls to the on default" \
  $([ $RC -ne 0 ] && grep -q "REFUSED: could not read gtm-reply-agent-dev's live MAGNET_REPLY" "$OUT" \
    && ! grep -q 'MAGNET_REPLY on (default' "$OUT" && echo 0 || echo 1)

echo "...a brand-new function (ResourceNotFoundException) is a real 'no live value', not a refusal"
FRESH_STATE="$(mktemp)"
OUT="$(mktemp)"
( cd "$REPO" && unset MAGNET_REPLY
  run "$OUT" "$FRESH_STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev --dry )
RC=$?
check "no live value yet: defaults to on, not refused" \
  $([ $RC -eq 0 ] && grep -q 'MAGNET_REPLY on (default: no live value yet)' "$OUT" && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: the dev rollback rehearsal end to end (F21.9, F21.13)"
STATE="$(mktemp)"
OUT="$(mktemp)"
rm -f "$LEGACY_ZIP" "$LEGACY_SRC"/*
( cd "$REPO" && export REPLY_AUTOSEND=off
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$PROD0_SHA" dev --rollback
  rc=$?; unset REPLY_AUTOSEND; exit $rc )
RC=$?
check "exits 0" $([ $RC -eq 0 ] && echo 0 || echo 1)
check "forces MAGNET_REPLY off and never prints a secret value" \
  $(grep -q 'MAGNET_REPLY off (forced: --rollback)' "$OUT" \
    && grep -q 'merged into both functions'"'"' env (values not printed)' "$OUT" && echo 0 || echo 1)
GOT_INGEST="$(FAKE_AWS_STATE="$STATE" python3 -c '
import json, os
s = json.load(open(os.environ["FAKE_AWS_STATE"]))
v = s["functions"]["gtm-ingest-dev"]["Environment"]["Variables"]
print(v.get("GTM_COMMIT"), v.get("MAGNET_REPLY"), v.get("REPLY_AUTOSEND"))')"
check "gtm-ingest-dev ends with GTM_COMMIT=<prod-0 sha>, MAGNET_REPLY=off, REPLY_AUTOSEND=off (the caller's)" \
  $([ "$GOT_INGEST" = "$PROD0_SHA off off" ] && echo 0 || echo 1)
check "both functions' CodeSha256 agree (one zip shipped to both) and the post-check passed" \
  $(grep -q 'CodeSha256' "$OUT" && ! grep -q 'MISMATCH' "$OUT" && echo 0 || echo 1)

echo "...a later forward dev deploy keeps MAGNET_REPLY off (the rollback's live value)"
OUT="$(mktemp)"
( cd "$REPO" && unset MAGNET_REPLY; run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev --dry )
check "kept off with no --switch-on" \
  $(grep -q 'MAGNET_REPLY off (kept: live value)' "$OUT" && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: a half-done deploy is caught (F21.12)"
# deploy-dev.sh updates gtm-ingest-dev, THEN gtm-reply-agent-dev (deploy.sh's
# own prod order is reply-agent then gtm-ingest; either way, the second of
# the two sequential updates failing must be caught the same way).
STATE="$(mktemp)"
OUT="$(mktemp)"
( cd "$REPO" && export FAKE_FAIL_UPDATE_CODE_FOR=gtm-reply-agent-dev
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev
  rc=$?; unset FAKE_FAIL_UPDATE_CODE_FOR; exit $rc )
RC=$?
check "the second function's update fails after the first's succeeded: exit non-zero" \
  $([ $RC -ne 0 ] && echo 0 || echo 1)
check "prints a re-run command and a rollback command" \
  $(grep -q '^re-run:' "$OUT" && grep -q '^rollback:' "$OUT" && echo 0 || echo 1)

echo "...a corrupted CodeSha256 on one function fails the post-check"
STATE="$(mktemp)"
OUT="$(mktemp)"
( cd "$REPO" && export FAKE_CORRUPT_SHA256_FOR=gtm-reply-agent-dev
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev
  rc=$?; unset FAKE_CORRUPT_SHA256_FOR; exit $rc )
RC=$?
check "exits non-zero, refuses on a CodeSha256 mismatch between the two functions" \
  $([ $RC -ne 0 ] && grep -qi 'different CodeSha256' "$OUT" && echo 0 || echo 1)
# The python3 helper below is the sole source of this check's rc -- unlike
# every other check() call here, it had no `&& echo 0 || echo 1` fallback,
# so a crash (a transient read on $STATE racing a concurrent writer under
# test_all's parallel load, 2026-10-27) printed nothing and handed check()
# an empty $2, crashing it under set -u. `|| echo 1` makes a crash a
# definite FAIL instead; 2>/dev/null keeps its traceback out of the log.
check "DEV_FIXTURES_OVERLAY_KEY lands on the reply agent only, never gtm-ingest-dev (RA-6)" \
  $(FAKE_AWS_STATE="$STATE" python3 -c '
import json, os
s = json.load(open(os.environ["FAKE_AWS_STATE"]))
ingest = s["functions"]["gtm-ingest-dev"]["Environment"]["Variables"]
agent = s["functions"]["gtm-reply-agent-dev"]["Environment"]["Variables"]
ok = "DEV_FIXTURES_OVERLAY_KEY" not in ingest and agent.get("DEV_FIXTURES_OVERLAY_KEY") == "dev/e2e/leads.json"
print(0 if ok else 1)' 2>/dev/null || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: step 8's rollback-zip save fails closed on a transient read error (verifier finding, 2026-10-27)"
# Code.Location (step 8) and CodeSha256/GTM_COMMIT (the post-check) are all
# read via the same `aws lambda get-function`, so the fake fails ONE exact
# --query for ONE function (never the create-vs-update existence check,
# which passes no --query at all).
STATE="$(mktemp)"
OUT="$(mktemp)"
( cd "$REPO" && export FAKE_FAIL_GET_FUNCTION_QUERY_FOR="gtm-reply-agent-dev:Code.Location"
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev
  rc=$?; unset FAKE_FAIL_GET_FUNCTION_QUERY_FOR; exit $rc )
RC=$?
check "exits non-zero, refuses by name rather than guessing the function doesn't exist yet" \
  $([ $RC -ne 0 ] && grep -q "REFUSED: could not read gtm-reply-agent-dev's current code location" "$OUT" \
    && ! grep -q 'gtm-reply-agent-dev does not exist yet' "$OUT" && echo 0 || echo 1)
check "the refusal is before any write: the deploy itself never ran (no update-function-code call logged)" \
  $(! grep -q 'update-function-code' "$STATE.log" && echo 0 || echo 1)

echo "...a brand-new function (ResourceNotFoundException) still reads as a real 'nothing to save', not a refusal"
STATE="$(mktemp)"
OUT="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev )
RC=$?
check "exits 0, 'does not exist yet' for both (first-ever deploy), the deploy still runs" \
  $([ $RC -eq 0 ] && grep -c 'does not exist yet; nothing to save' "$OUT" | grep -qx 2 && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: the post-check's CodeSha256 read fails closed on a transient read error (verifier finding, 2026-10-27)"
STATE="$(mktemp)"
OUT="$(mktemp)"
( cd "$REPO" && export FAKE_FAIL_GET_FUNCTION_QUERY_FOR="gtm-reply-agent-dev:Configuration.CodeSha256"
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" dev
  rc=$?; unset FAKE_FAIL_GET_FUNCTION_QUERY_FOR; exit $rc )
RC=$?
check "the deploy itself succeeds (only the post-check's read fails): exits non-zero anyway" \
  $([ $RC -ne 0 ] && echo 0 || echo 1)
check "refuses by name on the empty/failed hash, never treats it as a match or skips the comparison" \
  $(grep -q "gtm-reply-agent-dev: REFUSED could not read CodeSha256" "$OUT" && echo 0 || echo 1)
check "never prints 'is live on dev' (F21.12: a post-check it can't verify is a FAIL, not a pass)" \
  $(! grep -q 'is live on dev' "$OUT" && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: a forward (non-dry) PROD deploy — the real path to prod, end to end"
# FAST_REPLY is off in the common .env stub (dev tests never need the reply
# role); prod's own post-check needs both gtm-ingest and gtm-reply-agent, so
# turn it on for this one test and restore it straight after — no other test
# in this file runs prod forward, so nothing else is affected either way.
sed -i '' 's/^FAST_REPLY=off$/FAST_REPLY=on/' "$REPO/.env"
DEPLOYS_TXT="$REPO/loops/sales-hook-magnet/evidence/deploys.txt"
rm -f "$DEPLOYS_TXT"
STATE="$(mktemp)"
FAKE_AWS_STATE="$STATE" FAKE_AWS_LOG=/dev/null python3 - "$NEW_SHA" <<'PYEOF'
import json, os, sys
sha = sys.argv[1]
state = {"functions": {
    "gtm-ingest-dev": {"Environment": {"Variables": {"GTM_COMMIT": sha}}, "CodeSha256": "x"},
    "gtm-reply-agent-dev": {"Environment": {"Variables": {"GTM_COMMIT": sha}}, "CodeSha256": "x"},
}}
json.dump(state, open(os.environ["FAKE_AWS_STATE"], "w"))
PYEOF
OUT="$(mktemp)"
( cd "$REPO" && run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$NEW_SHA" prod )
RC=$?
check "exits 0" $([ $RC -eq 0 ] && echo 0 || echo 1)
check "prints 'is live on prod'" \
  $(grep -q "deploy-clean: $NEW_SHA is live on prod" "$OUT" && echo 0 || echo 1)
check "both functions' CodeSha256 agree with each other and with the built zip (the HIGH bug, 2026-10-27: the EXIT traps deleted GTM_ZIP before this check could even run)" \
  $(grep -q 'gtm-ingest: GTM_COMMIT=' "$OUT" && grep -q 'gtm-reply-agent: GTM_COMMIT=' "$OUT" \
    && ! grep -qi 'MISMATCH\|does not match the built zip' "$OUT" && echo 0 || echo 1)
check "appends one line to evidence/deploys.txt" \
  $([ -f "$DEPLOYS_TXT" ] && [ "$(wc -l < "$DEPLOYS_TXT" | tr -d ' ')" = 1 ] \
    && grep -q " prod $NEW_SHA forward$" "$DEPLOYS_TXT" && echo 0 || echo 1)

echo "...a corrupted CodeSha256 on one PROD function fails the post-check (catches a disabled/mutated hash check, deploy-clean.sh's WANT_HASH comparison)"
STATE2="$(mktemp)"
FAKE_AWS_STATE="$STATE2" FAKE_AWS_LOG=/dev/null python3 - "$NEW_SHA" <<'PYEOF'
import json, os, sys
sha = sys.argv[1]
state = {"functions": {
    "gtm-ingest-dev": {"Environment": {"Variables": {"GTM_COMMIT": sha}}, "CodeSha256": "x"},
    "gtm-reply-agent-dev": {"Environment": {"Variables": {"GTM_COMMIT": sha}}, "CodeSha256": "x"},
}}
json.dump(state, open(os.environ["FAKE_AWS_STATE"], "w"))
PYEOF
rm -f "$DEPLOYS_TXT"
OUT="$(mktemp)"
( cd "$REPO" && export FAKE_CORRUPT_SHA256_FOR=gtm-ingest
  run "$OUT" "$STATE2" bash "$DEPLOY_CLEAN" "$NEW_SHA" prod
  rc=$?; unset FAKE_CORRUPT_SHA256_FOR; exit $rc )
RC=$?
check "exits non-zero, refuses naming the built-zip mismatch" \
  $([ $RC -ne 0 ] && grep -qi 'does not match the built zip' "$OUT" && echo 0 || echo 1)
check "never writes evidence/deploys.txt on a refusal" \
  $([ ! -f "$DEPLOYS_TXT" ] && echo 0 || echo 1)
sed -i '' 's/^FAST_REPLY=on$/FAST_REPLY=off/' "$REPO/.env"
rm -f "$DEPLOYS_TXT"

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: --rollback's env merge refuses rather than wiping secrets on a failed read"
# prod-0's own (stand-in) deploy-dev.sh create-functions both functions
# fresh at step 10 regardless of any fixture seeded here, so the proof is
# NOT "a pre-seeded secret survives" — it's that the one function whose read
# fails is never update-function-configuration'd at all (no REPLACE with a
# partial map), while the other function's merge still goes through
# (the failure is per-function, never a blanket abort).
STATE="$(mktemp)"
OUT="$(mktemp)"
rm -f "$LEGACY_ZIP" "$LEGACY_SRC"/*
( cd "$REPO" && export REPLY_AUTOSEND=off FAKE_FAIL_GET_CONFIG_FOR=gtm-ingest-dev
  run "$OUT" "$STATE" bash "$DEPLOY_CLEAN" "$PROD0_SHA" dev --rollback
  rc=$?; unset REPLY_AUTOSEND FAKE_FAIL_GET_CONFIG_FOR; exit $rc )
RC=$?
check "exits non-zero (the deploy itself still ran; only the merge failed)" \
  $([ $RC -ne 0 ] && echo 0 || echo 1)
check "refuses by name, never falls back to an empty env" \
  $(grep -q "REFUSED: could not read gtm-ingest-dev's current env" "$OUT" && echo 0 || echo 1)
check "never calls update-function-configuration for the function it couldn't read" \
  $(! grep -q 'update-function-configuration --function-name gtm-ingest-dev' "$STATE.log" && echo 0 || echo 1)
check "the OTHER function's merge still goes through (per-function, not a blanket abort)" \
  $(FAKE_AWS_STATE="$STATE" python3 -c '
import json, os
s = json.load(open(os.environ["FAKE_AWS_STATE"]))
print(s["functions"]["gtm-reply-agent-dev"]["Environment"]["Variables"].get("GTM_COMMIT"))' \
    | grep -qx "$PROD0_SHA" && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean / deploy.sh: a stale legacy-path zip never reaches the uploaded zip (F21.13)"
# The real deploy.sh no longer has any hard-coded path (it mktemp -d's its
# own GTM_ZIP, see §21.13's comment at deploy.sh:178+); this proves it, by
# planting a stale "legacy fixed path" fixture (sandboxed under $WORK, never
# the real /tmp, verifier finding 2026-10-27) deploy.sh must not pick up.
rm -rf "$LEGACY_SRC"; mkdir -p "$LEGACY_SRC"
echo marker > "$LEGACY_SRC/STALE_MARKER.txt"
rm -f "$LEGACY_ZIP"
(cd "$LEGACY_SRC" && zip -qr "$LEGACY_ZIP" STALE_MARKER.txt)
STALE_HASH_BEFORE="$(openssl dgst -sha256 "$LEGACY_ZIP" | awk '{print $NF}')"
STATE="$(mktemp)"
OUT="$(mktemp)"
( cd "$REPO" && git checkout -q "$NEW_SHA" -- . 2>/dev/null
  run "$OUT" "$STATE" env GTM_COMMIT="$NEW_SHA" bash tools/ingest/deploy/deploy.sh )
UPLOADED_PATH="$(grep -o -- '--zip-file [^ ]*' "$STATE.log" | tail -1 | cut -d' ' -f2 | sed 's#^fileb://##')"
check "the uploaded zip is NOT the stale fixed path" \
  $([ -n "$UPLOADED_PATH" ] && [ "$UPLOADED_PATH" != "$LEGACY_ZIP" ] && echo 0 || echo 1)
check "the uploaded zip never carries the stale marker" \
  $(unzip -l "$UPLOADED_PATH" 2>/dev/null | grep -q STALE_MARKER && echo 1 || echo 0)
STALE_HASH_AFTER="$(openssl dgst -sha256 "$LEGACY_ZIP" 2>/dev/null | awk '{print $NF}')"
check "the stale legacy-path zip itself is untouched" \
  $([ "$STALE_HASH_BEFORE" = "$STALE_HASH_AFTER" ] && echo 0 || echo 1)
check "a failed deploy leaves no zip behind (the EXIT trap): the private zip is gone once the process exits" \
  $([ -n "$UPLOADED_PATH" ] && [ ! -e "$UPLOADED_PATH" ] && echo 0 || echo 1)

# ════════════════════════════════════════════════════════════════════════
echo "deploy-clean: the import smoke stubs only what the Lambda runtime provides (F21.8; DS5a step 1, 2026-10-27)"
# Live: a laptop python3 with no boto3 refused a sound tree. Each case below
# is a child commit of NEW_SHA on its own pushed branch (the dev gate needs a
# remote branch), built in a throwaway worktree so $REPO's checkout never
# moves. Their handlers mirror the real ones' import-time use: `import
# boto3`, `from botocore.exceptions import ClientError`, boto3.client(...) and
# os.environ["INGEST_BUCKET"/"APP_PASSWORD"] at module level.
make_variant() {  # branch overlay_dir -> prints the new commit's sha
  local branch="$1" overlay="$2" vwt="$WORK/variant-$1"
  git -C "$REPO" worktree add -q --detach "$vwt" "$NEW_SHA" >/dev/null 2>&1 || return 1
  cp -R "$overlay/." "$vwt/"
  git -C "$vwt" add -A >/dev/null
  git -C "$vwt" commit -q -m "variant: $branch" >/dev/null
  git -C "$vwt" rev-parse HEAD
  git -C "$vwt" push -q origin "HEAD:refs/heads/$branch" >/dev/null 2>&1
  git -C "$REPO" worktree remove --force "$vwt" >/dev/null 2>&1 || true
}
OV_BOTO="$WORK/ov-boto/tools/ingest/deploy"
mkdir -p "$OV_BOTO"
cat > "$OV_BOTO/lambda_handler.py" <<'EOF'
import os

import boto3
from botocore.exceptions import ClientError

BUCKET = os.environ["INGEST_BUCKET"]
PASSWORD = os.environ["APP_PASSWORD"]
s3 = boto3.client("s3")
lam = boto3.client("lambda")


def handler(event, context):
    return {"ok": True}
EOF
cat > "$OV_BOTO/reply_handler.py" <<'EOF'
import os

import boto3
from botocore.exceptions import ClientError

BUCKET = os.environ.get("INGEST_BUCKET", "")
s3 = boto3.client("s3")
lam = boto3.client("lambda")


def handler(event, context):
    return {"ok": True}
EOF
# (2): the same handlers, plus one import of a module that is NOT
# runtime-provided and NOT packaged.
mkdir -p "$WORK/ov-missing/tools/ingest/deploy"
cp "$OV_BOTO/reply_handler.py" "$WORK/ov-missing/tools/ingest/deploy/"
awk '{ print } /^from botocore.exceptions import ClientError$/ { print "import requests_nonexistent" }' \
  "$OV_BOTO/lambda_handler.py" > "$WORK/ov-missing/tools/ingest/deploy/lambda_handler.py"
# (3): the same handlers, plus a syntax error in a shipped ingest module.
mkdir -p "$WORK/ov-syntax/tools/ingest"
cp -R "$WORK/ov-boto/." "$WORK/ov-syntax/"
printf 'def broken(:\n    pass\n' > "$WORK/ov-syntax/tools/ingest/events.py"
SMOKE_BOTO_SHA="$(make_variant smoke-boto "$WORK/ov-boto")"
SMOKE_MISSING_SHA="$(make_variant smoke-missing "$WORK/ov-missing")"
SMOKE_SYNTAX_SHA="$(make_variant smoke-syntax "$WORK/ov-syntax")"
check "fixture: three variant commits built and pushed" \
  $([ -n "$SMOKE_BOTO_SHA" ] && [ -n "$SMOKE_MISSING_SHA" ] && [ -n "$SMOKE_SYNTAX_SHA" ] \
    && grep -q 'import requests_nonexistent' "$WORK/ov-missing/tools/ingest/deploy/lambda_handler.py" \
    && git -C "$REPO" branch -r --contains "$SMOKE_BOTO_SHA" | grep -q . \
    && git -C "$REPO" branch -r --contains "$SMOKE_MISSING_SHA" | grep -q . \
    && git -C "$REPO" branch -r --contains "$SMOKE_SYNTAX_SHA" | grep -q . && echo 0 || echo 1)
# "A python without boto3", the same on every machine: a boto3/botocore on
# PYTHONPATH that raises exactly what a missing one does. deploy-clean.sh
# puts its stub BEFORE the caller's PYTHONPATH, so the stub still wins.
NOBOTO="$WORK/noboto"
mkdir -p "$NOBOTO/boto3" "$NOBOTO/botocore"
echo 'raise ModuleNotFoundError("No module named '"'boto3'"'", name="boto3")' > "$NOBOTO/boto3/__init__.py"
echo 'raise ModuleNotFoundError("No module named '"'botocore'"'", name="botocore")' > "$NOBOTO/botocore/__init__.py"
# ...and "a python WITH boto3": a stand-in for the real one, so the stub
# must NOT be used.
WITHBOTO="$WORK/withboto"
mkdir -p "$WITHBOTO/boto3" "$WITHBOTO/botocore"
printf 'def client(*a, **k):\n    return object()\n' > "$WITHBOTO/boto3/__init__.py"
: > "$WITHBOTO/botocore/__init__.py"
printf 'class ClientError(Exception):\n    pass\n' > "$WITHBOTO/botocore/exceptions.py"

smoke_run() {  # out state pythonpath sha
  local out="$1" state="$2" pp="$3" sha="$4"
  ( cd "$REPO" && unset INGEST_BUCKET APP_PASSWORD MAGNET_REPLY REPLY_AUTOSEND
    export PYTHONPATH="$pp"
    run "$out" "$state" bash "$DEPLOY_CLEAN" "$sha" dev )
}

echo "...(1) a python without boto3: the smoke passes on the stub, says so, and the deploy goes ahead"
STATE="$(mktemp)"; OUT="$(mktemp)"
smoke_run "$OUT" "$STATE" "$NOBOTO" "$SMOKE_BOTO_SHA"
RC=$?
check "exits 0" $([ $RC -eq 0 ] && echo 0 || echo 1)
check "prints 'import smoke: boto3 stubbed (runtime-provided)' once, then 'import smoke: ok'" \
  $([ "$(grep -cx 'import smoke: boto3 stubbed (runtime-provided)' "$OUT")" = 1 ] \
    && grep -qx 'import smoke: ok' "$OUT" && echo 0 || echo 1)
check "names the placeholder env (INGEST_BUCKET, APP_PASSWORD: deploy.sh sets them on the Lambda)" \
  $(grep -q 'import smoke: placeholder env for INGEST_BUCKET APP_PASSWORD' "$OUT" && echo 0 || echo 1)
check "the deploy itself ran after the smoke (update-function-code logged)" \
  $(grep -q 'update-function-code' "$STATE.log" && ! grep -q 'REFUSED' "$OUT" && echo 0 || echo 1)

echo "...(1b) a python WITH boto3: no stub, the smoke still passes"
STATE="$(mktemp)"; OUT="$(mktemp)"
smoke_run "$OUT" "$STATE" "$WITHBOTO" "$SMOKE_BOTO_SHA"
RC=$?
check "exits 0, smoke ok, and never prints the stub line" \
  $([ $RC -eq 0 ] && grep -qx 'import smoke: ok' "$OUT" && ! grep -q 'boto3 stubbed' "$OUT" && echo 0 || echo 1)

echo "...(2) the stub never masks a missing NON-runtime module"
STATE="$(mktemp)"; OUT="$(mktemp)"
smoke_run "$OUT" "$STATE" "$NOBOTO" "$SMOKE_MISSING_SHA"
RC=$?
check "refused, non-zero, with the stub active" \
  $([ $RC -ne 0 ] && grep -q "REFUSED: the zip's import smoke failed" "$OUT" \
    && grep -q 'boto3 stubbed (runtime-provided)' "$OUT" && echo 0 || echo 1)
check "the reason is the missing module itself" \
  $(grep -q "No module named 'requests_nonexistent'" "$OUT" && echo 0 || echo 1)
check "no AWS write: the deploy never ran (no update-function-code logged)" \
  $(! grep -q 'update-function-code' "$STATE.log" && echo 0 || echo 1)

echo "...(3) a syntax error in a shipped module is refused"
STATE="$(mktemp)"; OUT="$(mktemp)"
smoke_run "$OUT" "$STATE" "$NOBOTO" "$SMOKE_SYNTAX_SHA"
RC=$?
check "refused, non-zero, naming a SyntaxError" \
  $([ $RC -ne 0 ] && grep -q "REFUSED: the zip's import smoke failed" "$OUT" \
    && grep -q 'SyntaxError' "$OUT" && echo 0 || echo 1)
check "no AWS write: the deploy never ran (no update-function-code logged)" \
  $(! grep -q 'update-function-code' "$STATE.log" && echo 0 || echo 1)

echo
if [ "$FAILURES" = 0 ]; then
  echo "deploy-clean: all checks passed"
  exit 0
else
  echo "deploy-clean: $FAILURES failing check(s)"
  exit 1
fi
