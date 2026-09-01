# GTM knowledge

Operating brain of Nairon GTM. Tools live in `/tools`. Read in this order:

1. [`context.md`](context.md) — who we sell to, who owns what, the bottleneck
2. [`status.md`](status.md) — live vs designed vs unbuilt
3. [`systems.md`](systems.md) — the outreach machine
4. The spec for the tool you are changing

```
knowledge/
  context.md status.md systems.md
  conventions/   Notion KB rules
  outreach/      ingest, dispatch, HeyReach, diagrams
  sourcing/      roles, finders, TAM — the unbuilt funnel
  evidence/      CSVs behind the numbers
  transcripts/pm/  current-niche call notes
```

## Operating picture

| File | Job |
|---|---|
| [`context.md`](context.md) | Niche, ICP, TAM, bottleneck, four-system split |
| [`status.md`](status.md) | Verified live state; resume order |
| [`systems.md`](systems.md) | Outreach machine + seven invariants |
| [`conventions/notion.md`](conventions/notion.md) | Hub pages, page types, agent safety |

## Outreach (built)

| File | Job |
|---|---|
| [`outreach/ingest.md`](outreach/ingest.md) | Ingest tool spec |
| [`outreach/dispatch.md`](outreach/dispatch.md) | Hive dispatch contract + runbook |
| [`outreach/hive-toolkit.md`](outreach/hive-toolkit.md) | Handoff to the hive repo |
| [`outreach/heyreach.md`](outreach/heyreach.md) | HeyReach ↔ Attio |
| [`outreach/flowcharts.html`](outreach/flowcharts.html) | Diagrams. `python3 -m http.server 8787 --directory knowledge/outreach` |

Code: [`../tools/ingest`](../tools/ingest).

## Sourcing (measured, unbuilt)

| File | Job |
|---|---|
| [`sourcing/target-roles.md`](sourcing/target-roles.md) | 29 roles we source |
| [`sourcing/prospecting.md`](sourcing/prospecting.md) | Finders vs shared pipe vs control |
| [`sourcing/people.md`](sourcing/people.md) | How TAM shops fulfil people |
| [`sourcing/account-finders.md`](sourcing/account-finders.md) | F1 |
| [`sourcing/contact-finders.md`](sourcing/contact-finders.md) | F2 |
| [`sourcing/bakeoff.md`](sourcing/bakeoff.md) | Exa vs Apify on 40 real accounts |
| [`sourcing/account-gap.md`](sourcing/account-gap.md) | Size of the account gap |
| [`sourcing/account-mapping.md`](sourcing/account-mapping.md) | Accounts vs TAM |
| [`sourcing/account-vendors.md`](sourcing/account-vendors.md) | F1 vendor catalog |
| [`sourcing/tam-agencies.md`](sourcing/tam-agencies.md) | How agencies cover a TAM |
| [`sourcing/pm-staffing.md`](sourcing/pm-staffing.md) · [`pm-software.md`](sourcing/pm-software.md) | Market notes |

These become **new tools**, not ingest features.

## Evidence and transcripts

| File | Job |
|---|---|
| [`evidence/`](evidence/README.md) | Source CSVs |
| [`transcripts/pm/`](transcripts/pm/) | Property-management call notes |
