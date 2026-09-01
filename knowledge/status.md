# Where we are — verified 2026-08-31

Current GTM operations state. Numbers were checked against the live systems
that day. Operating picture: [`context.md`](context.md). Architecture:
[`systems.md`](systems.md).

**The outreach machine is built and deployed. The funnel that feeds it is
measured and unbuilt.** The CRM holds ~11 sendable people.

---

## Live

| Thing | State |
|---|---|
| Lambda `gtm-ingest` | Active (last modified 2026-08-12) |
| Vercel `gtm-ingest.vercel.app` | `/api/health` 200 with `APP_PASSWORD` |
| Webhooks | Instantly: 8 active · HeyReach: 9 registered |
| Attio `campaign_queue` | Exists, 10 entries |
| Ingest tests | `python3 -m tools.ingest.test_ingest` |

Two things it is **not** doing:

- **Nothing has been sent through it.** All 8 PM Instantly campaigns have
  `email_list = []` and sit in draft.
- **No Hive agent is calling it.** Toolkit spec:
  [`outreach/hive-toolkit.md`](outreach/hive-toolkit.md).

---

## Built vs not

| Stage | State |
|---|---|
| Ingest stations 1–6 | Built · deployed · applied |
| Campaign queue | Live |
| Dispatch prepare/execute | Built · deployed · verified |
| Variables + missing-variable guard | Built · deployed |
| Event ingress (Instantly + HeyReach) | Built · deployed |
| Queue refill | Designed only |
| LinkedIn VIP lane | Designed only |
| Account finders (F1) | Measured, not built |
| Contact finders (F2) | Measured, not built |
| First account import (16 staged) | Not done |
| Deal auto-create on positive reply | Not started |
| HeyReach historical backfill | Not started |

---

## Resume

Human, short:

1. Assign mailboxes to the 8 PM Instantly campaigns (~225 warmed accounts;
   ~6 per campaign covers volume). Nothing can send until this happens.
2. Check Instantly billing (API showed 15,086 credits but null plan metadata
   on 08-31).
3. Subscribe to the free Data Axle PM dataset in AWS Data Exchange.

Then pick a **supply lane** — sending is not the constraint (~1,840 emails/day
vs ~11 sendable people):

| Lane | What | State |
|---|---|---|
| **Contacts** | 904 held accounts, 1.5 → ~14 people each. ~$0.005/usable. | Measured 08-13. Cheaper, better evidenced. |
| **Accounts** | Move 9% TAM coverage; 16 verified accounts ready to import. | Measured 08-13. Strategically larger, starts empty. |
| **Sending** | Wire Hive, run the daily loop on what's queued. | Deployed, idle. |

The people-vs-labels question is answered: 1,019 of 1,337 held people have no
job title, so an enrich backfill unlocks ~34 sendable people. It was never a
labelling problem. See [`sourcing/bakeoff.md`](sourcing/bakeoff.md).
