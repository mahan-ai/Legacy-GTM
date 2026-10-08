# 15 · Process upgrade build (2026-10-05)

The build spec for the swarm. Design source: `context/outbound-2026-10.html` (six tabs, agreed with Luka) and `decisions.md` entries dated 2026-10-05. Evidence: `tools/finder/runs/2026-10-05-deep-merged.json` (87 executives, 69 emailable on the 25 test accounts), `tools/finder/runs/2026-10-05-persona-filter-runs.json` (tuned LinkedIn filters), `context/research/jev-typesafe-2026-10-05.md`.

## The chain after this build

find people once per account (4 persona LinkedIn pulls + team pages) → label persona → merge → Attio people bank (no emails; `companies.people_found_at`) → planner: daily total per channel → next 25 available accounts → one person per level per account, best first → split each persona by `Share %` over Live + Planning campaign rows (Planning share held) → picks → contact step: emails for picks only → a failed lookup is replaced by the next-best person at the same account and level → openers where the copy uses `outreach_hook` (unchanged) → pre-flight (unchanged) → Smartlead (unchanged). After the 7-day reply window and 14-day cooldown the account is available again and the next-best not-yet-contacted person per level is picked from the bank, paying only for the email lookup.

## Personas (Luka, 2026-10-05)

| Persona | Level | Who | Not included |
|---|---|---|---|
| C-suite | L4 | any department: Owner, Co-owner, Founder, Co-founder, President, CEO, COO, CFO, any Chief X Officer, Principal / Managing Partner / Managing Member of the firm, Broker-Owner, Designated or Managing Broker | franchise owners of separate locations, look-alike companies, side businesses, board members and advisors, title noise ("Talent Acquisition Partner", "Business Partner", "Development Partner") |
| Head of leasing | L3 | VP / Director / Head of Leasing | |
| Head of operations | L3 | general operations heads only: VP / SVP / EVP / Director / Head of Operations, regional variants | heads of property management, and heads of every other department |
| Leasing manager | L2 | leasing manager, leasing team lead | |
| Leasing agent | L1 | leasing agent, consultant, specialist, professional | |

Persona definitions live in `tools/finder/personas.json` so a strategy change is an edit, not code.

## Rules

- One person per level per account per cycle (`Rules` tab of the planner sheet: `Max people per level per account` = 1). Because every campaign row is one level, this also means no two colleagues ever share a campaign.
- Best first within a persona: the title priority list in `personas.json`, then a verified email already on file (cheaper), then record id.
- Re-sweep: people never contacted first; a person contacted before is eligible again only after 90 days with no reply (existing rule).
- Old lane tags (`slice` approach, `outreach_track`) are ignored for choosing a campaign.
- Contact data only for picks.

## Contracts (every package builds against these; change one only through the orchestrator)

**C1 · Finder find output** (WP-A writes, WP-B reads). `python3 -m tools.finder find --accounts-file PATH | --account DOMAIN [--fixtures DIR] --label L [--cap-usd N]` writes `tools/finder/runs/<date>-<label>-people.csv` with columns exactly: `first_name,last_name,full_name,job_title,linkedin,company_domain,company_name,persona,target_level,role_type,found_via,source_list` (linkedin may be blank; no email columns; one row per person after dedupe), and `tools/finder/runs/<date>-<label>-accounts.csv` with columns `record_id,company_domain,people_found` listing EVERY account searched (zero included), plus its ledgered run report. An account is searched only when every source that applies ran: one where a pull or the website step could not run (budget, actor, model or Exa failure) is left out of the accounts CSV, so C2 never stamps it and it comes back, while its found people are still in the people CSV (2026-10-08). `target_level` follows the persona table. `role_type` uses Attio's existing options (C-suite → Executive / Owner unless the title names a department; heads and leasing staff → Operations or Leasing). `found_via` is `linkedin`, `website` or `linkedin, website`. `source_list` is `finder-persona-<date>`.

**C2 · Banking** (WP-B). `python3 -m tools.ingest.run run PEOPLE.csv --source finder --accounts-file ACCOUNTS.csv [--apply]` accepts persona rows with no email and no LinkedIn: identity is LinkedIn URL, else email, else normalised full name + company domain. Writes person `persona`, `found_via` (merged comma list), `target_level`, `role_type`, `job_title`, `linkedin`, company reference, `bench = true`; never queues a person without a verified email; writes `companies.people_found_at = today` for every account in the accounts file. Existing people keep their emails and history.

**C3 · Plan picks** (WP-C writes, WP-B and WP-D read). Each pick in the plan file carries: `record_id, account_id, level, persona, campaign_ids` (exactly one), `use_cases`, `needs_contact` (true when no Verified/Catch-all email on file). The plan also writes `tools/planner/runs/<date>-<label>-contact.json` = the picks with `needs_contact` true, and lists accounts that need a find run (`people_found_at` empty) in its refill output.

**C4 · Contact step** (WP-B). `python3 -m tools.finder contact --picks tools/planner/runs/<date>-<label>-contact.json --label L [--apply] [--cap-usd N]` (the `contact` subcommand is registered in `tools/finder/__main__.py` by WP-A and implemented in `tools/finder/contact.py` by WP-B): per pick, the email convention on the company, then the finder waterfall in `config.json` order, then the vulnv verifier with the garbage-address catch-all control; at most one catch-all address per account per cycle. Under `--apply` it writes the email, `email_verification` and `contact_checked_at = today` to the person and adds a found person to the Campaign queue; a failed lookup writes `contact_checked_at` (and `email_verification = Invalid` when the verifier says invalid). Report `tools/finder/runs/<date>-<label>-contact.json`, one row per pick with outcome `found_verified | found_catch_all | not_found | invalid | catch_all_cap | api_error` and cost; ledgered with its own closed vocabulary.

**C5 · Sheet reads** (WP-C). Campaigns tab `Share %` (header-resolved; blank on Archived rows); `Department` may hold a comma list (`Leasing, Operations`); `Rules` tab key/value rows; month tab daily total P from the `Total` row (email) and `LinkedIn total` row; E keeps being written to the lane rows as today.

**C6 · Allocation** (WP-C). For a batch: candidates are banked people at the picked accounts with a persona, not do-not-contact, not in a live sequence, and either never contacted or contacted 90+ days ago with no reply; a person whose `contact_checked_at` is within 30 days and who has no Verified/Catch-all email is skipped (lookup already failed). Choose at most `Max people per level per account` per level per account, best first. Group the chosen people by persona; the eligible rows for a persona are the Live and Planning rows at its level whose Department matches (L4 rows match any department; a Head of operations matches a row whose Department list includes Operations). Quota per row = largest-remainder rounding of `Share %` × group size, using the shares of Live + Planning rows only. People allotted to a Planning row are held (stay banked, not picked). Assign people to rows by smooth weighted round-robin in best-first order, never giving a person a row whose copy-angle (use case) they already received. Trim the batch's picks to the channel's remaining daily total, proportionally to the shares. Every person arrives at the ledger and lands in exactly one bucket with a declared reason.

**C7 · Persona from a title** (WP-A writes, WP-C reads). `tools/finder/persona.py` exposes a pure, rules-only function `persona_for_title(job_title: str) -> tuple[str | None, str]` returning (persona or None, reason code), driven by `personas.json`, no network and no model. The planner uses it to derive a persona for banked people who predate this build (persona blank), and the orchestrator uses it for a one-off persona backfill. Department matching (C6) compares a row's Department values to the person's `role_type` (`Operations`, `Leasing`, `Executive / Owner`, ...), not to the router's old Ops/Leasing/Maintenance tokens.

## Work packages (parallel, disjoint files)

| WP | Owns | Builds |
|---|---|---|
| A · Persona finder | `tools/finder/` except `contact.py` and `test_contact.py`; `context/process/02-find-people.md` | the four persona pulls from `config.json` (E seniority CXO + Owner/Partner; L title "Leasing"; O seniority VP + Director AND title "Operations"; X owner titles excluding seniority 310/320), the team-page reader (fetch the usual paths, one Exa site search fallback, cheap model extraction of name + title via `tools/ingest/llm.py`), persona labelling (rules from `personas.json`, model tail only for ambiguous titles), merge and dedupe, the `find` CLI per C1, the `contact` subcommand stub per C4 |
| B · Bank + contact | `tools/ingest/` (sources, normalize, resolve, write, queue, pipeline, run, reasons, tests, CLAUDE.md); `tools/finder/contact.py`, `tools/finder/test_contact.py`; `context/process/03-ingest-people.md` | C2 and C4 |
| C · Planner allocator | `tools/planner/` except `summary.py` and its test; `context/process/04-decision-layer.md` | C3, C5, C6; account pick order prefers accounts with banked, not-yet-contacted target people and flags accounts never searched; a dry-run-only `--what-if-live` flag that treats Planning rows as Live in memory (refuses `--apply`) for proofs |
| D · Operator loop | `context/process/workflows/daily-loop.js`, `context/process/08-whole-loop-run.md`, `context/process/09-agent-operator.md`, `tools/planner/summary.py`, `tools/planner/test_summary.py` | the daily loop on the new chain: sweep → plan → find for accounts never searched (≤25, parallel) → ingest → plan → contact for picks → re-plan to replace failed lookups (at most 3 rounds) → openers where needed → stamp → dispatch → activate (approved apply runs only) → KPI from the Total rows → one Slack summary per day via `SLACK_BOT_TOKEN` to `SLACK_ALERTS_CHANNEL` (`summary.py`, dry by default) |

## Guardrails for every agent

- Touch only the files your package owns. Another package is editing the same working tree at the same time.
- Never pass `--apply`; never call a paid vendor (Apify, Findymail, Prospeo, Anymailfinder, vulnv, Exa) from tests or acceptance; tests use fixtures and make no network calls. Read-only Attio and Google Sheet reads are allowed in acceptance dry runs. The cheap model (`tools/ingest/llm.py`, OpenRouter) may be called in acceptance with a hard cap of $1 per package.
- The ledger law (`tools/CLAUDE.md`): every station balances, every stop has a declared reason, every run persists a report.
- Never commit or push; the orchestrator verifies and commits.
- If something needs a decision only Luka can make, stop and report it; never guess.
