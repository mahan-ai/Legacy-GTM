#!/bin/bash
# Step 7 of a batch round: dispatch approved batches ONE AT A TIME, from the
# main session only (never from a workflow agent; never two dispatches at once).
#   context/process/workflows/batch/dispatch.sh <plan_date> loop-oct09-b17 loop-oct09-b18 ...
# Per batch: one dry run, then --apply. If the apply wrote no report
# (network drop), it retries once under a -retry label (dispatch is idempotent:
# already-enrolled people are skipped). Each batch takes 5-15 minutes, mostly
# the CRM load. Logs: /tmp/gtm-disp-<batch>[-dry].log
# DRY_ONLY=1 runs the dry runs only and prints each one's routed/held/push
# counts, so a supervisor (or round_dispatch.py's gate) can check them before
# a second call applies. That gate dry run IS the batch's one dry run
# (2026-10-16): when this batch has a DRY_ONLY report
# (<date>-<batch>-dispatch-dry-check*.json) from the last 60 minutes, the
# apply goes straight on; without one, a dry run runs first, as before. The
# dry run here never gated anything: the apply's own pre-flight runs every
# check before every push either way. DISPATCH_ONE_DRY_RUN=0 always runs the
# dry run first (the old behaviour). DISPATCH_SCOPE=queue makes every run
# read the whole queue (dispatch.py --scope; default batch).
# The planner sheet's Batches tab is synced from Attio (batch_log.py) when
# each batch's dispatch starts (before its dry run), when the dry run is done
# (the apply starts; skipped when the gate's dry run is reused, the start sync
# was just made) and after the apply (even with no report, since pushes
# may have happened: 10-14 b30). DRY_ONLY=1 never syncs (a preview writes
# nothing). Throttled to one sync per 120 s (a skipped call leaves one
# trailing sync behind). A failed sync prints one line and never fails the
# dispatch.
# LinkedIn guard (2026-10-19, bug P6): per batch, linkedin_guard.py prints a
# `WARNING linkedin-not-queued:` line when the batch's final plan has LinkedIn
# picks but no linkedin-queued marker (linkedin_approve_queue.py --apply was
# never run), before the dispatch and again after its summary. Warn only: it
# never blocks the dispatch, never queues, and a failure prints nothing.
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
  liw=""
  [ -f context/process/workflows/batch/linkedin_guard.py ] && \
    liw=$(python3 context/process/workflows/batch/linkedin_guard.py "$D" "$b" 2>/dev/null || true)
  [ -n "$liw" ] && echo "!!! $liw"
  logsync
  if [ "${DRY_ONLY:-0}" = 1 ]; then
    python3 -m tools.ingest.dispatch execute "$R" --label "$b-dispatch-dry-check" > "/tmp/gtm-disp-$b-dry.log" 2>&1
    rc=$?
    echo "== $b (dry run only): exit $rc, tail of /tmp/gtm-disp-$b-dry.log"
    tail -25 "/tmp/gtm-disp-$b-dry.log"
    [ -n "$liw" ] && echo "!!! $liw"
    continue
  fi
  gated=""
  [ "${DISPATCH_ONE_DRY_RUN:-1}" = 0 ] || \
    gated=$(find tools/ingest/runs -maxdepth 1 -name "????-??-??-$b-dispatch-dry-check*.json" -mmin -60 2>/dev/null)
  [ -n "$gated" ] && gated=$(ls -t $gated | head -1)
  if [ -n "$gated" ]; then
    echo "== $b: one dry run per batch, the gate's: $gated"
  else
    python3 -m tools.ingest.dispatch execute "$R" --label "$b-dispatch-dry" > "/tmp/gtm-disp-$b-dry.log" 2>&1
    logsync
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
  [ -n "$liw" ] && echo "!!! $liw"
  logsync
done
