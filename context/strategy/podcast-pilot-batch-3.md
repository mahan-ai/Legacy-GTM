# Podcast pilot — batch 3: 10 L4 owners (dispatched 2026-09-07)

Status: **LIVE** — 10 leads pushed into `PM/2026-09/podcast-invite`
(`67ddb0cb-0c08-4829-a05d-6a653f47fe83`), enrollment rows in Attio, hooks
riding as `{{outreach_hook}}`, first names fixed post-push (ingest still
writes full names into `first_name`; see ingest backlog).

Hooks: `data-hook-drafts-batch-3.json` (final text, angle, topic per
person). Copy: the "Podcast Campaign Copy" Google Doc is the source of truth
for bodies and follow-ups (grammar-fixed, theme-bridged, 2026-09-07).

## What this batch taught (all encoded in the `outreach-hooks` skill)

1. **Angle diversity** — vary the discovery path, not the verb; assign one
   angle per person from the catalog before writing.
2. **Frame** — never name their company; topics, places, projects,
   publications only. "I studied you" is low frame.
3. **Generalize** — the specific surfaces them; the invite is the theme the
   story is an example of ("building a business out of a downturn", not
   "$5 a month a house").
4. **Coherence** — hooks invite a theme, bodies must bridge to the AI show;
   grammar (apostrophes) matters; check hook × body × follow-ups every batch.

## Pipeline notes

- 2 of the original 10 picks rejected by research for stale titles (a "CEO"
  who was an individual contributor there; a CEO who handed over in 2018).
  Replaced from the gate-passing pool.
- `target_level` stamped L4 on all ten automatically by ingest.
- `dispatch execute` takes ~10 min of reads before pushing; run detached.
