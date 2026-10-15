#!/bin/bash
# Step 2 of a batch round: run the finder on every pinned account, 8 at a time.
#   context/process/workflows/batch/find.sh tools/planner/runs/<plan-date>-<label>-find.txt
# Each input line is "<batch label> <domain>"; each run is labelled
# "<batch label>-find-<slug>" (the label bank.py looks for). One shell job for
# all batches: never let several workflow agents run finders at once, they
# share a scratchpad and collided on 2026-10-09.
set -u
LIST="$1"; P="${P:-8}"
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
# The planner sheet's Batches tab (batch_log.py; "12 of 25 accounts" while this
# runs). Throttled to one sync per 120 s; a skipped call leaves one trailing
# sync behind. Never fails a step.
logsync() {
  PYTHONPATH=".${PYTHONPATH:+:$PYTHONPATH}" python3 context/process/workflows/batch/batch_log.py sync --apply --quiet --min-interval-s 120 || true
}
# After each account: one sync at a time across the 8 workers (a sync already
# running, or the next one, shows this account), output kept out of the find
# log (its "exit N" lines are what batch_log counts).
account_sync() {
  L="${FIND_SYNC_LOCK:-/tmp/gtm-hub-find-sync.lock}"
  # a lock older than 15 minutes belongs to a killed sync
  if [ -n "$(find "$L" -maxdepth 0 -mmin +15 2>/dev/null)" ]; then rmdir "$L" 2>/dev/null; fi
  mkdir "$L" 2>/dev/null || return 0
  logsync > /dev/null 2>&1
  rmdir "$L" 2>/dev/null
  return 0
}
one() {
  set -a; . ./.env; set +a
  b="$1"; d="$2"; slug=$(echo "$d" | tr 'A-Z' 'a-z' | sed -E 's/[^a-z0-9]+/-/g')
  python3 -u -m tools.finder find --account "$d" --label "$b-find-$slug" --cap-usd 0.60 > "/tmp/gtm-hub-$b-find-$slug.log" 2>&1
  echo "$b $d exit $?"
  account_sync
}
export -f one logsync account_sync
xargs -P "$P" -n 2 bash -c 'one "$0" "$1"' < "$LIST" | tee "${LIST%.txt}-find.log"
echo "finder: $(grep -c 'exit 0' "${LIST%.txt}-find.log") ok / $(grep -vc 'exit 0' "${LIST%.txt}-find.log") failed"
# Every account searched: the batches move on to Saving to CRM. One line out;
# a failed sync never fails the finder step.
logsync
# A failed account (network) can be retried with a new label: the finder
# refuses to reuse one ("one label, one run").
