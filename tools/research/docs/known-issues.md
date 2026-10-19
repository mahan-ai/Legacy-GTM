# tools/research — known issues and incident write-ups

Covers: the 16 "things that will bite you again" war stories (cost
recompute double-counting, the 81KB batch drop, the judge lane-aware invite
fix, the identity-field cross-unit mismatch, the Exa adaptive-downshift
ratchet, and the rest), plus the open Advisor-vs-Mentorship decision.
Moved verbatim from tools/research/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

---

## Things that will bite you again

- **`__main__.py` used to overwrite discover's own exact cost accounting
  with a flat estimate, right after computing it** (2026-09-15 cost-cut
  work). `discover()` sums `state['cost']['exa_searches']`/`exa_usd` (and
  now `exa_usd_by_person`) call-by-call as it goes, using Exa's own
  `costDollars.total` when the response carries it and the flat
  `_COST_PER_SEARCH` estimate only when it doesn't — but `cmd_prepare` then
  ran `state['cost']['exa_usd'] = round(exa.searches * 0.005, 4)` right
  after `discover()` returned, silently discarding the real number. That
  line is gone now. If a future "simplify the cost line" pass reintroduces
  a recompute-from-a-flat-rate step anywhere after `discover()` runs, it
  will reproduce exactly this bug — the visible symptom is a report.json
  whose `cost.exa_usd` is suspiciously round and never varies with which
  hits Exa actually returned.

- **The per-person search cap (`--max-searches-per-person`, default 4) and
  the two-shapes-of-strong-evidence early-stop rule are independent and
  both apply every call**, not just under the CLI's default. `discover()`
  itself defaults to 4 (not "unlimited"), so a test or script that wants to
  prove all six query shapes can land in one pack has to pass
  `max_searches_per_person=6` explicitly (see `test_spine.py`'s "plan
  DIS-1" fixture) — the old assumption that `discover()` always tries every
  shape no longer holds without that override.

- **This tool never holds a model API key.** Identify/write/judge only
  prepare prompts and ingest responses; the model work happens inside
  Claude Code subagents (see above). Wiring in an OpenRouter or Anthropic
  key here to "simplify" the loop is exactly the constraint Luka set this
  package up to avoid.

- **`intake.parse_source` deliberately drops `hook`, `angle`, `topic` and
  `evidence` from a `hook_snapshot` source.** Those four fields are the
  acceptance answer key (`data-hook-drafts-batch-4.json`'s whole reason for
  existing). Reading them back in at intake would let the pipeline see the
  approved hooks before it writes its own, which invalidates every
  acceptance run against that file forever, not just the one that leaked.

- **Hooks are stored lowercase-first** (`stamp.lowercase_first`) because the
  live template is `{{first_name}}, {{outreach_hook}}` (`{{firstName}},
  {{outreach_hook}}` on the old Instantly copy). Corrected 2026-09-16: the
  variable name changed with the Smartlead migration
  (`tools.ingest.copy_doc.VAR_RENAMES`), but the reason is unchanged, a
  capitalised hook reads as a second sentence, not a continuation.
  Sales-tier hooks (LinkedIn sales picks) are the exception since
  2026-10-19: they sit alone after `{{first_name}},\n\n`, so
  `stamp.stored_hook` capitalises their first character instead.

- **`hook_status`'s options are lowercase** (`none` / `draft` / `approved` /
  `rejected`) **while `outreach_track`'s options are title case** (`Podcast`,
  `Mentorship`, ...). `stamp_values` hardcodes both cases exactly as the
  Attio schema defines them (`01-crm-schema.md`); do not "normalize" one to
  match the other.

- **Attio schema writes are create-only — there is no un-create**
  (`tools/ingest/schema.py`, `tools/ingest/CLAUDE.md`). This package never
  touches schema itself, but it writes to the same `people` object those
  rules govern: a wrong `outreach_track` value written here needs a human to
  fix in the Attio UI, not a script to undo.

- **This tool's run reports live at
  `tools/research/runs/<date>-<label>-<cmd>.json` while a run's own working
  directory is `tools/research/runs/<run_id>/`.** These coexist by design —
  one is the ledger's accounting for a single command invocation
  (`report.write_report`'s naming), the other is `state.py`'s `RunDir` (packs,
  prompts, responses, `state.json`, and this unit's `acceptance.md`). A
  `--label batch-4` run's *report* file and its *run directory* are two
  different paths that happen to share a label; don't assume one contains
  the other.

- **Open issue for Luka — "Advisor" vs "Mentorship"** (`01-crm-schema.md`):
  `outreach_track`'s live Attio options include both "Mentorship" and
  "Advisor" for what may be the same lane; `tools/ingest/schema.py`'s
  `OUTREACH_TRACK_TO_APPROACH` map deliberately leaves "Advisor" unmapped
  rather than guess. `stamp.TRACK_BY_TIER` in this package writes
  `'Mentorship'` and **never** `'Advisor'` until Luka rules which one is
  correct. If that decision lands as "Advisor is the real name," this map
  is the one line that needs to change — and every person already stamped
  `'Mentorship'` needs a backfill, not a silent go-forward fix.

- **`snapshot()` never auto-computes a default path and never overwrites an
  existing file, on purpose.** The CLI only calls it when `--snapshot PATH`
  is passed explicitly (see `cmd_stamp` in `__main__.py`) — there is no
  "defaults to `data-hook-drafts-<label>.json`" behavior baked into this
  tool, because the one file that name always resolves to for batch 4 is
  the approved answer key, and the one thing worse than forgetting to write
  the review artifact is silently overwriting it. Pick a new path (or a
  fresh label) for a new batch's snapshot.

- **A `state['people']` entry's identity fields (`record_id`, `name`,
  `title`, `email`, `company`, `domain`, `target_level`, ...) are not
  reliably in one place.** `intake._fresh_person_entry` nests them under
  `entry['person']`; at least one later stage's prompt-building code reads
  them flat off the entry instead. `stamp._field` / `acceptance._field`
  check both locations as a stopgap so this package's own stages work
  either way — this is a live cross-unit shape mismatch between `intake.py`
  and the stages that read its output, not a resolved design, and belongs
  on whoever owns those files to reconcile into one shape.

- **`acceptance.compare` matches by email, never by `state['people']`'s own
  key.** That key is `intake._key_for`'s pick (record id, then email, then a
  name/anchor slug) — it is not guaranteed to be the email address, so
  matching batch 4's approved (email-keyed) file against `state['people']`
  directly would silently under-match the moment Attio enrichment resolves
  a record id. `acceptance._by_email` builds the email index explicitly;
  reuse it rather than iterating `state['people']` directly for anything
  that needs to line up against an approved batch file.

- **A real 10-person identify prompt hit 81 KB and a Sonnet worker silently
  dropped the last person while reporting success** (2026-09-15, the run
  that produced `tools/research/runs/2026-09-15-batch-4-acc`). identify's
  default batch size is 5 for this reason; write and judge stayed at 10
  because their prompts carry no evidence-hit text and stayed under 3 KB
  for the same people. Every stage's prompt also now carries an explicit
  count-assertion line ("This batch has N people; your people array must
  have exactly N entries..."), and every stage's `ingest()` treats a
  structurally valid response whose `people` list is a different length
  than the batch as a whole-batch `<stage>:not_in_response` stop — a short
  response is untrustworthy as a whole, never partially salvaged by
  trusting whichever rows happened to come back. None of this replaces
  actually running `ingest` and reading its ledger before trusting a
  subagent's own "done" claim.

- **`acceptance`'s verdict is a quality gate, not batch-4 reproduction**
  (decisions.md 2026-09-15 16:00). PASS needs every persisted report for
  the run to balance, every person who reached judge to have ended
  judged/stamped, distinct openers, and no company named — never the
  artifact/angle overlap against the approved answer key, which is a
  deterministic whole-batch allocation from artifact kinds
  (`angles.assign_angles`) and so is reported in `acceptance.md` for
  visibility only.

- **discover's adaptive downshift (`--exa-target-usd-per-person`, default
  0.20) only ever ratchets down, never back up, and never mid-person** —
  it's checked once per person, after that person is fully processed, not
  inside the per-person search loop. `state['cost']['exa_adapted']` is the
  bool to check first; `exa_adapted_at_person` /
  `exa_avg_usd_before_adapt` / `exa_avg_usd_after_adapt` only exist when
  it's `True`. The average is over every person `discover()` was handed in
  this call (whether or not they ever actually hit Exa — a `no_query` or
  `credits_exhausted` stop before any search still counts as "processed"),
  not over `exa_usd_by_person`'s billed-only keys — a different
  denominator from `exa_usd_avg_per_person` (`__main__.py`'s own average,
  billed people only), so don't assume the two numbers should match.

- **`regex_judge`'s invite check is lane-aware, not just "podcast present or
  not"** (2026-09-15, `2026-09-15-cohort-b1`). Podcast tier still requires a
  literal "podcast" mention. Mentorship tier never wants one at all — a
  mentorship hook that says "podcast" ANYWHERE, even in an incidental
  provenance clause ("was searching linkedin for podcast guests..."), fires
  `judge:wrong_lane_invite`, not just the ask itself. Instead mentorship
  accepts an invite from `_MENTORSHIP_INVITE_PHRASES` (advising / advise /
  pick your brain / 20 minutes / a call / keep me honest / your take) or a
  question mark / "would love to" ask form; a hook with no ask at all is
  still `judge:no_invite`. The tier comes from `entry['tier']` (tier.py),
  falling back to the person's upstream `lane` (Attio's `outreach_track`,
  title case) via `judge._effective_tier` for a row judge sees before
  tier.py has run. Re-judging the cohort with this fix genuinely fixed 4
  false-positive `judge:no_invite` stops, but also caught 3 previously-passed
  hooks whose model rewrite left a stray "podcast" mention in the discovery
  clause while asking for advising — a real lane-confusion bug the old,
  lane-blind rule could never see. `judge:duplicate_opener` on the remaining
  stopped rows is a separate, pre-existing bug, unrelated to this fix.
