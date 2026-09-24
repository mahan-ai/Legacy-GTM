#!/usr/bin/env bash
#
# WPU13 U3: the restore rehearsal driver's shell wrapper. Bash 3.2-safe (the
# macOS system bash, a launchd job, most CI images) — see deploy.sh's own
# note on why `${x,,}` is banned here. Resolves the repo root itself and
# refuses any prod-shaped argument BEFORE handing off to restore.py, the
# same posture deploy.sh takes before its own first npx call.
#
#   ./tools/linkedin/deploy/restore-rehearsal.sh --plan \
#       --target wpu13-restore-20260924 --live local-standin \
#       --snapshot-id snap-c25c3632fca0 --by luka --create-target --reconcile-key \
#       --gap-fixture tools/linkedin/deploy/fixtures/restore/gap_cohort.json
#
#   ./tools/linkedin/deploy/restore-rehearsal.sh --run  (same arguments)
#
# The WPU13 rehearsal form (run live 2026-09-24): --create-target starts an
# isolated LOCAL Convex backend inside the run's workdir (127.0.0.1 only,
# addressed as self-hosted, deleted at the end); --live local-standin
# restores the same snapshot into a second local backend and pauses it by
# hand, as the live deployment step 1 reads, so fine-ladybug-452 is never
# touched beyond the backup's own read-only export; --gap-fixture layers
# the synthetic gap cohort into the run's copy of the snapshot and serves
# the FakeUnipile and Attio evidence from the fixture (no network call).
#
# OI-1, OI-2, OI-3 answered by Luka 2026-09-24 17:14 (decisions.md): the
# rehearsal makes NO LinkedIn action, fine-ladybug-452 stays untouched,
# and the target never holds a real key (placeholders for all seven
# declared variables, the provider DSN on a dead local port, every action
# fetch through a dead proxy). OI-4 (an Attio order present in the gap
# with no matching snapshot enrollment) is a documented, by-design
# limitation: `gap_orders` reports it and writes nothing, on purpose.
set -euo pipefail

refuse_prod() {
  echo "REFUSED: this wrapper never passes a prod-shaped argument through to the rehearsal driver (PRD 3.7, review G13/F7)." >&2
  exit 2
}

to_lower() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

# Same scan deploy.sh runs: any argument, or the value right after
# --target/--live, that is prod-shaped in any spelling, or any
# CONVEX_DEPLOY_KEY in the ambient environment that resolves to production.
scan_args_for_prod() {
  local prev=""
  local arg
  for arg in "$@"; do
    local lowered
    lowered="$(to_lower "$arg")"
    case "$lowered" in
      --prod|prod|production) refuse_prod ;;
    esac
    case "$lowered" in
      prod:*|production:*|project:*) refuse_prod ;;
    esac
    case "$prev" in
      --target|--live)
        case "$lowered" in
          prod|production|prod:*|production:*|project:*) refuse_prod ;;
        esac
        ;;
    esac
    prev="$arg"
  done
}

refuse_if_dangerous_key_value() {
  local val="$1"
  [ -z "$val" ] && return 0
  local prefix="${val%%:*}"
  prefix="$(to_lower "$prefix")"
  case "$prefix" in
    prod|production|project) refuse_prod ;;
  esac
}

main() {
  local script_dir
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  local root
  root="$(cd "$script_dir/../../.." && pwd)"

  scan_args_for_prod "$@"
  refuse_if_dangerous_key_value "${CONVEX_DEPLOY_KEY:-}"

  exec python3 "$root/tools/linkedin/deploy/restore.py" "$@"
}

main "$@"
