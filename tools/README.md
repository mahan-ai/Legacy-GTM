# Tools

gtm-hub will grow by **adding tools**, not by expanding ingest until it is the
whole company.

A tool is a named piece of GTM plumbing with a boundary: one job, one spec,
dry-run by default, no targeting opinions compiled in.

## Today

| Tool | Code | Spec |
|---|---|---|
| Lead ingest (clean, match, enrich, screen, write, queue) plus dispatch and webhook ingress | [`../ingest/`](../ingest/) | [`../docs/ingest-flow.md`](../docs/ingest-flow.md) |
| Ingest uploader | [`../web/`](../web/) | UI for that tool only |

`ingest/` stays at the repo root because Lambda packaging, `python3 -m ingest…`,
and the Vercel proxy already point there. Do **not** relocate it as a drive-by
while adding the next tool.

## Adding the next tool

1. **Name it** for the job, not the vendor (`contact-find`, `queue-refill`,
   `linkedin-nominate` — not `apify-thing`).
2. **Put code in `tools/<name>/`.** Keep it importable as its own package.
   Do not add the new job as a station inside `ingest/` unless it truly is
   “another CSV column map.”
3. **Write a spec in `docs/`** and link it from [`docs/README.md`](../docs/README.md)
   under **Tools**. Update [`docs/gtm-context.md`](../docs/gtm-context.md) if the
   operating picture changed.
4. **Dry-run by default.** Writes need an explicit `--apply` (or equivalent).
5. **Reuse `ingest/attio.py`** for Attio I/O rather than a second client.
   Same three methods: `merge()`, `append_multiselect()`, `create()`.
6. **No ICP tables in code.** Read Notion at run time, or take decisions as
   arguments from a Hive agent.
7. **One README in the tool folder** with the commands, required secrets, and
   a pointer to the spec.

## Designed, not yet tools

These already have research or specs. They are the backlog of *tools*, not a
backlog of ingest features:

| Job | Starting docs |
|---|---|
| Account finders (F1) | `docs/account-finders.md`, `docs/account-gap-strategy.md` |
| Contact finders (F2) | `docs/contact-finders.md`, `docs/people-sourcing-playbook.md` |
| Prospecting control (ledger, work selector, coverage) | `docs/prospecting-systems.md` |
| Queue refill | `docs/system.md` §9 |
| LinkedIn VIP lane | `docs/system.md` §7, `docs/heyreach-notes.md` |

Finders emit a row; ingest (or a future shared write path) still qualifies,
resolves, and writes. **Only the finder layer multiplies per source.**
