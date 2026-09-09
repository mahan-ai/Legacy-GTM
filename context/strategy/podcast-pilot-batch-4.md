# Podcast pilot — batch 4: the end-to-end test (2026-09-08)

Status: **LIVE** — 10 L4 owners/leaders dispatched into `PM/2026-09/podcast-invite`
with the rebuilt pipeline: pre-flight ran inside execute (campaign checks all
green, 10 leads checked, 0 failures, 2 size-unknown flags), 10 routed, 10
pushed, first names correct at creation, `target_level` L4 stamped by ingest.

Hooks: `data-hook-drafts-batch-4.json` (angle + topic per person). Luka
validated in Attio, then "go".

## Timings (the new fast path, measured on this batch)

| Step | Wall time |
|---|---|
| Ingest `--apply`, 10 rows | 113 s |
| Dispatch prepare | 94 s |
| Dispatch execute, incl. pre-flight + Instantly membership check | 116 s |

Batch 3's execute alone was ~10 min and needed a detached run; the whole
Attio-to-Instantly leg now fits in one foreground command.

## Process notes

- Pool: 44 gate-passing L4s remained at the 424 third-party accounts after
  batches 2-3 and after excluding the advisor lane's leads (cross-lane).
- 15 researched, 13 podcast-tier, 2 honest mentorship-tier (no public
  artifact), 3 podcast-tier cut as weakest.
- The workflow's judge agent hit the account session limit; batch judging
  (angle diversity, openers, company names, topic, voice) was done by the main
  session against `outreach-hooks`.
- No post-push first-name patching needed: `write.py` now creates people with
  name components (PATCH semantics documented in the ingest CLAUDE.md).
