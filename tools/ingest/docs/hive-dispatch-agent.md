# Dispatch via a Hive agent

gtm-hub ships **zero agent code**. Dispatch is two HTTP jobs on the deployed
ingest service; the brain is a Hive agent Luka configures in the Hive UI. This
doc is the wiring spec: the tool entry Hive needs, the two JSON contracts, and
the agent's daily loop.

```
Hive routine (daily)
  └─ agent turn
       ├─ POST /api/dispatch-prepare        → job id
       ├─ GET  /api/status?job=…            → segment payload
       ├─ reads Notion (connected account)  → campaigns, ICPs, use cases
       ├─ decides routing                   → {segment key: [instantly ids]}
       ├─ [trial] post table in #gtm, wait for approval
       ├─ POST /api/dispatch-execute        → job id
       ├─ GET  /api/status?job=…            → report
       └─ post report in #gtm
```

## 1 · The Hive tool entry — the `direct` lane, per the n8n precedent

Verified against hive `origin/main` on **2026-08-12** (registry version
2026-06-26; shapes below copied from real entries, not invented).

Hive's principle is "integrations go through Composio" — and the registry
itself documents where that bends: **Fathom, Close, and n8n all run
`executor: "direct"` today**, each with a written reason. n8n's is
word-for-word the gtm-hub situation: *"No composio-proxy — Composio's Proxy
Execute needs a separately-scoped key our org can't mint, and the instance is
self-hosted."* The only `composio-proxy` toolkit is QuickBooks, and only
because Composio natively owns that OAuth connection and resolves the host
from it — gtm-hub has no Composio-known toolkit to resolve from. So `gtm_hub`
copies the n8n entry. Credential (the shared `APP_PASSWORD`) lives in WorkOS
Vault, injected at the HTTP edge; agents never see it. Raw agent HTTP
("curling") stays rejected — model-visible credential, no grants, no audit.

Two parallel maps in `hive/convex/lib/connectedAccounts/proxyOverrides.ts`:

```ts
// TOOLKIT_TRANSPORTS — mirrors the n8n entry exactly
gtm_hub: {
  executor: "direct",
  baseUrl: "https://gtm-ingest.vercel.app/api",
  auth: { in: "header", name: "x-auth" },        // raw key, no scheme (like n8n)
  healthCheckPath: "/health",                     // deployed; 200 with key, 401 without
},

// PROXY_OVERRIDES — field names per OverrideActionDef: path / query / body
gtm_hub: {
  GTM_HUB_DISPATCH_PREPARE: {
    method: "POST", endpoint: "/dispatch-prepare",
    description: "Sweep the Attio Campaign queue into segment cards. Returns {job}; poll GTM_HUB_JOB_STATUS.",
  },
  GTM_HUB_DISPATCH_EXECUTE: {
    method: "POST", endpoint: "/dispatch-execute",
    body: ["routing", "apply"],
    description: "Enroll + push a routing table {segment key: [instantly campaign ids]}. apply=false is a dry run. Returns {job}.",
  },
  GTM_HUB_JOB_STATUS: {
    method: "GET", endpoint: "/status",
    query: ["job"],
    description: "Poll a job. state: queued | running | done | error. done carries {result}.",
  },
},
```

Then in Hive: **connect** a `gtm_hub` account (paste the shared password once —
the connect flow health-checks `GET /health` and expects a 2xx, then vaults the
key), **grant** it to the dispatch agent, **create** the daily routine. If the
org ever gains a Proxy-Execute-scoped Composio key and registers gtm-hub as a
Composio custom toolkit, the cutover is: transport entry → `composio-proxy`,
delete `baseUrl`/`auth` — the action map doesn't change.

## 2 · The two contracts

### prepare → segment payload

```jsonc
{
  "queue_list": "Campaign queue",
  "queued": 1930,                    // everyone on the Attio list
  "routable_email": 1650,            // verified email — v1 is email-only
  "waiting_for_linkedin": 240,       // LinkedIn-only people, reachable through the LinkedIn engine
  "unreachable_no_channel": 40,
  "segments": [                      // ~2,000 people collapse to a few dozen of these
    {
      "key": "Property Management / Residential — Single Family / 11-50 / C-suite / Operations",
      "count": 143,
      "niche": ["Property Management"],
      "sub_niche": ["Residential — Single Family"],
      "employee_range": "11-50",     // Attio's own bucket, verbatim
      "seniority": "C-suite",
      "role_type": "Operations",
      "sample_titles": ["Director of Operations", "COO", "Head of Property Management"]
    }
  ]
}
```

### execute ← routing table

```jsonc
{
  "routing": {
    "<segment key, verbatim from prepare>": [
      "e291b272-b702-4d7d-aea0-65c7402bd079",   // instantly campaign ids
      "f82b0b6c-949b-41e0-ae1f-52d7dcf40da8"    // 2+ ids = even A/B split
    ]
  },
  "apply": false                                 // dry run unless explicitly true
}
```

Rules the plumbing enforces (the agent does not need to):

- **Ids are validated against Instantly.** Unknown ids leave their segments
  queued and appear in `unknown_campaign_ids`.
- **Even split** across the ids given for a segment.
- **Re-touch:** nobody re-enters a use case their enrollment history already
  shows (use case = last token of the campaign name). Everyone exhausted is
  counted in `exhausted_use_cases` and stays queued.
- **Order:** Attio enrollment row first, then the Instantly push, then queue
  removal. Half-finished runs self-heal on the next execute.
- Omitted segments simply stay queued — "no campaign yet" is a state.
- **Pre-flight, per target.** Every execute first judges each campaign
  (exists, Active or Paused, step delays sane, `REQUIRED_BCC` (`luka+crm@riverwelldata.com`) in
  `bcc_list`, every sender has a first and last name, no empty step-1
  subject, no em dash in copy) and each routed lead (verified email, a single
  first name, one person per company in the batch, in the ICP, an
  `outreach_hook` when the copy uses it, and not already in any Instantly
  campaign). A campaign that fails receives nobody: its segments stay queued.
  A lead that fails is held and listed in `preflight.leads.failures`. A lead
  Instantly already holds in any campaign is dequeued
  (`already_in_instantly`). Run `apply: false` first: the report is identical
  minus the writes.

### execute → report

```jsonc
{
  "applied": true,
  "routed": 1580, "pushed": 1580,
  "exhausted_use_cases": 12, "already_enrolled": 3, "unrouted_people": 55,
  "held_preflight": 4,               // failed a lead check; still queued, reasons under preflight
  "already_in_instantly": 2,         // Instantly already had them; dequeued
  "held_missing_variables": 0, "missing_variables": {},   // a Required variable the lead lacks
  "by_campaign": { "e291b272…": { "name": "Ops/l3/ops-leader/11-250/triage-escalation", "routed": 790 } },
  "unrouted_segments": [ { "key": "…", "count": 55 } ],
  "unknown_campaign_ids": [],
  "campaigns_missing_bcc": [],
  "preflight": {
    "ok": false,                     // any campaign or lead failure
    "campaigns": {
      "e291b272…": { "name": "Ops/l3/ops-leader/11-250/triage-escalation", "exists": true,
                     "status": 1, "status_name": "Active", "token": "triage-escalation",
                     "has_bcc": true, "delays": [3, 5, 0], "senders": 47, "uses_hook": true,
                     "checks": { "exists": true, "status": true, "delays": true, "bcc": true, "senders": true, "copy": true },
                     "failures": [], "flags": [], "ok": true }
    },
    "leads": {
      "checked": 1590, "membership_checked": true,
      "failures": [ { "record_id": "…", "email": "…", "code": "first_name",
                      "reason": "first_name 'Mitch Walters' is not a single name" } ],
      "flags":    [ { "record_id": "…", "email": "…", "code": "icp", "reason": "icp: size unknown" } ]
    }
  },
  "failures": []
}
```

When no campaign passes pre-flight the queue is not read at all; the report
carries `"note": "no campaign passed pre-flight; queue not read"`.

### 2a · WP6b — the seven `gate:*` refusal codes

Added 2026-09-15 alongside the six original lead checks (`email`,
`first_name`, `in_instantly`, `icp`, `hook`, `one_per_company` — all still
`preflight:*`). Same shape: a failing lead is held, listed under
`preflight.leads.failures`, and stays queued for the next run once the
underlying fact changes. The agent needs no new logic for any of these —
they show up in the same `failures` list it already reads — just what each
one means when reporting to Luka:

| Code | Means | Clears when |
|---|---|---|
| `gate:account_blocked` | The lead's company is Blocked (a human owns it, or DNC) | never automatically — a person decision |
| `gate:account_engaged` | The company already has a live human reply/deal | the deal or thread resolves |
| `gate:account_cooling` | The company is inside its 14-day post-sequence cooldown | the reason text names the exact date the cooldown ends |
| `gate:stale_verification` | A benched lead's email was verified more than 30 days ago | a fresh third-party re-verify |
| `gate:hook_not_approved` | The campaign uses `{{outreach_hook}}` and this person's `hook_status` isn't `approved` | the hook review step approves it |
| `gate:catch_all_cap` | This company already has one Catch-all address kept this run | it's a same-run, per-batch limit — the next run starts fresh |
| `gate:lead_cap` | The workspace's held-lead cap (25,000, decisions.md) would be exceeded | freeing workspace slots (`instantly_leads_cleanup.py`) |

**`gate:lead_cap` is special: it refuses the WHOLE batch, not just the
leads over the line.** Decisions.md's cap is a guard on the run, not a
trim — if pushing this batch would put the workspace over 25,000 held
leads, every lead in it comes back held with this code, none partially
routed. Report it as "the workspace is full, nothing went this run," not
as a per-lead problem.

**Fleet capacity (inboxes healthy/paused/errored, daily send capacity) is
reported, never enforced** (`report.preflight.capacity` — decisions.md
2026-09-14: dispatch is independent of capacity, Instantly schedules and
rolls over). It never appears as a refusal code and never holds a lead;
it's context for the report only, not something to route around.

**Fixed 2026-09-15 (review):** `gate:catch_all_cap` used to be unreachable
— every Catch-all-verified lead failed the older `preflight:email` check
first (it required a literal `Verified` `email_verification`), so no
Catch-all lead ever reached the catch-all bookkeeping. `preflight:email`
now accepts `Verified` or `Catch-all` (matching `write.SENDABLE_VERIFICATION`
and decisions.md's "send Catch-all, capped at one per account per cycle"),
so a second Catch-all address at the same company in the same run correctly
lands on `gate:catch_all_cap`, and the first one at that company passes
clean. See `test_preflight.test_gate_fixture_all_codes_reachable` for the
fixture that proves it.

### 2b · Planner write-back (`--planner-run`)

Since 2026-10-15 the E part of this write-back is refused in code: the
month tabs' E cells are SUMIFS formulas over the planner sheet's Batches
tab (`context/process/workflows/batch/batch_log.py`), and
`sheet.write_executed` stops every lane `writeback:e_is_formula` once
that tab exists. The sweep_state part still runs.

The CLI (and `execute(..., planner_run=...)`) accepts an optional planner
run id. When given, once `execute` finishes it calls
`tools.planner.writeback(report, planner_run=..., attio=..., apply=...)` —
guarded: `tools/planner` not existing yet, having no `writeback`, or that
call raising all show up as a line in `report.planner_writeback`
(`{"called": false, "reason": "..."}`) rather than crashing the push. It is
never called when no campaign passed pre-flight (nothing to write back);
that early return sets `{"called": false, "reason": "no campaign passed
pre-flight"}` itself. This is plumbing for the planner's own daily-demand
loop, not something the Hive dispatch agent needs to pass — it's a CLI/API
concern between dispatch and the planner.

## 3 · What the agent's prompt should say

Luka authors the agent; the plumbing assumes only this of it:

- Route **segments, never people** — the payload contains no individual leads.
- Read campaign context (which sizes, roles, segments, pains) **from Notion**
  each run. Nothing in these APIs describes an ICP, deliberately: Notion is
  the decision layer and it changes weekly.
- Return **Instantly campaign ids** — the one stable contract. Several ids for
  one segment means "A/B these."
- A segment that fits nothing: leave it out of the routing and say so in the
  `#gtm` report — that is the signal a campaign is missing from Notion.
- Trial period: post the routing table in `#gtm` and wait for approval before
  calling execute with `apply: true`. After trial, go autonomous.

## 4 · Safety posture

- `apply` defaults to false at every layer (Lambda, Vercel route, CLI).
- The Lambda has no public URL that skips the password; Vercel checks it, and
  Hive vaults it.
- Attio writes go through the same rate-limited client as ingest; a dispatch
  run cannot exceed 15 writes/sec.
- The queue list is the only dispatch input. If Hive never calls, leads
  accumulate harmlessly — dispatch is a pull system, silence is safe.

## Local mirror (no deploy needed)

```bash
python3 -m tools.ingest.dispatch prepare
python3 -m tools.ingest.dispatch execute routing.json          # dry run
python3 -m tools.ingest.dispatch execute routing.json --apply
python3 -m tools.ingest.dispatch execute routing.json --planner-run 2026-09-15-batch-1
```

## 5 · The runbook, as the agent reads it

Written 2026-08-12 with Luka, in plain words — paste-ready for the Hive agent
config. Steps 3–4 are the only judgement; everything else is fetch-and-copy.

You are the dispatch agent. Once a day you route waiting leads into campaigns.
You route groups, never individual people.

1. **Get the day's groups.** Call `GTM_HUB_DISPATCH_PREPARE`, poll
   `GTM_HUB_JOB_STATUS` until done. You receive segment cards —
   `key / count / sample titles`. The key reads: company type / sub-type /
   company size / seniority / department. You never see individual leads.
2. **Get the rulebook.** In Notion, read the Campaigns DB: per campaign its
   Status, Instantly Link, the ICP's Role / Size tiers / Segment, and the use
   case's Pain.
3. **Per card, four questions per campaign:** (a) Status Planning/Active AND
   has an Instantly Link? (b) niche matches — never stretch, unsure = no;
   (c) card's size bucket inside the ICP's Size tiers? (d) same human? The
   card says `C-suite / Operations`, the ICP says `Director of Operations,
   L3` — different words, same person. This is the one judgement call.
4. **Keep what survived.** Several → keep all (the system A/B splits evenly).
   One → route. Zero → leave the card out and name it in the report: that is
   the "a campaign is missing in Notion" signal, not a failure.
5. **Routing table:** segment keys verbatim from the payload → lists of
   Instantly campaign ids (the id at the end of each Instantly Link).
6. **Trial gate:** post the table in #gtm with a one-line reason per row,
   wait for approval. After trial, autonomous.
7. **Execute + report.** `GTM_HUB_DISPATCH_EXECUTE` with `apply: true`, poll,
   post the report: routed per campaign, who stayed queued and why.

Never: read individual leads · invent a campaign or write copy · stretch a
niche · route around Notion. Notion is the law; if the law is missing a case,
report the case.
