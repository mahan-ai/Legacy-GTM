#!/usr/bin/env bash
#
# Deploy tooling for the LinkedIn engine's Convex app (WPU11a U1; PRD §3.7,
# review G13). Runs from anywhere — it resolves the repo root itself,
# because every `npx` command below must run where `package.json` and
# `convex.json` (which points `functions` at `tools/linkedin/convex/`) live.
#
#   ./tools/linkedin/deploy/deploy.sh              # plan only, no npx call
#   ./tools/linkedin/deploy/deploy.sh --deploy      # push env vars, deploy
#   ./tools/linkedin/deploy/deploy.sh --dev --smoke # --dev is a no-op affirmation;
#                                                    # the target always comes from .env.local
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

# ── step 1: resolve repo root, cd there. Read NOTHING yet. ──────────────────
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"

# ── step 2: production refusal scan — before any file is SOURCED ───────────
# For every positional argument: lowercase it, cut at the first `=`, strip
# every leading `-`. A token that IS `prod`/`production`, or that STARTS
# WITH `prod`, is refused. This produces no other output.
refuse_prod() {
  echo "REFUSED: this script never targets production. The production deploy key never enters this repo's tooling (PRD 3.7, review G13)." >&2
  exit 2
}

for arg in "$@"; do
  token="${arg,,}"          # lowercase
  token="${token%%=*}"      # cut at first =
  while [ "${token#-}" != "$token" ]; do token="${token#-}"; done  # strip leading -
  case "$token" in
    prod|production|prod*) refuse_prod ;;
  esac
done

# The deploy key itself must never be echoed — only the prefix before its
# first `:` is inspected, and only to decide refuse-or-not. Deploy keys come
# in three shapes — `prod:…`, `preview:…` and `project:<team>:<project>|…`
# (Convex CLI: `isProjectKey` is `/^project:.*\|/`) — and a PROJECT key
# resolves to that project's PRODUCTION deployment for `convex deploy`
# exactly as a literal `prod:` key does, so both prefixes are refused, not
# only the literal string "prod".
refuse_if_dangerous_key_value() {
  local val="$1"
  [ -z "$val" ] && return 0
  local prefix="${val%%:*}"
  prefix="${prefix,,}"
  case "$prefix" in
    prod|production|project) refuse_prod ;;
  esac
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

# Ambient shell env first.
refuse_if_dangerous_key_value "${CONVEX_DEPLOY_KEY:-}"

# THEN `.env.local` and `.env` themselves — grepped for a `CONVEX_DEPLOY_KEY`
# line, never sourced here. This matters even though step 5 (below) only
# ever sources `.env`: the Convex CLI loads BOTH files itself via its own
# `dotenv.config({path: '.env.local'})` then `dotenv.config()` regardless of
# what this script exports, so a dangerous key sitting in either file would
# otherwise reach every `npx convex` call in step 7b while this guard saw
# nothing wrong.
for env_file in "$ROOT/.env.local" "$ROOT/.env"; do
  if [ -f "$env_file" ]; then
    key_line="$(grep -m1 -E '^[[:space:]]*CONVEX_DEPLOY_KEY[[:space:]]*=' "$env_file" || true)"
    if [ -n "$key_line" ]; then
      refuse_if_dangerous_key_value "$(extract_assigned_value "$key_line")"
    fi
  fi
done

# ── step 3: whitelist remaining flags ───────────────────────────────────────
DO_DEPLOY=0
DO_SMOKE=0
for arg in "$@"; do
  case "$arg" in
    --dev) : ;;                 # no-op affirmation; target always comes from .env.local
    --deploy) DO_DEPLOY=1 ;;
    --smoke) DO_SMOKE=1 ;;
    -h|--help)
      cat <<'USAGE'
usage: deploy.sh [--dev] [--deploy] [--smoke] [-h|--help]

  --dev      no-op affirmation (target always comes from CONVEX_DEPLOYMENT in .env.local)
  --deploy   push the six declared variables and run `npx convex deploy`
  --smoke    after any successful --deploy (or standing alone), run the smoke driver
  -h,--help  print this message

With no --deploy, the default is PLAN ONLY: prints the six variable names,
the target deployment and the commands --deploy would run, and makes no
npx call. Never targets production — any --prod-shaped flag is refused
before anything is read (PRD 3.7, review G13).
USAGE
      exit 0
      ;;
    *)
      echo "usage: deploy.sh [--dev] [--deploy] [--smoke] [-h|--help]" >&2
      exit 64
      ;;
  esac
done

# ── step 4: resolve target deployment from .env.local, without sourcing it ─
ENV_LOCAL="$ROOT/.env.local"
if [ ! -f "$ENV_LOCAL" ]; then
  echo "missing .env.local" >&2
  exit 1
fi

# First line matching ^[[:space:]]*CONVEX_DEPLOYMENT[[:space:]]*=, strip
# through the first =, strip from the first # to end of line, trim
# whitespace. The real value in this repo carries both a `dev:` prefix and
# a trailing comment — `dev:fine-ladybug-452 # team: nairon, project:
# gtm-hub` — and both must be handled.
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

# ── step 5: load .env (secrets) ─────────────────────────────────────────────
if [ ! -f .env ]; then
  echo "missing .env" >&2
  exit 1
fi
set -a
. ./.env
set +a

# ── step 6: the six declared variables, PRD §3.7 order ─────────────────────
VARS=(UNIPILE_API_KEY UNIPILE_DSN UNIPILE_WEBHOOK_SECRET ENGINE_FACADE_KEY SLACK_WEBHOOK_URL ATTIO_API_KEY)

is_present() {
  # `[ -n "${!NAME:-}" ]` as a function, since NAME is dynamic.
  local name="$1"
  [ -n "${!name:-}" ]
}

WEBHOOK_URL="https://${DEPLOYMENT}.convex.site/unipile"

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
    echo "  npx convex env set $name <value from .env, not shown>"
  done
  echo "  npx convex deploy"
  echo "webhook URL to register in the Unipile dashboard after a successful deploy:"
  echo "  $WEBHOOK_URL"
  echo "plan only: nothing was pushed and nothing was deployed."
}

run_smoke() {
  exec python3 "$ROOT/tools/linkedin/deploy/smoke.py" --run --deployment "$DEPLOYMENT"
}

# ── step 7a: plan mode (default) ────────────────────────────────────────────
if [ "$DO_DEPLOY" -eq 0 ]; then
  print_plan
  if [ "$DO_SMOKE" -eq 1 ]; then
    run_smoke
  fi
  exit 0
fi

# ── step 7b: --deploy ────────────────────────────────────────────────────────
MISSING=()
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
  npx convex env set "$name" "${!name}"
done

npx convex deploy

echo "webhook URL to register in the Unipile dashboard:"
echo "  $WEBHOOK_URL"

# ── step 7c: --smoke, chained after a successful --deploy ──────────────────
if [ "$DO_SMOKE" -eq 1 ]; then
  run_smoke
fi
