#!/usr/bin/env bash
# Read-only status digest for the sales-hook-magnet loop (F26.1).
#
# Usage: bash loops/sales-hook-magnet/digest.sh [--quick]
#
# This script never writes to the repo, never touches a live system
# beyond read-only reads, and never carries an apply flag, a Lambda
# invoke, or a deploy call. It only:
#   1. moves to the repo root (computed from this file's own path);
#   2. sources ./.env if present, without ever printing it;
#   3. hands off to digest.py, which does the actual work.
set -euo pipefail

# Hard guard against runaway recursion: no recheck row (F26.2 included) may
# ever call this script again. A nested invocation means something looped
# back into digest.sh instead of being a recorded or non-recursive check,
# so it refuses to start rather than risk an unbounded chain of digest runs.
if [ -n "${DIGEST_DEPTH:-}" ]; then
  echo "digest.sh: refusing to start — already inside a digest run (DIGEST_DEPTH=$DIGEST_DEPTH)." >&2
  echo "digest.sh: no recheck may call digest.sh itself; see F26.2 (recorded, never re-run)." >&2
  exit 1
fi
export DIGEST_DEPTH=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO_ROOT"

if [ -f ./.env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

exec python3 "$SCRIPT_DIR/digest.py" "$@"
