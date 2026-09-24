# Spec — gtm_hub toolkit in Hive

**Status:** requirements spec, ready to hand to a coding agent working in the
hive repo. Written 2026-08-12, verified against hive `origin/main` that day
(registry version `2026-06-26`). Where this doc and the hive codebase
disagree, the codebase wins — re-verify shapes before landing.

**One sentence:** register Nairon's deployed gtm-hub dispatch API as a
`direct` connected-account toolkit named `gtm_hub`, so a Hive agent can run
daily outreach dispatch as three granted tools.

---

## 1 · Background — what is being wrapped and why

gtm-hub is Nairon's GTM plumbing repo: a lead-ingest pipeline and a dispatch
service that drains an Attio list ("Campaign queue") into Instantly cold-email
campaigns. It is **deployed and live**: AWS Lambda (`gtm-ingest`, us-east-1)
behind a Vercel API (`https://gtm-ingest.vercel.app/api`), shared-password
auth in the `x-auth` header.

The routing *brain* is deliberately not in gtm-hub — **zero agent code lives
there**. A Hive agent decides which segment of queued people goes to which
Instantly campaign, reading campaign criteria from Notion (already a connected
account in the NaironAI workspace). gtm-hub only executes. This split is a
standing decision of Luka's: plumbing in gtm-hub, agents in Hive, Notion as
the decision layer.

The agent needs exactly three tools. That is this spec.

## 2 · Scope

**In scope (hive repo work):**

1. Registry entries for the `gtm_hub` toolkit in
   `convex/lib/connectedAccounts/proxyOverrides.ts` — transport + three
   actions.
2. Whatever registry-version bump / test updates the file's own conventions
   require (`OVERRIDE_REGISTRY_VERSION` is bumped manually per its comment).
3. Verifying the standard direct-toolkit connect → grant → tool-surfacing flow
   works for it end to end (no new platform code is expected to be needed).

**Out of scope (explicitly):**

- The gtm-hub API itself — already deployed and verified; nothing to build.
- The dispatch agent (persona, prompt), its grants, the daily routine, the
  `#gtm` trial-approval flow — workspace configuration Luka does in the Hive
  UI, not code. The agent runbook lives in
  `gtm-hub/tools/ingest/docs/hive-dispatch-agent.md` §5.
- Any Composio-side registration (see §5 — decision record).
- LinkedIn dispatch (gtm-hub v1 is email-only).

## 3 · The API surface being wrapped

Base URL: `https://gtm-ingest.vercel.app/api`
Auth: shared password in header `x-auth` (raw value, no scheme).
Pattern: the two POST operations start **async jobs** (the underlying sweep
reads ~37k Attio records and runs 3–6 minutes); results are fetched by
polling. All routes return JSON. `apply` defaults to false at every layer —
a forgotten flag is a dry run, never a send.

| Route | Method | Params | Returns |
|---|---|---|---|
| `/health` | GET | — | `200 {"ok": true}` with a valid key; `401` without. Exists for Hive's connect-time health check. |
| `/dispatch-prepare` | POST | none | `202 {"job": "<id>", "state": "queued"}` |
| `/dispatch-execute` | POST | body: `routing` (object: segment key → array of Instantly campaign id strings), `apply` (bool) | `202 {"job": "<id>", ...}` · `400` if routing malformed |
| `/status` | GET | query: `job` | `{"state": "queued"\|"running"\|"done"\|"error", ...}` — `done` carries `result`, `error` carries `error` + `trace` |

### prepare result (the segment payload)

```jsonc
{
  "queue_list": "Campaign queue",
  "queued": 1930,
  "routable_email": 1650,          // v1 is email-only
  "waiting_for_linkedin": 240,     // LinkedIn-only people, reachable through the LinkedIn engine
  "unreachable_no_channel": 40,
  "segments": [
    {
      "key": "Property Management / no-sub / 11-50 / C-suite / Operations",
      "count": 143,
      "niche": ["Property Management"],
      "sub_niche": [],
      "employee_range": "11-50",
      "seniority": "C-suite",
      "role_type": "Operations",
      "sample_titles": ["COO", "Director of Operations"]
    }
  ]
}
```

### execute result (the report)

```jsonc
{
  "applied": true,
  "routed": 1580, "pushed": 1580,
  "exhausted_use_cases": 12, "already_enrolled": 3, "unrouted_people": 55,
  "by_campaign": { "<instantly id>": { "name": "Ops/l3/…", "routed": 790 } },
  "unrouted_segments": [ { "key": "…", "count": 55 } ],
  "unknown_campaign_ids": [],
  "failures": []
}
```

Semantics the service enforces (the agent/tools need not): campaign ids are
validated against Instantly; multiple ids per segment = deterministic even
A/B split; nobody re-enters a use case their enrollment history shows;
enrollment rows are written before pushes (half-finished runs self-heal);
omitted segments stay queued.

## 4 · The registry entries

Toolkit slug: `gtm_hub` (canonical lowercase, keyed in both maps). Two
parallel maps in `proxyOverrides.ts`:

```ts
// ── TOOLKIT_TRANSPORTS ──────────────────────────────────────────────
// gtm-hub (Nairon's own GTM dispatch service on Vercel/AWS). Runs as
// `direct`, mirroring the n8n entry: self-hosted first-party API, raw
// header key, no Composio toolkit to resolve a host from.
gtm_hub: {
  executor: "direct",
  baseUrl: "https://gtm-ingest.vercel.app/api",
  auth: { in: "header", name: "x-auth" },   // raw key, no scheme
  healthCheckPath: "/health",
},

// ── PROXY_OVERRIDES ─────────────────────────────────────────────────
gtm_hub: {
  GTM_HUB_DISPATCH_PREPARE: {
    method: "POST",
    endpoint: "/dispatch-prepare",
    description:
      "Sweep the Attio Campaign queue into segment cards (counts, facts, " +
      "sample titles — never individual leads). Async: returns {job}; poll " +
      "GTM_HUB_JOB_STATUS until state=done, result holds the payload. " +
      "Takes 3–6 minutes.",
  },
  GTM_HUB_DISPATCH_EXECUTE: {
    method: "POST",
    endpoint: "/dispatch-execute",
    body: ["routing", "apply"],
    description:
      "Execute a routing table {segment key: [instantly campaign ids]}. " +
      "apply=false is a full dry run (default). Multiple ids per segment " +
      "= even A/B split. Async: returns {job}; poll GTM_HUB_JOB_STATUS. " +
      "The service validates ids, blocks repeated use cases, writes Attio " +
      "enrollment rows before pushing to Instantly.",
  },
  GTM_HUB_JOB_STATUS: {
    method: "GET",
    endpoint: "/status",
    query: ["job"],
    description:
      "Poll a dispatch job. state: queued | running | done | error. done " +
      "carries {result}; running carries {step}. Poll every 15–30s.",
  },
},
```

Field names follow `OverrideActionDef` as read on 2026-08-12: `method`,
`endpoint`, `path`, `query`, `queryArrays`, `body`, `description` (plus the
passthrough escape hatches, none needed here). **Do not** use
`pathParams`/`queryParams`/`bodyParams` — those names are wrong.

Notes for the implementer:

- `baseUrl` must pass `validateDirectBaseUrl` (https, no userinfo/query/
  fragment) — it does.
- `nativeScopeMode` is irrelevant: there are no native Composio `GTM_HUB_*`
  actions to union with.
- Bump `OVERRIDE_REGISTRY_VERSION`.
- The generated runtime bridge mirrors parts of this path — follow whatever
  sync the file's comments/tests demand for new toolkit entries.

## 5 · Decision record — why `direct`, not Composio

Luka's platform principle is "integrations go through the Composio
ecosystem." The registry itself documents the sanctioned exception lane, and
three toolkits use it today: **Fathom, Close, n8n**. The n8n comment is
word-for-word the gtm-hub situation:

> "No composio-proxy — Composio's Proxy Execute needs a separately-scoped key
> our org can't mint, and the instance is self-hosted."

`composio-proxy` additionally has no host to resolve for gtm-hub: it omits
`baseUrl` and relies on Composio knowing the toolkit (QuickBooks works only
because Composio owns that OAuth connection). gtm-hub is not a Composio
toolkit.

**Cutover path** if the org later gains a Proxy-Execute-scoped key and
registers gtm-hub as a Composio custom toolkit: change the transport entry to
`executor: "composio-proxy"` and delete `baseUrl`/`auth`. The action map does
not change.

Raw agent HTTP ("curling") stays rejected: credential in model-visible
context, no per-action grants, no runtime tool-event audit.

## 6 · Security invariants to preserve

- The shared password enters Hive once, at connect time, and lives only in
  WorkOS Vault (`connectDirectToolkit` path,
  `convex/connectedAccounts.ts:570`). Never a row, log, error message, or
  prompt.
- Per-action authorization at execution time — the context packet alone is
  not authority (platform invariant; nothing special needed here, just don't
  bypass it).
- Every call produces a runtime tool event tied to the exact Agent Turn.
- `GTM_HUB_DISPATCH_EXECUTE` with `apply: true` is the only mutating call in
  the set, and the service still re-validates everything server-side.

## 7 · Acceptance criteria

1. **Connect:** in the NaironAI workspace, connecting `gtm_hub` with the real
   password succeeds (health check `GET /health` → 200). With a wrong key it
   fails with `CREDENTIALS_VALIDATION_FAILED` and offers "connect anyway".
2. **Grant + surface:** granting the account to one agent makes exactly three
   tools appear in that agent's toolbox; ungranted agents see none.
3. **Round trip (read-only):** the agent calls `GTM_HUB_DISPATCH_PREPARE` →
   gets a job id → polls `GTM_HUB_JOB_STATUS` → within ~6 min receives
   `state=done` with a `result.segments` array.
4. **Round trip (dry write):** `GTM_HUB_DISPATCH_EXECUTE` with
   `{"routing": {"x": ["00000000-0000-0000-0000-000000000000"]}, "apply": false}`
   completes with `unknown_campaign_ids` non-empty and `routed: 0` — proving
   body passthrough, id validation, and that a dry run mutates nothing.
5. **Audit:** each of the above calls is visible as a runtime tool event on
   its turn.
6. **Secret hygiene:** the password appears nowhere in rows, logs, or the
   agent transcript.

## 8 · References

| Where | What |
|---|---|
| hive `convex/lib/connectedAccounts/proxyOverrides.ts` | the registry — types, n8n template entry, version constant |
| hive `convex/connectedAccounts.ts:570` | `connectDirectToolkit` — connect flow + health check semantics |
| hive `docs/architecture/runtime/09-tools-proxy-and-mcp.md` | how tools reach agents; audit invariants |
| hive `docs/architecture/backend/06-integrations-and-accounts.md` | executor modes, credential storage |
| gtm-hub `tools/ingest/docs/hive-dispatch-agent.md` | the living contract doc: payloads, agent runbook (§5), trial gate |
| gtm-hub `tools/ingest/dispatch.py` | the service implementation behind the three routes |
| gtm-hub `tools/web-uploader/api/*.ts` | the Vercel routes, incl. `/health` |

## 9 · After this ships (not this spec, listed for continuity)

Luka, in the Hive UI: create the dispatch agent (runbook §5), grant the
`gtm_hub` account, create the daily routine, run the trial period with
routing-table approval in `#gtm`, then flip autonomous.
