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
| icp_status | select | In ICP, Borderline, Out - Commercial, Out - HOA, Out - STR, Out - Not PM, Out - Size, Unreachable, Unclassified | TAM website classifier | the verdict per account |
| icp_fit | select | Strong, Medium, Weak, Not ICP | nothing | unused |
| account_status | select | Not contacted, In outreach, Engaged, Meeting booked, Customer, Do Not Contact | nothing | where the sweep state belongs; not maintained today |
| account_tier | select | A, B, C | nothing | in the segment key, always blank |
| source_list | text | | ingest | which file or pull the account came from |
| last_contacted, last_enriched_at | date | | events (partly) | freshness |
| primary_location | location, SYSTEM | | Attio enrichment | city/state for copy variables |
| campaign_enrollments, signals | reference, multi | | Attio back-links | |
| tech_stack, est_installs_mo | select / number | AppFolio, Buildium, ServiceTitan, Aurora, OpenSolar | Solar era | legacy, ignore |

## People — Attio `people`

| Attribute | Type | Values | Writer | Role in the process |
|---|---|---|---|---|
| **name** | personal-name, SYSTEM | first, last, full | ingest, as components via PATCH | `{{firstName}}` in every email. A bare string lands in `first_name` too ("Mitch Walters," incident) |
| **email_addresses** | email, multi | | ingest, waterfall | the send address. `merge()` replaces the list wholesale; never rewrite when one exists |
| **email_verification** | select | Verified, Risky, Invalid, Unknown | verifier, bounce events | dispatch requires Verified. **No catch-all value yet** |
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

## Campaign Enrollments — custom object, one row per person per campaign

| Attribute | Type | Values | Writer | Role |
|---|---|---|---|---|
| **person**, company | reference | | dispatch | who and where |
| **campaign_name**, **instantly_campaign_id** | text | e.g. `PM/2026-09/podcast-invite` | dispatch | re-entry block keys on the last token of the name (the use case) |
| **enrolled_date** | date | | dispatch, **before** the Instantly push | the memory screening trusts |
| **outcome** | select | Active, Completed - no reply, Replied - positive, Replied - negative, Bounced, Unsubscribed, Paused, Meeting booked | event ingress | sequence lifecycle; Completed is what should start the cooldown |
| interest_status | select | Interested, Meeting booked, Meeting completed, Won, Not interested, Wrong person, Lost, Out of office | event ingress | Instantly's lead label |
| emails_sent, opens, clicks, replies, step_reached | number / text | | event ingress | engagement counters |
| first_sent, last_contacted, replied_date, ended_date | date | | event ingress | timeline |
| channel | select | Email, LinkedIn | dispatch | lane medium |
| instantly_lead_id, sending_inbox, heyreach_campaign_id | text | | event ingress | provider keys |

Event → field map (`tools/ingest/events.py`): `email_sent` → person.last_contacted, contact_status=In sequence, enrollment.emails_sent/first_sent · `email_bounced` → email_verification=Invalid, contact_status=Bounced, outcome=Bounced · `reply_received` → last_replied, replies · `lead_interested / not_interested / meeting_booked` → contact_status + interest_status + outcome · `lead_unsubscribed` → do_not_contact=true, outcome=Unsubscribed · `campaign_completed` → outcome=Completed - no reply, ended_date.

## Other objects and the list

| Object | Holds | Attributes that matter | State |
|---|---|---|---|
| Deals (`deals`) | opportunities | stage (status): Interested/Replied, Discovery Call, Audit Call, Close Call, Won 🎉, Lost · deal_source: Cold outreach, Inbound, Referral, Partner · lost_reason · next_step, next_step_date, opened_date | exists; not auto-created on positive reply yet |
| Signals (`signals`) | buying signals per person or company | signal_type (Hiring - PM / Leasing / Maintenance / Sales, New funding, Expansion, Portfolio, Other), strength, source, details, level (Company / Contact), signal_date | schema exists, nothing writes it |
| LinkedIn Activities (`linkedin_activities`) | HeyReach events | event_type, direction, content, occurred_at, heyreach_campaign, linkedin_url, lead | written by HeyReach webhooks |
| Users, Workspaces | Attio system objects | | not ours |
| **Campaign queue** (list `campaign_queue` on people) | who is eligible to dispatch | entry per person, no entry fields | written by ingest, drained by dispatch, swept by the ICP gate (`qualify sweep`) |

## What the schema is missing for the account-sweep process (2026-09-13 design)

1. **Account state for the sweep.** `account_status` exists with sales-stage values. The process needs Available, In sequence, Cooling, Engaged, Exhausted, plus a `next_sweep` date. Reuse the field with new options or add `sweep_state`.
2. **Slice on the person.** Function × seniority × approach as one value, so "4 active per account, distinct slices" is a query, not a computation.
3. **Catch-all as an email state.** `email_verification` needs a value for "address built, domain accepts anything" (19% of TAM domains).
4. **Bench flag on the person.** Found, not yet sent, which sweep it is reserved for.
5. **Email convention on the account.** The learned pattern (`flast`, `first.last`, …) so the finder never re-learns it, plus the catch-all probe result.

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
