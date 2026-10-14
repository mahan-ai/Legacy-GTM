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
                                           # test_sources, test_presence, test_finder,
                                           # test_roster_rank, test_convention_verify, test_finders
```
Add `--fixtures DIR` to any command for a zero-network replay. Full
command set (every flag variant): `docs/find-path.md`.

## Module map

| Module | Role |
|---|---|
| `find.py` / `__main__.py` | `find` CLI: account→identity→linkedin→website→extract→label→merge→cap→result |
| `cap.py` | an off-by-default bank cap (config null = bank everyone found); when set, best-first per level and per account |
| `identity.py` | firm name + company-LinkedIn confirmation; feeds the `icp.py` pre-check |
| `icp.py` | the `identity` command's ICP verdict stage (in/out/unclear) |
| `pulls.py` | the four persona LinkedIn pulls + one repair-on-empty |
| `teampage.py` | homepage/team-page fetch, discovery, extraction |
| `persona.py` + `personas.json` | title → persona rules (the strategy, as data) |
| `merge.py` | one person per profile; name-variant + duplicate-profile joins |
| `presence.py` | LinkedIn-invite-worthy verdict (strong / weak / left) |
| `contact.py` | C4: emails for planner picks only, incl. free checks + retries |
| `models.py` / `model.py` / `http.py` | shared spine: dataclasses, cheap-model seam, page fetch |
| `reasons.py` | closed stop/flag vocabulary for both paths |
| `config.py` / `config.json` | vendor/actor names, per-unit costs, caps, `finder_order` |
| `accounts.py` | the only module that touches Attio inside `find` (reads only) |
| `apify.py` | async Apify run→poll→dataset seam |
| `run.py` / `roster.py` / `rank.py` / `convention.py` / `finders.py` / `verify.py` | legacy `run` path: roster→rank→convention→finders→verify |
| `mxprobe.py` | domain-MX accept-all probe (email waterfall free check) |

## Hard invariants

- **`find` batches cap at 25 accounts**; a bigger file is refused before any spend.
- **One label, one run** — `find` refuses if `runs/<date>-<label>-people.csv` already exists.
- **Searches are limited, banking is not** (Luka, 2026-10-12: "bank everyone found, searches are just
  limited" / "i dont want to pay for research and not save it"). Per account: E and O pulls return at most
  15 profiles, leasing is split into L (managers and above, 10) and A (agents, 5), X (owners) keeps 50.
  Everyone found is banked: `bank_per_level_cap` / `bank_per_account_cap` are `null` in `config.json`.
  `cap.py` remains as an off-by-default limit (set a number to turn it on; overflow would stop
  `cap:over_level_cap` / `cap:over_account_cap`). No size gate: big accounts are searched, only limited.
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

## Live gotchas

- Apify actor ids use `~` not `/` in the URL path (`apify.run_actor` handles it).
- `companyBatchMode` must stay snake_case `one_by_one` — copy from `config.json`, never retype.
- Apify runs are always async (poll+dataset); `run-sync` caps at 300s and only the run object carries `usageTotalUsd`.
- **Apify's bill lands after the run ends**: a fresh SUCCEEDED read shows $0 and no `chargedEventCounts`; events arrive about 3 s later, the dollar total about 10 s later. `run_actor` waits for them (up to 25 s) and prices from the events (`run_cost`). Before 2026-10-14 the logs undercounted Apify by about 30% a round. Every run carries `maxTotalChargeUsd` (what's left of the budget, minimum $0.05). A run that hits it ends SUCCEEDED with fewer items, silently.
- **Batched people search (`prepull`, `persona_pulls.batch`) is built but OFF.** The 2026-10-14 live test on 10 accounts was 60% cheaper ideally, but recall was 85% against single searches, losing real people including a founder (`context/research/cost-reduction-2026-10-14.md` §6). Don't enable it without a new test that clears 95% recall. find.sh doesn't call it.
- Roster/profile URNs (`ACwAA…`) never equal the resolver's output ids (`ACoAA…`) — `find` joins a URN to a banked person by name/no-space key (`merge.py`), never by id; the legacy `run` path's `rank.py` does the same by name within an account.
- Catch-all is decided by a 3-garbage-address control on vulnv (`convention.probe_catch_all`), not any single vendor field — a vendor's own "accept-all" answer has been wrong before.
- **Only a vendor's answer can be a miss; a refusal or credit exhaustion falls through to the next rung** (`finders.classify`). Misclassifying it as `not_found` locks a person out of lookup for 30 days. Vendor response shapes are adapter-specific, covered by `test_finders.py` fixtures.
- **`'Error'` vs `'Unknown'` on the catch-all control are different failures and grade differently.** `Error` = the control run failed outright; the row stops `verify:catch_all_probe_failed` and `catch_all` is never written back to Attio. `Unknown` = the control ran but was inconclusive; that's a flag (`verify:catch_all_unknown`), not a stop — the person keeps vulnv's own verdict. No named regression test pins this distinction (riskiest cut); full mechanics in `docs/legacy-run-path.md`.
- Writing the same Attio select value back does **not** re-date it — clear then re-set to bump `active_from` (`contact._same_grade`, guarded by `test_regrade_reads_fresh`).
- Company LinkedIn URLs keep `www.` — same rule as `tools/ingest/CLAUDE.md`.

## Docs

Build narrative, measured numbers, vendor bake-offs, and dated "fixed on
…" stories live in `tools/finder/docs/` and `context/history/`, not
here. Read the matching doc before changing the modules it covers.

| Doc | Covers |
|---|---|
| `docs/find-path.md` | find-path stations, vocabulary, the pre-check, personas strategy, cost model, gotchas, fixtures — in full |
| `docs/outputs.md` | the C1/C9 CSV contract, column by column |
| `docs/presence.md` | the `presence` command: Apify fields, pricing, the open Attio-field question |
| `docs/email-waterfall.md` | the three free email checks run before a paid vendor |
| `docs/legacy-run-path.md` | the `run` path: stations, commands, vendor HTTP shapes, catch-all Error/Unknown mechanics |

Dated incident write-ups (181-account audit, rank-cap postmortem,
pre-check accuracy, "Fixed 2026-xx" stories):
`context/history/finder-build-history.md`.
