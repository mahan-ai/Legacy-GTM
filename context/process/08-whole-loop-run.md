# 08 · The whole loop, run end to end

Every tool in one chain on 25 accounts at a time. People are found once per
account and banked in Attio without emails; the planner picks one person per
level per account and splits each persona across campaigns by `Share %`;
Claude researches each picked account's listing (with days, no days, none)
before allocation, and each pick walks its campaign chain to the first row
whose facts exist; emails are looked up for those picks only, and a failed
lookup is replaced by the next-best person at the same account and level;
every personalized email is rendered into Attio for Luka's approval before
dispatch. Dry everywhere a send could happen. The push to the sending provider (Smartlead, 2026-09-16;
Instantly gets no further writes, `decisions.md` rule 12) waits for Luka's
"go". Every stage balances under the law (`e2e-tests.md`), and the day ends
with one Slack summary. The personas, rules and contracts C1-C7 are in
`context/process/15-process-upgrade-build.md`, and research before
allocation (R1-R7) is `context/process/16-research-driven-allocation.md`;
this doc does not restate them. The agent's view of the same day is
`09-agent-operator.md`.

## Batch rule

25 accounts per batch, never more (decisions.md, 2026-09-15). A day is a loop
of batches: the first plan picks 25 available accounts, the batch is pinned
to them with a cohort file, and every later step in the batch works on those
25 only. After dispatch the KPI is read against the day's total per channel
(the month tab's `Total` row for email, `LinkedIn total` for LinkedIn), and
the next 25 start while any channel with P > 0 is short and available
accounts remain. Accounts never searched are searched once, inside the batch
that picks them; banked people are consumed one per level per account per
cycle.

## The chain

`<n>` is the batch number, `<b>` stands for `loop-<label>-b<n>`, `<k>` is the
contact round (in `l<k>` and `f<k>`, the batch's listings round). The
workflow that runs it is
`context/process/workflows/daily-loop.js`.

| # | Step | Command | Writes | Report |
|---|---|---|---|---|
| 0 | Sweep (once per day) | `python3 -m tools.ingest.sweep_completed [--apply]` | closes finished enrollments, starts account cooldowns | its run report under `tools/ingest/runs/` |
| 1 | Plan 25 and pin the batch | `python3 -m tools.planner plan --accounts 25 --date <date> --label <b>-p1` (every plan passes `--date <date>`) (`--what-if-live` on dry runs only, on every plan) | nothing in Attio; the pin `tools/planner/runs/<date>-<b>-cohort.txt` | `tools/planner/runs/<date>-<b>-p1.json`, `<date>-plan.json`, `<date>-routing.json`, `<date>-<b>-p1-facts-needed.json` (every plan writes its own) |
| 2 | Find never-searched accounts (≤25, 6 at a time) | `python3 -m tools.finder find --account <domain> --label <b>-find-<domain-slug> --cap-usd 2` (dry run: `--cap-usd 0`) | nothing in Attio; vendors bill with or without `--apply`, so a dry run's cap 0 stops every paid call and pays nothing | per account `tools/finder/runs/<date>-<b>-find-<domain-slug>-people.csv`, `-accounts.csv` and run report; merged into `tools/finder/runs/<date>-<b>-people.csv` and `-accounts.csv` |
| 3 | Bank the people | `python3 -m tools.ingest.run run tools/finder/runs/<date>-<b>-people.csv --source finder --accounts-file tools/finder/runs/<date>-<b>-accounts.csv --label <b>-bank [--apply]` | people (persona, found via, level, no email) and `companies.people_found_at` | `tools/ingest/runs/<date>-<b>-bank.json` |
| 4 | Plan again (only when step 2 ran) | `python3 -m tools.planner plan --cohort <pin> --label <b>-p2` | nothing | `tools/planner/runs/<date>-<b>-p2.json`, `<date>-<b>-p2-contact.json`, `<date>-<b>-p2-facts-needed.json` |
| 5 | Listing facts (only when the latest plan's facts-needed file lists accounts) | first the check: a fixed `python3 -c` (in `daily-loop.js`) reads that plan's facts-needed file and every loop facts file (`tools/research/runs/*-loop-*-listings*-facts.json`, this run's and earlier runs'), judges them with the planner's own reader, writes the accounts no unexpired `listing_category` covers to `tools/planner/runs/<date>-<b>-l<k>-input.json` and names the files to reuse. Then, only for those accounts: `python3 -m tools.research listings prepare --accounts <that input file> --label <b>-listings`, one Claude worker per prompt file (up to 5 accounts each; approved apply runs only; a worker that wrote nothing is retried once), then `python3 -m tools.research listings ingest <every prompt's response path> --run <the run id prepare printed>` | nothing in Attio: the facts ride the batch (R1) | `tools/research/runs/<run id>/` (prompts, responses), `<run id>-facts.json`, `<run id>-listings-prepare.json` and `-ingest.json` (a later round in the batch: `<b>-listings-2`, …) |
| 6 | Plan with facts (only when step 5 added a facts file) | `python3 -m tools.planner plan --cohort <pin> --label <b>-f<k> --facts <file> [--facts <file> …]`: each pick walks its chain to the first row whose facts exist (R3); every later plan in the batch passes every facts file the batch holds | nothing | `tools/planner/runs/<date>-<b>-f<k>.json`, `<date>-<b>-f<k>-contact.json` |
| 7 | Emails for picks (dry: `--cap-usd 0`, one round) | `python3 -m tools.finder contact --picks <the latest plan's contact.json> --label <b>-c<k> --cap-usd <$0.10 × picks> [--apply]` | email, `email_verification`, `contact_checked_at`; a found person joins the Campaign queue | `tools/finder/runs/<date>-<b>-c<k>-contact.json` |
| 8 | Replace failed lookups (apply only: ≤3 replacement rounds) | after every contact round, the last one too: re-plan `--cohort <pin> --label <b>-r1` … `-r4` (plus every `--facts`), then steps 5 and 6 again for any account a moved chain head now needs, then step 7 again on the picks in the latest plan's `contact.json` no earlier round tried (`tools/planner/runs/<date>-<b>-c<k>-input.json`); stops when no pick needs an email, no new person appears, or after round 4's re-plan | as steps 5 to 7 | `tools/planner/runs/<date>-<b>-r<k>.json` and its `-contact.json`; contact reports as step 7 |
| 9 | Final plan | `python3 -m tools.planner plan --cohort <pin> --label <b>-final [--facts <file> …] [--apply]` (the last plan before dispatch, because dispatch's write-back reads `<date>-plan.json`) | dry: nothing; `--apply`: In sequence and hook stamps, E only after a real dispatch | `tools/planner/runs/<date>-<b>-final.json`, `<date>-plan.json` (copied to `<date>-<b>-picks.json`), `<date>-routing.json` (with `person_vars` and `person_vars_expire`), research file |
| 10 | Openers where the copy uses `outreach_hook` | `python3 -m tools.research prepare identify --from <research.json> --label <b>` (`--offline` on a dry run: no Exa spend), then the Claude Code agents write and judge, then `ingest` and `stamp` (`--apply` stamps `hook_status`) | Attio `outreach_hook`, `hook_status` | `tools/research/runs/<date>-<b>/` |
| 11 | Render personalized emails for approval (R7; skipped on a `what_if_live` run) | `python3 -m tools.ingest.review render <routing.json> --label <b>-review [--apply]`; any row stopped `review:failed` or `review:no_campaign_copy` stops the day before dispatch (that row keeps its earlier `send_vars` / `review_email`; dispatch re-renders and holds any mismatch) | `--apply`: the person's `send_vars` (every variable, plus `_campaign` and `_expires_at`), `review_email`, and `hook_status = draft` when the text changed, shown in Attio's "To approve" view; Luka approves with `hook_status`; dry: nothing | `tools/ingest/runs/<date>-<b>-review.json` |
| 12 | Dispatch, dry | `python3 -m tools.ingest.dispatch execute <routing.json> --label <b>-dispatch --planner-run <final plan's run id>` (pre-flight runs inside; `--max-push <N>` on pilot runs; skipped on a `what_if_live` run, whose routing file carries placeholder ids). A personalized pick Luka has not approved holds `push:review_pending`, one whose facts expired holds `push:fact_expired`: both expected, never failures | nothing | `tools/ingest/runs/<date>-<b>-dispatch.json` |
| 13 | **Luka's go** | the same command with `--apply` | leads into the sending provider (Smartlead, `SENDING_PROVIDER=smartlead`) with each pick's facts in `custom_variables`, enrollments, sweep_state, sheet E column | same |
| 14 | Activate what received leads | for every campaign in the dispatch report's `needs_activation`: the provider's activate call (Smartlead API for email, the `unipile` provider for LinkedIn); verify the status reads `active` | campaign status | ledger entry per activation |
| 15 | KPI | read P and E under today's date from the month tab's `Total` (email) and `LinkedIn total` rows; channels with P > 0 only | nothing | the batch's ledger entry |
| 16 | Slack summary (once per run) | `python3 -m tools.planner.summary --date <date> --label <label> --kpi '<P and E per channel>' --stop '<why the loop stopped>' [--post]` | one message to `SLACK_ALERTS_CHANNEL` with `--post`; dry prints only | `tools/planner/runs/<date>-loop-<label>-summary.json` |

To look at a day by hand, `python3 -m tools.planner.summary --date <date>` (no
`--label`) prints a dry summary for every loop that ran that day and never
posts. How to syntax-check `daily-loop.js` (plain `node --check` cannot pass
on a workflow script): see `09-agent-operator.md`.

No run of this chain has been measured yet (2026-10-05); the funnel table
below is the WP8 baseline of the chain before it.

Steps 3, 7, 9 and 11 write only in an approved apply run. Step 13 only on
the word "go" in the thread, recorded in the ledger; step 14 only in the same
approved run, and only for the campaigns that report names.

## Research before allocation, approval before dispatch

Which campaign a person gets depends on what research finds about their
account (`16-research-driven-allocation.md`). Every plan writes
`<date>-<label>-facts-needed.json`: the accounts whose picks could reach a
row needing listing facts. Only those accounts are researched (step 5), and
only when no unexpired fact exists for them yet: listing facts are valid
until `expires_at` (48 hours after they are found), and until then any
loop's facts file is reused, never researched again. A fresh run would
move `listing_days` on by a day (or name another listing), the render would
change, and an email Luka approved would go back to draft. Step 5 runs
under its own research label (`<b>-listings`), apart from the openers' run
(`<b>`): `listings prepare` always opens a fresh run, the openers' `prepare`
resumes one of its label, and a shared label would mix the two runs' state.

Step 5 runs again after every re-plan (step 8). A failed email lookup
brings in the next-best person, `Share %` re-allots the chain heads, and a
head can land on an account nobody researched; unresearched, its pick
would walk past the sales rows to content. Allotment never depends on
facts, so the re-plan after step 5 keeps the same heads, and the final plan
allots exactly as the latest plan did: every account it needs is
researched by then.

On an approved apply run, an account that comes back from listing research
without a category (a worker failed twice, or a prompt was left out:
`listings:no_response`, `listings:bad_shape`, `listings:bad_input`) stops
the day. The walk cannot tell it from an account with no listing, and
its picks would go to content with no review hold and then sit out the
cycle.

A dry run spends nothing on listing research: prepare writes the prompts,
no worker runs, ingest stops every account on its unread response file
(`listings:bad_shape`), the facts file holds no facts, and every chain falls
to the row that needs no listing fact (content), unless an apply run
already holds unexpired facts for that account. The chain walk is still
exercised end to end.

Every personalized pick is rendered into Attio before dispatch (step 11).
Dispatch pushes only the ones Luka has approved in the "To approve" view;
the rest hold `push:review_pending` and go on a later run once approved,
while their listing facts are unexpired (the later run reuses them, so the
render is unchanged and the approval stands). A pick still unapproved when
its facts expire is researched again and its new text goes back to draft.
On an apply run, two batches in a row that push nobody end the day: a held
pick's account stays Available and first in line, so further batches
would only pick the same accounts again.
`python3 -m tools.planner loop` still drives the pre-2026-10-05 chain (finder
`run` refill) and is not the path for this one.

## Push, then activate

The sending provider refuses to activate a campaign with no leads, and any
edit to a campaign pauses it if it's active — true on Instantly and on
Smartlead alike. So a new campaign is a Draft until its first push;
pre-flight flags it (`preflight:draft_needs_activation`) instead of failing
it, dispatch (steps 12 and 13) lists it under `needs_activation`, and the
activation step (14) activates exactly those campaigns after the push, in
the same approved apply run. Dispatch never activates anything
itself. Instantly is history from the cutover on — no write of any kind
goes there again (`decisions.md`, rule 12); live pushes and activations run
against Smartlead (`context/process/10-smartlead-migration.md`).

## What "green" means

- Every stage of every report balances; every stop carries a reason from
  that tool's closed list; no row is counted in two terminal buckets.
- The funnel table below is filled from the reports, not from memory.
- The summary report `tools/planner/runs/<date>-loop-<label>-summary.json`
  balances, and the Slack message says the same numbers.
- Emails were looked up only for picks: every row in a contact report is a
  pick from that batch's plan, and nobody else's contact data was bought.
- Vendor spend per dispatched person ≤ $0.10 soft cap (reported, not enforced).
- Nothing was pushed, activated or deleted in the sending provider without a
  go. Instantly is history — no write of any kind goes there again
  (`decisions.md`, rule 12); live activity runs on Smartlead.

## Funnel table — the WP8 baseline on the pinned cohort (2026-09-15, Instantly-era measurement)

These are the WP8 baseline numbers on the pinned cohort
`tools/planner/runs/2026-09-15-cohort.txt`, and they are the range WP15's
whole-loop dry run is measured against (`context/process/decisions.md`,
2026-09-15 19:25: one cohort, nothing else). Pulled from the two persisted
run reports named below, not from memory.

**Dated, 2026-09-15, before the move off Instantly.** The last row's "zero
`route:campaign_failed_preflight`" reflects the 57 Instantly inboxes live
that day; it is not a Smartlead number. The range stays the acceptance bar
because it measures the planner/dispatch logic, not the provider. See
`e2e-tests.md`'s WP15 sections for the Smartlead dry runs measured against
it, including the clean re-run that reached this same 25 → 100 → 82 shape.

| Stage | Arrived | Passed | Stopped | Top stop reasons |
|---|---|---|---|---|
| planner · demand (lanes) | 5 | 4 | 1 | one live lane closed for this cohort |
| planner · accounts | 25 | 25 | 0 | — |
| planner · fill (bench candidates → picked) | 319 | 100 | 219 | slice_taken, no_email, catch_all_cap, not_verified, account_cap |
| planner · route | 100 | 82 | 18 | route:sub_niche_excluded (commercial/retail-only accounts, the tab's exclusion) |
| planner · research (people still needing a hook) | 43 | 0 | 43 | held for hooks this cycle; 24 already-approved hooks from an earlier pass cover the rest of the routed picks |
| dispatch · batch (queue → this batch's allowlist) | 3,228 | 94 | 3,134 | `dispatch:not_in_batch` (the rest of the queue, left for a later batch) |
| dispatch · route | 94 | 81 | 13 | `route:unrouted_segment` |
| dispatch · pre-flight | 81 | 35 | 46 | 26 `preflight:hook`, 20 `gate:hook_not_approved` |
| dispatch · would push (dry) | 35 | 35 | 0 | zero `route:campaign_failed_preflight` |

Sources: `tools/planner/runs/2026-09-15-cohort-dry-4.json` (demand, accounts,
fill, route, research stages) and `tools/ingest/runs/2026-09-15-cohort-go-dry.json`
(dispatch, route, preflight, push stages). Both reports balanced at every
stage.

## Known gaps recorded at WP8 (2026-09-15)

- Legacy enrollment names (`podcast-invite`, `advisor-invite`,
  `dom-owner-report`) must map to their use-case tokens wherever "already
  been through this use case" is decided (`dispatch.use_case_token`,
  planner route) — one table, one place.
- `instantly_setup.PM_CAMPAIGNS` and the cleanup keep-list should read
  `campaign_reconcile.tab_campaign_ids` so the 35 campaigns are the authority.
- Content campaigns carry `COPY PENDING` and their tab rows are TRUE (Luka,
  11:10): pre-flight needs a `gate:copy_pending` refusal (sequence subject or
  body contains COPY PENDING) so nobody is pushed into placeholder copy; the
  routing check already stops them. Approving the content copy and PATCHing
  it into the three Draft campaigns clears both.
- Fleet capacity is 57 inboxes until the 162 disconnected ones return
  (Luka, 2026-09-15: not a blocker).

## Pilot: the first 10 leads through Smartlead (2026-09-16 plan)

Runs once, at the US morning (09:00 America/Detroit = 17:00 Dubai), after Luka has put mailboxes into Smartlead. Two gos: one for the 10, one for the rest.

| # | Step | Command / evidence | Who |
|---|---|---|---|
| 1 | Mailboxes present | `python3 -m tools.ingest.fleet report` shows the accounts; then `fleet warm --apply` (warmup on), `instantly_setup --provider smartlead --apply` (shared pool on all 35, BCC crm@naironai.com, 35 distinct staggered starts); `campaign_reconcile --provider smartlead` shows configured 35/35 | operator |
| 2 | Go checklist | `python3 -m tools.ingest.cutover --label pilot` → fleet rows ok, routing 35/35, webhook 855794 ok; Slack row may stay blocked | operator |
| 3 | Go line | Luka appends the go row to `loop-ledger.md` (format in `decisions.md`, 2026-09-16 08:39 entry), scoped "pilot, 10 leads" | Luka |
| 4 | Pilot run | `daily-loop.js` with `cohort: tools/planner/runs/2026-09-15-cohort.txt, apply: true, max_batches: 1, max_push: 10, label: pilot` → sweep, plan, hooks (approved ones already stamped), dispatch pushes the first 10 routable leads, activates only the campaigns that received them, writes E back | operator |
| 5 | Proof | Smartlead: 10 leads across the named campaigns, those campaigns ACTIVE; first `EMAIL_SENT` deliveries reach Attio through the webhook (person.last_contacted, enrollment.first_sent); funnel table posted in the ledger | operator |
| 6 | Second go | Luka records the go for the rest; same run without `max_push`; the 20+ people stopped `dispatch:pilot_cap` are picked up first | Luka, then operator |

Warmup note: Smartlead recommends two to three weeks of warmup before volume; a 10-lead pilot on fresh mailboxes is a deliverability risk Luka accepts knowingly, or the pilot waits for pre-warmed mailboxes.

## Pilot: the first 10 connection requests through HeyReach (2026-09-16 plan) — superseded 2026-09-24

HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26); LinkedIn's first live day is the LinkedIn engine's stage 0 (Unipile + Convex, `tools/linkedin/`, provider `unipile`), per `12-linkedin-engine-prd.md` §9.5.

`fleet seats` and `campaign_reconcile --provider heyreach` no longer exist.
