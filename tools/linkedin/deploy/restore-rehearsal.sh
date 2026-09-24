#!/usr/bin/env bash
#
# WPU13 U3: the restore rehearsal driver's shell wrapper. Bash 3.2-safe (the
# macOS system bash, a launchd job, most CI images) — see deploy.sh's own
# note on why `${x,,}` is banned here. Resolves the repo root itself and
# refuses any prod-shaped argument BEFORE handing off to restore.py, the
# same posture deploy.sh takes before its own first npx call.
#
#   ./tools/linkedin/deploy/restore-rehearsal.sh --plan \
#       --target wpu13-restore-20260924 --live fine-ladybug-452 \
#       --snapshot-id snap-000000000000 --by luka
#
#   ./tools/linkedin/deploy/restore-rehearsal.sh --run \
#       --target wpu13-restore-20260924 --live fine-ladybug-452 \
#       --snapshot-id snap-000000000000 --by luka --create-target
#
# OI-1, OI-2, OI-3 answered by Luka 2026-09-24 17:14 (decisions.md): the
# rehearsal makes NO LinkedIn action (the gap is simulated from a
# FakeUnipile fixture), fine-ladybug-452 stays untouched (this driver only
# ever READS its control:status), and the target never holds the real
# Unipile key. OI-4 (an Attio order present in the gap with no matching
# snapshot enrollment) is a documented, by-design limitation: `gap_orders`
# reports it and writes nothing, on purpose -- not a blocker. A real
# end-to-end --run against a live isolated deployment has not yet been
# exercised (see context/process/loop-ledger.md); rehearse with --plan
# first, and see this file's own test suite for everything --run does.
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
