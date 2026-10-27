# Nairon Q3 outbound system — the process

One loop, read left to right and then back around: **accounts in Attio →
find people → ingest people → decision layer → personalize (L3/L4 only) →
Instantly → events back into Attio → 3-week sweep → decision layer again.**
The planner's daily demand per lane decides how many accounts open each day;
Attio holds every fact; nothing is sent that is not verified and gated.

Each section below is one Markdown file, in process order. Every file states
**current state** (what runs today) against **designed state** (what it
should become), because the two are easy to confuse and the gap is the work.

| # | Section | File | State today |
|---|---|---|---|
| 1 | CRM schema | `01-crm-schema.md` | built; all sweep fields live; enrollment gained provider fields 2026-09-16 (`status-board.md` §1) |
| 2 | Find people | `02-find-people.md` | built (`tools/finder/`), live on 25-account batches (`status-board.md` §2) |
| 3 | Ingest people | `03-ingest-people.md` | built, ledger-backed, 44+ tests (`status-board.md` §3) |
| 4 | Decision layer | `04-decision-layer.md` | built (`tools/planner`); routing reads Smartlead ids from column K (`status-board.md` §4) |
| 5 | Personalize | `05-personalize.md` | built (`tools/research`); discover blocked on Exa credits (`status-board.md` §5) |
| 6 | Instantly, the dispatch | `06-instantly-dispatch.md` | built; sending runs on Smartlead through the provider layer since 2026-09-16, Instantly kept for history only (`status-board.md` §6, `10-smartlead-migration.md`) |
| 8 | The whole loop, run end to end | `08-whole-loop-run.md` | the WP8 chain, funnel table, the go gate |
| 14 | LinkedIn engine review pack | `14-linkedin-engine-review-pack.md` | brief, reading order, critique questions and open items for Luka's architect |
| 13 | LinkedIn engine setup | `13-linkedin-engine-setup.md` | the accounts Luka creates: Convex deployment, Unipile workspace, the throwaway seat, Slack |
| 12 | LinkedIn engine PRD | `12-linkedin-engine-prd.md` | our own sequencer on Unipile: safety model, governor, architecture, build plan; canary on Mahan's throwaway |
| 11 | LinkedIn channel contract (HeyReach-era design, superseded 2026-09-24) | `11-linkedin-heyreach.md` | §1 still describes how the LinkedIn lane plugs into planner, route, dispatch and pre-flight; HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26), and the LinkedIn engine (row 12) is the only LinkedIn path |
| 10 | Smartlead migration | `10-smartlead-migration.md` | provider layer, the six packages WP10–WP15, cutover checklist; sending runs on Smartlead from 2026-09-16 |
| — | **Running batches today** | `batch-runbook.md` | the current way: pick → find → bank → v5 workflows in parallel → LinkedIn queue → approve → sequential dispatch → E write-back; scripts in `workflows/batch/` (2026-10-10) |
| 9 | Operating the loop as an agent (superseded by `batch-runbook.md`) | `09-agent-operator.md` | the 2026-09 design: `workflows/daily-loop.js`, which nobody runs anymore |
| 19 | Firm-level reply rule | `19-firm-reply-rule.md` | designed 2026-10-25, deferred by Luka: what one person's reply does to colleagues in every lane (options A/B/C) |
| 7 | Post-reply system | later | replies to humans, bounces, unsubscribes, deals |
| 8 | 3-week account sweep | later | state machine and refill |
| 9 | Find accounts system | later | TAM pulls, classification, import |

Status of every node in one place: `status-board.md`. How the build proves itself: `e2e-tests.md`. How it gets built: `implementation-plan.md`. The build loop's own memory, outside any session: `loop-ledger.md`.

## The rules the whole system obeys (Luka, 2026-09-13)

1. **4 active people per account at most, each in a different slice** (function, seniority or approach). Two leasing managers at the same firm: no.
2. **Open deals, live threads and DNC skip the account.**
3. **7-day reply window, then a 14-day cooldown**, then the account can be swept again for another 4. The same person may enter a second lane only after 90 days and a non-reply.
4. **Everyone found is written to Attio**, with or without an email.
5. **No Instantly credits for leads, accounts or verification.** Pay-per-use providers preferred; subscriptions only when utilization is confident.
6. **Verify every address with a third party before it is sent**, and never send from a binary "verified" on a catch-all domain.
7. **Design is checked as a diagram before code is written.**
8. **Dispatch volume is never throttled by sending capacity**; Instantly schedules. Target ~15,000 fresh contacts a month.
9. **Catch-all domains are sent, one per account per cycle, as their own state.** Partnerships lane is dropped until it has an audience; mentorship is an equal split of the L3/L4 pool with podcast.

All decisions with their date: `decisions.md`.

## The numbers at a glance, measured 2026-09-10 to 09-13

| Unit | Expectation |
|---|---|
| One account | ~30 staff on the roster, ~4 to 10 ranked into slices, ~2.6 emailable senior people on run one, ~$0.15 |
| One batch of 25 accounts | ~70 dispatched across four lanes, ~20 benched for the next sweep, ~5 accounts produce nothing, ~$6 |
| 1,000 ranked names | ~350 send-ready verified emails, ~65 more on catch-all domains, ~$16 |
| 5,000 accounts | 200 batches, first pass ~23 working days at 600 sends a day, ~14,000 dispatched, ~$1,200 usage plus ~$100 a month in subscriptions |

## How to read the state labels

- **Built**: code in `tools/`, tests, ran on real data.
- **Practised**: done by hand or by a Claude session more than once, repeatable, not a tool.
- **Measured**: numbers exist from a real run on our accounts.
- **Designed**: a decision was made and written down, no code.
- **Proposed**: my suggestion, not yet decided by Luka.

10. **Batches of 25 accounts, no more** (Luka, 2026-09-15). The day's KPI is the P per lane in the planner sheet; the loop works it 25 accounts at a time and repeats until E reaches P or supply runs out. Never a bigger batch, however far behind the KPI.
11. **Four emailable people per account, about 100 contacts per batch** (Luka, 2026-09-15). A batch that pushes 21 is a defect, not a supply fact: the finder keeps enough candidates and the loop refills every picked account to 4 before dispatch.
12. **Smartlead is the sending provider; Instantly is history** (Luka, 2026-09-15). All 35 campaigns live in Smartlead with the tab's exact names and the copy doc's verbatim copy, every A/B variant included, plain text, day 0/3/8. No write of any kind goes to Instantly again. Webhooks enter through the Vercel proxy (`/api/webhook?source=smartlead`), not the Lambda URL. `SENDING_PROVIDER=smartlead` selects the provider; dry run stays the default and `--apply` needs the approval in `decisions.md`.
