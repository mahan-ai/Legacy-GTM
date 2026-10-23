# tools/finder — people finder

Finds the people at an ICP account (a PM company in Attio). Three
subcommands: `find` (current path, since 2026-10-05), `contact` (C4,
emails for the planner's picks only), `run` (2026-09 email-first finder,
kept working for history/replays, no longer the loop's path). Process
specs: `context/process/02-find-people.md`,
`15-process-upgrade-build.md` (C1/C4/C7), `16-account-identity-build.md`
(C8/C9). Ledger/report law every station obeys: `tools/CLAUDE.md`.

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.finder find --accounts-file accounts.txt --label wk41    # <=25 accounts
python3 -m tools.finder find --account acme.com --label acme
python3 -m tools.finder identity --accounts-file accounts.csv --label L   # free pre-check + ICP verdict
python3 -m tools.finder contact --picks tools/planner/runs/<date>-<label>-contact.json --label L
python3 -m tools.finder presence --needed <planner-presence-needed.json> --label L
python3 -m tools.finder run --accounts 25 --apply                         # legacy path
python3 -m tools.finder.test_find         # also: test_identity, test_persona, test_teampage,
                                           # test_sources, test_presence, test_finder, test_apify,
                                           # test_config, test_prepull, test_contact,
                                           # test_roster_rank, test_convention_verify, test_finders,
                                           # test_finders_parallel, test_spend_guard, test_apify_throttle,
                                           # test_throttle_reports
python3 -m tools.finder.spend_guard       # free balance reads; exit 1 = Apify under $10 left (find.sh runs it)
```
Add `--fixtures DIR` to any command for a zero-network replay. Full
command set (every flag variant): `docs/find-path.md`.

Batch people search runs through `context/process/workflows/batch/find.sh`
(both batch systems): 16 accounts at a time (`FIND_PARALLEL`, 8 = before
2026-10-16), `--cap-usd 0.60` per account, the spend guard first
(`SPEND_GUARD=0` skips it). Every number that runs in parallel, its off
switch and the vendor's own limit: `docs/find-path.md`, "Parallel work and
throttling".

## Module map

| Module | Role |
|---|---|
| `find.py` / `__main__.py` | `find` CLI: account→identity→linkedin→website→extract→label→merge→cap→result |
| `cap.py` | an off-by-default bank cap (config null = bank everyone found); when set, best-first per level and per account |
| `identity.py` | firm name + company-LinkedIn confirmation; feeds the `icp.py` pre-check |
| `icp.py` | the `identity` command's ICP verdict stage (in/out/unclear) |
| `pulls.py` | the active LinkedIn people search (`M`) + one repair-on-empty, the 3-day pull cache |
| `teampage.py` | homepage/team-page fetch, discovery, extraction |
| `persona.py` + `personas.json` | title → persona rules (the strategy, as data) |
| `merge.py` | one person per profile; name-variant + duplicate-profile joins |
| `presence.py` | LinkedIn-invite-worthy verdict (strong / weak / left) |
| `contact.py` | C4: emails for planner picks only, incl. free checks + retries |
| `models.py` / `model.py` | shared spine: dataclasses, cheap-model seam |
| `http.py` | vendor transport (429/5xx retried with jitter, Retry-After honoured up to 30 s), the per-vendor `throttled` tally, page fetch |
| `reasons.py` | closed stop/flag vocabulary for both paths |
| `config.py` / `config.json` | vendor/actor names, per-unit costs, caps, `finder_order`, per-vendor `max_concurrent` |
| `accounts.py` | the only module that touches Attio inside `find` (reads only) |
| `apify.py` | async Apify run→poll→dataset seam; retries and counts 429s and capacity refusals |
| `finders.py` | the paid email vendors and `run_waterfall` (used by `contact` and `run`); `Finder.find` keeps `max_concurrent` lookups in flight |
| `run.py` / `roster.py` / `rank.py` / `convention.py` / `verify.py` | legacy `run` path: roster→rank→convention→finders→verify (`convention` and `verify` also serve `contact`) |
| `mxprobe.py` | domain-MX accept-all probe (email waterfall free check) |
| `spend_guard.py` | before a round: Apify under $10 left refuses, Findymail without capacity warns (find.sh, batch.py check) |

## Hard invariants

- **`find` batches cap at 25 accounts**; a bigger file is refused before any spend.
- **One label, one run** — `find` refuses if `runs/<date>-<label>-people.csv` already exists.
- **One LinkedIn search per account, `M`** (Luka, 2026-10-14: "approved for future batches, expecting
  50% cost savings"; evidence `context/research/people-search-v2-2026-10-14.md`). `persona_pulls.active`
  is `["M"]`: one run, one company, 48 `jobTitles` (L's + A's + X's + "Operations", "Leasing" + 8 executive
  spellings), no seniority filter, no exclusions, at most 200 profiles. Live test, 20 accounts: L3/L4 90/90,
  98% of the people at the firm, 0 new wrong attributions, $6.21 per 100 accounts against $12.38. No E
  backstop. **Rollback = `active` back to `["E", "L", "A", "O", "X"]`** in `config.json` and `config.py`,
  one line each; the five stay defined. The rollback keeps the 3-day pull cache; also set
  `persona_pulls.cache_ttl_days` to 0 for the exact pre-2026-10-14 live behaviour (nothing read or
  written). Nothing outside `pulls.active_keys` may name a pull key.
- **Banking is not capped** (Luka, 2026-10-12: "bank everyone found"). Agents are no longer cut to 5 a
  firm at search level; the 200 cap never binds (largest seen 83). A firm that reaches it, or the run's
  charge ceiling, flags `linkedin:capped`. `bank_per_level_cap` / `bank_per_account_cap` are `null`;
  `cap.py` remains as an off-by-default limit (overflow would stop `cap:over_level_cap` /
  `cap:over_account_cap`).
- **`find` never writes Attio** — read only; banking the people/accounts it
  finds is `tools/ingest`'s job over the CSVs (C2). `run --apply` and
  `contact --apply` are the only commands that write Attio directly, and
  only specific fields (`email_convention`/`catch_all` for `run`; the
  email grade/`contact_checked_at` for `contact`).
- **Outputs are contract C1/C9** — exact CSV column names are depended on by `tools/ingest` and `tools/planner`; renaming a column breaks both silently. Full shapes: `docs/outputs.md`.
- **`personas.json`'s 5 persona names + 7 exclusion reasons are a cross-package contract** (C1–C7) with `tools/ingest.normalize.PERSONAS` and `tools/planner.models.PERSONAS` — add/rename a persona in all three, plus `reasons.py` and the Attio options.
- **Priority fragments are plain lowercase substrings, never regex** (`persona.title_priority` does `fragment in title.casefold()`).
- **`--no-model` never marks an account searched** — an account a source couldn't run on stops (`result:source_failed`); it's never silently stamped done. (The run path's `--no-llm` is unrelated: it just disables the model tail and restores pre-2026-09-15 behavior — `docs/legacy-run-path.md`.)
- **A stop at `convention`/`finders` (run path) is "no answer from this rung," not "done"** — the row continues down the waterfall; only `verify` is terminal for the email. In `find`, `result:source_failed` is account-level (the account isn't marked searched, it's retried); a `label:unchecked`/`label:unclassified` row, though, is dropped for good — never banked on a guess.
- Presence reads always go through **Apify, never Unipile seats** (a seat read burns the prospect's view budget).
- **`finder_order` is `findymail`, `prospeo`, `anymailfinder`** (Luka, 2026-10-16: "Okay go"). Icypeas and Enrow
  are out: 2 sendable emails in 1,216 lookups over 4 rounds, and the slowest rungs. Their adapters, config blocks
  and prices stay; restoring them is the one `finder_order` line in `config.json` and `config.py`.
- **Parallel lookups keep the serial guarantees** (`finders.Finder.find`). Only the vendor call runs on a worker
  thread. Answers are handled on the calling thread in input order, `on_found` fires before the next answer is
  handled, and at most `max_concurrent` calls are ever sent and not yet handled (a kill loses at most that many).
  A vendor with no `max_concurrent` (Prospeo) or `PollingFinder` (Icypeas, Enrow) looks up one at a time.
- **The spend guard refuses a round with under $10 left of Apify's monthly cap** (`spend_guard.APIFY_MIN_USD`;
  once the cap is spent every Apify run fails, the prod reply agent's too). Findymail without capacity is only a
  warn (the waterfall skips a refusing vendor), and a balance read that fails is a warn, never a refuse.
- Speed work here changes the agent process only. Email capacity and the prospecting plan are
  Luka's (2026-10-16, `context/research/cursor-round-analysis-2026-10-16.md`, "Scope").

## Live gotchas

- Apify actor ids use `~` not `/` in the URL path (`apify.run_actor` handles it).
- `companyBatchMode` must stay snake_case `one_by_one` — copy from `config.json`, never retype.
- Apify runs are always async (poll+dataset); `run-sync` caps at 300s and only the run object carries `usageTotalUsd`.
- **Per-account cap >= M's worst case + $0.03** (M = $0.02 + 200 x $0.0025 = $0.52, plus Exa room). find.sh, round.py `FIND_CAP_USD` and v5's own find step (`batch-to-review-v5.js` `FIND_STEPS`, used only when find is not skipped; $0.50 until 2026-10-16) all pass $0.60. At $0.50 a firm with 192+ matches stops at the charge ceiling (`linkedin:capped`, not cached) and leaves nothing for the Exa site search or the repair.
- **Apify's bill lands after the run ends**: a fresh SUCCEEDED read shows $0 and no `chargedEventCounts`; events arrive about 3 s later, the dollar total about 10 s later. `run_actor` waits for them (up to 25 s) and prices from the events (`run_cost`). Before 2026-10-14 the logs undercounted Apify by about 30% a round. Every run carries `maxTotalChargeUsd` (what's left of the budget, minimum $0.05). A run that hits it ends SUCCEEDED with fewer items, silently.
- **The pull cache: a page searched within 3 days is never paid for again** (`persona_pulls.cache_ttl_days`). Every live run that SUCCEEDED with people is written to `runs/<date>-<label>-pulls.jsonl` just before the report (so both batch systems commit it with the batch); a later `find` of the same page, pull and filters reads it for $0 and flags `linkedin:cached`, batching on or off. The `.jsonl` suffix is load-bearing: no `*-<B>-find-<slug>*.json` report glob (bank.py, round.py, round_report.py, batch.py) can take a cache for a report. Never cached: empty answers, failed runs, runs at their charge ceiling (a bill within one profile of it), fixture/stand-in answers. Corrupt or foreign files, and entries filed under an id their own page/key/filters don't make, are skipped. `cache_ttl_days` 0 turns it off.
- **The LinkedIn repair's Exa search has three switches, `exa_repair` in `config.json`** (2026-10-23, `context/process/19-exa-cost-trim.md`). `skip_when_site_found_people` (on): team pages run before the repair, and an account whose website gave people gets `linkedin:repair_skipped` instead. **`own_domain_only` and `skip_without_homepage_link` are OFF and must stay off:** the 2026-10-23 live check found the old `category: company` search fixed 8 of 8 accounts, `includeDomains` + 1 result fixed 0 at the same $0.007, and all 8 homepages were readable with no LinkedIn link. Exa's company entries carry the LinkedIn link, the firm's own pages don't. Each switch off = the old behaviour. Tests written before that date pin all three off (`LEGACY_REPAIR` in `test_find.py` / `test_identity.py`).
- **Batched people search (`prepull`, `persona_pulls.batch`) is built but OFF.** The 2026-10-14 live test on 10 accounts was 60% cheaper ideally, but recall was 85% against single searches, losing real people including a founder (`context/research/cost-reduction-2026-10-14.md` §6). Don't enable it without a new test that clears 95% recall. find.sh doesn't call it. It only batches keys that are also in `active`; with `active` `["M"]` and `batch.keys` the five, none is left and `prepull` exits 2 before any spend.
- Roster/profile URNs (`ACwAA…`) never equal the resolver's output ids (`ACoAA…`) — `find` joins a URN to a banked person by name/no-space key (`merge.py`), never by id; the legacy `run` path's `rank.py` does the same by name within an account.
- Catch-all is decided by a 3-garbage-address control on vulnv (`convention.probe_catch_all`), not any single vendor field — a vendor's own "accept-all" answer has been wrong before.
- **Only a vendor's answer can be a miss; a refusal or credit exhaustion falls through to the next rung** (`finders.classify`). Misclassifying it as `not_found` locks a person out of lookup for 30 days. And a lookup where any rung refused is incomplete even when the others missed (`contact._incomplete_lookups`, 2026-10-21): never stamped `contact_checked_at`. Vendor response shapes are adapter-specific, covered by `test_finders.py` fixtures.
- **`'Error'` vs `'Unknown'` on the catch-all control are different failures and grade differently.** `Error` = the control run failed outright; the row stops `verify:catch_all_probe_failed` and `catch_all` is never written back to Attio. `Unknown` = the control ran but was inconclusive; that's a flag (`verify:catch_all_unknown`), not a stop — the person keeps vulnv's own verdict. No named regression test pins this distinction (riskiest cut); full mechanics in `docs/legacy-run-path.md`.
- Writing the same Attio select value back does **not** re-date it — clear then re-set to bump `active_from` (`contact._same_grade`, guarded by `test_regrade_reads_fresh`).
- Company LinkedIn URLs keep `www.` — same rule as `tools/ingest/CLAUDE.md`.
- **A 429 is never a refusal** (2026-10-16). `CREDIT_STATUSES` is 402 and 423 only, and an error text saying
  "rate limit", "too many requests/attempts/calls" or "throttl" reads as an error unless the status is 402/423.
  Before, three 429s in a row tripped the 3-refusal stop and switched a funded vendor off for the run.
  `http.py` retries 429/5xx 4 times (0.5, 1, 2, 4 s, each plus up to half again of jitter; a Retry-After in
  seconds or as an HTTP date wins, capped at 30 s). Still throttled = `error`: the person moves to the next
  vendor. Prospeo then waits once for its minute to reset (`throttle_reset_s` 60 s, or a shorter Retry-After)
  and sends the batch again.
- **Lookups in flight per vendor:** Findymail and Anymailfinder `max_concurrent` 8 (`config.json` blocks;
  1 = the pre-2026-10-16 one at a time). Prospeo stays one bulk call of up to 50 at a time (Starter: 300 a
  minute, counted per person). The ICP pre-check runs `icp.max_concurrent` 32 model calls at once (8 = old).
- **The 3-refusal stop under concurrency:** no new call is sent after the third refusal in a row, but the calls
  already in flight are still handled. With 8 in flight a refusing vendor gets up to 10 calls (3 + 7), and the
  rest are recorded `refused` without a call ("not sent: the vendor refused 3 calls in a row"). Seen live
  2026-10-16, Findymail unfunded: `402 refused` 10, `not_sent refused` 12.
- **Prospeo is never sent a numbers-only company LinkedIn id** (`company_linkedin_for_prospeo`):
  `linkedin.com/company/83172963` makes Prospeo 400 `INTERNAL_ERROR` on the whole 50-person bulk call (oct14a-b4;
  the plan counted 171). `company_website` still names the company. A `400 error` in `vendor_http_status` is
  that bug back; `400 not_found` is Prospeo's normal `NO_MATCH` answer.
- **`throttled` in a run report = 429s retried and then got past**, `{vendor: n}`, absent = 0. In the `find`
  report (Exa through `http.py`, plus Apify's own count) and the `contact` report. A call that still ended on
  a 429 is not in it: it shows in `vendor_http_status` as `429 error`. Apify also retries and counts a 402
  capacity refusal (`actor-memory-limit-exceeded`, `concurrent-runs-limit-exceeded`: no run was made, so a
  retry cannot double-charge).
- **The finder's own Exa calls (site search, repair company search) are not under any QPS limiter.** They go
  through `http.py`, so a 429 is retried and counted (`throttled.exa`). 0 in loop-oct16-b32's 25 find reports
  at 16 accounts at once. Only `tools/research/exa.py` holds the 2/s per process limit.
- **The repair's second pull drops people the first pull already returned** (`find._repair_step`, fixed
  2026-10-16). When the repair (`linkedin:repaired`) searches a second company page, `pulls._people_source` runs
  again with a fresh dedupe map, so a profile both pages list came back twice. Before the fix it reached `label`
  twice and the whole account failed (`label: row ... arrived twice`, a `LedgerError` from
  `tools/ingest/ledger.py`; 13 reports over 8 accounts since 10-09). Now the repeats are dropped before
  `label`, and the pull row is flagged `linkedin:duplicate_profile` with the count. vastland.com, which failed
  twice in loop-oct16-b32, ends balanced (`runs/2026-10-16-canary-oct16-fix-find-vastland-com.json`). Don't
  undo the drop. A failed account is still retried once under `-r2` for any other failure. If `arrived twice`
  ever shows again, it is a new cause. Full mechanism and the account list: `docs/find-path.md`, gotchas.

## Docs

Build narrative, measured numbers, vendor bake-offs, and dated "fixed on
…" stories live in `tools/finder/docs/` and `context/history/`, not
here. Read the matching doc before changing the modules it covers.

| Doc | Covers |
|---|---|
| `docs/find-path.md` | find-path stations, vocabulary, the pre-check, personas strategy, cost model, parallel work and throttling (2026-10-16), gotchas, fixtures — in full |
| `docs/outputs.md` | the C1/C9 CSV contract, column by column |
| `docs/presence.md` | the `presence` command: Apify fields, pricing, the open Attio-field question |
| `docs/email-waterfall.md` | the three free email checks run before a paid vendor |
| `docs/legacy-run-path.md` | the `run` path: stations, commands, vendor HTTP shapes, catch-all Error/Unknown mechanics |

Dated incident write-ups (181-account audit, rank-cap postmortem,
pre-check accuracy, "Fixed 2026-xx" stories):
`context/history/finder-build-history.md`.
