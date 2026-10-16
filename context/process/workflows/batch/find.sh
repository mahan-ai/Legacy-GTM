#!/bin/bash
# Step 2 of a batch round: run the finder on every pinned account, 16 at a time.
#   context/process/workflows/batch/find.sh tools/planner/runs/<plan-date>-<label>-find.txt
# FIND_PARALLEL sets how many at once (default 16; 8 = before 2026-10-16; the
# older P= still works). Apify allows the account 128 runs at once and each
# account's finder starts about one.
# Each input line is "<batch label> <domain>"; each run is labelled
# "<batch label>-find-<slug>" (the label bank.py looks for). One shell job for
# all batches: never let several workflow agents run finders at once, they
# share a scratchpad and collided on 2026-10-09.
set -u
LIST="$1"; P="${FIND_PARALLEL:-${P:-16}}"
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
# Before any spend: the spend guard (tools/finder/spend_guard.py, two free
# balance reads). A REFUSE line (Apify under $10 left this cycle) stops the
# step before any account runs; a warn (Findymail without capacity, a read
# that failed) only prints. A guard that could not run at all is a warn too:
# a flaky balance read never blocks a round. SPEND_GUARD=0 skips it.
if [ "${SPEND_GUARD:-1}" != 0 ]; then
  # .env is sourced the same way each finder worker sources it, so the guard reads the
  # same Apify token the search will spend (an exported stale token must not win here)
  guard=$( ( [ -f ./.env ] && { set -a; . ./.env; set +a; }
             PYTHONPATH=".${PYTHONPATH:+:$PYTHONPATH}" python3 -m tools.finder.spend_guard ) 2>&1 ); grc=$?
  if [ "$grc" -eq 1 ] && printf '%s\n' "$guard" | grep -q '^spend guard: REFUSE'; then
    printf '%s\n' "$guard"
    echo "finder: not started, the spend guard refused (SPEND_GUARD=0 skips it)"
    exit 1
  elif [ "$grc" -eq 0 ]; then
    printf '%s\n' "$guard"
  else
    echo "spend guard: warn did not run (exit $grc: $(printf '%s\n' "$guard" | tail -1)); not blocking"
  fi
fi
# The planner sheet's Batches tab (batch_log.py; "12 of 25 accounts" while this
# runs). Throttled to one sync per 120 s; a skipped call leaves one trailing
# sync behind. Never fails a step.
logsync() {
  PYTHONPATH=".${PYTHONPATH:+:$PYTHONPATH}" python3 context/process/workflows/batch/batch_log.py sync --apply --quiet --min-interval-s 120 || true
}
# After each account: one sync at a time across the workers (a sync already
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
