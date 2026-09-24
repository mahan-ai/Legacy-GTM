#!/usr/bin/env bash
#
# Thin front door for the weekly export/retention job (WPU13 U1; PRD §3.7
# step 4, §9.6, review F10). All the real work — ISO-week naming, sha256,
# per-table row counts, and the ledger-backed report — lives in backup.py,
# because none of that fits a portable bash 3.2 script. The one thing this
# file does on its own, before Python is ever started, is the same
# production-shaped-argument scan `deploy.sh` runs on every flag it sees:
# fast, dependency-free, and effective before a single file is read.
#
#   ./tools/linkedin/deploy/backup.sh              # plan only (--dry-run is the default)
#   ./tools/linkedin/deploy/backup.sh --dry-run     # same, explicit
#   ./tools/linkedin/deploy/backup.sh --apply       # writes a real weekly snapshot
#
# `deploy.sh --backup` is now only a delegation: it execs straight into
# `backup.sh --apply` after its own prod scan, before `.env` is ever
# sourced. This file needs no secret at all — backup.py only ever greps for
# a dangerous `CONVEX_DEPLOY_KEY` line, never sources `.env`.
set -euo pipefail

# Portable case-lowering — `${x,,}` is a bash 4+ expansion and this script
# must run under `/bin/bash` 3.2 (the macOS system bash), where it is a
# syntax error (deploy.sh's own `to_lower()` carries the full story).
to_lower() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"

for arg in "$@"; do
  token="$(to_lower "$arg")"      # lowercase
  token="${token%%=*}"            # cut at first =
  while [ "${token#-}" != "$token" ]; do token="${token#-}"; done  # strip leading -
  case "$token" in
    prod|production|prod*)
      echo "REFUSED: backup.sh never targets production. The production deploy key never enters this repo's tooling (PRD 3.7, review G13)." >&2
      exit 2
      ;;
  esac
done

exec python3 "$ROOT/tools/linkedin/deploy/backup.py" "$@"
