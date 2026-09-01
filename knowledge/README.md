# GTM knowledge

This directory is the operating brain of Nairon GTM. Tools are in `/tools`.
Agents should be able to recover who we sell to and how work flows without
opening Python.

Read in this order:

1. [`context.md`](context.md) — market, ICP, CRM state, who owns what
2. [`status.md`](status.md) — live vs designed vs unbuilt (dated)
3. [`systems.md`](systems.md) — the outreach machine
4. The spec for the tool you are changing (`outreach/`, or a future `tools/` README)

```
knowledge/
  context.md status.md systems.md
  conventions/     Notion KB rules
  outreach/        the live machine (ingest, dispatch, HeyReach, diagrams)
  sourcing/        filling the funnel — roles, finders, TAM
  history/         how we learned this (timelines, session logs)
  evidence/        CSVs and logs behind the numbers
  transcripts/     call transcripts
```

---

## Operating picture

| File | Job |
|---|---|
| [`context.md`](context.md) | Niche, ICP, TAM, roles, bottleneck, four-system split |
| [`status.md`](status.md) | Verified live state; resume order |
| [`systems.md`](systems.md) | Outreach machine + seven invariants |
| [`conventions/notion.md`](conventions/notion.md) | Hub pages, page types, agent safety |

## Outreach (the machine that is built)

| File | Job |
|---|---|
| [`outreach/ingest.md`](outreach/ingest.md) | Ingest tool spec |
| [`outreach/dispatch.md`](outreach/dispatch.md) | Hive dispatch contract + runbook |
| [`outreach/hive-toolkit.md`](outreach/hive-toolkit.md) | Handoff to the hive repo |
| [`outreach/heyreach.md`](outreach/heyreach.md) | HeyReach ↔ Attio |
| [`outreach/flowcharts.html`](outreach/flowcharts.html) | 11 diagrams. `python3 -m http.server 8787 --directory knowledge/outreach` |

Code: [`/tools/ingest`](../tools/ingest).

## Sourcing (the funnel that is not built)

| File | Job |
|---|---|
| [`sourcing/target-roles.md`](sourcing/target-roles.md) | 29 roles we source (L0 excluded) |
| [`sourcing/prospecting.md`](sourcing/prospecting.md) | Finders vs shared pipe vs control |
| [`sourcing/people.md`](sourcing/people.md) | How TAM shops fulfil people |
| [`sourcing/account-finders.md`](sourcing/account-finders.md) | F1 — net-new PM companies |
| [`sourcing/contact-finders.md`](sourcing/contact-finders.md) | F2 — people at companies we hold |
| [`sourcing/account-gap.md`](sourcing/account-gap.md) | Size of the account gap |
| [`sourcing/account-mapping.md`](sourcing/account-mapping.md) | Accounts vs TAM |
| [`sourcing/account-vendors.md`](sourcing/account-vendors.md) | F1 vendor notes |
| [`sourcing/tam-agencies.md`](sourcing/tam-agencies.md) | How agencies cover a TAM |
| [`sourcing/prospecting-research.md`](sourcing/prospecting-research.md) | People-discovery research |
| [`sourcing/pm-staffing.md`](sourcing/pm-staffing.md) · [`pm-software.md`](sourcing/pm-software.md) | Market notes |

These are the next **tools**, not ingest features.

## History and evidence

| File | Job |
|---|---|
| [`history/timeline.md`](history/timeline.md) | 2026-08-03 → 08-31 |
| [`history/build-log.md`](history/build-log.md) | What each piece cost to learn |
| [`history/account-effort.md`](history/account-effort.md) | Account lane, rounds 1–13 |
| [`history/session-2026-08-13.md`](history/session-2026-08-13.md) | Account sprint day |
| [`history/session-contact-sourcing.md`](history/session-contact-sourcing.md) | Contact sprint |
| [`history/bakeoff-results.md`](history/bakeoff-results.md) | Exa vs Apify |
| [`evidence/`](evidence/README.md) | Source CSVs / logs |
| [`transcripts/`](transcripts/) | Call transcripts |
