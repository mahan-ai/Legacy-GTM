#!/bin/bash
# Step 7 of a batch round: dispatch approved batches ONE AT A TIME, from the
# main session only (never from a workflow agent; never two dispatches at once).
#   context/process/workflows/batch/dispatch.sh <plan_date> loop-oct09-b17 loop-oct09-b18 ...
# Per batch: a dry run first, then --apply. If the apply wrote no report
# (network drop), it retries once under a -retry label (dispatch is idempotent:
# already-enrolled people are skipped). Each batch takes 5-15 minutes, mostly
# the CRM load. Logs: /tmp/gtm-disp-<batch>[-dry].log
# DRY_ONLY=1 runs the dry runs only and prints each one's routed/held/push
# counts, so a supervisor can check them before a second call applies.
# The planner sheet's Batches tab is synced from Attio (batch_log.py) when
# each batch's dispatch starts (before its dry run), when the dry run is done
# (the apply starts) and after the apply (even with no report, since pushes
# may have happened: 10-14 b30). DRY_ONLY=1 never syncs (a preview writes
# nothing). Throttled to one sync per 120 s (a skipped call leaves one
# trailing sync behind). A failed sync prints one line and never fails the
# dispatch.
set -u
D="$1"; shift
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
set -a; . ./.env; set +a
logsync() {
  [ "${DRY_ONLY:-0}" = 1 ] && return 0
  PYTHONPATH=".${PYTHONPATH:+:$PYTHONPATH}" python3 context/process/workflows/batch/batch_log.py sync --apply --quiet --min-interval-s 120 || true
}
for b in "$@"; do
  R="tools/planner/runs/$D-$b-final-routing.json"
  [ -f "$R" ] || { echo "$b: no $R, skipped"; continue; }
  logsync
  dl="$b-dispatch-dry"; [ "${DRY_ONLY:-0}" = 1 ] && dl="$b-dispatch-dry-check"
  python3 -m tools.ingest.dispatch execute "$R" --label "$dl" > "/tmp/gtm-disp-$b-dry.log" 2>&1
  rc=$?
  logsync
  if [ "${DRY_ONLY:-0}" = 1 ]; then
    echo "== $b (dry run only): exit $rc, tail of /tmp/gtm-disp-$b-dry.log"
    tail -25 "/tmp/gtm-disp-$b-dry.log"
    continue
  fi
  f=""
  for try in 1 2; do
    sfx=$([ "$try" = 2 ] && echo "-retry")
    python3 -m tools.ingest.dispatch execute "$R" --apply --label "$b-dispatch$sfx" > "/tmp/gtm-disp-$b.log" 2>&1
    f=$(ls -t tools/ingest/runs/*"$b"-dispatch*.json 2>/dev/null | grep -v dry | head -1)
    [ -n "$f" ] && break
  done
  echo "== $b: ${f:-NO REPORT, see /tmp/gtm-disp-$b.log}"
  [ -n "$f" ] && python3 - "$f" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
print('  balanced', d.get('balanced'), '| unbalanced', d.get('unbalanced'))
for k, v in (d.get('report') or {}).items():
    if isinstance(v, (int, float, str)) or (isinstance(v, dict) and len(v) < 12):
        print('  ', k, v)
EOF
  logsync
done
