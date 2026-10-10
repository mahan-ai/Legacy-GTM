#!/bin/bash
# Step 7 of a batch round: dispatch approved batches ONE AT A TIME, from the
# main session only (never from a workflow agent; never two dispatches at once).
#   context/process/workflows/batch/dispatch.sh <plan_date> loop-oct09-b17 loop-oct09-b18 ...
# Per batch: a dry run first, then --apply. If the apply wrote no report
# (network drop), it retries once under a -retry label (dispatch is idempotent:
# already-enrolled people are skipped). Each batch takes 5-15 minutes, mostly
# the CRM load. Logs: /tmp/gtm-disp-<batch>[-dry].log
set -u
D="$1"; shift
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
set -a; . ./.env; set +a
for b in "$@"; do
  R="tools/planner/runs/$D-$b-final-routing.json"
  [ -f "$R" ] || { echo "$b: no $R, skipped"; continue; }
  python3 -m tools.ingest.dispatch execute "$R" --label "$b-dispatch-dry" > "/tmp/gtm-disp-$b-dry.log" 2>&1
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
done
