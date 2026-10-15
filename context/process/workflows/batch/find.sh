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
one() {
  set -a; . ./.env; set +a
  b="$1"; d="$2"; slug=$(echo "$d" | tr 'A-Z' 'a-z' | sed -E 's/[^a-z0-9]+/-/g')
  python3 -u -m tools.finder find --account "$d" --label "$b-find-$slug" --cap-usd 0.60 > "/tmp/gtm-hub-$b-find-$slug.log" 2>&1
  echo "$b $d exit $?"
}
export -f one
xargs -P "$P" -n 2 bash -c 'one "$0" "$1"' < "$LIST" | tee "${LIST%.txt}-find.log"
echo "finder: $(grep -c 'exit 0' "${LIST%.txt}-find.log") ok / $(grep -vc 'exit 0' "${LIST%.txt}-find.log") failed"
# The planner sheet's Batches tab shows the batches as Searching (people
# found so far). One line out; a failed sync never fails the finder step.
PYTHONPATH=".${PYTHONPATH:+:$PYTHONPATH}" python3 context/process/workflows/batch/batch_log.py sync --apply --quiet || true
# A failed account (network) can be retried with a new label: the finder
# refuses to reuse one ("one label, one run").
