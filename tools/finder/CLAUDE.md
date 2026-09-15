# tools/finder — people finder

Turns an ICP account (a Property Management company in Attio) into a ranked
bench of people with verified work emails, and writes everyone found —
emailed or not — to a hand-off CSV `tools/ingest` can pick up. Measured on
50 held accounts before this tool existed: `context/process/02-find-people.md`,
`context/research/people-finder-bakeoff-2026-09-10.md`.

## The five stations

| # | Station | Module | Ledger unit | What happens |
|---|---|---|---|---|
| 1 | Roster | `roster.py` | account | one Apify `harvestapi~linkedin-company-employees` run (Short mode) per company LinkedIn URL, cap 50 profiles |
| 2 | Rank | `rank.py` | person | classify via `tools/ingest/enrich.py`, build the slice (`function/level/approach`), pick up to `picks_per_account` per account across distinct slices, resolve the ~4-10 picks' URNs to public slugs (`harvestapi~linkedin-profile-scraper`), drop leavers |
| 3 | Convention | `convention.py` | person | learn the domain's email pattern from Attio's existing verified people or this run's own finds, build a candidate for every ranked name, batch-verify (skipped on a known catch-all domain) |
| 4 | Finders | `finders.py` | person | pay-on-found waterfall — Findymail, then Prospeo, then Anymailfinder — on whoever convention didn't resolve |
| 5 | Verify | `verify.py` | person | one true verify pass on every address (`vulnv~email-validator`, $0.002), graded against the domain's catch-all state |

Spine (this unit, U1) that every station above imports and none redefines:

| File | What it is |
|---|---|
| `models.py` | `Account`, `Person`, `ApifyRun`, `Find` — the only dataclasses in the package — plus `bare_domain()` and `split_name()` |
| `reasons.py` | `FINDER_STAGES`, `REASONS`, `FLAGS` — the closed vocabulary every `Stage.stop()`/`flag()` call is checked against |
| `config.py` / `config.json` | vendor/actor names, per-unit costs, the soft spend cap, `finder_order` |
| `budget.py` | `Budget` — pure spend tracker, gates every paid call before it fires |
| `accounts.py` | the only module that touches Attio: `pick`, `one`, `load_known_emails`, `write_company_facts` |
| `handoff.py` | `write_csv` (the hand-off to `tools/ingest`) and `FindSink` (save-as-you-go for paid finds) |
| `apify.py` / `http.py` | the injectable network seams — async run→poll→dataset for Apify, a `Transport` callable for the three HTTP finder vendors — so every station and every test can swap in a fake |
| `run.py` / `__main__.py` | orchestration: wires the five stations to one `Ledger`, writes the CSV and the run report |

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.finder run --accounts 25                 # dry run, picks 25 ICP accounts
python3 -m tools.finder run --accounts 25 --apply          # writes learned conventions/catch-all to Attio
python3 -m tools.finder run --account acme.com              # one account by domain
python3 -m tools.finder run --accounts 25 --cap-usd 5       # override config.json's usd_per_run
python3 -m tools.finder run --accounts 25 --demand demand.json   # lane demand: {"sales":N,"podcast":N,"mentorship":N}
python3 -m tools.finder run --accounts 25 --fixtures tools/finder/fixtures --no-report   # zero-network replay
python3 -m tools.finder.test_finder                          # spine tests (models/reasons/budget/accounts/handoff + one full dry batch)
python3 -m tools.finder.test_roster_rank                     # station 1+2 tests
python3 -m tools.finder.test_convention_verify                # station 3+5 tests
python3 -m tools.finder.test_finders                          # station 4 tests
```

`--apply` is the only thing that writes, and it only ever writes two company
fields (`email_convention`, `catch_all`) — the finder never creates or
updates a person or an account directly; that hand-off is `tools/ingest`'s
job over the CSV this tool produces. Never pass `--apply` in this repo's
tests or acceptance runs (guardrail).

`--fixtures DIR` swaps Attio, Apify, and the three finder HTTP adapters for
a deterministic, network-free fake seeded from `DIR/accounts_25.json` — the
"dry batch" tier of `context/process/e2e-tests.md`. It does not replay the
individual per-station fixture recordings under `fixtures/*.json` (those
belong to each station's own unit test); it only needs `accounts_25.json`.

## The reason vocabulary

The one non-obvious rule, from `reasons.py`'s own docstring: **a stop at
`convention` or `finders` means "no email from this rung," not "done" — the
row continues down the waterfall.** Only a `verify` stop is terminal for the
email, and even `verify:catch_all` still reaches the hand-off CSV (process
rule 4: everyone found is written, with or without an email).

| Stage | Reasons |
|---|---|
| `roster` | `roster:account_not_available` (Engaged/Cooling/Blocked) · `roster:no_domain` · `roster:no_company_linkedin` · `roster:budget_exceeded` · `roster:actor_failed` · `roster:empty` |
| `rank` | `rank:no_name` · `rank:unclassified_title` · `rank:unmapped_function` · `rank:slice_taken` · `rank:over_account_cap` · `rank:budget_exceeded` · `rank:left_company` · `rank:resolve_failed` |
| `convention` | `convention:no_pattern` · `convention:unbuildable` · `convention:not_verified` · `convention:budget_exceeded` |
| `finders` | `finder:not_found` · `finder:credits_exhausted` · `finder:vendor_error` · `finder:budget_exceeded` |
| `verify` | `verify:invalid` · `verify:catch_all` · `verify:unknown` · `verify:budget_exceeded` · `verify:no_api_key` · `verify:error` · `verify:catch_all_probe_failed` |

Flags (never affect `balance()`): `roster:duplicate_profile`, `roster:capped`,
`rank:resolve_failed`, `rank:slug_unresolved`, `convention:pattern_learned`,
`convention:catch_all_domain`, `finder:off_domain`, `finder:credits_exhausted`
(a refusal that's still falling through the waterfall, not terminal),
`finder:vendor_error` (a skipped rung, not terminal — see the gotcha below).

## Gotchas

- **Fixed 2026-09-15 — a run with no `--demand` file stamped a lane
  anyway.** `rank._select_approach` returned `'sales'` for every L1-L3
  person and alternated podcast/mentorship for L4 regardless of whether
  demand was ever given, so a run's `slice` column always carried a full
  `function/level/approach` even when the lane was never decided — 460
  people ingested from the 2026-09-15 no-demand run all landed on
  `.../sales` in Attio, a default that looked like a decision. `rank()` now
  only calls `_select_approach`/`_spend_approach` when `demand` is not
  `None`; with no demand the slice stays two tokens (`function/level`,
  `person.approach` unset) and the planner decides the lane later at fill
  time (`tools/planner/fill.py`). `account_state.slices_collide` already
  treats a short slice as colliding with any longer one sharing its
  prefix, so `rank:slice_taken` still blocks a second same-function/level
  pick at an account with no demand — including two L4s, who used to
  survive as `podcast`/`mentorship` even without a decided lane.
  `test_no_demand_never_asserts_an_approach` and
  `test_no_demand_two_l4s_at_one_account_collide` are the regression lock.
- **Apify actor ids use `~` as the owner separator in the URL path**
  (`harvestapi~linkedin-company-employees`), never `/` — a bare slash 404s.
  `apify.py`'s `run_actor` translates it so no caller has to remember.
- **Run-sync caps at 300s; only the run object carries `usageTotalUsd`.**
  `apify.py` always does async start → poll → dataset, never
  `run-sync-get-dataset-items` — a 50-profile roster run can exceed 300s,
  and the budget meter needs the real spend on every call, success or not.
- **The roster's URN (`ACwAA…`) never equals the resolver's output
  (`ACoAA…`)** — they're different id spaces for the same profile. `rank.py`
  joins the resolve response back to a pick by NAME within each account's
  window, never by id, with a positional fallback only when the name match
  is ambiguous.
- **`vulnv~email-validator` carries no catch-all signal of its own.** Its
  item is `{input_email, email, checked, is_valid, status, provider,
  error}` — nothing about whether the domain accepts anything. That's why
  `convention.probe_catch_all` (`sumitr_mardy~email-verifier`) exists as a
  separate, per-domain check, and both `convention.py` and `verify.py` read
  its result in as `catch_all` to grade a "valid" verdict correctly.
- **A stop at `convention` or `finders` is not a discard** — see "the reason
  vocabulary" above. Miscounting this the same way Findymail's 826 refused
  calls were once miscounted as misses is exactly the leak
  `context/process/e2e-tests.md` names.
- **A credit/quota refusal is `finder:credits_exhausted`, never
  `finder:not_found` — and it falls through to the NEXT configured vendor,
  it does not terminate the row.** Three consecutive refusals stop that
  adapter for the rest of the run; a missing API key removes the vendor
  from `finders.build_vendors` entirely, and `run_waterfall` SKIPS that one
  rung (flags it, keeps the row pending) rather than aborting the whole
  waterfall. A row only stops terminally — `finder:credits_exhausted` or
  `finder:vendor_error` / `no_api_key` — once every configured rung has
  been walked or skipped and no vendor ever gave it a real try.
- **`convention.probe_catch_all` returns `'Error'` for a domain whose probe
  run itself failed** (FAILED/TIMED-OUT/ABORTED/ERROR) — never `{}`, which
  would be indistinguishable from "nothing here is catch-all". `verify.py`
  reads `'Error'` in and stops the row `verify:catch_all_probe_failed`
  instead of stamping a binary Verified off a probe that never finished;
  `run.py` never writes `'Error'` back to Attio's `catch_all` field.
- **Company LinkedIn URLs keep `www.`** (the same ingest gotcha as
  `tools/ingest/CLAUDE.md`) — `Account.linkedin` is never canonicalised to a
  bare host, or the roster actor's company lookup silently misses.

## Fixtures

`fixtures/*.json` are recorded vendor responses, one row per stop reason,
used by each station's own test file (`test_roster_rank.py`,
`test_convention_verify.py`, `test_finders.py`) so none of them ever calls a
live vendor. `fixtures/attio_accounts.json` + `attio_company_people.json`
back `test_finder.py`'s `pick()` ordering test (ties, exclusions, a
`*.ueniweb.com` subdomain, a wrong-size account). `fixtures/accounts_25.json`
is the 25-account set the `--fixtures` end-to-end dry batch runs over —
2 accounts excluded before roster even starts or return nothing, 2 catch-all
domains, 10 with a known convention, 11 with none, so the batch balances at
every stage without ever touching the network.
