---
name: Outreach crew ops
saved_in_grok_as: /home/box/agent-data/workflows/outreach-crew-ops/SKILL.md
loaded_by: Head of Sellers, Head of Buyer Relations
read_from_grok: 2026-12-03
---
# Outreach crew ops

A skill written for the bots. Copied word for word from the bots' shared computer, except that a Google Sheet id is removed. Change it there, then paste the new text here.

`````markdown
---
name: Outreach crew ops
description: >-
  use this when running or briefing an outreach crew split by angle: podcast,
  mentorship, and sales personas
---
# Outreach crew ops

Angle-based crew. One bot per motion. The strategist assigns work; bots do not start campaigns on their own.

## Bots
- **Podcast:** find shows, qualify host/audience fit, draft a guest pitch or booking note from a real episode or theme.
- **Mentorship:** find the person, state why them, draft a specific low-ask request.
- **Sales:** three persona tracks inside one ICP. Different pain, proof, and ask per persona. Never blend pitches.

## Flow
1. Lock offer, ICP, and the three sales personas before any list work.
2. Strategist assigns a lane (podcast / mentorship / sales persona).
3. That bot returns a shortlist plus drafts for approved names only.
4. Human confirms before anything is sent.
5. After a confirmed send, log the count on the Outreach daily tracker (any crew bot can write; counts are leads actually sent, not researched).

## Tracker
- File: `Outreach daily tracker` id `[sheet id removed]`
- Tabs: `Aug 2026` … `Dec 2026`. Rows: Podcast / Mentorship / Sales / Total. Days are columns. Total row is formulas; never overwrite those cells.
- Write as `crm@` via [Google Sheets as crm@](sand-workflow:google-sheets-as-crm). Helper:

```
gsheets log-send <podcast|mentorship|sales> <YYYY-MM-DD> <count>
gsheets log-send sales 2026-08-31 6 --replace
```

Default is add-to-existing. Use `--replace` to set the day's number.

## Rules
- Never invent an ICP, a personal fact, listenership, or a send.
- Never blast. Personalize or skip.
- One angle per bot. Do not have the sales bot write podcast pitches.
- Replies and hot leads go to the human the same day.
- Nothing sends without explicit human confirmation.
`````
