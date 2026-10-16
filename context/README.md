# context/ — the GTM brain

Read this directory and you know how Nairon runs go-to-market. It is the
context layer agents load before doing any GTM work; if a fact about how our
GTM operates isn't derivable from the tools' code, it belongs here.

## Reading order after a gap

1. `history/status.md` — verified current state: what's live, what's not, what to do next
2. `system.md` — the whole machine end to end: the four-system split (Attio
   facts / Notion decisions / Hive judgement / this repo's plumbing) and the
   seven invariants
3. `history/timeline.md` — the complete chronological record, every measured number

## Shelves

| Shelf | What's on it |
|---|---|
| `system.md` + `flowcharts.html` | Architecture. The HTML is the zoomable 11-tab diagram viewer — design is verified there before code gets written |
| `process/` + `process-map.md` | The outbound loop as a numbered folder: README overview, then 01 CRM schema, 02 find people, 03 ingest people, 04 decision layer, 05 personalize, each with current vs designed state and measured numbers. `process-map.md` is the one-page map of the same loop. **To run batches: `process/batch-runbook.md`** · batch speed, vendor limits and every off switch: `process/18-batch-speedup.md` |
| `strategy/` | How we choose what to go after: the account-gap plan, the people-sourcing playbook, the 29 target roles. `strategy/luka-updates.md` is Luka's running update and future-wishes log (direction, not approved work) |
| `research/` | Evidence-tagged research: account & contact vendor landscapes, bake-off results, TAM work, PM-industry benchmarks. `research/data/` holds the measured CSVs the docs cite |
| `history/` | The record: timeline, status, build log (what each bug cost to learn), and the session logs — `session-log-2026-09.md` is the most recent. `history/deliverability/` holds the weekly deliverability reports (skill `deliverability-report`). `history/batch-index.jsonl` is one clean summary row per outbound batch (`tools/planner/batch_index.py`), the starting point for cross-batch analysis instead of each batch's ~100 loose run files |
| `intel/` | Raw market intel for the current niche — call and podcast transcripts (`intel/pm/` = property management) |
| `notion-conventions.md` | How every hub page in the Nairon Notion KB is structured |

## Rules

- Docs here tag claims **VERIFIED** vs **CLAIMED** and separate what was
  *measured* from what was *estimated* — keep that discipline when adding.
- When the niche changes, `intel/` for the old niche gets deleted, not hoarded
  (the Solar-era transcripts already went; content lives on in Notion).
- Tool-specific specs do **not** live here — they live with the tool in
  `tools/<name>/docs/`.
