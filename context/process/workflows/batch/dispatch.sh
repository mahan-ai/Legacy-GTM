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
# Sales hook x magnet (F15, F23.8, F23.11, F24.1; 2026-10-26):
# - Every dispatch run gets `--batch <batch>` (the per-lead stale rule, the
#   archive refusal, the review report the per-lead path reads).
# - Before anything else, `python3 -m tools.ingest.sales_send gate` refuses
#   the whole call when any batch is archived (archived-batches.json):
#   `REFUSED: <B> is archived (<reason>); nothing read or sent`, exit 2; or
#   when a batch's routing has per-lead picks but no complete applied review
#   report (missing or partial): `REFUSED: <B> has per-lead drafts but no
#   matching review report: re-run review render --apply`, exit 2.
# - The gate's dry run is reused only when it is from the last 60 minutes
#   (by its own `started`) AND newer than the batch's newest review report,
#   so a fix after the dry check forces a fresh one.
# - After each apply the report is found with `report newest --kind dispatch
#   --batch <b> --since <this apply's start>` (never `ls -t`, never mtime):
#   none, then the -retry; still none, `NO REPORT`, never an older report.
# - The PER-LEAD lines and any `!!!` line of the run are printed after the
#   summary; a `!!!` (a read-back pause that failed) makes the exit 1.
# - No send-window check: dispatch never waits for a window.
set -u
D="$1"; shift
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
set -a; . ./.env; set +a
export PYTHONPATH=".${PYTHONPATH:+:$PYTHONPATH}"
python3 -m tools.ingest.sales_send gate "$D" "$@"
grc=$?
if [ "$grc" != 0 ]; then
  [ "$grc" = 2 ] || echo "REFUSED: the dispatch gate could not run (exit $grc); nothing read or sent"
  exit 2
fi
logsync() {
  [ "${DRY_ONLY:-0}" = 1 ] && return 0
  python3 context/process/workflows/batch/batch_log.py sync --apply --quiet --min-interval-s 120 || true
}
worst=0
for b in "$@"; do
  R="tools/planner/runs/$D-$b-final-routing.json"
  [ -f "$R" ] || { echo "$b: no $R, skipped"; continue; }
  liw=""
  [ -f context/process/workflows/batch/linkedin_guard.py ] && \
    liw=$(python3 context/process/workflows/batch/linkedin_guard.py "$D" "$b" 2>/dev/null || true)
  [ -n "$liw" ] && echo "!!! $liw"
  logsync
  if [ "${DRY_ONLY:-0}" = 1 ]; then
    python3 -m tools.ingest.dispatch execute "$R" --batch "$b" --label "$b-dispatch-dry-check" > "/tmp/gtm-disp-$b-dry.log" 2>&1
    rc=$?
    echo "== $b (dry run only): exit $rc, tail of /tmp/gtm-disp-$b-dry.log"
    tail -25 "/tmp/gtm-disp-$b-dry.log"
    [ -n "$liw" ] && echo "!!! $liw"
    continue
  fi
  gated=""
  [ "${DISPATCH_ONE_DRY_RUN:-1}" = 0 ] || \
    gated=$(python3 -m tools.ingest.report newest --kind dispatch --batch "$b" --dry \
              --since "$(( $(date +%s) - 3600 ))" --newer-than review 2>/dev/null)
  if [ -n "$gated" ]; then
    echo "== $b: one dry run per batch, the gate's: $gated"
  else
    python3 -m tools.ingest.dispatch execute "$R" --batch "$b" --label "$b-dispatch-dry" > "/tmp/gtm-disp-$b-dry.log" 2>&1
    logsync
  fi
  f=""
  for try in 1 2; do
    sfx=$([ "$try" = 2 ] && echo "-retry")
    t0=$(date +%s)
    python3 -m tools.ingest.dispatch execute "$R" --apply --batch "$b" --label "$b-dispatch$sfx" > "/tmp/gtm-disp-$b.log" 2>&1
    f=$(python3 -m tools.ingest.report newest --kind dispatch --batch "$b" --since "$t0" 2>/dev/null)
    [ -n "$f" ] && break
  done
  echo "== $b: ${f:-NO REPORT, see /tmp/gtm-disp-$b.log}"
  [ -n "$f" ] && python3 - "$f" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
print('  balanced', d.get('balanced'), '| unbalanced', d.get('unbalanced'))
for k, v in (d.get('report') or {}).items():
    if k == 'per_lead' and isinstance(v, dict):
        print('   per_lead sends', len(v.get('sends') or []), '| held', v.get('held'),
              '| paused', len(v.get('paused') or []))
    elif isinstance(v, (int, float, str)) or (isinstance(v, dict) and len(v) < 12):
        print('  ', k, v)
EOF
  grep -E '^(PER-LEAD|  paused |!!!)' "/tmp/gtm-disp-$b.log" 2>/dev/null
  grep -q '^!!!' "/tmp/gtm-disp-$b.log" 2>/dev/null && worst=1
  [ -n "$liw" ] && echo "!!! $liw"
  logsync
done
exit $worst
