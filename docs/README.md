# GTM knowledge map

This folder is the operating context for Nairon GTM — **not** the ingest
manual with some extra files. Agents should be able to recover who we sell
to, how work flows, and what is already decided without reading the Python.

Read in this order unless you already know the job:

1. [`gtm-context.md`](gtm-context.md) — market, ICP, CRM state, system split
2. [`status.md`](status.md) — what is live vs designed vs unbuilt (dated)
3. [`system.md`](system.md) — the outreach machine, end to end
4. The spec for the *tool* you are actually changing

---

## Operating context

| File | Job |
|---|---|
| [`gtm-context.md`](gtm-context.md) | **Start here.** Niche, ICP, TAM, roles, bottleneck, who owns what |
| [`status.md`](status.md) | Verified live state after a gap; resume order |
| [`system.md`](system.md) | Architecture of the outreach machine and the seven invariants |
| [`target-roles.md`](target-roles.md) | The 29 roles we source for (L0 excluded) |
| [`prospecting-systems.md`](prospecting-systems.md) | Finders vs the shared pipe vs control layer |
| [`people-sourcing-playbook.md`](people-sourcing-playbook.md) | How TAM shops fulfil people; vendor landscape |

## Tools (specs)

| File | Tool |
|---|---|
| [`ingest-flow.md`](ingest-flow.md) | **Ingest tool** — six stations, field policy, decisions log |
| [`flowcharts.html`](flowcharts.html) | Same system as diagrams (11 tabs). `python3 -m http.server 8787 --directory docs` |
| [`hive-dispatch-agent.md`](hive-dispatch-agent.md) | Contract + runbook for the Hive dispatch agent |
| [`hive-gtm-hub-spec.md`](hive-gtm-hub-spec.md) | Hive-repo handoff: register `gtm_hub` toolkit |
| [`heyreach-notes.md`](heyreach-notes.md) | HeyReach ↔ Attio: events, payloads, why LinkedIn is not a native Attio activity |

Ingest code lives in `/ingest`. How to add the next tool: [`/tools/README.md`](../tools/README.md).

## Supply lanes (designed / measured, mostly unbuilt)

| File | Job |
|---|---|
| [`account-finders.md`](account-finders.md) | F1 — ways to get net-new PM companies |
| [`contact-finders.md`](contact-finders.md) | F2 — people at companies we already hold |
| [`account-gap-strategy.md`](account-gap-strategy.md) | Size of the account gap and cost per usable account |
| [`account-mapping.md`](account-mapping.md) | How accounts map onto the TAM |
| [`account-finder-vendors.md`](account-finder-vendors.md) | Vendor notes for F1 |
| [`tam-agency-fulfilment.md`](tam-agency-fulfilment.md) | How agencies cover a TAM |

These are the next *tools*, not ingest features. Prospecting is new finders in
front of the existing pipe (`prospecting-systems.md`).

## Evidence and history

Use these to check a number or a decision. Do not treat them as the current
operating manual.

| File | Job |
|---|---|
| [`timeline.md`](timeline.md) | Complete record, 2026-08-03 → 08-31 |
| [`build-log.md`](build-log.md) | What each piece cost to learn |
| [`account-effort-timeline.md`](account-effort-timeline.md) | Account lane, rounds 1–13 |
| [`session-log-2026-08-13.md`](session-log-2026-08-13.md) | Account sprint day |
| [`session-log-contact-sourcing.md`](session-log-contact-sourcing.md) | Contact sprint |
| [`bakeoff-results.md`](bakeoff-results.md) | Exa vs Apify, surviving numbers |
| [`pm-staffing-benchmarks.md`](pm-staffing-benchmarks.md) | PM staffing |
| [`pm-software-spend.md`](pm-software-spend.md) | PM software spend |
| [`pm-tier-pnl-data.json`](pm-tier-pnl-data.json) | Supporting P&L numbers |
| [`n8n-archive/`](n8n-archive/) | Retired n8n workflow JSON |

## Also at repo root

| File | Job |
|---|---|
| [`/AGENTS.md`](../AGENTS.md) | Agent entry point |
| [`/CLAUDE.md`](../CLAUDE.md) | Coding conventions, ingest commands, Attio traps |
| [`/Notion.md`](../Notion.md) | Notion KB conventions (hubs, page types, agent safety) |
