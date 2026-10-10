# CRM schema — what Attio holds and which fields drive the process

Pulled from the live Attio API on 2026-09-14 (`GET /objects`, `/attributes`,
`/options`). Re-pull rather than trust this page when a field matters; the
command is at the bottom. **Bold rows are the fields the process decisions
hinge on today.** "Writer" is the part of the system that sets the value.

Companions: `system.md` (how the machine uses these), `crm-schema` section
of `tools/ingest/CLAUDE.md` (write gotchas), `history/status.md` (state).

## Accounts — Attio `companies`

| Attribute | Type | Values | Writer | Role in the process |
|---|---|---|---|---|
| **domains** | domain, multi | | ingest, `learn_domains` | the join key for everything: people finder, waterfall, catch-all probe, dedupe |
| **name** | text | | ingest, TAM import | display only. ~79% of pre-Sept accounts hold the domain string here; never match on it |
| **linkedin** | text | company page URL | ingest, TAM import | the roster key (Apify by company URL). 48 of 50 sampled accounts have it |
| **employee_range** | select, SYSTEM | 1-10, 11-50, 51-250, 251-1K, 1K-5K, 5K-10K, 10K-50K, 50K-100K, 100K+ | Attio enrichment, TAM import | ICP gate size band (11-50, 51-250). Weak: 4 of 50 sampled were mis-sized |
| **niche** | select, multi | Property Management, Real Estate Brokerage, Solar, HVAC, Logistics, Franchise, Veterinary, Funeral Homes, Self-storage, Dental, Medical Staffing, Other | classification swarm | ICP gate (`icp.json`) |
| **sub_niche** | select, multi | Third-party PM, Owner-operator, PM - General, Residential - Single Family, Residential - Multifamily, HOA / Community Association, Commercial / Retail, Short-Term Rental, Student Housing, Affordable / Section 8, Other | classification swarm | segment key; lane copy applicability. Two taxonomies (operator model + property type) share one field, see `research/sub-niche-strategy-2026-09-06.md` |
| icp_status | select | In ICP, Borderline, Out - Commercial, Out - HOA, Out - STR, Out - Not PM, Out - Size, Unreachable, Unclassified | TAM website classifier; the ingest stamp / identity run write Unreachable (2026-10-05); the identity run writes the batch pre-check's ICP verdict (In ICP / Out - ...) on blank accounts only (2026-10-08, `tools/finder/docs/find-path.md`, "The pre-check before a batch picks") | the verdict per account. Unreachable also means binned: the finder could not confirm the account's identity (Luka, 2026-10-05: "just bin them"); the planner never picks it (`accounts:unreachable`) |
| icp_fit | select | Strong, Medium, Weak, Not ICP | nothing | unused |
| account_status | select | Not contacted, In outreach, Engaged, Meeting booked, Customer, Do Not Contact | nothing | sales-stage field, still unmaintained; not the sweep state — see `sweep_state` below |
| account_tier | select | A, B, C | nothing | in the segment key, always blank |
| source_list | text | | ingest | which file or pull the account came from |
| last_contacted, last_enriched_at | date | | events (partly) | freshness |
| primary_location | location, SYSTEM | | Attio enrichment | city/state for copy variables |
| campaign_enrollments, signals | reference, multi | | Attio back-links | |
| tech_stack, est_installs_mo | select / number | AppFolio, Buildium, ServiceTitan, Aurora, OpenSolar | Solar era | legacy, ignore |
| **sweep_state** | select | Available, In sequence, Engaged, Cooling, Exhausted, Blocked | nothing (sweep, planner — not built) | the account-sweep state; the sweep and the account picker (`04-decision-layer.md` node 2) read this field and nothing else |
| **next_sweep** | date | | nothing (sweep, planner — not built) | when a Cooling account becomes Available again |
| **catch_all** | select | Yes, No, Unknown | nothing (sweep, planner — not built) | domain probe result; companion to `email_convention` |
| **email_convention** | text | e.g. `first.last`, `flast`, `first` | nothing (sweep, planner — not built) | the learned pattern, so the finder never re-learns it |
| **people_found_at** | date | | persona people search (2026-10-05) | people are found once per account; a later sweep picks from the bank instead of searching again |
| **people_found** | number | | persona people search (2026-10-05) | target people the last search found; 0 = nobody, the planner skips the account (`accounts:nobody_found`); clear both fields to search it again |

## People — Attio `people`

| Attribute | Type | Values | Writer | Role in the process |
|---|---|---|---|---|
| **name** | personal-name, SYSTEM | first, last, full | ingest, as components via PATCH | `{{firstName}}` in every email. A bare string lands in `first_name` too ("Mitch Walters," incident) |
| **email_addresses** | email, multi | | ingest, waterfall | the send address. `merge()` replaces the list wholesale; never rewrite when one exists |
| **email_verification** | select | Verified, Risky, Invalid, Unknown, Catch-all | verifier, bounce events | dispatch requires Verified |
| **job_title** | text, SYSTEM | | ingest | source of level and role |
| **target_level** | select | L1, L2, L3, L4 | `enrich.target_level` regex | lane routing; ICP gate requires it |
| **role_type** | select | Executive / Owner, Operations, Sales & BD, Finance, Property Management, Leasing, Maintenance / Facilities, Admin / Office, Other | enrich | the function half of a slice |
| **seniority** | select | Owner/Founder, C-suite, VP/Director, Manager, IC | enrich | segment key; overlaps target_level |
| **outreach_track** | select | Podcast, Mentorship, Content advice, Advisor, Direct Sale, Not assigned | research pass | the lane; third part of the segment key |
| **outreach_hook**, outreach_evidence | text | | research pass | `{{outreach_hook}}` in L3/L4 copy, stored lowercase-first, plus its source URL |
| **company** | reference, SYSTEM | | ingest | ties the person to the account |
| linkedin | text, SYSTEM | person URL | ingest, slug resolve | URL-path finders, current-employer check |
| **do_not_contact** | checkbox | | unsubscribe event, manual | hard stop |
| contact_status | select | Not contacted, In sequence, Replied - positive, Meeting booked, Replied - negative, Bounced, Unsubscribed, Do Not Contact, Contacted - no reply | event ingress | per-person state, maintained by webhooks |
| last_contacted, last_replied | date | | event ingress | recency |
| next_eligible, last_touched | date | | nothing | built for cooldown, never wired |
| department, role_level, email_provider, linkedin_connections | select / number | | nothing | unused |
| campaign_enrollments, signals, linkedin_activities | reference, multi | | Attio back-links | |
| **slice** | text | `function/level/approach`, e.g. `Leasing/L2/sales` | `tools/ingest/schema.py backfill-slice`, finder later | makes "4 active per account, distinct slices" a query, not a computation |
| **bench** | checkbox | | nothing (sweep, planner — not built) | found, not yet sent |
| **sweep_no** | number | | nothing (sweep, planner — not built) | which sweep the person is reserved for |
| **hook_status** | select | none, draft, approved, rejected | the hook stamp (`tools.research stamp`) and `tools.ingest.review render` write draft; Luka sets approved or rejected | node 6 of `04-decision-layer.md`, the research trigger; pre-flight's hook approval; since R7 (2026-10-05) also the one approval switch for every research-personalized email (`review_email`) |
| **persona** | select | C-suite, Head of leasing, Head of operations, Leasing manager, Leasing agent | persona people search (2026-10-05) | which campaign family the person can enter; the Share % split groups people by it |
| **found_via** | text | comma list: `linkedin`, `website` | persona people search | which sources found the person, to measure each source |
| **contact_checked_at** | date | | contact step (emails for picks only, 2026-10-05) | a pick whose lookup failed is skipped for the next-best person instead of paying for the same lookup again |
| **send_vars** | text | JSON object | `tools.ingest.review render` (R4, 2026-10-05) | every Smartlead variable for the person's next email in one field (Luka: no Attio field per variable), plus `_campaign` (the campaign row it was written for) and `_expires_at` (earliest research expiry). Dispatch sends its keys, never the `_` ones, and only when `_campaign` is the person's routed campaign |
| **review_email** | text | | `tools.ingest.review render` (R7, 2026-10-05) | the personalized email Luka approves in the "To approve" view: subject and step-1 body of the pick's campaign, variables filled. Approval is `hook_status = approved`, and means approved for exactly this text: dispatch pushes a research-personalized pick only when its own render equals this field. Review only: the send uses `send_vars`, never this text |

`send_vars` and `review_email` (R4/R7, `context/process/16-research-driven-allocation.md`;
decisions.md 2026-10-05, "exactly two new people fields, ever") are declared
in `tools/ingest/schema.py` and created on the next human-approved
`schema apply --apply`; until then `schema check` lists them missing and
every research-personalized pick holds `push:review_pending`.

## Campaign Enrollments — custom object, one row per person per campaign

| Attribute | Type | Values | Writer | Role |
|---|---|---|---|---|
| **person**, company | reference | | dispatch | who and where |
| **campaign_name**, **instantly_campaign_id** | text | e.g. `PM/2026-09/podcast-invite` | dispatch | re-entry block keys on the last token of the name (the use case) |
| **enrolled_date** | date | | dispatch, **before** the sending-provider push (Instantly historically, Smartlead today) | the memory screening trusts |
| **outcome** | select | Active, Completed - no reply, Replied - positive, Replied - negative, Bounced, Unsubscribed, Paused, Meeting booked, **Never sent** | event ingress; **`Never sent` written by `Dispatcher`'s rollback** | sequence lifecycle; Completed is what should start the cooldown; `Never sent` closes an enrollment whose push failed at the provider (added WP15, 2026-09-16) so screening and the planner's `tried_use_cases` ignore it, and `account_state.account_view()` does not count it toward In sequence |
| interest_status | select | Interested, Meeting booked, Meeting completed, Won, Not interested, Wrong person, Lost, Out of office | event ingress | the sending provider's lead label |
| emails_sent, opens, clicks, replies, step_reached | number / text | | event ingress | engagement counters |
| first_sent, last_contacted, replied_date, ended_date | date | | event ingress | timeline |
| channel | select | Email, LinkedIn | dispatch | lane medium |
| **provider** | select | `instantly`, `smartlead` (plus the legacy `heyreach` option, which stays in Attio and is never deleted); `unipile` is declared in `tools/ingest/schema.py` and created on the next human-approved `schema apply --apply` | dispatch, at enrollment time (added WP15, 2026-09-16) | which sending-provider adapter wrote this row; lets a mixed history (Instantly rows, Smartlead rows) be told apart without guessing from which id column is populated. A LinkedIn enrollment carries `unipile`: the LinkedIn engine (Unipile + Convex, `tools/linkedin/`, provider `unipile`) is the only LinkedIn path |
| instantly_lead_id, sending_inbox, **smartlead_lead_id, smartlead_campaign_id** | text | | event ingress | provider keys. The two Smartlead columns sit beside their Instantly counterparts — same type, same writer, nothing renamed and no history moved. Documentation only here: the attribute itself is created by `tools.ingest.schema apply --apply` (WP15), not by this page. A LinkedIn engine enrollment writes no provider-id column: its `campaign_name` is its identity |
| heyreach_campaign_id | text | | nothing (legacy) | legacy attribute: HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26). It stays in Attio and nothing writes it; only `tools/ingest/sweep_completed.py` reads it, so old LinkedIn rows without a `channel` value still close on the 21-day horizon |

Event → field map (`tools/ingest/events.py`): `email_sent` → person.last_contacted, contact_status=In sequence, enrollment.emails_sent/first_sent · `email_bounced` → email_verification=Invalid, contact_status=Bounced, outcome=Bounced · `reply_received` → last_replied, replies · `lead_interested / not_interested / meeting_booked` → contact_status + interest_status + outcome · `lead_unsubscribed` → do_not_contact=true, outcome=Unsubscribed · `campaign_completed` → outcome=Completed - no reply, ended_date. Auto-reply (out of office, left the company, blocked) → contact_status=Contacted - no reply, an Active enrollment closes outcome=Completed - no reply + ended_date. Every Smartlead event, onto its own campaign's enrollment (2026-10-08): smartlead_lead_id; sends and replies also sending_inbox and step_reached (the sequence step as text, forward only). The person is found by the enrolled address (`sl_lead_email`) first, the replying address last; a reply nobody matches alerts in Slack.

Smartlead's own event names map into the same eight internal names above,
never a ninth: `EMAIL_SENT` → `email_sent`; `EMAIL_REPLY` / `EMAIL_REPLIED` /
`LEAD_REPLIED` → `reply_received`; `EMAIL_BOUNCE` / `EMAIL_BOUNCED` /
`LEAD_BOUNCED` → `email_bounced`; `LEAD_UNSUBSCRIBED` → `lead_unsubscribed`;
`LEAD_CATEGORY_UPDATED` → one of the three interest events, resolved through
`tools/ingest/smartlead_categories.json`. `FIRST_EMAIL_SENT` is never
subscribed and never produces an event — it fires on step 1 alongside
`EMAIL_SENT` and would double-count `emails_sent`. Smartlead has no
`campaign_completed` event at all, so `outcome = 'Completed - no reply'`,
`ended_date`, and the 14-day cooldown come from `tools/ingest/sweep_completed.py`'s
daily sweep rather than from a webhook event. A vendor category string is
**never** written into `interest_status` directly — it is a closed select
and a bad option cannot be un-created — the value written is always the
internal event name (`lead_interested` / `lead_not_interested` /
`lead_meeting_booked`), the same as every other provider.

## Other objects and the list

| Object | Holds | Attributes that matter | State |
|---|---|---|---|
| Deals (`deals`) | opportunities | stage (status): Interested/Replied, Discovery Call, Audit Call, Close Call, Won 🎉, Lost · deal_source: Cold outreach, Inbound, Referral, Partner · lost_reason · next_step, next_step_date, opened_date | exists; not auto-created on positive reply yet |
| Signals (`signals`) | buying signals per person or company | signal_type (Hiring - PM / Leasing / Maintenance / Sales, New funding, Expansion, Portfolio, Other), strength, source, details, level (Company / Contact), signal_date | schema exists, nothing writes it |
| LinkedIn Activities (`linkedin_activities`) | LinkedIn engine events | event_type, direction, content, occurred_at, linkedin_url, lead, **provider_event_id**; `heyreach_campaign` is a legacy attribute (HeyReach retired 2026-09-24; it stays in Attio and nothing writes it) | written by the LinkedIn engine's Attio mirror (`tools/linkedin/convex/attio.ts`), never by `events.py`; **provider_event_id** (text, create-only, D6/D7 2026-09-17) is the mirror's dedupe key, created by `tools.ingest.schema apply --apply` 2026-09-18 |
| Users, Workspaces | Attio system objects | | not ours |
| **Campaign queue** (list `campaign_queue` on people) | who is eligible to dispatch | entry per person, no entry fields | written by ingest, drained by dispatch, swept by the ICP gate (`qualify sweep`) |

## The five sweep fields — created 2026-09-14

1. **Account state for the sweep** — `sweep_state` (select) on companies: Available · In sequence · Engaged · Cooling · Exhausted · Blocked. Plus `next_sweep` (date). A new field, not a reuse of `account_status`: `account_status` keeps its sales-stage values and is still unmaintained; the sweep and the account picker read `sweep_state` and nothing else.
2. **Slice on the person** — `slice` (text), written as `function/level/approach`, e.g. `Leasing/L2/sales`, `Ops/L4/podcast`, `Maintenance/L2/sales`. The function half uses the router's tokens (Ops, Leasing, Maintenance) from `04-decision-layer.md`, not the raw `role_type` value, because `role_type` values contain slashes and because a slice the router cannot route is useless. The approach half is read from the person's `outreach_track` (`OUTREACH_TRACK_TO_APPROACH` in `schema.py`: Direct Sale → sales, Podcast → podcast, Mentorship → mentorship, Content advice → content) — **not** a hardcoded value. It was hardcoded to `"sales"` until the WP2 review (2026-09-14) caught two failures that come from it: the value would have been wrong and permanent for every non-sales person (`slice:already_set` never lets this tool correct one later), and two L3/L4 people at one account in different lanes would collapse onto the same `.../sales` slice, breaking the "distinct slice per active person" rule. Fixed by reading the real lane instead of guessing it.
3. **Catch-all as an email state** — `Catch-all` added as a fifth option on `email_verification`; the existing Verified / Risky / Invalid / Unknown are untouched. Companion field `catch_all` (select: Yes · No · Unknown) on companies holds the domain probe result.
4. **Bench flag on the person** — `bench` (checkbox) and `sweep_no` (number).
5. **Email convention on the account** — `email_convention` (text), e.g. `first.last`, `flast`, `first`.
6. **Hook status on the person** — `hook_status` (select: none · draft · approved · rejected) on people. This is node 6 of `04-decision-layer.md`, the field the gap list never named but the design implied.

Created by `python3 -m tools.ingest.schema apply --apply` on 2026-09-14 under
the `decisions.md` authority ("Attio schema: swarm applies it — create-only,
idempotent script"). The tool is create-only and idempotent — a second run
changes nothing and says so; `check` re-verifies without writing and now
genuinely fails (exit 1, `ok: false`) if a field goes missing, gets archived,
or gets recreated with the wrong type — it used to hardcode `ok: true` and
always exit 0. Run reports are in `tools/ingest/runs/`, one file per run
(`<date>-<label>-<HHMMSS>.json`) so two same-day runs can no longer overwrite
each other's evidence, which is what happened to the creating run above —
the surviving `2026-09-14-schema-apply.json` under the old naming is actually
the second, idempotent, `no_changes: true` run.

**Not done, and the L4 story corrected:** the `slice` backfill over existing
people was measured dry on 2026-09-14 at 3,960 people passing (21,568 with
`target_level` set, 17,608 stopped) and NOT applied — it is over the
3,000-person gate on `backfill-slice --apply`. Open for Luka: raise the gate,
or run it as-is once he says go.

That 3,960/17,608 split was measured **before** the WP2 review fix above, when
`approach` was still hardcoded to `"sales"` and every L4 person (17,315 of the
17,608 stopped) was blanket-deferred with `slice:level_deferred` because there
was no way to represent a podcast or mentorship slice at all. L4 is not a
fringe band to defer — `enrich.py` assigns it to owner/founder/principal/CEO
titles, and that population is exactly who podcast and mentorship route to
(`04-decision-layer.md`: "~10 L4 to podcast/mentorship", "the L3/L4 pool is
split 50/50 between the two lanes"). Post-fix, `slice_for` computes a real
slice for an L4 person once their `outreach_track` is set (e.g.
`Ops/L4/podcast`); an L4 with no `outreach_track` yet stops at
`slice:no_outreach_track` instead — the research pass hasn't reached them,
not "held back on purpose." Re-running the dry backfill after the research
pass has written `outreach_track` will show a different, likely much larger,
passing count than 3,960.

**Open issue for Luka — "Advisor" vs "Mentorship":** `outreach_track`'s live
options (pulled above) include both "Mentorship" and "Advisor" as separate
values, but only the two live personalised-lane campaigns are named
`podcast-invite` and `advisor-invite` (see `tools/ingest/instantly_setup.py`
and the 2026-09-08 cross-lane-exclusion incident), while every design doc
(`04-decision-layer.md`, `decisions.md`) calls that second lane "mentorship"
and never mentions "Advisor." `schema.py`'s `OUTREACH_TRACK_TO_APPROACH` map
deliberately leaves "Advisor" unmapped rather than guess it means
"mentorship" — a wrong guess would burn a permanent, uncorrectable slice into
every Advisor-tracked person once `backfill-slice` runs. Luka's call: is
"Advisor" the old name for the same lane as "Mentorship" (fold it into the
`mentorship` approach token), or a distinct fifth lane the Campaigns tab
doesn't route yet?

## Re-pull

```bash
set -a && source .env && set +a
PYTHONPATH=. python3 -c "
from tools.ingest.attio import Attio; a=Attio(dry_run=True)
for o in a._request('GET','/objects')['data']:
    print('==', o['api_slug'])
    for at in a._request('GET', f\"/objects/{o['api_slug']}/attributes\")['data']:
        if not at.get('is_archived'): print(' ', at['api_slug'], at['type'], 'SYS' if at.get('is_system_attribute') else 'custom', 'multi' if at.get('is_multiselect') else '')"
```
