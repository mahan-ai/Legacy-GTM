# 09 · Operating the loop as an agent

The operator of this system is a Claude Code session running a swarm of
subagents (Sonnet and Opus) through dynamic workflows. Nothing here assumes a
human at a terminal. A human sets the day's KPI in the planner sheet and gives
the go; the agent runs the day.

## What the agent must know before touching anything

1. `tools/CLAUDE.md` — the ledger law. Every tool is a ledger; every stop has a
   reason; a report that does not balance is a finding, not noise.
2. `context/process/decisions.md` — overrides older text. Today's hard rules:
   batches of 25 accounts, no more; keep running batches until every
   channel's E reaches its P; dry run is the default; `--apply` only where
   the day's go is recorded in `loop-ledger.md`.
3. `context/process/loop-ledger.md` — the memory outside any session. Read the
   State table first; append an entry after every step. Ledger and git win
   over anything remembered.
4. `context/process/15-process-upgrade-build.md` — the personas, the rules
   and the contracts C1-C7 every command below is built against (find
   output, banking, plan picks, contact step, sheet reads, allocation,
   persona from a title). This doc does not restate them.
5. `context/process/16-research-driven-allocation.md` — R1-R7: listing
   facts researched before allocation, campaign chains walked per pick, the
   facts riding the batch to Smartlead, and Luka's approval view in Attio.
6. `context/process/08-whole-loop-run.md` — the chain, step by step, and the
   funnel table shape.

## The day, as the agent runs it

Launch `context/process/workflows/daily-loop.js` with the Workflow tool:

    args: { repo: <abs path>, date: <YYYY-MM-DD>,
            apply: <true only with a recorded go>,
            max_batches: 20,
            label: <lowercase letters, digits, hyphens>,
            cohort?: <path to a cohort file; the day is exactly one batch>,
            max_push?: <integer; dispatch step only>,
            what_if_live?: <true treats Planning rows as Live in memory;
                            dry runs only, refused with apply>,
            post_summary?: <true posts the Slack summary; defaults to apply>,
            find_cap_usd?: <vendor cap per searched account on approved apply runs;
                            default 2; a dry run always uses 0> }

Before any LinkedIn push: `python3 -m tools.ingest.cutover --channel linkedin`
must show the LinkedIn rows ok (the planner's LinkedIn block and the go). It
is a read-only check the agent runs itself, on top of `daily-loop.js`'s own
steps, not something the workflow enforces for you. LinkedIn sends only
through the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider
`unipile`); its seats and pacing are the engine's own
(`12-linkedin-engine-prd.md` §2.3 and §4). `fleet seats` was HeyReach-only
and went with it (HeyReach retired 2026-09-24, decisions.md 2026-09-24 17:26).

Before the first step the workflow refuses a run with both `apply` and
`what_if_live`, a `label` that is not lowercase letters, digits and hyphens
(it names every run file), or a `date` that is not `YYYY-MM-DD`.

Per batch it does, through the tools' CLIs and nothing else. `<n>` is the
batch number and `<b>` stands for `loop-<label>-b<n>`; every command is a
ledger with a run report, and a report that does not balance stops the day:

| Step | Command | Model work |
|---|---|---|
| Sweep (step 0, once per day) | `python3 -m tools.ingest.sweep_completed --apply` | none |
| Plan 25 | `python3 -m tools.planner plan --accounts 25 --date <date> --label <b>-p1` (every plan passes `--date`, so its files carry the loop's date). The batch is then pinned to the accounts it picked with the cohort file `tools/planner/runs/<date>-<b>-cohort.txt`, and every later plan in the batch uses `--cohort` with it, so no step drifts onto other accounts. With a `cohort` arg, that file is the pin from the start. Every plan carries `--what-if-live` when `what_if_live` is set (dry runs only). Zero accounts stops the day | none |
| Find never-searched accounts | for each account the plan lists as never searched (`people_found_at` empty): `python3 -m tools.finder find --account <domain> --label <b>-find-<domain-slug> --cap-usd 2` (`find_cap_usd` overrides the 2); at most 25 per batch, 6 at a time. The vendors bill with or without `--apply`, so a dry run passes `--cap-usd 0`: every paid call (Apify, Exa, the cheap model) stops at the budget gate, nothing is paid, and every account ends `result:source_failed`, so there is nothing to bank and no second plan. An account is searched once and never re-searched. The per-account CSVs (paths from each run report's `report.people_csv` / `report.accounts_csv`) are merged into `tools/finder/runs/<date>-<b>-people.csv` and `-accounts.csv` | rules, plus the cheap model for team pages and ambiguous titles (inside the finder) |
| Bank | `python3 -m tools.ingest.run run tools/finder/runs/<date>-<b>-people.csv --source finder --accounts-file tools/finder/runs/<date>-<b>-accounts.csv --label <b>-bank [--apply]`: people are banked without emails and every searched account gets `people_found_at` | none |
| Plan again | only when a find ran: `python3 -m tools.planner plan --cohort <pin> --label <b>-p2`. The plan's `tools/planner/runs/<date>-<b>-p2-contact.json` (a JSON list of pick dicts, C3) lists the routed picks with no Verified or Catch-all email on file. Every plan also writes `<date>-<b>-<tag>-facts-needed.json` (`[{account_id, domain, names}]`): the accounts whose picks could reach a row needing listing facts; a plan that does not write it stops the day | none |
| Listing facts | only when the latest plan's facts-needed file lists accounts. First a fixed check (`python3 -c` in `daily-loop.js`, judged by the planner's own facts reader) writes `tools/planner/runs/<date>-<b>-l<k>-input.json`: the accounts no unexpired `listing_category` in any loop facts file covers. Every covering file is reused, never researched again (a fresh run moves `listing_days` on and resets an approval). Then, for the uncovered accounts only: `python3 -m tools.research listings prepare --accounts <that input file> --label <b>-listings` (its own research run, never the openers' label: `listings prepare` always opens a fresh run and the openers' `prepare` resumes one of its label) → one subagent per prompt file (up to 5 accounts each) researches the listings by the R5 method and writes the response the prompt names; one that wrote nothing is retried once → `python3 -m tools.research listings ingest <every prompt's response path> --run <the run id prepare printed>` writes the facts file `tools/research/runs/<run id>-facts.json` (R1). On an apply run any account left without a category (`listings:no_response`, `listings:bad_shape`, `listings:bad_input`) stops the day: its picks would fall to content. A dry run spawns no worker: ingest stops every account on its unread response file, the facts file holds no facts, and every chain falls to the row that needs no listing fact | Sonnet researches (Exa), one subagent per prompt file, approved apply runs only |
| Plan with facts | only when the listing step added a facts file: `python3 -m tools.planner plan --cohort <pin> --label <b>-f<k> --facts <file> [--facts <file> …]`: each pick walks its chain to the first row whose facts exist (R3). Every later plan in the batch passes every facts file the batch holds | none |
| Emails for picks | `python3 -m tools.finder contact --picks <the latest plan's contact.json> --label <b>-c<k> --cap-usd <$0.10 × picks> [--apply]`. A dry run passes `--cap-usd 0` (contact pays its vendors even without `--apply`), one round, no re-plan | none |
| Replace failed lookups | apply runs only. After every contact round, the last one too: re-plan with `--label <b>-r1` … `-r4` (plus every `--facts`), then the listing step again for any account a moved chain head now needs (a failed lookup brings in the next-best person and `Share %` re-allots the heads), then `contact` again (`-c2` … `-c4`) on the picks in the latest plan's `contact.json` that no earlier round tried (written to `tools/planner/runs/<date>-<b>-c<k>-input.json`), so a lookup that ended `api_error` or over budget is not paid for twice in a day; at most 3 replacement rounds. It stops early when no pick needs an email or no new person appears. A failed lookup is replaced by the next-best person at the same account and level | none |
| Final plan | `python3 -m tools.planner plan --cohort <pin> --label <b>-final` (plus every `--facts`), plus `--apply` on approved runs. It allots exactly as the latest plan did, so every account it needs listing facts for was researched by then. Its routing file carries each pick's facts (`person_vars`, `person_vars_expire`); the plan doc is copied to `tools/planner/runs/<date>-<b>-picks.json`. Nothing else plans before dispatch, because dispatch's write-back reads `<date>-plan.json` | none |
| Openers | where the final plan's research step names people (the copy uses `outreach_hook`): `python3 -m tools.research prepare identify --from <research.json>` → subagents write responses → `ingest identify` → `prepare write` → subagents → `ingest write` → `prepare judge` → Opus subagents → `ingest judge` → `stamp --apply` (a dry run prepares identify with `--offline`, so no Exa search is paid; otherwise unchanged; defaults carry the Exa spend cut: 3 results/3 searches per person, auto-downshifting to 2/2 once the run's average cost per person tops $0.20 after the first 5 people) | Sonnet writes, Opus judges, one subagent per prompt file |
| Render for approval | `python3 -m tools.ingest.review render <routing.json> --label <b>-review [--apply]`: every personalized pick (copy using a researched fact or a hook) is rendered, subject and step-1 body with its vars filled, into the person's `send_vars` and `review_email` (and `hook_status = draft` when the text changed) for Attio's "To approve" view (R7); Luka approves with `hook_status`. Any row stopped `review:failed` or `review:no_campaign_copy` stops the day before dispatch: that row keeps its earlier `send_vars` / `review_email`, and dispatch re-renders and holds any mismatch, so an approval of an older text never carries a new one out. A dry run renders and writes nothing. Skipped on a `what_if_live` run | none |
| Dispatch | `python3 -m tools.ingest.dispatch execute <routing.json> --label <b>-dispatch [--apply] --planner-run <final plan's run id>` (since 2026-10-15 `--planner-run` no longer writes E: the E cells are SUMIFS formulas over the Batches tab and `sheet.write_executed` refuses, `writeback:e_is_formula`; pre-flight inside; hook-lane leads are held by `gate:hook_not_approved` until stamped; a personalized pick Luka has not approved holds `push:review_pending`, one whose facts expired holds `push:fact_expired`; all expected, none a failure). Each pushed pick's facts go to Smartlead as custom variables (R4). Skipped on a `what_if_live` run: its routing file carries placeholder ids and is never a dispatch input | none |
| Dispatch, pilot cap | add `--max-push <N>` to bound this run's push stage to the first N routable people (`dispatch:pilot_cap`); everyone else stays queued for the next run (decisions.md 2026-09-16 "Pilot plan") | none |
| Activate | approved apply runs only, and only after a balanced dispatch that pushed someone: activate exactly the campaigns in that dispatch report's `needs_activation`, each on the provider its own channel names (unchanged rule; see the guardrails) | none |
| KPI | read P and E under today's date (header `<Mon D>`, P in that column, E in the next) from the month tab (`<Mon YYYY>`): the `Total` row for email and the `LinkedIn total` row for LinkedIn, found by label. Only channels with P > 0 count. A dry run adds the day's would-be pushes to E in memory. The day stops when every such channel has E ≥ P, when two batches in a row push nobody on an apply run (a pick held for approval, a hook, an email or a fact leaves its account Available and first in line, so the next batch picks it again), when no available accounts remain (the batch's p1 picked fewer accounts than it asked for), after one batch on a `cohort`, after one batch on a dry run (nothing was written, so a second batch would repeat the first), at `max_batches`, or when any step's report does not balance (sweep, plan, find, bank, listing facts, contact, openers, stamp, render for approval, dispatch, activation). It also stops when an apply run's listing research leaves an account without a category, and when the render for approval stops any row `review:failed` or `review:no_campaign_copy` | none |
| Slack summary (once per run) | `python3 -m tools.planner.summary --date <date> --label <label> --kpi '<P and E per channel>' --stop '<why the loop stopped>' [--post]`: built only from the day's run reports; one message per run to `SLACK_ALERTS_CHANNEL` via `SLACK_BOT_TOKEN`, and Slack's `ok:false` counts as a failure. Without `--post` it prints the text only. `--post` is passed when `post_summary` is true | none |

`python3 -m tools.planner loop` still drives the pre-2026-10-05 chain
(plan → `tools.finder run` refill → dispatch → KPI). It is not the path for
the persona chain; the workflow above is.

## Guardrails the agent enforces on itself

- Batch size is 25. The CLIs refuse more; do not work around them.
- Never activate a campaign, never delete in the sending provider, never push
  a lead past a pre-flight failure. A gate stop is the system working.
- `--what-if-live` never with `--apply`. The planner refuses the pair; the
  workflow refuses `what_if_live` on an apply run before any step runs.
- Emails are looked up for picks only. Nobody else's contact data is bought.
- Listings are researched only for the accounts a plan's facts-needed file
  lists, only on approved apply runs, and only when no unexpired fact
  exists for the account (facts expire 48 hours after they are found; until
  then every later run reuses them). Never invent a listing, a date or a
  day count.
- A personalized email goes out only after Luka approves it in Attio. A
  `push:review_pending` hold is the system working, not a failure.
- Any campaign edit pauses it on the sending provider (rename included);
  after an edit check status and re-activate only with a go.
- Instantly is history: no write of any kind goes there again
  (`decisions.md`, rule 12). Live sends run on Smartlead —
  `context/process/10-smartlead-migration.md`.
- LinkedIn campaigns are never activated on the email provider. A
  `needs_activation` entry with no channel (and no channel resolvable from
  the batch's own routing file either) is held, never guessed — activating
  a campaign on the wrong provider is unrecoverable.
- LinkedIn's go is recorded as two rows in `loop-ledger.md`, canonical
  format, one for the pilot and one for the day's quota:

      | <date> | linkedin go recorded | pilot, 10 connection requests, Unipile engine | Luka |
      | <date> | linkedin go recorded | day's quota, <N> connection requests, Unipile engine | Luka |

  Two gos, two rows — the pilot's go never covers the rest of the day.
- Vendor spend is reported per run; soft cap $0.10 per dispatched person.
- Secrets come from `.env` and are never printed. Reports live under
  `tools/<tool>/runs/` and are committed; nothing lives in a scratchpad.
- Every batch ends with one ledger entry: numbers, report paths, commit hash.

## What "the e2e test passed" means for the agent

One full day run, dry or live, where every run report under `tools/*/runs/`
dated that day balances, every batch produced its routing and dispatch
reports, hook-lane leads and personalized picks were held until approved
and released after, the
funnel table in `08-whole-loop-run.md` is filled from the reports, the
summary report `tools/planner/runs/<date>-loop-<label>-summary.json`
balances, and the KPI stop fired for the right reason (met, supply
exhausted, or max batches), recorded in the ledger.

## Checking the script and the day

- **Syntax of `daily-loop.js`.** The workflow runtime runs the script body
  inside an async function, and the script ends with `return summary`, like
  every script in `workflows/`. So `node --check` (module mode) always fails
  with "Illegal return statement"; that is not a bug. Check it the way the
  runtime parses it instead:
  `node -e "const s=require('fs').readFileSync(process.argv[1],'utf8').replace(/^export const meta/m,'const meta');new (Object.getPrototypeOf(async function(){}).constructor)('args','agent','parallel','pipeline','phase','log','budget','workflow',s)" context/process/workflows/daily-loop.js && echo syntax-ok`
  (it compiles the body without running it).
- **A look at the day.** `python3 -m tools.planner.summary --date <date>`
  with no `--label` prints one dry summary per loop that ran that day, and
  "no loop ran" (exit 0) when none did. It never posts: `--post` needs
  `--label`. The loop itself always passes `--label`, and there a label that
  left no reports exits 1.

## Handing back to the human

The Slack summary is the hand-back: accounts searched, people banked by
persona, picks by campaign against `Share %`, emails found against failed,
pushed, held by reason, spend, the KPI (E/P per channel), and why the loop
stopped. Add the ledger entry for the day. Then stop.
