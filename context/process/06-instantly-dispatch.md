> **This document is the historical record of the Instantly-era dispatch**
> and remains accurate for `InstantlyProvider`, which still reads Instantly
> for history. From the cutover go, the system **sends on Smartlead** — see
> `context/process/10-smartlead-migration.md`. No write of any kind goes to
> Instantly again (`decisions.md`, rule 12).

# 6 · Instantly: the dispatch

**Job:** put gated people into the right Instantly campaign with every Attio
fact riding along, let Instantly pace the sending inside the fleet's
capacity, and get every event back into Attio.

**State: built, with two capacity checks still designed.** Dispatch, the
enrollment-first ordering, the pre-flight campaign checks and the event
ingress all ran on batch 4 (10 pushed, 116 s, zero post-push fixes). What
is not built: the capacity and lead-cap checks, seed-testing as a step,
mailboxes on the 8 sales campaigns, and the planner write-back.

## The four nodes (the consolidated view; the detailed table below keeps every sub-step)

| # | Node | Owns | State |
|---|---|---|---|
| 1 | Gate | campaign readiness (delays, `bcc_list`, senders, copy), lead-cap guard, lead asserts (verified or catch-all within cap, one first name, one per company, not in any Instantly campaign, ICP, hook approved, bench re-verified if over 30 days) | built; lead cap, catch-all cap, bench age, hook_status designed |
| 2 | Enroll and push | enrollment row → Instantly insert with all Attio facts → dequeue, one transaction | built |
| 3 | Send | Instantly's pacing inside the window, steps day 0/3/8, BCC to Attio | built on podcast; sales campaigns need mailboxes |
| 4 | Events back | 8 webhooks → `events.py` → person and enrollment fields; cooldown start and planner write-back | built; cooldown and write-back designed |

No code changes are implied by this view: every built check keeps running
where it is; the consolidation only assigns each rule one owner. (Luka,
2026-09-14: merge code later, iteratively, after the first full loop runs.)

## Inputs and outputs

| In | Out |
|---|---|
| routed people from the decision layer: person id, campaign ids, variables | enrollment row in Attio, created before the push |
| Campaigns tab rows with Status = Live | a lead in Instantly with `firstName`, `lastName`, `companyName` and ~25 custom variables |
| Instantly fleet state: inboxes, daily limits, workspace lead count | webhook events into `events.py`, then Attio person and enrollment fields |

**`routing.json` carries the batch, not just the segments** (2026-09-15):
alongside the `{segment key: {campaigns, require}}` entries the planner
writes one reserved top-level `"people"` key — the sorted Attio person record
ids of that batch's picks — and dispatch pushes only those, stopping every
other queue entry `dispatch:not_in_batch`, because routing is by segment
while the population is the whole Campaign queue and a 25-account batch
otherwise held 791 people against decisions.md's "batches of 25 accounts, no
more". A routing with no `people` key sweeps the queue exactly as before.

## The nodes

| # | Node | Module | What happens | Current | Designed |
|---|---|---|---|---|---|
| 1 | Campaign readiness | `preflight.py` campaign checks | exists; status Active or Paused; step delays `[3, 5, 0]`; `bcc_list` contains crm@; named senders assigned; copy present with resolvable variables | **built**, refusal per campaign | a row on the Campaigns tab may only be flipped to Status = Live after this passes; `python3 -m tools.ingest.preflight CAMPAIGN_ID` is the button |
| 2 | Seed test | | dropped by decision 2026-09-14; pre-flight's campaign checks carry the delay and BCC invariants | | |
| 3 | Capacity | none | fleet capacity is **reported, never enforced**: Instantly schedules and rolls over, overfilling beats underfilling (decided 09-14). The workspace lead cap is a guard: refuse a batch that would exceed it | **not built** | lead-cap guard in pre-flight; cleanup of old-niche leads in WP6 |
| 4 | Lead readiness | `preflight.py` lead checks | verified email; single-token first name; one person per company per run; **not already in any Instantly campaign**; ICP; hook approved when the copy needs it | **built**, 10 of 10 passed on batch 4 | add account state and slice checks from the decision layer |
| 5 | Enroll first | `dispatch._enroll_and_push` | enrollment row: person, company, campaign name and id, `enrolled_date`, `outcome = Active`, `channel = Email` | **built** | unchanged; this ordering is why screening can be trusted |
| 6 | Push | `Instantly.add_lead` | email, first and last name, company name, and every non-empty Attio fact as a custom variable (`{{outreach_hook}}`, `{{company_city}}`, …); Instantly takes scalars only | **built**, 25 variables measured | unchanged; new personalization is an Attio write plus a line of copy, never a deploy |
| 7 | Dequeue | `queue.py` | remove the person from the Campaign queue | **built** | unchanged |
| 8 | Send | Instantly | campaign paces inside its window: 7 days, 09:00 to 18:00 Detroit, 12-minute gap plus up to 5 random, ESP matching, text only, unsubscribe header, steps on day 0, 3, 8 | **built** on the podcast campaign, 47 senders | one shared mailbox pool on every campaign (decided 09-14); the swarm configures drafts, creates the split and content campaigns, assigns the pool |
| 9 | Events back | 8 Instantly webhooks → `gtm-ingest` Lambda → `events.py` | `email_sent`, `email_bounced` → email Invalid, `reply_received`, interest labels, `lead_unsubscribed` → DNC, `campaign_completed` → row closed | **built**, all 8 active | `campaign_completed` also starts the account's 21-day cooldown |
| 10 | Emails into Attio | `bcc_list` crm@ | every send lands in the person's Attio timeline | **built**, verified with a live send | unchanged |
| 11 | Write back | none | executed count per lane to the planner's E column; account state → In sequence | **not built** | one write after node 7 |

## Capacity, the two walls

| Wall | Today | At 600 new a day | When it bites |
|---|---|---|---|
| Fleet sends | 225 inboxes, ~1,839 a day: Zoho 147 × 2, SMTP 57 × 20, Microsoft 21 × ~19 | ~1,800 a day by week two once three steps stack | week two |
| Workspace leads | 18,712 of 25,000 used, ~6,300 free | 600 a day | **about 10 working days** |

Decided 2026-09-14: free slots by exporting each non-PM campaign marked DONE
or Paused to CSV in the repo, then deleting its leads. Attio keeps the
enrollment history. Fleet capacity is not a gate.

## Live campaign facts, 2026-09-09

| Campaign | Status | Leads | Senders | Notes |
|---|---|---|---|---|
| `PM/2026-09/podcast-invite` | Active | 29 | 47 | delays `[3, 5, 0]`, `bcc_list` crm@, 2 replies, 0 bounces |
| `PM/2026-09/advisor-invite` | Paused | 2 | | paused after the 09-07 incidents |
| 8 sales campaigns, Leasing / Maintenance / Ops | Draft | 0 | **none** | cannot go live until mailboxes are assigned |

## What one batch of 25 accounts looks like here

~70 routed → ~65 pushed after pre-flight, ~2 minutes → first sends the same
day inside the window → follow-ups on days 3 and 8 → replies mostly inside
48 hours of each step → enrollment rows closed by `campaign_completed` on
day 8 → accounts into Cooling for 21 days. Expected bounce rate under 3%,
since every address passed a third-party verifier.

## Invariants that burned us and are now enforced

1. Step `delay` means days to wait **after** a step; `[0, 3, 5]` sent steps 1 and 2 twenty minutes apart. Correct is `[3, 5, 0]`.
2. BCC is `bcc_list`; the legacy `bcc` key is always null and silently fails, and the enrollment counters keep moving so the gap is invisible.
3. A person in any other Instantly campaign is refused; enrollment history alone cannot see other lanes.
4. Enrollment row before push, never after.

### Campaign fleet, realized 2026-09-15

`tools/ingest/campaign_reconcile.py` made Instantly match the Campaigns tab:
35 rows → 35 campaigns with the exact tab names (24 sales across L2/L3/L4,
4 podcast, 4 mentorship, 3 content), the 10 pre-existing campaigns renamed
(`PM/2026-09/podcast-invite` → `podcast/L4/Owner/11-250/podcast`,
`PM/2026-09/advisor-invite` → `mentorship/L4/Owner/11-250/mentorship`, the
eight `Ops/…`, `Leasing/…`, `Maintenance/…` drafts → `sales/…`), 25 created
as clones of a sibling's sending configuration, ids written back to column B
(that run predates the 2026-09-30 Status-column insert; Instantly id is
column C today).
The three content campaigns carry a `COPY PENDING` placeholder step until the
content copy is approved; the routing check refuses them until then. Its dry
run is the routing e2e test (`e2e-tests.md`). Gotcha recorded there: any
campaign PATCH pauses the campaign, rename included. Follow-ups: source
`instantly_setup.PM_CAMPAIGNS` and the cleanup keep-list from
`campaign_reconcile.tab_campaign_ids`; map the legacy enrollment names
(`podcast-invite`, `advisor-invite`, `dom-owner-report`) to their use-case
tokens in one place before WP8's routing relies on "already been through".
