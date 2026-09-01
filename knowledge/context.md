# GTM context — what an agent needs in order to operate

The operating picture for Nairon go-to-market. Numbers below were verified
**2026-08-31** unless noted. When they drift, update this file — do not leave
agents fishing through session logs.

Companions: [`status.md`](status.md) (live vs not) · [`systems.md`](systems.md)
(outreach machine) · [`sourcing/target-roles.md`](sourcing/target-roles.md) (the 29 roles).

---

## Who we sell to

**Niche:** US **property management** (pivoted from solar on 2026-08-04).

**ICP, as stored facts (not compiled into code):**

- Company is a PM firm (niche / sub-niche on the Attio company).
- Size band **10–250 employees** (`employee_range`). ~65% of US PM firms are
  under 5 people; a finder with no size signal is mostly junk.
- People in the **29 target roles** (L1–L4). L0 titles we classify if they
  arrive; we never go looking for them.

Sub-niches we actually hold include PM-General, multifamily, SFR, HOA /
community association, commercial/retail, short-term rental, affordable /
Section 8, student housing. Residential NAICS 531311 is the TAM denominator
most account-gap numbers use; HOA, commercial, and STR are **not** 531311.

**Do not put “in ICP” on a record.** Store `employee_range`, niche, title,
seniority, role_type. Notion decides what is in play this week.

---

## The numbers that explain every priority fight

| Fact | Number | Why it matters |
|---|---|---|
| TAM (SUSB, NAICS 531311, residential PM) | **6,724** firms | Account-gap denominator |
| In-ICP companies we hold | **904** (≈**603** residential) | Coverage is **~9%**, not 13% |
| People at those accounts | **~1.5 / company**; 73% hold exactly one | Contact gap, not a labelling gap |
| People with no job title | **1,019 of 1,337** in one census | Enrich backfill unlocks ~34 sendable people — not the lane |
| Already contacted | **~97%** of held people | Queue is empty because we already wrote |
| Sendable people in CRM | **~11** | Why the outreach machine is idle |
| In-ICP target population (roles × 10–249 emp) | **145,975** people | [`sourcing/target-roles.md`](sourcing/target-roles.md) |
| Instantly capacity | **~225** mailboxes, **~1,840** emails/day | Sending is not the constraint |
| Campaign queue | **10** entries (Attio list) | Staged, not sent |
| Cooling-off | `next_eligible` = last touched + **90 days** | Instantly backfill pushed the refill wave to late October |

**The machine works. The top of the funnel does not.** Pick a supply lane
(accounts vs contacts), not another outreach feature, unless a human says
otherwise. Contacts is the cheaper measured lane: ~$0.005 per usable person on
accounts we already hold; 904 × ~14 people ≈ 12,000 leads in the departments
campaigns are written for.

---

## Who owns what

```
find companies / people     (unbuilt finders)     → Attio facts
        │
   ingest tool              (built)               → Campaign queue
        │
   Hive dispatch agent      (specced, not wired)  → Instantly / HeyReach
        │
   webhooks                 (built)               → Attio facts again
```

| System | Owns | This repo's job |
|---|---|---|
| **Attio** | Facts: companies, people, enrollments, queue membership, touch dates | Read/write via named helpers; never wipe fields |
| **Notion** | Decisions: ICPs, campaign rows, channel, required variables, copy | Read at run time. Do not hard-code ICP tables |
| **Hive** | Judgement: segment → campaign, VIP nominations | Expose tools; do not implement the agent here |
| **gtm-hub** | Plumbing + this operating manual | Move data, enforce safety, remember what we learned |

Notion page types (Team / Context / Systems / Instructional / Record) and hub
rules: [`conventions/notion.md`](conventions/notion.md).

---

## People we actually want

29 roles, three search clusters. Full table: [`sourcing/target-roles.md`](sourcing/target-roles.md).

| Cluster | Examples |
|---|---|
| Ops & leadership | Property / community / regional manager, director of ops, VP PM, COO, president, owner, principal broker |
| Leasing & growth | Leasing consultant / manager, BD manager, owner relations, client success |
| Maintenance & finance | Maintenance coordinator / supervisor / director, property accountant, controller, accounting manager |

F2 contact finders emit **name, title, company, LinkedIn URL**. Email is a
separate waterfall. A source without titles is useless for routing.

---

## Channels

| | Email | LinkedIn |
|---|---|---|
| Tooling | Instantly | HeyReach |
| Grain | segment level, autonomous after trial | person level, human-approved |
| Status | Dispatch **built**; campaigns still have `email_list = []` so nothing sends | Lane **designed**, not built |
| Cross-channel | Only `do_not_contact` crosses. A bounce is email-only | |

v1 of dispatch is email-only. Overflow is deliberate: we push everything
routed; Instantly paces sending.

---

## What is live vs waiting

Live: ingest stations 1–6, campaign queue, dispatch prepare/execute, Attio-fact
variables, Instantly + HeyReach webhooks, Vercel + Lambda.

Designed, not built: queue refill, LinkedIn VIP lane, account finders (F1),
contact finders (F2), prospecting control layer (C1–C6), deal auto-create.

Idle on purpose: no Hive agent is registered, and the 8 PM Instantly campaigns
have no sending accounts assigned.

Detail and resume order: [`status.md`](status.md).

---

## Invariants that apply to every tool

Copied here so you do not have to open the ingest spec to stay safe:

1. Enrollment row **before** the Instantly/HeyReach push.
2. Never `PUT /records?matching_attribute=`.
3. LinkedIn URLs keep `www.`.
4. A bounce blocks the channel, not the person.
5. Match before create.
6. Facts in Attio, judgements in Notion.
7. Segment grain for bulk; person grain only when a row is worth a thought.

---

## Where work should go next (default)

Unless the request names a different job:

1. Do not grow ingest into “the GTM app.”
2. New finders, refill, LinkedIn, and reporting are **new tools** —
   [`../tools/README.md`](../tools/README.md).
3. Prefer dry-run. Do not `--apply` or assign production mailboxes unasked.
