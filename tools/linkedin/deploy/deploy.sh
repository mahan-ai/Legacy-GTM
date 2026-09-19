#!/usr/bin/env bash
#
# Deploy tooling for the LinkedIn engine's Convex app (WPU11 U1; PRD §3.7,
# review F10, round two F7, second-pass G13). Runs from anywhere — it
# resolves the repo root itself, because every `npx` command below must run
# where `package.json` and `convex.json` (which points `functions` at
# `tools/linkedin/convex/`) live.
#
#   ./tools/linkedin/deploy/deploy.sh                 # plan only, no npx call
#   ./tools/linkedin/deploy/deploy.sh --deploy         # push env vars, push code
#   ./tools/linkedin/deploy/deploy.sh --dev --smoke    # --dev is a no-op affirmation;
#                                                       # the target always comes from .env.local
#   ./tools/linkedin/deploy/deploy.sh --backup         # weekly export, outside git, 8 kept
#   ./tools/linkedin/deploy/deploy.sh --mark-restored  # stamp the restore marker (WPU13's verb)
#   ./tools/linkedin/deploy/deploy.sh --release-pause  # guard: refuses, or prints the resume command
#
# THE TARGET BUG THIS PASS FIXES. `npx convex deploy --help` (convex
# 1.46.0) says verbatim: "If the CONVEX_DEPLOYMENT environment variable is
# set (typical during local development), the target is the project's
# DEFAULT PRODUCTION DEPLOYMENT." There is no `--dev` flag on that
# subcommand. A script that ran it, with CONVEX_DEPLOYMENT set as ours
# always is, pushed to PRODUCTION — the one thing this package cannot do.
# The fix (second-pass G13's own words): "packages use npx convex dev
# --once against fine-ladybug-452." §7b below runs `convex dev --once`,
# never `convex deploy`, and pins CONVEX_DEPLOYMENT into that one call's
# own environment rather than trusting the ambient shell.
#
# PRODUCTION NEVER ENTERS THIS SCRIPT (G13). The production deploy key is a
# full-access admin credential — it can read every message body and push
# code — and it never lives in the `.env` this repo's tooling reads. This
# script only ever targets the deployment named by CONVEX_DEPLOYMENT in
# .env.local (dev today: fine-ladybug-452). Any `--prod`-shaped flag, in any
# spelling, is refused before a single file is read.
#
# PRINTING RULES. The six declared variables (PRD §3.7) are read from .env
# and pushed to Convex, but a value is NEVER printed, echoed or interpolated
# into a message — only presence/absence and the variable's own name. The
# one URL this script does print is the public Unipile webhook endpoint
# (https://<deployment>.convex.site/unipile) — that is a route, not a
# secret. SLACK_WEBHOOK_URL and UNIPILE_WEBHOOK_SECRET are values, and
# values are never printed; do not confuse the two.
set -euo pipefail

# ── pure helpers — safe to `source` this file and call these directly, ─────
# because nothing below this point runs until main() is invoked, and main()
# only runs when the file is executed, not sourced (see the bottom guard).

refuse_prod() {
  echo "REFUSED: this script never targets production. The production deploy key never enters this repo's tooling (PRD 3.7, review G13)." >&2
  exit 2
}

# REVIEW FIX (2026-09-19, WPU11 confirmed finding, medium severity): `${x,,}`
# is a bash 4+ case-conversion expansion. The shebang is `#!/usr/bin/env
# bash`, which resolves to Homebrew bash 5.3 on this machine but to
# `/bin/bash` 3.2.57 (the macOS system bash) on a stock PATH, in a launchd
# job, or in most CI images — where `${x,,}` is a syntax error ("bad
# substitution"), so the production-refusal scan below never runs at all
# and the script dies with the wrong exit code and no G13 message. `tr` is
# POSIX and portable back to bash 3.2; this replaces every `${x,,}` site.
to_lower() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

# Pulls the assigned value off an already-grep-matched `NAME=value # comment`
# line: strip through the first `=`, strip a trailing comment, trim
# whitespace, strip one layer of surrounding quotes. Never echoes the line
# itself — only the caller's refuse-or-not check ever sees the result, and
# that check never prints it either.
extract_assigned_value() {
  local raw="$1"
  local val="${raw#*=}"
  val="${val%%#*}"
  val="$(printf '%s' "$val" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"
  if [[ "$val" == \"*\" && "$val" == *\" ]]; then
    val="${val%\"}"; val="${val#\"}"
  elif [[ "$val" == \'*\' && "$val" == *\' ]]; then
    val="${val%\'}"; val="${val#\'}"
  fi
  printf '%s' "$val"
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

# `[ -n "${!NAME:-}" ]` as a function, since NAME is dynamic.
is_present() {
  local name="$1"
  [ -n "${!name:-}" ]
}

# Deletes all but the newest 8 `*.zip` files in `dir` (PRD 3.7 step 4).
# Sorted by NAME, not mtime — the `YYYY-MM-DD-<deployment>.zip` naming
# scheme makes name order the same as time order, and name order survives a
# `cp -p`/`rsync` that would scramble mtimes. Prints one line per deletion,
# as the spec asks, and does nothing at all when 8 or fewer files exist.
#
# A standalone function on purpose (review F10, WPU11 U1 case 11): the
# retention arithmetic is the one piece of --backup worth testing without
# also driving a real `npx convex export`, so a test can `source` this file
# and call `prune_backups` directly. It touches nothing but the filesystem —
# no ROOT, no DEPLOYMENT, no npx — which is what makes that safe.
prune_backups() {
  local dir="$1"
  local files=()
  local f
  for f in "$dir"/*.zip; do
    [ -e "$f" ] || continue
    files+=("$f")
  done
  local sorted
  IFS=$'\n' sorted=($(printf '%s\n' "${files[@]}" | sort)); unset IFS
  local count=${#sorted[@]}
  [ "$count" -le 8 ] && return 0
  local to_delete=$((count - 8))
  local i
  for ((i = 0; i < to_delete; i++)); do
    echo "deleting old backup: ${sorted[$i]}"
    rm -f "${sorted[$i]}"
  done
}

print_plan() {
  echo "linkedin engine deploy · PLAN ONLY (no --deploy, no npx call made)"
  echo "repo root: $ROOT"
  echo "target deployment: $DEPLOYMENT (CONVEX_DEPLOYMENT in .env.local, prefix $PREFIX)"
  echo "declared variables (convex/convex.config.ts, PRD 3.7) — values are never printed:"
  for name in "${VARS[@]}"; do
    if is_present "$name"; then
      printf '  %-24s present\n' "$name"
    else
      printf '  %-24s MISSING\n' "$name"
    fi
  done
  echo "commands --deploy would run, in order:"
  for name in "${VARS[@]}"; do
    echo "  npx convex env set $name <value from .env, not shown> --deployment $DEPLOYMENT"
  done
  echo "  CONVEX_DEPLOYMENT=$RAW_VALUE npx convex dev --once --typecheck enable --codegen disable"
  echo "webhook URL to register in the Unipile dashboard after a successful deploy:"
  echo "  $WEBHOOK_URL"
  echo "plan only: nothing was pushed and nothing was deployed."
}

run_smoke() {
  # `--deployment-pin "$RAW_VALUE"` carries the REAL prefix (dev:/local:/
  # none) through to smoke.py explicitly (review finding — smoke.py's own
  # `resolve_deployment_pin` cannot tell a stripped `local:` from a
  # stripped `dev:` once only the bare `$DEPLOYMENT` reaches it, and used
  # to force `dev:` onto every explicit bare name regardless). `$DEPLOYMENT`
  # (bare) is still passed as `--deployment`, the same bare form every
  # other `--deployment` flag in this script uses.
  exec python3 "$ROOT/tools/linkedin/deploy/smoke.py" --run --deployment "$DEPLOYMENT" --deployment-pin "$RAW_VALUE"
}

# ── --backup (PRD 3.7 step 4, review F10) ───────────────────────────────────
# Writes a weekly export OUTSIDE git, with bounded retention, because there
# is no point-in-time recovery on this plan, Convex's own manual backups
# keep only 7 days and 2 snapshots, and a full export carries every message
# body — committing one into permanent git history would keep prospect
# conversations forever and silently outlive the `messages` table's own
# 12-month expiry (F10).
run_backup() {
  local dir="${LINKEDIN_BACKUP_DIR:-$HOME/backups/linkedin-engine}"

  # Resolve the absolute path FIRST (mkdir -p so `cd` has somewhere to land,
  # then `pwd` for the canonical form) and refuse before anything else
  # happens if it is $ROOT itself or lives under it. This is the F10
  # guarantee enforced, not merely documented in a comment: no export can
  # land where `git add` could ever reach it.
  mkdir -p "$dir"
  local resolved
  resolved="$(cd "$dir" && pwd)"
  if [ "$resolved" = "$ROOT" ] || [[ "$resolved" == "$ROOT"/* ]]; then
    echo "REFUSED (review F10): LINKEDIN_BACKUP_DIR resolves to $resolved, which is the repo root or a path under it. A full export carries every message body and must never be reachable by 'git add'. Point LINKEDIN_BACKUP_DIR outside $ROOT." >&2
    exit 3
  fi

  mkdir -p "$dir" && chmod 700 "$dir"

  local snapshot="$dir/$(date -u +%Y-%m-%d)-$DEPLOYMENT.zip"

  # REVIEW FIX (2026-09-19, WPU11 execution pass, found live on the first
  # real populated export): `npx convex export --path` REFUSES a path that
  # already exists — "Error: Path <path> already exists." — and exits
  # non-zero AFTER the snapshot has already been taken server-side. So a
  # second --backup on the same UTC day produced no file at all: the
  # re-export of a populated deployment died because an earlier, empty
  # same-day snapshot was sitting at the target name. The export is now
  # staged in a hidden sibling directory and MOVED into place. Three
  # properties are preserved deliberately: the `YYYY-MM-DD-<deployment>.zip`
  # name prune_backups sorts on is unchanged; the staging directory is
  # hidden and holds no `*.zip` at rest, so prune_backups' own glob never
  # counts it; and a download that dies half-way can no longer leave a
  # truncated file at the real path, because nothing reaches that path
  # until the export has already succeeded.
  local stage="$dir/.staging-$$"
  rm -rf "$stage"
  mkdir -p "$stage" && chmod 700 "$stage"
  local staged="$stage/$(date -u +%Y-%m-%d)-$DEPLOYMENT.zip"
  # No --include-file-storage: PRD 3.7 step 4 is a data-only export.
  if ! npx convex export --deployment "$DEPLOYMENT" --path "$staged"; then
    rm -rf "$stage"
    # Wording note: this message deliberately does NOT spell the export
    # invocation out, because test_deploy.sh case 9 scans every line
    # carrying that literal for a --deployment flag and an echo is not an
    # invocation.
    echo "REFUSED: the snapshot export failed; no snapshot was written and any existing $snapshot was left untouched." >&2
    exit 4
  fi
  mv -f "$staged" "$snapshot"
  rm -rf "$stage"
  chmod 600 "$snapshot"

  prune_backups "$dir"

  local retained
  retained="$(ls -1 "$dir"/*.zip 2>/dev/null | wc -l | tr -d ' ')"
  echo "snapshot: $snapshot"
  echo "retained: $retained"
  echo "reason: no point-in-time recovery on this plan; Convex's own manual backups keep 7 days and 2 snapshots; a full export carries every message body so it never enters git (review F10)"
}

# ── --mark-restored (round two F7) ──────────────────────────────────────────
# Stamps an UNDECLARED deployment env var, ENGINE_RESTORED_FROM_SNAPSHOT —
# undeclared on purpose: convex.config.ts is not in this package's allowed
# files, and only the CLI (this script) ever reads this one. This is the
# verb WPU13's restore rehearsal calls; nothing in this package calls it.
run_mark_restored() {
  local ts
  ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  npx convex env set ENGINE_RESTORED_FROM_SNAPSHOT "$ts" --deployment "$DEPLOYMENT"
  echo "marked $DEPLOYMENT restored from snapshot at $ts"
}

# ── --release-pause (round two F7) ──────────────────────────────────────────
# A guard, never an operator: it never runs control:resume itself, in any
# mode. Non-empty marker => the seat stays paused until WPU13 passes and a
# human reviews the reconciliation; empty marker => print the exact command
# a human would run, and stop there.
run_release_pause() {
  local marker
  marker="$(npx convex env get ENGINE_RESTORED_FROM_SNAPSHOT --deployment "$DEPLOYMENT" 2>/dev/null || true)"
  marker="$(printf '%s' "$marker" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"
  if [ -n "$marker" ]; then
    echo "until WPU13 passes, a seat restored from a snapshot does not resume sending: PRD 3.7 steps 1 to 6 may run, step 7 may not; the seat stays paused for a human review"
    return 3
  fi
  echo "not marked restored. To resume manually (this script never runs this):"
  echo "  npx convex run control:resume '{...}' --deployment $DEPLOYMENT"
  return 0
}

main() {
  # ── step 1: resolve repo root, cd there. Read NOTHING yet. ────────────────
  ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
  cd "$ROOT"

  # ── step 2: production refusal scan — before any file is SOURCED ─────────
  # For every positional argument: lowercase it, cut at the first `=`, strip
  # every leading `-`. A token that IS `prod`/`production`, or that STARTS
  # WITH `prod`, is refused. This produces no other output.
  for arg in "$@"; do
    local token
    token="$(to_lower "$arg")"      # lowercase
    token="${token%%=*}"            # cut at first =
    while [ "${token#-}" != "$token" ]; do token="${token#-}"; done  # strip leading -
    case "$token" in
      prod|production|prod*) refuse_prod ;;
    esac
  done

  # The deploy key itself must never be echoed — only the prefix before its
  # first `:` is inspected, and only to decide refuse-or-not. Deploy keys
  # come in three shapes — `prod:…`, `preview:…` and
  # `project:<team>:<project>|…` (Convex CLI: `isProjectKey` is
  # `/^project:.*\|/`) — and a PROJECT key resolves to that project's
  # PRODUCTION deployment for `convex deploy` exactly as a literal `prod:`
  # key does, so both prefixes are refused, not only the literal string
  # "prod".
  #
  # Ambient shell env first.
  refuse_if_dangerous_key_value "${CONVEX_DEPLOY_KEY:-}"

  # THEN `.env.local` and `.env` themselves — grepped for a
  # `CONVEX_DEPLOY_KEY` line, never sourced here. This matters even though
  # step 5 (below) only ever sources `.env`: the Convex CLI loads BOTH files
  # itself via its own `dotenv.config({path: '.env.local'})` then
  # `dotenv.config()` regardless of what this script exports, so a
  # dangerous key sitting in either file would otherwise reach every `npx
  # convex` call in step 7b while this guard saw nothing wrong.
  local env_file key_line
  for env_file in "$ROOT/.env.local" "$ROOT/.env"; do
    if [ -f "$env_file" ]; then
      key_line="$(grep -m1 -E '^[[:space:]]*CONVEX_DEPLOY_KEY[[:space:]]*=' "$env_file" || true)"
      if [ -n "$key_line" ]; then
        refuse_if_dangerous_key_value "$(extract_assigned_value "$key_line")"
      fi
    fi
  done

  # ── step 3: whitelist remaining flags ─────────────────────────────────────
  DO_DEPLOY=0
  DO_SMOKE=0
  DO_BACKUP=0
  DO_MARK_RESTORED=0
  DO_RELEASE_PAUSE=0
  for arg in "$@"; do
    case "$arg" in
      --dev) : ;;                 # no-op affirmation; target always comes from .env.local
      --deploy) DO_DEPLOY=1 ;;
      --smoke) DO_SMOKE=1 ;;
      --backup) DO_BACKUP=1 ;;
      --mark-restored) DO_MARK_RESTORED=1 ;;
      --release-pause) DO_RELEASE_PAUSE=1 ;;
      -h|--help)
        cat <<'USAGE'
usage: deploy.sh [--dev] [--deploy] [--smoke] [--backup] [--mark-restored] [--release-pause] [-h|--help]

  --dev             no-op affirmation (target always comes from CONVEX_DEPLOYMENT in .env.local)
  --deploy          push the six declared variables, then push code with `convex dev --once`
  --smoke           after any successful --deploy (or standing alone), run the smoke driver
  --backup          weekly data export, written outside git, 8 snapshots retained (PRD 3.7 step 4)
  --mark-restored   stamp the restore marker on the deployment (WPU13's verb; nothing else calls it)
  --release-pause   guard only: refuses while the restore marker is set, else prints (never runs)
                    the manual resume command
  -h,--help         print this message

With no --deploy, the default is PLAN ONLY: prints the six variable names,
the target deployment and the commands --deploy would run, and makes no
npx call. Never targets production — any --prod-shaped flag is refused
before anything is read (PRD 3.7, review G13).
USAGE
        exit 0
        ;;
      *)
        echo "usage: deploy.sh [--dev] [--deploy] [--smoke] [--backup] [--mark-restored] [--release-pause] [-h|--help]" >&2
        exit 64
        ;;
    esac
  done

  # ── step 4: resolve target deployment from .env.local, without sourcing it
  local ENV_LOCAL="$ROOT/.env.local"
  if [ ! -f "$ENV_LOCAL" ]; then
    echo "missing .env.local" >&2
    exit 1
  fi

  # First line matching ^[[:space:]]*CONVEX_DEPLOYMENT[[:space:]]*=, strip
  # through the first =, strip from the first # to end of line, trim
  # whitespace. The real value in this repo carries both a `dev:` prefix and
  # a trailing comment — `dev:fine-ladybug-452 # team: nairon, project:
  # gtm-hub` — and both must be handled.
  local RAW_LINE
  RAW_LINE="$(grep -m1 -E '^[[:space:]]*CONVEX_DEPLOYMENT[[:space:]]*=' "$ENV_LOCAL" || true)"
  if [ -z "$RAW_LINE" ]; then
    echo "no CONVEX_DEPLOYMENT line found in .env.local" >&2
    exit 1
  fi
  RAW_VALUE="${RAW_LINE#*=}"
  RAW_VALUE="${RAW_VALUE%%#*}"                       # strip trailing comment
  RAW_VALUE="$(echo "$RAW_VALUE" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"  # trim
  if [ -z "$RAW_VALUE" ]; then
    echo "CONVEX_DEPLOYMENT in .env.local is empty" >&2
    exit 1
  fi

  if [ "${RAW_VALUE#*:}" != "$RAW_VALUE" ]; then
    PREFIX="${RAW_VALUE%%:*}"
    DEPLOYMENT="${RAW_VALUE#*:}"
  else
    PREFIX=""
    DEPLOYMENT="$RAW_VALUE"
  fi

  case "$PREFIX" in
    dev|local|"") : ;;
    *) refuse_prod ;;
  esac

  # ── step 5: load .env (secrets) ───────────────────────────────────────────
  if [ ! -f .env ]; then
    echo "missing .env" >&2
    exit 1
  fi
  set -a
  . ./.env
  set +a

  # ── step 6: the six declared variables, PRD §3.7 order ───────────────────
  VARS=(UNIPILE_API_KEY UNIPILE_DSN UNIPILE_WEBHOOK_SECRET ENGINE_FACADE_KEY SLACK_WEBHOOK_URL ATTIO_API_KEY)

  WEBHOOK_URL="https://${DEPLOYMENT}.convex.site/unipile"

  # ── the three standalone subcommands, each exits on its own ───────────────
  if [ "$DO_BACKUP" -eq 1 ]; then
    run_backup
    exit 0
  fi

  if [ "$DO_MARK_RESTORED" -eq 1 ]; then
    run_mark_restored
    exit 0
  fi

  if [ "$DO_RELEASE_PAUSE" -eq 1 ]; then
    set +e
    run_release_pause
    local rc=$?
    set -e
    exit "$rc"
  fi

  # ── step 7a: plan mode (default) ──────────────────────────────────────────
  if [ "$DO_DEPLOY" -eq 0 ]; then
    print_plan
    if [ "$DO_SMOKE" -eq 1 ]; then
      run_smoke
    fi
    exit 0
  fi

  # ── step 7b: --deploy ──────────────────────────────────────────────────────
  local MISSING=()
  for name in "${VARS[@]}"; do
    is_present "$name" || MISSING+=("$name")
  done
  if [ "${#MISSING[@]}" -gt 0 ]; then
    echo "missing required variable(s), before any npx call:" >&2
    for name in "${MISSING[@]}"; do
      echo "  $name" >&2
    done
    exit 1
  fi

  for name in "${VARS[@]}"; do
    npx convex env set "$name" "${!name}" --deployment "$DEPLOYMENT"
  done

  # `--codegen disable` is LOAD-BEARING, not a style choice: `convex dev
  # --once` with codegen enabled regenerates
  # tools/linkedin/convex/_generated/api.d.ts, which is committed to git and
  # is NOT in this package's allowed file list. CONVEX_DEPLOYMENT is pinned
  # into this one call's own environment (the full raw value, `dev:` prefix
  # included — the same reason smoke.py's `resolve_deployment_pin` exists)
  # rather than trusted from the ambient shell, because trusting the
  # ambient shell for exactly this value is the bug this pass fixes.
  CONVEX_DEPLOYMENT="$RAW_VALUE" npx convex dev --once --typecheck enable --codegen disable

  echo "webhook URL to register in the Unipile dashboard:"
  echo "  $WEBHOOK_URL"

  # ── step 7c: --smoke, chained after a successful --deploy ─────────────────
  if [ "$DO_SMOKE" -eq 1 ]; then
    run_smoke
  fi
}

# Only run main() when this file is EXECUTED, not when it is `source`d. A
# test can `source` this file to call `prune_backups` (or any other pure
# helper above) directly, without triggering the repo-root resolution,
# production-refusal scan, or any npx call that main() would otherwise make.
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  main "$@"
fi
