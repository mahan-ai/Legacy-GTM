# tools/ — the GTM toolbox

One self-contained directory per tool: code, docs, deploy scripts, and a
tool-local CLAUDE.md together. Nothing about a tool lives outside its
directory except this inventory row and any context it contributes to
`context/`.

## Inventory

| Tool | What it does | Runs as | Docs |
|---|---|---|---|
| `ingest/` | Scraper CSV → reviewed, deduplicated, enriched Attio records; campaign-queue dispatch to the sending provider selected by `SENDING_PROVIDER` (Smartlead in production from the cutover; Instantly kept for history); webhook event ingress; the go-cutover checklist, evaluated live | CLI on demand + the `gtm-ingest` AWS Lambda | `ingest/docs/ingest-flow.md` |
| `web-uploader/` | Browser UI: upload a lead CSV, watch the run, read the report | Vercel (TanStack Start) | `web-uploader/README.md` |
| `research/` | Evidence packs from Exa, hook drafting and judging via Claude Code prompt files, Attio hook stamping | CLI on demand | `research/CLAUDE.md` |
| `finder/` | ICP account → ranked bench of people with verified work emails; roster, rank, convention, finders, verify, CSV hand-off to ingest | CLI on demand | `finder/CLAUDE.md` |
| `planner/` | Today's demand per lane → picked accounts → filled slices → routed people; routing.json for dispatch, research trigger, sheet write-back | CLI on demand | `planner/CLAUDE.md` |

## Adding a tool

1. Create `tools/<name>/` with the code and a CLAUDE.md (purpose, commands,
   gotchas).
2. Add one row to the inventory above.
3. Stack and hosting conventions are in the root `CLAUDE.md` — TanStack
   Start/shadcn/Convex/Better Auth; microservices on AWS, frontends on Vercel.

For Python tools, `tools/` is a package: run modules as
`python3 -m tools.<name>.<module>`.
