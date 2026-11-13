# tools/ — the GTM toolbox

One self-contained directory per tool: code, docs, deploy scripts, and a
tool-local CLAUDE.md together. Nothing about a tool lives outside its
directory except this inventory row and any context it contributes to
`context/`.

## Inventory

| Tool | What it does | Runs as | Docs |
|---|---|---|---|
| `ingest/` | Scraper CSV → reviewed, deduplicated, enriched Attio records; campaign-queue dispatch to the sending provider selected by `SENDING_PROVIDER` (Smartlead in production from the cutover; Instantly kept for history). Smartlead-era commands: `campaign_reconcile.py --provider smartlead` (routing + config), `fleet.py` (mailbox pool: connect/warm/bcc/report/oauth-status), `fleet_order.py` (ledgered Cloudflare+InboxKit domain/mailbox ordering, dry-run by default), `events.py` (webhook ingress), `sweep_completed.py` (daily completion sweep, replaces the `campaign_completed` event Smartlead does not send), `cutover.py` (the go checklist, read-only), `deliverability.py` (weekly read-only deliverability collector: DNS/blocklists, warm-up, bounces, campaign health), `dispatch.py` (`prepare`/`execute`, `--max-push N` pilot cap) | CLI on demand + the `gtm-ingest` AWS Lambda | `ingest/CLAUDE.md` (index of `ingest/docs/`) |
| `web-uploader/` | Browser UI: upload a lead CSV, watch the run, read the report | Vercel (TanStack Start) | `web-uploader/README.md` |
| `research/` | Evidence packs from Exa, hook drafting and judging via Claude Code prompt files, Attio hook stamping | CLI on demand | `research/CLAUDE.md` |
| `finder/` | ICP account → ranked bench of people with verified work emails; roster, rank, convention, finders, verify, CSV hand-off to ingest | CLI on demand | `finder/CLAUDE.md` |
| `planner/` | Today's demand per lane → picked accounts → filled slices → routed people; routing.json for dispatch, research trigger, sheet write-back | CLI on demand | `planner/CLAUDE.md` |
| `linkedin/` | Nairon's own LinkedIn outreach engine on Unipile: governor, sequences, detection, Attio mirror. Convex functions under `convex/`, Python facade | Dev Convex deployment `fine-ladybug-452` (US East; `npx convex dev --once`, never `npx convex deploy`), pushed and inspected via `tools/linkedin/deploy/deploy.sh`; offline TypeScript test suite (vitest + convex-test) alongside it | `linkedin/CLAUDE.md` |
| `health/` | Dashboard tabs in the Outreach Planner sheet, built only from sheet data: `sheet_tabs.py prospecting` (re)builds the Prospecting tab (six cards, live formulas over the hidden Daily tab that `batch_log.py sync` writes), dry-run by default | CLI on demand (laptop or box; needs `~/bin/gsheets batch`) | `health/CLAUDE.md` |
| `riverwell/` | Riverwell outreach (named Northwell until 11 Nov 2026): Grok Bot's `find-emails`, `send` (approved sheet rows -> Smartlead `riverwell/` campaigns + LinkedIn engine orders, no Attio), `status` (replies on both channels), `stop` (a reply on one channel stops the other) and `reply` (an approved email answer in the same thread). Sellers at volume (2026-11-13): `sellers` (`build` a batch from Mahan's 5 project tabs, `check` it with checker agents, `sample` for Mahan, `send`), `sellers_setup` (Smartlead seller campaigns and their read-back), `redirects` (sending domains forward to riverwelldata.com) | CLI, run by Grok Bot | `riverwell/CLAUDE.md` |

## Adding a tool

1. Create `tools/<name>/` with the code and a CLAUDE.md (purpose, commands,
   gotchas).
2. Add one row to the inventory above.
3. Stack and hosting conventions are in the root `CLAUDE.md` — TanStack
   Start/shadcn/Convex/Better Auth; microservices on AWS, frontends on Vercel.

For Python tools, `tools/` is a package: run modules as
`python3 -m tools.<name>.<module>`.
