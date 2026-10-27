# Channel split — email and LinkedIn in parallel, the 50/50 note test, batch size split

Covers how `fill.py`/`allocate.py` pick and split people across email and
LinkedIn at once, the LinkedIn note/no-note test, and the 51-250/11-50 batch
size split. Moved verbatim from `tools/planner/CLAUDE.md` on 2026-10-10; the
rules an agent needs every turn stay in that file.

**2026-10-08, email and LinkedIn in parallel, on different people** (Luka;
memory `email-linkedin-parallel-channels`, go-live plan items 6-11).
`fill.py` (`_choose_per_level`) and `allocate.py`; tests
`test_channels.py`. The load-bearing facts:

- **The split.** The month tab's `LinkedIn total` remaining (P - E) is the
  day's LinkedIn number; no ramp logic. Inside each account (batch order)
  and level, LinkedIn goes first: the best LinkedIn-capable people take
  the level's slots on LinkedIn until the remaining is used, then the
  rest are taken for email exactly as before. One person per level per
  account holds across both channels; LinkedIn takes at most
  `LINKEDIN_ACCOUNT_CAP` (2) an account. Each chosen person is allocated
  over their own channel's rows only, so Share % splits each channel on
  its own. LinkedIn order is title priority, persona, record id (the
  email-on-file tie-break is an email cost). A LinkedIn pick allotted to
  a Planning LinkedIn row is held and still uses that day's slot.
- **LinkedIn-capable** = L4/L3 persona, a `linkedin` URL, a Live/Planning
  LinkedIn row that fits (`row_matches`), and an unexpired `strong`
  `linkedin_presence` person fact from `--facts`. `weak` goes to email;
  `left` stops `fill:left_company` on both channels.
- **L4/L3 only, a hard guard** (`models.LINKEDIN_LEVELS`). `allocate.
  _channel_matches` never matches an L2/L1 to a LinkedIn row whatever its
  `target_level` says; an L2/L1 whose only rows are LinkedIn rows stops
  `fill:linkedin_level`; a LinkedIn pick below L3 stops
  `route:linkedin_level`; the report lists every such row under
  `campaign_rows_linkedin_level`. A `Fallback` to the other channel ends
  the chain (`campaign_rows_bad_fallback`).
- **A failed email lookup closes email only.** `fill:lookup_failed` now
  stops a person only when LinkedIn does not take them (same detail).
- **...and such a person is account supply while LinkedIn is on**
  (2026-10-08). `accounts.linkedin_on(rows, remaining)`: a Live or
  Planning LinkedIn row on the tab AND the `LinkedIn total` remaining
  above 0. Then `fill.bank_candidates(linkedin=True)` keeps an L4/L3 with
  a LinkedIn URL whose only stop is `fill:lookup_failed`
  (`fill.linkedin_supply`), so an account whose remaining people only
  LinkedIn can take is Available (the `incoming_emailable` rescue in
  `accounts._assess`), not Exhausted, and reaches a batch; fill then
  lists them in presence-needed. No presence check at picking (presence
  is the second pass). Off, the email-only bank byte for byte;
  `account_state.py` is unchanged (it stays email-only and standalone).
  Tests `test_channels.py`: `test_linkedin_on`,
  `test_lookup_failed_is_supply_only_for_linkedin`,
  `test_plan_passes_linkedin_on`.
- **Presence is a two-pass, like listing facts.** Every plan writes
  `<date>-<label>-presence-needed.json`: the people a LinkedIn row fits
  with no unexpired verdict, in LinkedIn order, capped at 3 x the
  LinkedIn remaining less the `strong` verdicts in hand (flag
  `fill:presence_needed`). `python3 -m tools.finder presence --needed
  <it> --label L` reads them through Apify and writes
  `tools/finder/runs/<date>-<label>-presence-facts.json`; the next plan
  takes it with `--facts`. No verdict = not on LinkedIn today (email if
  they can; `fill:linkedin_presence` when only LinkedIn rows fit).
- **Exclusivity is the old rules, now pinned** (`test_one_channel_at_a_time`):
  an active LinkedIn enrollment stops `fill:in_sequence`; any touch inside
  90 days, either channel, stops `fill:contacted_recently`.
- **Artifacts.** Picks carry `channel`, LinkedIn picks `needs_contact:
  false` and `linkedin_presence` (+ `_expires`); routing.json's
  `person_channel` / `channels` / `person_campaign` carry them to
  dispatch (WPL2, unchanged); `contact.json` and `reverify` never list
  them; research.json entries carry `channel` and `linkedin`, and
  `python3 -m tools.planner hookable <research.json> --out PATH` keeps
  entries with an email OR on LinkedIn (the batch workflow's hook input).
  Report: `picks_by_channel`, `routed_by_channel`, `presence_needed`,
  `allocation.channel_split`; the CLI prints `picks by channel:` and
  `presence-needed:`; the Slack summary prints `Picks by channel:` and
  computes each row's "% of level" within its channel; `batch_index`
  rows carry `picks.by_channel`.
- **LinkedIn total 0 = the email plan, byte for byte** (routing, contact,
  research, refill, facts-needed and every fill stop identical on the
  fixtures; the plan doc only gains `presence_needed_path` and
  `allocation.channel_split`).
- **The batch workflow** is `context/process/workflows/batch/batch-to-review-v5.js`
  (v3/v4 were session scratchpad copies). It runs the presence read after
  the p2 plan, feeds its facts to every later plan, and filters hooks with
  `python3 -m tools.planner hookable`. How to run a round:
  `context/process/batch-runbook.md`.

**2026-10-08, The 50/50 note test** (Luka: a 50/50 test of connection
requests with a note vs without). Tests: `test_channels.py`'s
`test_note_test_*`. The load-bearing facts:

- **Two rows per lane per sender, never a variant.** The Campaigns tab
  carries 12 LinkedIn rows, `li/<sales|podcast|mentorship>/L4/<luka|mahan>/
  <no-note|note>`, one per approved copy section
  (`context/strategy/linkedin-copy-2026-10.md`). One row per sender because
  one engine campaign binds one seat. A request-step variant inside one
  campaign cannot carry the test: `copy_doc` refuses a variant on a blank
  request and a variant whose tokens differ from variant 1's.
- **Every row:** Status Planning (until Luka flips it), channel LinkedIn,
  Approach and copy-angle = the lane, Department `Leasing, Operations`,
  target_level `L4,L3`, persona `C-suite, Head of leasing, Head of
  operations`, required vars `first_name, outreach_hook`, `seat`
  `luka-main` / `mahan-main` (description only), `LinkedIn id` blank until
  the engine campaigns exist (id convention `li-sales-l4-luka-no-note`).
- **Share %:** sales 9, podcast 8, mentorship 8 on every row, so 100 over
  the LinkedIn rows and the note and no-note rows of a lane and sender
  always equal. Lane weights are a proposal for Luka.
- **How even it is.** Within one persona group and one plan, note and
  no-note are exactly equal on an even count. An odd count leaves one over,
  and it goes to the row that sorts first: no-note, then luka, then sales
  (ties go to the lower sheet row; `sort_tab` orders by name). Below 12
  people of one persona in a plan, rows also fill in tab order, so sales
  comes first and mentorship last (10 C-suite: sales 4, podcast 4,
  mentorship 2; luka 6, mahan 4). Nothing rotates between days.
- **One person, one request.** Each pick gets one row (C3) and dispatch is
  pinned to its one campaign (`person_campaign`). The engine refuses a
  second order for the same person on any seat (`sequence:duplicate_profile`).
  Both variants of a lane are one use case (`dispatch.use_case_token` gives
  the lane), so a person who got either variant never gets the other later
  (`fill:exhausted_use_cases` once all three lanes are used).

**2026-10-08, every batch is half 51-250, half 11-50** (Luka: "i cant burn
through 51-250 in the next few weeks only. need the 11-50 to test copy
on"). `pick_accounts` ranks exactly as before, then each size band takes
its best-ranked accounts up to its target (`accounts.size_targets`): 51-250
gets floor(n x share / 100), 11-50 the rest, so 25 = 12 + 13 (the odd one
always to 11-50, the band being spent; no state carried between batches).
The share is the Rules tab's `51-250 share of each batch` (0-100, `%`
optional; default 50 while the row is missing, as it is today). A band
with too few eligible accounts is filled from the other, best-ranked
first, and each fill-in flags `accounts:size_band_short` (detail `51-250
short (5 of 12); filled from 11-50`). The picked keep rank order, never
size-first; `accounts:over_batch`'s detail is the account's size.
**2026-10-21, the band is `accounts.size_band`** (Rule 10, vendor headcount
is ~3x wrong for PM firms and the September mapping size-checked every In
ICP account): 51-250 is the big band; 11-50, 1-10 and blank are the 11-50
side for an In ICP account; In ICP at 251-1K or above, and an unverified
account not sized 11-50/51-250, stop `accounts:out_of_size`. A pick's
`employee_range` is that band, so routing matches an In ICP 1-10 account
to an 11-250 row. The plan
doc and run report carry `size_split` (`targets`, `picked` per size,
`short`, `share_51_250`, `share_source`) and the CLI prints `accounts by
size: ...`. `--cohort` keeps its exact list (`targets: null`), so in the
daily loop the split happens at p1 (`--accounts 25`) and every
cohort-pinned step after it inherits it; `batch_index`'s `account_sizes`
already shows the split.
