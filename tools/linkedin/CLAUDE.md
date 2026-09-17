# tools/linkedin — Nairon's LinkedIn engine on Unipile (Convex runtime)

Status 2026-09-17: scaffold only. Design: `context/process/12-linkedin-engine-prd.md`
(Convex addendum pending note 08), setup: `context/process/13-linkedin-engine-setup.md`.

## Layout

- Convex functions live here in `convex/` because the repo root `convex.json` sets
  `"functions": "tools/linkedin/convex/"` (repo rule: one directory per tool). Run every
  `npx convex …` command from the repo root, where `package.json` and `convex.json` are.
- `convex/_generated/` is committed (types the code imports).
- Dev deployment: `fine-ladybug-452` (team Nairon, project gtm-hub, US East), recorded in the
  git-ignored `.env.local` as `CONVEX_DEPLOYMENT`, `CONVEX_URL`, `CONVEX_SITE_URL`.
  Production is a separate deployment reached with `CONVEX_DEPLOY_KEY` in `.env`.
- Python side (facade, tests, run reports) arrives with the work packages WPU1–WPU12.

## Rules

- Dry run is the default; no LinkedIn action without the governor's decision record.
- Secrets only in `.env` / `.env.local` and the Convex deployment's environment variables.
- Reports under `runs/`, committed; every run balances under the ledger law (`tools/CLAUDE.md`).
