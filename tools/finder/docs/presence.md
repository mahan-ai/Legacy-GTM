# tools/finder — presence command

Covers: the `presence` subcommand — Apify field names, pricing, the
"still at the account" evidence rules, and the open Attio-field proposal
for caching the verdict.
Moved verbatim from tools/finder/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

---

## `presence` — is this person worth a LinkedIn invite? (2026-10-08)

**Why.** Email and LinkedIn run in parallel on different people (Luka,
2026-10-08), and LinkedIn is only for someone who is there to read it:
still at the account AND (500+ connections OR posted/commented in the last
90 days). `presence.py` turns that into a verdict per person, which the
planner reads as a person fact (`--facts`, name `linkedin_presence`):
`strong` may go to LinkedIn, `weak` goes to email, `left` stops on both
channels (`fill:left_company`).

```bash
python3 -m tools.finder presence --needed tools/planner/runs/<D>-<label>-presence-needed.json --label L [--cap-usd 0.25]
python3 -m tools.finder presence --needed tools/finder/fixtures/presence/needed.json --label fx \
    --fixtures tools/finder/fixtures/presence --today 2026-10-08                  # zero-network
python3 -m tools.finder.test_presence
```

- **Input** is the planner's presence-needed file: the LinkedIn candidates
  it is about to pick with no verdict, capped at 3x the day's LinkedIn
  remaining. **Output** `runs/<date>-<label>-presence-facts.json` (R1
  shape, scope `person`, `expires_at` = read date + 30 days) and the run
  report `runs/<date>-<label>-presence.json`. One label, one run.
- **Reads go through Apify, never our Unipile seats** (a seat read is a
  profile view the prospect sees and spends the seat's view budget).
  `harvestapi~linkedin-profile-scraper` once per person ($0.004:
  `connectionsCount`, `currentPosition`; URN URLs go as `profileIds`).
  Only people still there with under 500 connections also get
  `harvestapi~linkedin-profile-posts` (newest post since 90 days ago,
  reposts included) and then, if no post,
  `harvestapi~linkedin-profile-comments` (newest comment); both pay per
  item returned ($0.002). Field names confirmed by a 3-profile live read
  on 2026-10-08 ($0.008, `config.py` notes them).
- **Still at the account** = any current position whose company page
  (slug or universal name), name (`rank._company_key`), or name prefix
  (6+ characters) matches the account: one piece of evidence is enough,
  because a false `left` also stops the person's email. "Current" is
  `currentPosition`, else the `experience` entries with no end date (the
  scraper leaves `currentPosition: []` when the role has no dates: 8 of 20
  live profiles, 2026-10-09). No current position, or no profile returned
  = `weak` (flags `presence:no_current_position` /
  `presence:profile_missing`). The scraper answers an id it cannot read
  with an error item (`status` 400, `error`, `free: true`, no profile
  fields): that is the profile missing, never "no current position", and
  is not charged. When the stored member id is all lowercase
  (`/in/acwaa...`) the flag is `presence:bad_linkedin_id`: the id is
  case-sensitive and needs its original case back in Attio. URLs go to
  the actor exactly as stored.
- **Only the verdict is stored** (PRD 12 §9.6): counts and dates decide,
  then are dropped; the reason is words ("connections 500+").
- **The 30-day cache** is the facts files themselves: every unexpired
  verdict in `runs/*-presence-facts.json` is copied into the new file
  (`presence:cached`, no spend). Stops (no verdict, listed again next
  plan): `presence:bad_input`, `presence:duplicate`, `presence:no_url`,
  `presence:budget_exceeded`, `presence:actor_failed`.
- **Open: the Attio field.** Luka asked for the verdict cached on the
  person. No existing field fits: `linkedin_connections` (number, unused)
  holds a count, not a verdict (and PRD §9.6 says not to store counts),
  and cannot say `left` or "active". Proposed, NOT created: a people
  select `linkedin_presence` (strong / weak / left), to be written by a
  `presence --apply` (not built), its value's `active_from` the check date (the
  `email_verification` convention), re-read after 30 days. Note
  decisions.md 2026-10-05 says "exactly two new people fields, ever"
  (about Smartlead variables); Luka decides. Until then the facts files
  are the cache.

