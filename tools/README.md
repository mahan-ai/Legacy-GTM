# Tools

One directory per tool. Ingest is the first. The next one is a sibling, not a
new file inside ingest.

```
tools/
  ingest/          CSV → Attio → campaign queue; dispatch; webhooks
  <next-tool>/     you add this
```

A tool is named for the job, has a README, is dry-run by default, and holds
no targeting opinions.

## ingest

| | |
|---|---|
| Code | [`tools/ingest/`](ingest/) |
| UI | [`ingest/web/`](ingest/web/) |
| Deploy | [`ingest/deploy/`](ingest/deploy/) |
| Spec | [`../knowledge/outreach/ingest.md`](../knowledge/outreach/ingest.md) |

```bash
python3 -m tools.ingest.run inspect leads.csv
python3 -m tools.ingest.run run leads.csv              # dry run
python3 -m tools.ingest.run run leads.csv --apply
python3 -m tools.ingest.dispatch prepare
python3 -m tools.ingest.test_ingest
```

Lambda still imports the package as `ingest` (the zip flattens these modules).
Locally the canonical command is `python3 -m tools.ingest…` from the repo root.

Attio I/O for **every** tool goes through `tools/ingest/attio.py` until a
shared client earns its own package: `merge()`, `append_multiselect()`,
`create()`. Never `PUT /records?matching_attribute=`.

## Adding the next tool

1. `tools/<name>/` with a README (commands, secrets, pointer to spec).
2. Spec under `knowledge/` — outreach, sourcing, or a new folder — and a
   link from `knowledge/README.md`.
3. Update `knowledge/context.md` if the operating picture changed.
4. Dry-run by default. Writes need `--apply`.
5. No ICP tables in code. Read Notion at run time, or take decisions as
   arguments from Hive.

## Designed, not yet directories

| Job | Start here |
|---|---|
| Account finders (F1) | `knowledge/sourcing/account-finders.md` |
| Contact finders (F2) | `knowledge/sourcing/contact-finders.md` |
| Prospecting control | `knowledge/sourcing/prospecting.md` |
| Queue refill | `knowledge/systems.md` §9 |
| LinkedIn VIP lane | `knowledge/systems.md` §7 |

Finders emit a row. Qualify / resolve / write stay shared. **Only the finder
layer multiplies per source.**
