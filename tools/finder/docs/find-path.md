# tools/finder — the find path, in full

Covers: the `find`/`identity`/`contact` overview, full commands, the
nine-station table and spine, the closed vocabulary, the pre-check
before a batch picks, `personas.json`'s strategy, the cost model, what
runs in parallel and how throttling is handled (2026-10-16), and every
find-path gotcha and fixture.
Moved verbatim from tools/finder/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

---

# tools/finder — people finder

Finds the people at an ICP account (a Property Management company in
Attio). Two paths live here:

- **`find`** (2026-10-05, the current path): find the target personas once
  per account and hand them to `tools/ingest` to bank in Attio, without
  emails. Process doc: `context/process/02-find-people.md`; build specs:
  `context/process/15-process-upgrade-build.md` (contracts C1, C4, C7),
  `context/process/16-account-identity-build.md` (C8, C9: the identity
  station, repair on empty, the free `identity` command). Since
  2026-10-08 `identity` is also the batch pre-check: identity plus a
  cheap-model ICP verdict per account, run before a batch picks (see
  "The pre-check before a batch picks" below).
- **`run`** (2026-09, kept for history and replays): the email-first finder,
  roster -> rank -> convention -> finders -> verify. Documented below the
  find path.

`contact` (C4, `contact.py`, built by WP-B) is the third subcommand: emails
for the planner's picks only.


## Find people once per account (the find path)

**Why.** Finding people and finding their contact data are separate steps
with separate costs (decisions 2026-10-05). Email lookup is the per-person
cost that scales with everyone found, and most people found are not
sequenced in a given cycle. So `find` pays only for the names of the five
personas we contact, banks them once, and never looks up an email.

**What it does.** The firm's own name and LinkedIn link off its homepage ->
one LinkedIn people search per account, `M` (2026-10-14; one repair when it
comes back empty) plus
the firm's own team pages -> persona label -> merge -> a people CSV and an
accounts CSV for `tools/ingest` (C2). No email lookup of any kind, no Attio writes. Emails
come later, only for planner picks, through `python3 -m tools.finder
contact` (C4).


### Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.finder find --accounts-file accounts.txt --label wk41      # up to 25 accounts
python3 -m tools.finder find --account acme.com --label acme                # one account by domain
python3 -m tools.finder find --accounts-file accounts.txt --label wk41 --cap-usd 10   # override usd_per_run (soft)
python3 -m tools.finder find --accounts-file tools/finder/fixtures/find/accounts.txt --label fx \
    --fixtures tools/finder/fixtures/find                                   # zero-network replay
python3 -m tools.finder find --account acme.com --label acme --no-model    # LinkedIn + rules only (see gotchas)
python3 -m tools.finder identity --accounts-file accounts.csv --label L   # pre-check: identity (free) + ICP verdict (~$0.0002/account)
python3 -m tools.finder identity --accounts-file accounts.csv --label L --no-icp   # identity only: free, no model
python3 -m tools.finder identity --accounts-file accounts.csv --label L --icp-recheck --icp-cap-usd 0.2   # also ask accounts Attio already classified (measuring only)
python3 -m tools.finder contact --picks tools/planner/runs/<date>-<label>-contact.json --label L   # C4, WP-B
python3 -m tools.finder contact --picks failed.json --label L --apply --retry-failed   # re-look-up failures inside the 30-day window (after a broken/unfunded vendor)
python3 -m tools.finder.persona --replay tools/finder/runs/2026-10-05-deep-linkedin.json \
    tools/finder/runs/2026-10-05-deep-website.json \
    --truth tools/finder/runs/2026-10-05-deep-merged.json                   # offline persona check, --cap-usd 1 by default
python3 -m tools.finder.test_sources                                        # pulls, team pages, model seam
python3 -m tools.finder.test_persona                                        # personas.json rules, model tail, replay
python3 -m tools.finder.test_teampage                                       # website + extract stations over fixtures/find
python3 -m tools.finder.test_find                                           # CLI, merge, C1 files, ledger
python3 -m tools.finder.test_identity                                       # C8 name/LinkedIn rules, repair, the 36 binned accounts, ICP pre-check
python3 -m tools.finder.test_identity                                       # C8 name/LinkedIn rules, repair, identity command
python3 -m tools.finder.test_presence                                       # the LinkedIn presence verdicts (2026-10-08)
python3 -m tools.finder.spend_guard                                         # before a round: two free balance reads; exit 1 = refuse
python3 -m tools.finder.test_finders_parallel                               # lookups in flight, input order, the 3-refusal stop, 429s
python3 -m tools.finder.test_spend_guard                                    # refuse / warn rules, a failed read never refuses
python3 -m tools.finder.test_apify_throttle                                 # Apify 429 + capacity-refusal retries and their count
python3 -m tools.finder.test_throttle_reports                               # the `throttled` block in find and contact reports
```

- **Accounts file.** `.txt` / `.tsv`: one account a line, a domain and/or an
  Attio record id. `.csv`: a `company_domain` or `domain` column, optional
  `record_id`. `.json`: the planner's `refill_accounts` (or `accounts`)
  list. A line with no usable domain stops `account:no_domain`; it is never
  dropped silently.
- **Batches are 25 accounts, no more** (decisions 2026-09-15). A bigger
  file is refused before any spend; split it.
- **One label, one run.** If `runs/<date>-<label>-people.csv` already
  exists, `find` refuses (exit 2) so the CSVs and their report stay a pair.
- **Exit codes.** 0 clean; 1 a stage did not balance or the report could
  not be written (the report is still written when it can be); 2 a usage
  error caught before any spend.
- `find` never writes anywhere but `tools/finder/runs/`. Attio is read
  only (`resolve_by` per account, one batched `referencing` read of the
  people already banked at the batch's accounts). Banking is
  `tools/ingest`'s job over the two CSVs (C2).


### The nine stations

| # | Station | Module | Ledger unit | What happens |
|---|---|---|---|---|
| 1 | `account` | `accounts.py` | `acct:<domain>` | read the accounts file (`.txt` one account a line, `.csv` with a `company_domain` or `domain` column, or the planner's `.json` with `refill_accounts` / `accounts`) or `--account`; dedupe it; resolve each Attio company by domain and read the people Attio already holds there (`load_bank`, read only). A company with no LinkedIn page is still searched: its website can name people. If the banked-people read fails, every account stops `account:bank_read_failed` before any spend |
| 2 | `identity` | `identity.py`, `find._identity_station` | `acct:<domain>` | fetch the homepage once (`teampage.fetch_home`, the website station reuses it); read the firm's own name (`og:site_name`, JSON-LD organisation `name`, `<title>` segments) and its company LinkedIn links; decide `name_action` (`write` / `keep` / `unverified` / `retry`, rules in the gotchas) and the page the pulls use (Attio's; the homepage's only when Attio has none). `unverified` stops `identity:unverified` (binned); `retry` (homepage not read, nothing else confirms it) stops `identity:homepage_unread` (not binned, not marked searched) on its first two days, and `identity:homepage_unread_cap` (binned) on the third (`identity.UNREAD_TRIES`, days counted from earlier run reports); the rest pass, flags say what would be corrected |
| 3 | `linkedin` | `pulls.py`, `find._repair_step` | `pull:<domain>:<key>`, one per active pull (`persona_pulls.active`: today `M`, one per account; the rollback's five are E, L, A, O, X); a repair's second set `...:<key>:r` | one Apify run per company per pull, filters from `config.json` `persona_pulls`, all launched at once (`max_concurrent` 50); a pull the 3-day pull cache answers is not run (`linkedin:cached`, $0); each pull passes or stops once; its people become records, read from each profile's current position at the account (no current position -> `label:not_current` later); a profile two pulls return is one record. When every pull answers `linkedin:empty` (or all stop `linkedin:no_company_linkedin`), one repair: the homepage's one company link, else one Exa company search; a different page -> the pulls once more on it, and their status is the account's for `result`. Never a second repair |
| 4 | `website` | `teampage.py` | `site:<domain>` | the identity station's homepage plus the usual team paths on the final host; keep pages with people words; one Exa site search when none qualify (for the site's own name when the identity station is fixing the Attio name); one cheap-model extraction call per account |
| 5 | `extract` | `teampage.py` | `xr:<domain>:<i>`, one per extracted row | keep a row only when its name and title are written verbatim in the page text, and the title sits within 150 characters of the name with no other extracted name in between (a grid shifted by one is stopped `extract:title_not_near_name`) |
| 6 | `label` | `persona.py` | `SourceRecord.ledger_id` | `personas.json` rules decide persona or exclusion (the model reads the account as `identity.label_account_text`: the Attio name, plus "which calls itself <site name> on its website" unless the name is kept); three kinds of row go to the cheap model: titles no rule reads, C-suite titles that need a company check (a bare "partner", "business owner", "operating / regional partner", extra words beyond the C-suite vocabulary), and LinkedIn rows whose current position is at another company. Rows the model leaves unanswered are asked once more; still unanswered, a check row stops `label:unchecked` and an unknown row `label:unclassified` (fail closed) |
| 7 | `merge` | `merge.py` | `SourceRecord.ledger_id` | one person per LinkedIn profile; a team-page record joins the profile with the same `models.name_key`, else the one open profile `models.match_name_key` finds under another spelling (no-space key, or same last name + first initial and the same persona), flagged `merge:name_variant`; records without a profile group by name key. The identity record (the LinkedIn one when there is one) passes, the rest stop `merge:duplicate`. Two profiles with one name at one account are one person with a duplicate profile: the best-ranked profile is the identity, the other stops `merge:duplicate`, flagged `merge:same_name_two_profiles` (2026-10-05 proof run: 5 of 253). Last, a URN (or blank) LinkedIn URL is swapped for the public slug URL Attio already holds for that person (exact or no-space name, one banked and one found person only), flagged `merge:linkedin_from_bank` |
| 8 | `cap` | `cap.py` | `FoundPerson.ledger_id` | the bank cap (Luka, 2026-10-12): per account, at most `bank_per_level_cap` (3) people per target level and `bank_per_account_cap` (12) in all reach the people CSV. Kept best-first in the planner's own order (`fill._candidate` rank_key): the persona's title priority, then a printed team-page address, then persona order (Head of leasing before Head of operations), then `found_via` (both, LinkedIn, website), then name; when the account cap binds, levels take turns (every level's best before any level's second). The rest stop `cap:over_level_cap` / `cap:over_account_cap`, detail `name \| title \| persona level; limit`, and are listed in the report's `bank_cap.people`. The accounts CSV's `people_found` counts the banked rows. October history (2026-10-12 simulation over the 23 banked people CSVs): 4,022 -> 2,352 people, max 52 -> 12 an account, the top 37 accounts' share 28.0% -> 16.1%; 252 of 509 accounts lose someone, 98 of them only a 4th-or-later executive |
| 9 | `result` | `find.py` | `acct:<domain>` | an account where every source that applies answered passes and is written to the accounts CSV (flagged `result:labels_unanswered` when the persona model left rows unanswered); an account where any source could not run stops `result:source_failed` (detail names each one): its people stay in the people CSV and get banked, but it is not marked searched (2026-10-08) |

`models.py` (`SourceRecord`, `FoundPerson`, `name_key`,
`split_full_name`, `linkedin_profile_url`), `model.py` (the cheap-model
seam: `chat(system, user) -> (text, usd)`, with `FixtureModel` for tests)
and `http.py`'s `urllib_get` (page fetch that never raises) are the shared
spine of this path.


### The closed vocabulary (`reasons.FIND_REASONS`, `reasons.FIND_FLAGS`)

| Stage | Stop reasons | Flags (never affect balance) |
|---|---|---|
| `account` | `account:no_domain` · `account:not_in_attio` · `account:bank_read_failed` | `account:duplicate_in_file` · `account:record_id_mismatch` |
| `identity` | `identity:unverified` (binned: no pulls, no spend; Luka 2026-10-05 "just bin them") · `identity:homepage_unread` (2026-10-08: no pulls, not binned, left out of the accounts CSV so it is searched again; detail ends `(try N of 3)`) · `identity:homepage_unread_cap` (the third day the homepage was not read: binned like `unverified`, detail names the days) | `identity:name_fix` (old -> new) · `identity:linkedin_from_homepage` |
| `icp` (the `identity` command only; `reasons.ICP_REASONS` / `ICP_FLAGS`, kept out of `FIND_STAGES`) | `icp:out_commercial` · `icp:out_hoa` · `icp:out_str` · `icp:out_not_pm` (detail = the page phrase quoted) | `icp:in_icp` · `icp:unclear` · `icp:status_set` · `icp:no_text` · `icp:not_checked` |
| `linkedin` | `linkedin:no_company_linkedin` · `linkedin:budget_exceeded` · `linkedin:actor_failed` · `linkedin:empty` | `linkedin:capped` (the pull's cap, M's 200, or the run's charge ceiling: a firm with more people than banked) · `linkedin:cached` (answered from the pull cache, $0) · `linkedin:duplicate_profile` · `linkedin:repaired` (old -> new) · `linkedin:repair_none`, both on the account's first pull row (`pull:<domain>:M`) |
| `website` | `website:model_unavailable` · `website:exa_failed` · `website:budget_exceeded` · `website:no_team_page` · `website:unreadable` (not one page fetch answered and Exa had nothing: a failure, bug 14) · `website:model_error` · `website:no_people` | `website:redirected` · `website:fetch_errors` · `website:exa_used` · `website:truncated` |
| `extract` | `extract:no_title` · `extract:name_not_on_page` · `extract:title_not_on_page` · `extract:title_not_near_name` · `extract:incomplete_name` · `extract:duplicate` | `extract:site_email` (the person's own address, printed next to them; detail = the address) |
| `label` | `label:no_name` · `label:no_title` · `label:not_current` · `label:title_noise` · `label:franchise_owner` · `label:board_or_advisor` · `label:different_company` · `label:side_business` · `label:not_target` · `label:unclassified` · `label:unchecked` | `label:model` · `label:model_disagreed` · `label:company_mismatch` |
| `merge` | `merge:duplicate` | `merge:persona_conflict` · `merge:same_name_two_profiles` · `merge:name_variant` · `merge:linkedin_from_bank` |
| `cap` | `cap:over_level_cap` · `cap:over_account_cap` (2026-10-12; detail = name, title, persona, level, the limit) | none |
| `result` | `result:source_failed` | `result:labels_unanswered` · `result:some_sources_failed` (retired 2026-10-08, kept so old reports read) |

A `linkedin:empty`, `website:no_team_page` or `website:no_people` is an
answer, not a failure: the source looked and the firm has nobody there, and
the account is marked searched (zero people included).
`linkedin:no_company_linkedin` is neither (the pull cannot apply). A source
that could not run (`linkedin:actor_failed`, `linkedin:budget_exceeded`,
`website:model_unavailable`, `website:model_error`, `website:exa_failed`,
`website:budget_exceeded`, `website:unreadable`; `find._FAILED_PULL`, `find._FAILED_SITE`) means
the account was NOT searched (2026-10-08): it stops `result:source_failed`
with every failed source in the detail, stays out of the accounts CSV, so
ingest never stamps `people_found_at`, and the planner lists it for find
again (`accounts:refill_needed`, people_found_at empty). The people the
other sources found are still in the people CSV and get banked (the
report's `incomplete_accounts` counts them in `people_found`), so the
planner can pick them while the account waits for its re-search. The
re-search runs the pull and the website again (about $0.08; a pull that
answered within 3 days comes from the pull cache for $0); ingest dedupes
the people it finds twice.


### The pre-check before a batch picks (2026-10-08)

**Why.** Luka (2026-10-08): a 25-account batch should be 25 real, in-ICP
property-management accounts. Accounts with a blank `icp_status` are
eligible (fc2677d; 1,580 of the 1,934 in the planner's universe were blank
and never searched on 10-08) and are where the bad ones come from: about
14% of the accounts the 10-06..08 batches picked turned out Out of ICP,
Unreachable or Borderline only after find and listing research were paid
for, and the identity station binned real firms (silent-failure audit
finding #3, fixed above).

**What.** `python3 -m tools.finder identity` on the candidate accounts:
the account and identity stations (free), then the `icp` stage
(`icp.py`): one call to the cheap model (`model.py`, `OPENROUTER_MODEL`,
qwen3.7-flash) on the homepage text the identity station already fetched
(meta description + visible text, first 4,000 characters), for each
confirmed account whose Attio `icp_status` is blank. It answers one of a
closed set:

| Verdict | Means | Ledger | Attio option on apply |
|---|---|---|---|
| `in_icp` | manages long-term residential rentals (single-family or multifamily), for owners or as owner-operator; a firm that also does sales, HOA or commercial work is in | pass, flag `icp:in_icp` | In ICP |
| `out_commercial` | commercial property only | stop `icp:out_commercial` | Out - Commercial |
| `out_hoa` | homeowner / condo / community associations only | stop `icp:out_hoa` | Out - HOA |
| `out_str` | vacation or short-term rentals only | stop `icp:out_str` | Out - STR |
| `out_not_pm` | does not manage rental property at all | stop `icp:out_not_pm` | Out - Not PM |
| `unclear` | the page does not say enough | pass, flag `icp:unclear` | nothing |

Fail closed, never out on a guess: an out (or in) verdict needs a quote
the model copied from the page (checked, case and punctuation aside);
without one, or with a verdict outside the set, or a reply that is not
JSON, it is `unclear`. A failed call, no key, the run's cap spent
(`icp.cap_usd`, $0.50) or a page with no text leave the verdict blank and
the account passes (`icp:not_checked` / `icp:no_text`). An account Attio
already classified is not asked (`icp:status_set`; `--icp-recheck` asks
it anyway, for measuring only).

**Apply.** `python3 -m tools.ingest.run identity <identity.csv> --apply`
(dry run without `--apply`) writes the verdict's option to `icp_status`
on a blank account only, never over a status already set (one set after
the finder read it blank is held back, `identity:icp_stale`), never for
`unclear`; the same run bins `unverified` rows (Unreachable) and writes
the name / LinkedIn corrections, as before. `retry` rows write nothing.
See `tools/ingest/CLAUDE.md`, "The identity-only run".

**Cost and accuracy, measured 2026-10-08** (`runs/2026-10-08-icp-dry*`,
`--icp-recheck --icp-cap-usd 0.2`, 30 accounts: 20 blank never-searched
accounts sampled from the universe, 10 that were blank when a 10-06..08
batch picked them and that research has classified since): 28 asked (two
homepages answered 403: no text), $0.0056, so $0.0002 an account. Blank
sample: 5 of 20 out (2 commercial, 2 short-term, 1 developer). Research
sample: 4 of 6 known outs caught (commercial, not-PM, STR, HOA), 0 of 3 In
ICP accounts called out, the Borderline one in. The two misses follow the
rules as given: Pacific Continental Realty also manages apartments (mixed
is in), and Brookline Housing Authority is a public housing authority
(research files those Out - Not PM; the rules say nothing about them).

**Where the batch calls it** (`context/process/workflows/daily-loop.js`,
batch loop step 1, between `plan(n, 'p1')` and the cohort pin; not wired
yet, the orchestrator's call):

1. `plan(n, 'p1')` (dry) picks 25; its `find_domains` (the refill file's
   `refill_accounts`, the never-searched picks) are the candidates, the
   ones with no bank yet and where the blank accounts are.
2. `python3 -m tools.finder identity --accounts-file
   tools/planner/runs/<D>-refill.json --label <b>-precheck` (the planner's
   refill JSON is a valid accounts file).
3. Approved apply run: `python3 -m tools.ingest.run identity
   tools/finder/runs/<D>-<b>-precheck-identity.csv --apply`. The planner's
   `_gate` then stops the out ones (`accounts:out_of_icp`) and the
   unverified ones (`accounts:unreachable`).
4. `plan(n, 'p1')` again: the gate drops what step 3 wrote and replacements
   come in. Pre-check only the new never-searched picks; repeat (at most
   three rounds) until a round drops nothing.
5. Pin the cohort from the last p1 minus any `retry` row (homepage not
   read: nothing was written for it, so the planner keeps picking it until
   its homepage answers, or until its third day unread bins it). On a dry run nothing persists, so the pin is the
   p1 picks minus every out, unverified and retry row, and the batch may be
   under 25.

Then step 2 (find) searches only accounts the pre-check passed. Free
identity plus about $0.0002 an account; a 25-account batch with three
rounds is well under a cent. The loop's dry-run guard ("spend nothing")
predates this: a dry loop either accepts that cent or passes `--no-icp`
(identity only, and the ICP drop is skipped).


### `personas.json`: the strategy, as data

- **Five personas** (C-suite L4, Head of leasing L3, Head of operations L3,
  Leasing manager L2, Leasing agent L1), each with `include` title rules,
  `role_type`, and a `priority` list (best first inside the persona).
- **Seven exclusions**: `franchise_owner`, `different_company`,
  `side_business`, `board_or_advisor`, `title_noise`, `not_current`,
  `not_target`. `different_company` and `side_business` need the profile's
  company, so only the model decides them.
- **Who counts as a persona is an edit, not code.** Add or change a title
  rule, an exclusion pattern or a priority fragment, and `find`, the
  planner and the backfill all follow.
- **The persona set itself is code.** The five persona names, the seven
  exclusion reasons and `model_labels` are a cross-package contract
  (C1-C7): `load_personas` refuses a file whose names differ from the
  constants in `persona.py`. Adding, renaming or dropping a persona also
  needs `reasons.py`, `tools/ingest` (`normalize.PERSONAS`),
  `tools/planner` (`models.PERSONAS`) and the Attio `persona` options.
- **Priority lists are plain lowercase fragments, never regexes.** The
  planner ranks through `persona.title_priority` (C6), which tests
  `fragment in title.casefold()`; plain fragments mean any other reader of
  the file with a substring test ranks a title the same way (on 10-05 a
  planner draft did exactly that against regex entries and matched
  nothing; `test_priority_is_the_planners_test`). Every fragment is its own rank: "owner" ranks before "founder" before
  "ceo". A fragment can sit inside a longer word, so short acronyms that
  live inside common words ("cto" in "director") are left out.
- **The pure functions the planner reads** (no network, no model):
  - `persona.persona_for_title(job_title) -> (persona | None, reason)` (C7).
    Reasons: `rule`, `needs_company_check` (persona set, but `find` asks
    the model), `no_title`, `not_current`, `title_noise`, `franchise_owner`,
    `board_or_advisor`, `not_target`, `unknown`. The planner labels people
    banked before this build with it.
  - `persona.title_priority(persona, job_title) -> int`: the index of the
    first `priority` fragment the lowercased title contains (lower is
    better), the best-first order inside a persona (C6).
  - `persona.level_for(persona)` and `persona.role_type_for(persona,
    job_title)`.
- **Rule order is the logic** (see `persona_for_title`'s docstring):
  not-current, title noise and franchise owners ("franchis", "independent
  business owner") first; then C-suite, first matching include wins (which
  beats board words: "Chairman & Co-Founder" is C-suite); then board and
  advisors; then Head of leasing; then other department heads are cut
  before Head of operations; then leasing staff; then not-target titles.
  A title with a C-suite token (`model_tail_tokens`: chief, the C-level
  acronyms, broker) is never stopped by the two not-target lists: it is
  `unknown` and the model reads it.
- **Rules first, model for the tail, fail closed.** The model sees only
  the rows in station 5's three kinds and may only answer one of
  `model_labels`. Rows it does not answer are re-sent once. With no answer
  (`--no-model`, no key, over budget, an error, a row left out), an unknown
  title stops `label:unclassified` and a company-check row stops
  `label:unchecked`: a rule guess on a "Business Owner" or an "Owner,
  Other Co" is exactly what the check exists to overrule.
- **The priority order is a first draft.** `notes.priority` in the file
  says so; Luka confirms it (open issue in `02-find-people.md`).


### Cost model

| Spend | Unit | Measured / estimated |
|---|---|---|
| LinkedIn people search (M, since 2026-10-14) | one run an account: $0.02 start fee + $0.0025 a Short profile (true prices, 2026-10-14 audit) | **about $0.02 + about 22 profiles x $0.0025 = about $0.075 an account** (about 12 profiles at 11-50 employees, 32 at 51-250; largest seen 83). Live test, 20 accounts: $6.21 per 100 accounts projected at the round's size mix against $12.38 for the five pulls (`context/research/people-search-v2-2026-10-14.md`) |
| The five pulls (rollback) | five runs an account, same prices | about $0.12 an account; start fees were 80% of it |
| Pull cache hit | a page, pull and filters searched within 3 days | $0 (the run that fetched it carries the bill) |
| Exa site search | ~$0.01, only when no usual page names people | estimate |
| Repair on empty | one Exa company search ($0.007, `exa_company`) when the pulls are empty and the homepage has no other page; then about $0.075 of pull if a page is found | estimate |
| Team-page extraction | one cheap-model call an account | about a cent an account |
| Persona model tail | per title the rules cannot decide | fractions of a cent per title |

The budget gate prices each pull from `persona_pulls.expected_profiles`
(M: 22, the live test's mean; the five: the 10-05 per-account means,
rounded up) before launching it, then charges what Apify billed (or the
start fee plus the item-count floor when it reported nothing). A pull that
returns more people than expected still completes, so `--cap-usd` is a
soft cap; the hard one is each run's `maxTotalChargeUsd` (what is left of
the budget). M's worst case is $0.52 (200 profiles + the fee): at the old
`--cap-usd 0.50` a 200-person firm reaches the ceiling first (at about 192),
and the row flags `linkedin:capped` with the reason. A run counts as at its
ceiling when one more profile would not have fit (`run.usd` + $0.0025 >
ceiling): Apify stops before the profile that would go over, so the bill
lands up to one profile under it. **Rule: the per-account cap is at least
M's worst case + $0.03** ($0.55; $0.60 recommended), so a full M still
leaves room for the Exa site search and the repair's Exa company search.

**The pull cache** (2026-10-14; `pulls.py`). 32% of Apify spend from 10-12
to 10-14 was relaunches searching the same company page again. Every live
single run that SUCCEEDED with people, below its charge ceiling, is
written to the run's own `runs/<date>-<label>-pulls.jsonl` (prepull's entry
format: page + pull key + filter hash; items without `_meta`), just before
the report, so both batch systems commit it with the batch's run files. Any
later `find` that searches the same page with the same pull and filters
within `persona_pulls.cache_ttl_days` (3) takes the people from there:
no run, $0, `linkedin:cached` (the detail names the run and the label that
was billed). Batching does not need to be on. Not cached: an empty answer
(a re-run costs $0.02 and a blank may be LinkedIn's), a failed run, a run
at its ceiling, anything a fixture or stand-in client returned. A repair
searches another page, so it misses. Files are written aside and renamed
(a reader never sees half a file, and a failed write leaves no aside
file); a corrupt or foreign file, or an entry filed under an id its own
page, key and filters do not make, is skipped. The `.jsonl` suffix keeps
the cache out of every `*-<B>-find-<slug>*.json` report glob of both batch
systems (the legacy `*-pulls.json` name is still read). Changing `active`
or a pull's filters changes the filter hash, so the old entries simply stop
matching. `cache_ttl_days` 0 turns the cache off (nothing read or written).


### Parallel work and throttling (2026-10-16)

**Why.** Round cursor-oct15a took 3h56. About 70% of it was our code waiting
on vendors one call at a time, 22% AI (`context/research/cursor-round-analysis-2026-10-16.md`).
On the slowest batch: email lookups 42 min, find 24.3 min for the round's
100 accounts; the ICP check at 32 at once saves about 3.5 min. The vendor
research (`context/research/parallelization-plan-2026-10-16.md`) found 5-30x
headroom at every vendor we run in parallel, and one bug that had to go
first: a 429 read as "out of credits". Luka's go: 2026-10-16, "Go" (the
speed-up) and "Okay go" (Icypeas and Enrow out). Scope (Luka, 2026-10-16):
the agent process only; email capacity and the prospecting plan are his.
Commit `2175ed94`.

**What runs at once.**

| Work | At once | Set in | Off switch (old value) | The vendor's own limit |
|---|---|---|---|---|
| Accounts searched per batch step | 16 `find` processes | `context/process/workflows/batch/find.sh` `FIND_PARALLEL` (the older `P=` still read) | `FIND_PARALLEL=8` | Apify Scale plan: 128 runs at once. Each account starts about one |
| Pulls inside one `find` | up to 50 | `persona_pulls.max_concurrent` | unchanged | as above |
| ICP pre-check model calls (`identity`) | 32 | `icp.max_concurrent` | 8 | OpenRouter: no cap on paid models |
| Findymail lookups | 8 in flight | `findymail.max_concurrent` | 1 | 300 at once (docs). A 5,000 header seen; per minute is unverified |
| Prospeo lookups | 1 bulk call of up to 50 | no block = 1 | n/a | Starter: 5/s, 300/min, 2,000/day, per person |
| Anymailfinder lookups | 8 in flight | `anymailfinder.max_concurrent` | 1 | none documented |
| Icypeas, Enrow | not run | `finder_order` | add `"icypeas", "enrow"` back at the end | Icypeas: 30 result reads a minute. Enrow: 10 starts/s |
| Exa (research discover) | 4 people, 2 searches/s per process | `tools/research/discover.py` `DISCOVER_THREADS`, `exa.QPS` | `RESEARCH_DISCOVER_THREADS=1`; QPS was 4.0 | 10/s per key: `tools/research/CLAUDE.md` |

The limits are per process. Across the 4 batches of a Cursor round,
Findymail sees up to 32 lookups at once (11% of its documented 300).
`run_waterfall` still walks the vendors in order. The parallelism is inside
one vendor's turn over the people still unfound.

**How a vendor's turn runs** (`finders.Finder.find`).
- The people are cut into batches of `batch_size` (Prospeo 50, everyone
  else 1). Up to `max_concurrent` batches are sent on a `ThreadPoolExecutor`.
- `_call` (worker thread) only sends and classifies: `(response, kind,
  detail)`, or `(None, 'error', <exception>)` when the adapter raised.
  It touches nothing but the vendor.
- `_take` (calling thread) handles the answers in input order: the verdict
  for every person in the batch, `on_found` for each find before the next
  answer is handled. A new call is sent only as an earlier one is handled,
  so at most `max_concurrent` calls are ever sent and not yet handled. A
  killed run loses at most that many paid answers.
- **The 3-refusal stop:** after three refusals in a row no new call is
  sent. Calls already in flight are still handled; everyone never sent is
  recorded `refused` with no call. With 8 in flight that is up to 10 calls
  to a refusing vendor (3 + 7). A refusal is a 402, a 423, or a
  credits/quota/plan text.
- A server error after `http.py`'s retries is asked once more before the
  batch is given up (`_retryable`, bug sweep 2026-10-09 #15).
- `PollingFinder` (Icypeas, Enrow) forces `max_concurrent` 1 whatever the
  config says: one search id is in flight per adapter.

**429s and other retries.**
- `http.urllib_transport` retries 429, 500, 502, 503, 504 and network
  errors 4 times: 0.5, 1, 2, 4 s (cap 8), each plus up to half again of
  random jitter so parallel lookups don't retry in lockstep
  (`retry_delay`). A Retry-After header (delta-seconds or an HTTP date) wins
  when longer, capped at `MAX_RETRY_AFTER_SECONDS` 30.
- `finders.classify`: a final 429, or an error text matching rate limit /
  too many requests, attempts or calls / throttl, is `error` unless the
  status is 402 or 423. `error` falls through to the next vendor exactly
  like a refusal (flag `finder:vendor_error`) but never counts toward the
  3-refusal stop. Before 2026-10-16, 429 was in `CREDIT_STATUSES` and three
  in a row switched a funded vendor off for the run.
- Prospeo (`throttle_reset_s` 60): its limit is per minute, so a 429 the
  short retries didn't clear waits once (60 s, or a shorter Retry-After)
  and sends the batch again. Still 429 = `error`.
- Apify (`apify.ApifyClient._request`): 429, 5xx and a 402 capacity
  refusal (`actor-memory-limit-exceeded`, `concurrent-runs-limit-exceeded`;
  no run was created) are retried on 1, 2, 4, 8, 15 s across 5 attempts.

**`throttled` in the run reports** (contract C2). `{vendor: n}`, the 429s a
call retried and then got past; vendors at 0 are left out (absent = 0).
- `http.py` keeps one process-wide tally keyed by host name
  (`app.findymail.com` -> `findymail`, `vendor_of`). A run snapshots it at
  start and reports the difference (`throttled_since`), plus Apify's own
  count (`ApifyClient.throttle_report`).
- In the `find` report (`report.throttled`: Exa through `http.py`, and
  Apify) and the `contact` report (`report.throttled`: the email vendors,
  vulnv's Apify runs). Prospeo's reset wait counts its 429s itself
  (`count_throttled`).
- A call that still ended on a 429 is not in `throttled`. It is a final
  429, visible in the contact report's `vendor_http_status` as
  `429 error`. A canary proves "no hidden throttling" with both: `throttled`
  {} and no `429` in `vendor_http_status`.

**Prospeo never gets a numbers-only company LinkedIn id**
(`company_linkedin_for_prospeo`). `linkedin.com/company/83172963` made
Prospeo answer HTTP 400 `INTERNAL_ERROR` for the whole 50-person bulk call
(oct14a-b4: landmarknational.com's numeric id broke every Prospeo call in
the batch; the plan counted 171 HTTP 400s). Only a name slug is sent;
`company_website` still names the company. In `vendor_http_status` that
bug is `400 error`; `400 not_found` is Prospeo's documented "no match"
(`NO_MATCH`, `Prospeo.miss_codes`), a normal miss that still appears.

**The spend guard** (`tools/finder/spend_guard.py`, gap 6 of the plan).
Two free balance reads before a round spends anything:
- Apify (`GET /v2/users/me/limits`): under `APIFY_MIN_USD` ($10) left of
  this cycle's monthly cap is a **refuse**. Once the cap is spent every
  Apify run fails until the cycle resets, the prod reply agent's
  title lookups included.
- Findymail (`GET /api/credits`): `has_capacity` false, or a balance at or
  under 0, is a **warn**. The waterfall skips a refusing vendor.
- A read that fails (no key, network error, odd answer) is a warn, never a
  refuse. The reads and their parsing are `tools/planner/daily_review.py`'s
  (`BALANCE_READS`, `parse_balance`), so the daily review and the guard
  never disagree.
- CLI: `python3 -m tools.finder.spend_guard` prints one line per finding
  (`spend guard: REFUSE ...`, `spend guard: warn ...`, or `spend guard: ok
  (Apify $X left, ...)`) and exits 1 on a refuse. Never prints a key.
- Callers: `find.sh` runs it before the first account, with the repo's
  `.env` sourced the way each finder worker sources it (`SPEND_GUARD=0`
  skips it; a guard that could not run at all is a warn). The Cursor
  round's `batch.py check` calls `check()` and fails the check on a refuse.

**Off switches, in one place.**

| Change | Switch back |
|---|---|
| 16 accounts at once | `FIND_PARALLEL=8` for find.sh |
| Findymail / Anymailfinder 8 in flight | `max_concurrent` 1 in their `config.json` blocks (and `config.py`) |
| ICP check 32 at once | `icp.max_concurrent` 8 |
| Icypeas, Enrow out | `finder_order` with `"icypeas", "enrow"` at the end |
| Spend guard | `SPEND_GUARD=0` for find.sh |
| A 429 is an error, Prospeo id rule, `throttled` | none: bug fixes, revert the commit |

**Measured.**
- Live test 1, 2026-10-16 (`runs/2026-10-16-canary-oct16-b1c1-contact.json`,
  no `--apply`, so no Attio writes, but real paid lookups: 52 picks, 22
  sent to the paid vendors): the `finders`
  stage took 38 s, about 1.7 s a person against about 13 s before.
  `throttled` {}, no final 429, 0 Prospeo 400s (Prospeo `200 found` 2,
  `200 not_found` 20; Anymailfinder `200 found` 4), $0.23 in all. Findymail
  was unfunded (`402 refused` 10, `not_sent refused` 12: the stop held at
  3 + 7 in flight).
- Live test 2, Claude Code batch loop-oct16-b32 (in progress at the time of
  writing): find 4.6 min for 25 accounts (first start 14:28:42Z to last
  end 14:33:19Z), about 12 min per 100 projected
  against 24.3 min for cursor-oct15a's 100. 0 throttled in the 25 find
  reports. One account (vastland.com) failed on the "row arrived twice"
  bug, not a vendor error. Fixed the same day (gotchas, below).

MEASURED RESULTS (loop-oct16-b32, 2026-10-16):
- contact rounds: 8 rounds, 6.7 min in total; round 1's lookup step 55 s for 26 people (2.1 s per person, vs about 13 s on cursor-oct15a); finds Prospeo 10, Anymailfinder 7 (Findymail unfunded, 402); `throttled` 0; final 429s 0
- sequenced per account: 1.04 (26 sent / 25 accounts) vs oct15a's 1.65: below the bar on this sample. Cause: these 25 accounts had 6.8 banked target-role people each vs 9.4; every conversion step matched oct15a (picks/banked 17.6% vs 18.2%, benched level_taken 51% vs 52%, lookups failed 20% vs 22.5%), so not the speed-up. Test 3 (100 accounts) is the comparison
- full 4-batch Cursor round time vs 3h56 (target about 2h15, pass 2h40 or less): not run yet


### Gotchas (find path)

- **Identity: a name verifies through a word of the domain, so a place in
  the domain verifies SEO text.** On raleighproperty.management the title
  "Property Management Raleigh NC" verified through "raleigh" and would
  have replaced the right Attio name "KRS Property Management" (free check,
  2026-10-05). Two guards (review 2026-10-05): a title segment that is
  industry words then a place ("Property Management Raleigh NC") is
  dropped, as is any segment that is only a place ("Beaufort SC") or a
  state with industry words ("Texas Property Management Company"); and the
  site writing the Attio name keeps it, whatever the domain holds (KRS is
  the og:site_name there). "Raleigh Property Management" reads exactly
  like "Archway Communities", so it stays a candidate: without a list of
  places, a building name in Attio on a city domain whose homepage never
  names the firm can still be replaced by the city's SEO title (open in
  `02-find-people.md`). A firm's own word beside industry words is a name,
  never a place ("Bay Management Group Texas"); so is an all-caps word
  ("BMG Texas"). `STOP_WORDS` in `identity.py` is the industry list; a
  word added there stops verifying anything.
- **A word of the name must be a word of the domain.** It starts or ends
  the domain label or sits next to an industry word or another word of the
  name (`1stchoiceinc` holds `choice`, `meetatrium` holds `atrium`); a
  word buried inside a longer one does not count ("Apply Now" never
  verifies through snowdenproperties.com).
- **Or the domain is spelled from the name** (`identity._spelled`,
  2026-10-08). Initials and short brands have no 3-letter word to share:
  wrcompanies.com is "Wind River Management", onqpm.com "On Q Property
  Management", nmresidential.com "NM Residential", somliving.com "South
  Oxford Management", fandfinc.com "F&F Properties", 3lliving.com "3L
  Living", and the 10-07/08 batches binned all of them. The label verifies
  when it is spelled entirely, left to right, from the name's words (whole,
  or a run of initials; camelCase split, so "WindRiver" gives w r), with
  industry words and their short forms (`_FILLERS`: pm, prop, co, ...)
  anywhere and a state code at the end, and the name's own pieces cover at
  least two letters. Industry words alone never verify: "Smith Property
  Management" does not spell pmhomes.com (the run of initials p m is
  industry words only). A word's prefix is not a piece, so inv-rel.com is
  not "Investment Realty".
- **The company LinkedIn page is a second source** (2026-10-08). Attio's
  page (or the homepage's only link when Attio has none) confirms the
  account when its slug spells the domain by the same two rules
  (heritage-properties-inc on heritageproperties.com, glen-una-management
  on glenuna.com, real-estate-equities on reeapartments.com): `keep`,
  `confirmed_by` `linkedin`, nothing written, and the label model reads
  the page beside the Attio name ("Calumet Business Center (glenuna.com,
  LinkedIn page glen-una-management)"). A homepage name that spells the
  slug ("Metro Detroit Property Management" and
  metro-detroit-property-management on detpro.com; "RPM Colorado" and
  real-property-management-colorado) is a firm's name confirmed by two
  sources and is written (`confirmed_by` `site_name+linkedin`), even when
  the domain shares no word with it (birchstonecapital.com now redirects
  to Ashcroft Capital, whose page Attio holds). The slug is spelled from
  the name, or the name from the slug with no word of the name left out,
  so a title carrying the firm among other words ("Top Rated Property
  Management Company I Intempus Realty") is never written. A numeric page
  (`linkedin.com/company/10237494`) names nobody. Attio's name and Attio's
  page agreeing proves nothing: both came from the same import.
- **Identity never writes on a guess.** `write` needs the Attio name to
  fail against the domain AND be absent from the homepage's names, and a
  homepage name to pass that reads as a firm's: one with an industry or
  legal word ("Kelley Realty"), or whose every word is in the domain, or
  one that spells the company page. A person ("Emily Kelley" in a
  RealEstateAgent JSON-LD on kelleyrealty.com, "John Smith, Broker") or a
  call to action ("New Listings") is never written; the run says so in the
  detail. Anything else is `keep`, `retry` or `unverified`, and an
  unverified account is BINNED (Luka, 2026-10-05: "if couldn't be
  confirmed automatically just bin them"): it stops `identity:unverified`
  before any pull, is listed in the report's `identity.binned`, and goes
  to the accounts CSV with `people_found` blank so the ingest stamp sets
  `companies.icp_status = Unreachable`; the planner never picks it again
  (`accounts:unreachable`). jkrsi.com and myapartmenthome.com are kept
  because their homepages write the Attio name; Southampton Management on
  s-h-m.com because the site writes "SOUTHHAMPTON" (a long word one letter
  apart counts as the same word).
- **A homepage that was not read never bins an account** (2026-10-08). Not
  read means no answer, an error status (403 on robbinspropertyllc.com and
  jewishhomelife.org, 502 on reeapartments.com), an empty body, or a bot
  check served with 200 (`identity.homepage_unread`: Cloudflare "Just a
  moment" / "Checking your browser" / "Attention Required", `cf_chl_opt`,
  Sucuri, Incapsula; on cottonwoodpropertiesnc.com "Checking your browser
  - reCAPTCHA" was read as the firm's name and binned it). The Cloudflare
  bot script `/cdn-cgi/challenge-platform/` sits on normal pages too and
  is not a marker. Such an account is still confirmed by its Attio name or
  its company page; with neither it is `retry`: it stops
  `identity:homepage_unread` with no pulls, is listed in the report's
  `identity.retry`, and is left out of the accounts CSV, so ingest neither
  bins it nor stamps it searched and the planner sends it to find again in
  a later batch (the same mechanism as `result:source_failed`).
- **At most 3 tries, then binned** (Luka's default, 2026-10-08;
  `identity.UNREAD_TRIES`). A try is a DAY with a failed read, not a run:
  the pre-check rounds and a find on one day count once, so one bad
  afternoon never bins a real firm. The days come from the run history,
  `find.unread_history(<runs dir>)`: the `identity.retry` lists of every
  earlier finder report (find and identity both write one), a replay
  (`report.fixtures` set, `--fixtures`) never counting. No Attio field
  holds the count, and none was created. On the third day the account
  stops `identity:homepage_unread_cap` and goes to the CSV as an
  `unverified` row (people_found blank), so the existing ingest path bins
  it: `icp_status = Unreachable`, never over an Out verdict (e72f735), and
  the planner stops it `accounts:unreachable`. Before that the detail ends
  `(try 1 of 3)` / `(try 2 of 3)`.
- **Title segments** (2026-10-08): " / ", a hyphen with a space on one side
  ("Homepage -NM Residential") and a capital I used as a bar ("... Company
  I Intempus Realty, Inc.") also split a title. A service phrase keeps
  the text before its service word when that still reads as a firm (a
  firm word and a word of its own: "Heritage Properties in MS, TX",
  "Palms Island Property Management Serving Tampa, FL"); "Apartments for
  Rent" and "Property Management in Beaufort SC" stay dropped. A trailing
  "Home" after a firm word is cut ("At Home Real Estate Services Home"). A
  two-letter state code before industry words is a brand ("NM
  Residential", "The CT Group"); after them it is a place.
- **The homepage is fetched once.** `teampage.fetch_home` runs in the
  identity station; `gather_pages(home=...)` reuses it. A test counts the
  fetches.
- **LinkedIn pages compare by slug**, case-insensitive, without scheme,
  `www.` and trailing slash (`identity.same_page`): Attio's
  `.../cci-management/` and Exa's `linkedin.com/company/cci-management`
  are one page, so CCL's repair finds nothing new. Pages are written
  `https://www.linkedin.com/company/<slug>` (company URLs keep www.).
- **The repair reads only the Exa result on the account's own domain.** A
  company search for artisanproperties.com also returns Atesian's LinkedIn
  page as a result; its URL is on linkedin.com, so it is never read.

- **`companyBatchMode` is snake_case `one_by_one`** (2026-10-05), not
  camelCase. Copy the value from `config.json`, never retype it.
- **The actor needs top-level `maxItems` besides `maxItemsPerCompany`.**
  It honours only one of them per batch mode, so both are set. M sets both
  to 200 in its own block (`persona_pulls.common`'s 15 is the rollback's E
  and O limit; X keeps 50 and L 10, A 5 in theirs).
- **One search, not five (Luka, 2026-10-14: "approved for future batches,
  expecting 50% cost savings").** LinkedIn reads a `jobTitles` list as "any
  of these", so M = L's + A's + X's titles + "Operations" + "Leasing" + CIO,
  CMO, CTO, EVP, Executive VP, Proprietor, Presidente, Propietario (48,
  de-duplicated in that order) returns who the five returned. No
  `seniorityLevelIds`, no exclusions (the seniority filters are what lost
  people when batched), one company a run. Live test of 20 accounts: 90 of
  90 L3/L4, 98% of the people at the firm, 0 new wrong attributions; the E
  backstop recovered nobody, so there is none. Labelling is by title only,
  so who is a target is unchanged; property and community managers still
  stop `label:not_target`. Agents are no longer cut to 5 a firm: everyone
  found is banked, and the 200 cap never binds (largest firm seen 83).
  Rollback: `persona_pulls.active` back to `["E", "L", "A", "O", "X"]` in
  `config.json` and `config.py`, nothing else (`test_find`'s rollback
  fixture batch holds the five-pull behaviour). The rollback keeps the
  3-day pull cache; `cache_ttl_days` 0 as well gives the exact
  pre-2026-10-14 live behaviour.
- **(Rollback) X excludes seniority 310/320** so it never pays twice for E's people.
  X still matches "Vice President" titles on purpose: excluding them saved
  126 profiles but lost 5 of 63 executives on 10-05.
- **Short mode returns URN profile URLs (`/in/ACwAA...`), not public
  slugs** (360 of 571 on 10-05). A URN never equals the slug URL a person
  banked by the old run path carries, so ingest's LinkedIn match would
  miss and the name match refuses two different URLs. `find` therefore
  reads the people Attio holds at each account and swaps a URN for the
  banked slug on an exact or no-space name (`merge:linkedin_from_bank`).
  Measured on the 10-05 URN records against Attio (read only): 101 had a
  banked namesake with a slug, 93 were swapped; the other 8 were two
  profiles with one name at one account, left as they are. A person not
  yet banked keeps the URN URL, which is the dedupe key and what the next
  find matches on. Paying to resolve every URN is not part of `find`.
- **One person, two spellings.** "Tom Whyte" on the team page and "Thomas
  Whyte" on LinkedIn were two people on 10-05 (10 such pairs on the 25
  accounts). Merge joins them by `models.match_name_key`; the first-initial
  tier also needs the same persona, so "Jane Smith, Leasing Agent" never
  joins "John Smith, Owner".
- **A franchise word is not proof.** "Business Owner", "Operating Partner"
  and "Regional Partner" are company checks, not hard stops: at a small
  independent firm "Business Owner" is the owner's own title. Only
  "franchis..." and "Independent Business Owner" stop on the title alone.
- **Firms redirect to another domain** (renewinginc.com ->
  whereumatter.com). The team paths are fetched on the final host after
  the homepage redirect, never on the input domain.
- **The model may only copy names and titles found verbatim in the page
  text.** Anything else stops at `extract` (`name_not_on_page`,
  `title_not_on_page`). A model that "helpfully" completes a title is the
  failure this guards against. The title must also sit next to its name
  (`title_not_near_name`); not caught: a page that prints each title
  before its name, shifted the other way.
- **Heads of property management are not a persona** (Luka, 2026-10-05).
  "Director of Property Management" is `label:not_target`, like every other
  department head except leasing and general operations.
- **Managing Director is `not_target`.** It looks like an executive title,
  but on 10-05 it was a senior title outside the persona list.
- **Executives are kept whatever their department.** CFO, CMO,
  Broker/Owner and Designated Broker used to be dropped by the old
  function map in `rank.py`; in `find`, any C-suite title is C-suite, and
  the department only sets `role_type`.
- **`--no-model` never marks an account searched.** The website stage
  stops `website:model_unavailable` for every account, a source that could
  not run, so every account stops `result:source_failed` and the accounts
  CSV is empty; the LinkedIn people are still in the people CSV. Use it to
  look. (Until 2026-10-08 it stamped every account whose pulls answered,
  team page never read.) The same holds when OpenRouter runs dry
  (`website:model_error`): the accounts come back, they are not lost.
- **The model seam is `model.py`, not `llm.classify_titles`.** The finder
  needs a plain `chat(system, user)` that reports OpenRouter's
  `usage.cost`; `model.py` reuses `tools/ingest/llm.py`'s endpoint,
  `model_name()` and `available()`, so `OPENROUTER_MODEL` swaps the model
  for both tools.
- **Workers only call vendors.** Pulls, page fetches and extraction run in
  thread pools; every ledger write and budget charge happens in the main
  thread in input order, so a report is the same whatever order the runs
  finished in.
- **Fixed 2026-10-16: `label: row li:<domain>:<urn> arrived twice`.**
  The repair (`find._repair_step`, flag `linkedin:repaired`) runs the pulls
  on a second company page through a second `pulls._people_source` call,
  whose dedupe map (`by_id`) starts empty. A profile the first page also
  returned became a second record with the same ledger id, and
  `Stage.arrive` at `label` raised `LedgerError`. The run exited 1 with no
  people or accounts CSV, so the account was neither banked nor stamped
  searched. The repair runs when every person the first page returned works
  somewhere else (`_needs_repair`, bug 21), which is how one firm's two
  LinkedIn pages (vastland-realty-group, vastland-companies) list the same
  three people. 13 reports (11 before 2026-10-16), 8 accounts:
  atlanta.avenuewest.com, fcpg.com, hifipm.com, realwise.com (10-09),
  birgorealty.com, naiemoryhill.com (10-13/14), landlord.net (10-15),
  vastland.com (10-16, find and find2).
  - **The fix:** `_repair_step` collects the first pull's ledger ids, drops
    every second-pull record whose id is among them before `label`, and
    flags the account's pull row `linkedin:duplicate_profile` with the
    count ("N already returned by the first pull"). The flag never affects
    `balance()`.
  - **Verified live:** `find --account vastland.com --label
    canary-oct16-fix-find-vastland-com` ends balanced with 1 person found,
    $0.008 from a cached pull, flag "3 already returned by the first pull"
    (`runs/2026-10-16-canary-oct16-fix-find-vastland-com.json`). Suites
    pass: test_find 34, test_finder 9, test_apify 12,
    test_throttle_reports 3.
  - A failed account is still retried once under `-r2` (batch runbook,
    Step 2) for any other failure.


### Fixtures (find path)

`--fixtures DIR` replaces every outside service with a file in DIR
(`find_fixtures.py`): `accounts.json` (Attio-shaped companies, read by
`resolve_by`), `people.json` (Attio-shaped banked people, read by
`referencing`; optional), `linkedin.json` (`{company_url: {pull_key: run}}`;
a page with no `M` entry answers M with the union of its five-pull entries,
each profile once, so one fixture serves M and the rollback),
`pages.json` (`{url: {status, url, html}}`, keyed by final URL so a
redirect is one entry), `exa.json` (`{domain: {status, body}}`) and
`model.json` (`{extract: {domain: [rows]}, labels: {title: label}}`) and
`exa_company.json` (`{domain: {status, body}}`, the repair's company search,
keyed by its query).
Anything missing answers as the real service does when there is nothing
there: an empty pull, a 404, no Exa results. `fixtures/persona_replay/`
holds small synthetic files in the shape of the 10-05 deep files
(`runs/2026-10-05-deep-{linkedin,website,merged}.json`), for
`test_persona`'s replay test. `fixtures/identity/` is the identity batch
(`test_identity.py`): homepages built from the 10-05 proof accounts
(Highland Ridge / irtliving.com, The Parq / robbinspropertyllc.com,
Coldwell Banker / chicagoapartmentfinders.com, Mosaic / archwaycommunities.org,
Middleton Street / beaufort.rent, kept because its title writes the Attio
name, "Home - Emily Kelley"), Artisan and CCL
with their wrong LinkedIn pages and Exa answers, and one synthetic account
for the one-repair rule; its `model.json` `icp` block answers the ICP
pre-check by domain (in, out_not_pm, a quote not on the page, a reply
that is not JSON) and CCL carries `icp_status` In ICP (not asked).
`fixtures/identity/binned_2026-10-08.json` holds the 36 accounts the
identity station binned 2026-10-05..08, each with its Attio name and page
and the homepage head fetched 2026-10-08 (title, og:site_name, JSON-LD
names, company links, the challenge or lander marker; status and final
URL); `test_binned_batch_cases` pins the verdict on every one (32
confirmed, 4 still binned). `fixtures/persona_replay/spec/` is the shape the build fixed:
four truth executives (LinkedIn only, website only, both, and an "Owner,
X Co" the model decides), one C-only executive left out of truth, and
three non-truth rows; `test_replay_spec_fixture` asserts its recall and
precision as exact fractions.

