#!/bin/bash
# Run a command while holding the gtm-hub plan lock: every `tools.planner plan`
# writes the shared <date>-plan/-routing/-research.json, so parallel batches
# serialise their plans (and the final plan's copy) through this lock.
LOCK=/tmp/gtm-hub-plan.lock
until mkdir "$LOCK" 2>/dev/null; do
  # a lock older than 15 minutes belongs to a killed run
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +15 2>/dev/null)" ]; then rmdir "$LOCK" 2>/dev/null; fi
  sleep 3
done
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
"$@"
