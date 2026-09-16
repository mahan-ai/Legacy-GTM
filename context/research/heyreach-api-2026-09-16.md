# HeyReach API — research for the LinkedIn go-live (2026-09-16)

Why this exists: email (Smartlead) is blocked on mailboxes for up to two
weeks. LinkedIn outreach through HeyReach has to go live today instead. This
is the API research needed to build a `HeyReachProvider` (the third
`SendingProvider` beside `InstantlyProvider`/`SmartleadProvider`) and to
confirm what `events.py`'s existing `handle_heyreach` already assumes.

**Sources**: the official Postman collection
(https://documenter.getpostman.com/view/23808049/2sA2xb5F75), HeyReach's own
blog post on the Campaign API
(https://www.heyreach.io/blog/campaign-api), HeyReach's Help Center
(https://help.heyreach.io/en/), and live read-only GETs/POSTs against
`https://api.heyreach.io/api/public` on 2026-09-16 using the key in `.env`
(`HEYREACH_API_KEY`). Third-party pages (Swarmhit, Nango, Mindcloud, n8n
community node, Composio, Scalekit, OutboundSync) are cited only where they
fill a gap the official docs leave open, and are marked as such — HeyReach
publishes no OpenAPI spec, only the Postman collection, so third-party
connector docs are often the only place an endpoint's exact shape is spelled
out. The original task URL
(`https://documenter.getpostman.com/view/23808049/2sA2xb5F6g`) 404s —
`2sA2xb5F75` is the live collection id today.

## 1. Summary table

| # | Question | Answer | Source |
|---|---|---|---|
| 1a | Auth header | `X-API-KEY: <key>` on every request. No OAuth. | Postman collection; live-verified `GET /auth/CheckApiKey` → 200 |
| 1b | Base URL | `https://api.heyreach.io/api/public` | Postman collection; live |
| 1c | Rate limit | **Conflicting, not resolved.** HeyReach's own Postman "Get Started" page says **60 req/min**; HeyReach's own blog and multiple third-party docs (Swarmhit, Nango) say **300 req/min, org-wide, shared across every integration**. No `X-RateLimit-*` response header was observed on any live call today to settle it. Treat 60/min as the safe design number; do not assume 300 in code without hitting a 429 first. | Postman collection (60) vs. https://www.heyreach.io/blog/campaign-api and https://www.swarmhit.com/blog/heyreach-api (300); live headers checked, none present |
| 2a | Sender-seat list endpoint | `POST /li_account/GetAll` (not `GET`; not `/linkedinaccount/GetAll`, which 404s) | Postman collection; live |
| 2b | What a seat exposes | Per the schema: `id`, `emailAddress`, `firstName`, `lastName`, `profileUrl`, `authIsValid`, `isValidNavigator`, `isValidRecruiter`, cooldown flags (`searchCooldown`, `connectionRequestCooldown`, `connectionNoteCooldown`, `inMailCooldown`). **No per-day numeric limit field was seen on the account object itself** — daily limits are configured per-account in the HeyReach UI ("Configure Limits") or, per-campaign, via a documented-but-unverified `UpdateAccounts`/limits endpoint; not confirmed live today. | `linkedInAccount` sub-object inside a live `inbox/GetConversationsV2` response (see §8); `li_account/GetAll`'s own item schema not directly observed — see the gap in §8 |
| 2c | Seats right now (live) | **0**, per `li_account/GetAll` — see §8, this is the headline finding | Live `POST /li_account/GetAll` |
| 2d | Seat names | One seat is referenced elsewhere (campaign ownership, inbox) even though the list endpoint returns empty: **Luka Erić**, `lukaericba@gmail.com`, id `210622`, `authIsValid: true` | Live `campaign/GetById` + `inbox/GetConversationsV2` |
| 3a | Campaign list/get | `POST /campaign/GetAll` (filters: `keyword`, `statuses[]`, `accountIds[]`, `offset`, `limit`, up to 100/request); `GET /campaign/GetById?campaignId=` for one | Postman collection; live |
| 3b | Campaign create via API | **Yes**, `POST /campaign/Create` — creates in DRAFT status in one call (name, lead list id, sender account ids, optional schedule/sequence) | https://www.heyreach.io/blog/campaign-api (HeyReach's own post) |
| 3c | Campaign object / sequence | A campaign is `id/name/status/campaignAccountIds/linkedInUserListId/progressStats/...`. The sequence is a separate object, a tree of nodes (`CONNECTION_REQUEST`, `MESSAGE`, `VIEW_PROFILE`, `CHECK_IS_CONNECTION`, `END`, …) each with `actionDelay` + `actionDelayUnit` (`HOUR`/`DAY`), fetched via `GET /campaign/GetCampaignSequence?campaignId=` and written via `POST /campaign/UpdateSequence`. **Yes, fully editable via API** — confirmed live read of a real sequence, see §6 for the verbatim tree. | Postman collection; https://www.heyreach.io/blog/campaign-api; live `GET /campaign/GetCampaignSequence` |
| 3d | Status values | `DRAFT, IN_PROGRESS, PAUSED, FINISHED, CANCELED, FAILED, STARTING, SCHEDULED` (from the `GetAll` filter enum, confirmed against a live campaign reading `FAILED`) | Postman collection; live |
| 3e | Start/pause via API | `POST /campaign/StartCampaign`, `POST /campaign/PauseCampaign`, `POST /campaign/ResumeCampaign` (all `{campaignId}`). **Not directly confirmed against the official Postman doc's own page text** — corroborated by three independent third-party connector docs (Mindcloud's per-action pages, the n8n community node, Swarmhit's blog) all naming the same three endpoints consistently with HeyReach's own documented naming convention (`Create`, `GetAll`, `UpdateSettings`, …). Treat as *very likely correct, not live-verified* — no write call was made per the read-only mandate. | https://www.heyreach.io/blog/campaign-api (Start only, HeyReach's own post); Mindcloud/n8n/Swarmhit for Pause/Resume (third-party, not independently live-verified) |
| 3f | Senders tied to a campaign | Yes — `campaignAccountIds` on the campaign object; assigned/replaced via `POST /campaign/UpdateAccounts`. Only DRAFT/SCHEDULED/PAUSED campaigns accept this edit. | Postman collection; https://www.heyreach.io/blog/campaign-api; live (`campaignAccountIds: [210622]` on campaign 502268) |
| 4a | Add-leads endpoint | `POST /campaign/AddLeadsToCampaignV2` — up to **100 leads per call**, each paired with a `linkedInAccountId` (sender) via `accountLeadPairs[]`. An older v1 (`AddLeadsToCampaign`) also exists, undocumented on the official page but named by third-party connectors. | https://www.swarmhit.com/blog/heyreach-api (limit); third-party connector docs (orangeslice, cotera, n8n) for the request/response shape — see §4 for the verbatim example. Not independently live-tested (write). |
| 4b | Required fields | `profileUrl` (LinkedIn URL) is the identity key — **not email**. `firstName`/`lastName` also expected. `emailAddress` is optional and separate. Personalization variables ride in `customUserFields: [{name, value}]`, referenced in copy as `{variableName}` (curly braces, not the `{{double}}` HeyReach's own Instantly/Smartlead siblings use) | Third-party connector docs + https://help.heyreach.io/en/articles/9879182-how-to-import-and-use-custom-variables (HeyReach's own Help Center, confirms `customUserFields` and the `{name}` templating syntax) |
| 4c | Dedupe behaviour | `AddLeadsToCampaignV2` reports `addedLeadsCount` / `updatedLeadsCount` / `failedLeadsCount` — a lead already in the list is **updated, not duplicated**. Campaign-level exclusion flags (`excludeContactedFromOtherCampaigns`, `excludeHasOtherAccConversations`, `excludeContactedFromSenderInOtherCampaign`) control whether a lead already touched elsewhere is silently skipped at add time. | orangeslice connector docs (response shape); https://www.heyreach.io/blog/campaign-api (exclusion flags, HeyReach's own post) |
| 4d | Already-in-campaign check | `POST /campaign/GetCampaignsForLead` (named by HeyReach's own blog/Swarmhit) and, per-campaign, `POST /campaign/GetLeadsFromCampaign` (live-verified, see §8) which returns each lead's `leadCampaignStatus`/`leadConnectionStatus`/`leadMessageStatus`/`errorCode` | https://www.swarmhit.com/blog/heyreach-api; live `GET/POST campaign/GetLeadsFromCampaign` |
| 4e | Stop/remove a lead | `POST /campaign/StopLeadInCampaign` (`campaignId`, `leadMemberId`) — named consistently by Mindcloud and Swarmhit; not live-tested (write, and the task is read-only) | https://www.swarmhit.com/blog/heyreach-api; Mindcloud action docs |
| 5a | Webhook event list | 12 documented types (see §5 for the full table); **`every_message_reply_received` is the one to subscribe for replies** — `message_reply_received`/`inmail_reply_received` (first-reply-only) double-count if run alongside it. This matches `events.py`'s own `HEYREACH_IGNORED = ("message_reply_received",)` exactly. | https://help.heyreach.io/en/articles/9877965-webhooks (HeyReach's own Help Center) |
| 5b | Registration | **Both** a UI flow (Integrations → Webhooks → "View and Create", one webhook per event type) *and* an API: `POST /webhooks/CreateWebhook` (live-verified name — see §5), `POST /webhooks/GetAllWebhooks` (live-verified), `PATCH /webhooks/UpdateWebhook?webhookId=`, `DELETE /webhooks/DeleteWebhook?webhookId=`. **One webhook = one event type + a `campaignIds[]` filter (empty = all campaigns)** — there is no single "subscribe to everything" call. | https://help.heyreach.io/en/articles/9877965-webhooks (UI); live `POST /webhooks/GetAllWebhooks` confirms the API path and shape; a third-party integration's source (github.com/TerseAI/Terse) independently names the same four endpoints |
| 5c | Payload shape | `event_type, correlation_id, timestamp, sender{profile_url,full_name}, lead{profile_url,full_name,email_address?,company_name,position}, campaign{id,name}, recent_messages[{message,creation_time,is_reply}], tags/auto_tag` — matches `tools/ingest/docs/heyreach-notes.md` exactly. Only the latest message is included; full threads need `POST /inbox/GetChatroom` (unreliable per that file) or the inline `messages[]` from `inbox/GetConversationsV2` (live-verified, see §8). | `tools/ingest/docs/heyreach-notes.md` (prior verified research); live `inbox/GetConversationsV2` corroborates the `lead`/`sender`/`messages` shape |
| 5d | Signature/secret | **None.** No signing header, no HMAC, nothing to verify — confirmed by the absence of any signature field across every source checked (HeyReach's own Help Center webhook article, three different third-party receiver integrations). This matches `tools/web-uploader/api/webhook.ts`'s own comment ("instantly/heyreach: unverified sources by design, neither vendor signs") and `events.py`'s `?k=` URL-token gate being the only real protection. | https://help.heyreach.io/en/articles/9877965-webhooks; cross-checked against 3 receiver integrations' docs, none mention a secret; `tools/web-uploader/api/webhook.ts` |
| 5e | Retries | **Not officially documented.** One third-party receiver (OutboundSync) states "5 retry attempts within 24 hours" as their own operational observation, not sourced to a HeyReach doc page — treat as anecdotal, not contractual. | https://outboundsync.com/docs/integrations/engagement/heyreach/webhooks/heyreach-webhook-guide/ (third-party claim, not HeyReach's own docs) |
| 6a | Campaign stats | `POST /stats/GetOverallStats` — `campaignIds[]` (required, confirmed live — a 400 without it), optional `accountIds[]`, `startDate`/`endDate`. Returns `overallStats` (totals) plus `byDayStats` (per-day breakdown): `connectionsSent`, `connectionsAccepted`, `messagesSent`, `totalMessageReplies`, `messageReplyRate`, `inmailMessagesSent`, `totalInmailReplies`, `autoTaggedInterested`, `profileViews`, `postLikes`, `follows`, etc. | Live `POST /stats/GetOverallStats` — see §8 for real numbers |
| 6b | Per-lead status | `POST /campaign/GetLeadsFromCampaign` — each item carries `leadCampaignStatus` (e.g. `"Failed"`), `leadConnectionStatus`, `leadMessageStatus`, `errorCode` (e.g. `"CannotViewLeadProfileOrLeadDoesnotExist"`), `leadCampaignStatusMessage`, `linkedInSenderId`/`linkedInSenderFullName`. Confirmed live against 3,081 real leads. | Live `POST /campaign/GetLeadsFromCampaign` |
| 6c | Inbox/conversations | `POST /inbox/GetConversationsV2` — paginated, each item has `correspondentProfile`, `linkedInAccount` (the sender, with `authIsValid`), `messages[]` (full thread inline, `body`/`createdAt`/`isInMail`/`isVoiceNote`), `lastMessageAt`, `read`. This is the live, working endpoint `tools/ingest/docs/heyreach-notes.md` recommended over the flakier `GetChatroom`. | Live `POST /inbox/GetConversationsV2` — confirms the prior research file's own recommendation |
| 7a | LinkedIn connection-request limits (HeyReach's own guidance) | Weekly hard cap: **200/week per sender, enforced by HeyReach regardless of account status/license.** Daily: HeyReach *allows* up to 40/day but *recommends* 25/day once warmed (30/day only if warmed AND >1,000 connections). | https://help.heyreach.io/en/articles/15128619-how-do-connection-request-limits-work-in-heyreach (HeyReach's own Help Center) |
| 7b | Messages/InMail limits | No hard HeyReach-enforced cap found in official docs; HeyReach's own blog post recommends 100–150 messages/day and 10 InMails/day for an established account (20–30 msgs, 5 InMails during warm-up) | https://www.heyreach.io/blog/automated-linkedin-messaging (HeyReach's own blog) |
| 7c | New-seat warm-up | HeyReach's own Help Center: brand-new LinkedIn account should reach **100 connections manually before ever connecting to HeyReach**, then ramp Week 1: 5/day → Week 2: 10/day → Weeks 3+: 15–20/day, target 300–500 total connections; stay ≤20–25/day until >1,000 connections. A separate HeyReach blog post gives a slightly different (also HeyReach-authored) ramp: Week 1 10–15/day → 2–3 weeks to full volume. **Two HeyReach-owned pages give two different numeric ramps** — use the more conservative (Help Center) one, note the discrepancy. | https://help.heyreach.io/en/articles/10415479-can-i-use-a-free-linkedin-account-with-heyreach vs. https://www.heyreach.io/blog/linkedin-outreach-strategy (both HeyReach's own) |
| 8a | Campaigns in this account | **2** — see §8 for full detail (one FAILED, dead since Aug 10; one empty DRAFT) | Live `POST /campaign/GetAll` |
| 8b | Leads in this account | 3,081 in the FAILED campaign's list (`Solar Leads \| Instantly`, 4,422 total in the list); a second, **currently unused** list `Commercial PM \| Instantly` with **736 leads**, attached to no campaign | Live `POST /campaign/GetLeadsFromCampaign`, `POST /list/GetAll` |
| 8c | Sender seats | **0** live per the seat-list endpoint, despite one seat (`210622`) still referenced by the campaign and by the inbox — see §8, this is the most important open question for going live today | Live `li_account/GetAll` vs. `campaign/GetById` / `inbox/GetConversationsV2` |
| 8d | Webhooks already registered | **9**, all already pointed at this repo's own ingest URL — see §8 | Live `POST /webhooks/GetAllWebhooks` |

## 2. Auth, base URL, rate limits — detail

```
Base:   https://api.heyreach.io/api/public
Header: X-API-KEY: <HEYREACH_API_KEY>
Check:  GET /auth/CheckApiKey   -> 200 if valid (live-verified today)
```

No OAuth, no token expiry — the key is a long-lived secret, rotated only by
deleting/regenerating in the UI (Settings → Integrations → HeyReach API).

**Rate limit is genuinely unresolved.** HeyReach's own "Get Started" page in
the Postman collection says 60/min; HeyReach's own April 2026 Campaign API
blog post and every third-party integration doc checked (Swarmhit, Nango)
says 300/min shared org-wide. No response today carried an `X-RateLimit-*`
or `Retry-After` header to settle it either way. **Design the adapter for
the conservative number (60/min)** and back off hard on any 429, rather than
assuming the higher one.

## 3. Sender accounts — detail

Endpoint: `POST /li_account/GetAll` — body `{"offset":0,"limit":100}` (max
100/page per the docs). **Live result today: `{"totalCount":0,"items":[]}`**,
reproduced 4 times with different body shapes (empty body, with `keyword`,
with `organizationUnitId`) — not a pagination or parameter mistake.

That is the single most important finding in this file for "go live today":
**this HeyReach account currently has zero connected LinkedIn sender seats**,
by the one endpoint whose whole job is listing them.

And yet a seat clearly still exists elsewhere in the account:
- `campaign/GetById?campaignId=502268` names `campaignAccountIds: [210622]`.
- `inbox/GetConversationsV2` returns real message threads with
  `"linkedInAccount": {"id": 210622, "emailAddress": "lukaericba@gmail.com",
  "firstName": "Luka", "lastName": "Erić", "authIsValid": true, ...}`.

So the seat (Luka Erić, `lukaericba@gmail.com`, id `210622`) is real, its
auth reads `authIsValid: true` as of today, and it is still attributed as
the sender on real historical messages — but the dedicated
list-all-seats endpoint will not return it. **Not documented anywhere
checked.** Two live-consistent hypotheses, neither confirmed: (a)
`li_account/GetAll` scopes to a different `organizationUnitId` than the one
the campaign/inbox data lives under (the campaign object carries
`organizationUnitId: 141328` — passing that as a filter to `li_account/GetAll`
made no difference, tested live), or (b) the seat is in some
disconnected/re-auth-needed state that keeps it out of the "list" endpoint
while old data referencing it stays queryable. **Before building anything
that depends on "how many seats do we have," verify this by hand in the
HeyReach UI (LinkedIn Accounts panel) rather than trusting the API's count.**

No per-seat daily-limit field was found on the account object in any read
today — the account limits described in §7 are configured in the UI
("Configure Limits") or via campaign-level sender-limit endpoints not
exercised in this pass (write-only, out of scope for a read-only research
task).

## 4. Leads — add-lead example (verbatim JSON, from third-party connector docs)

`POST /campaign/AddLeadsToCampaignV2` — **not independently live-tested**
(would be a write). Assembled from consistent third-party documentation
(orangeslice, cotera, github.com/bcharleson/n8n-nodes-heyreach usage
examples), which agree on every field name:

```json
{
  "campaignId": 502268,
  "accountLeadPairs": [
    {
      "linkedInAccountId": 210622,
      "lead": {
        "firstName": "John",
        "lastName": "Doe",
        "location": "San Francisco, CA",
        "companyName": "Acme Property Management",
        "position": "Regional Manager",
        "emailAddress": "john.doe@acmepm.com",
        "customUserFields": [
          { "name": "hook", "value": "saw your post about the Q3 vacancy numbers" },
          { "name": "firstName", "value": "John" }
        ],
        "profileUrl": "https://www.linkedin.com/in/johndoe"
      }
    }
  ]
}
```

Response (per orangeslice's documented shape):

```json
{
  "addedLeadsCount": 1,
  "updatedLeadsCount": 0,
  "failedLeadsCount": 0
}
```

Key facts:
- **`profileUrl` is the identity key, not email.** This matches
  `01-crm-schema.md`'s note that the `linkedin` field must keep `www.` — any
  push code must NOT canonicalise the Attio `linkedin` value before sending
  it here.
- **Personalization uses single curly braces** (`{hook}`, `{firstName}`),
  confirmed by HeyReach's own Help Center article on custom variables — this
  is a different templating syntax from both Instantly's `{{firstName}}` and
  Smartlead's `{{first_name}}`. A shared `dispatch.lead_payload` cannot reuse
  the same rendering step across providers without a per-provider template
  rewrite.
- **Up to 100 leads per call** (Swarmhit); a lead already in the target list
  is updated in place, not duplicated (`updatedLeadsCount`).
- A campaign's `linkedInUserListId` is **locked after first activation** —
  you can keep adding leads to a running campaign via this endpoint, but you
  cannot point it at a different list without a new campaign.

## 5. Webhooks — detail

**12 documented event types** (HeyReach's Help Center article,
cross-checked against the live `GetAllWebhooks` read which shows the exact
UPPERCASE spelling HeyReach stores internally):

| Event (lowercase, as `events.py` normalises it) | UPPERCASE (as stored/registered) |
|---|---|
| `connection_request_sent` | `CONNECTION_REQUEST_SENT` |
| `connection_request_accepted` | `CONNECTION_REQUEST_ACCEPTED` |
| `message_sent` | `MESSAGE_SENT` |
| `message_reply_received` (first-reply only — **ignore**, `events.HEYREACH_IGNORED`) | `MESSAGE_REPLY_RECEIVED` |
| `every_message_reply_received` (**the one to use**) | `EVERY_MESSAGE_REPLY_RECEIVED` |
| `inmail_sent` | `INMAIL_SENT` |
| `inmail_reply_received` | `INMAIL_REPLY_RECEIVED` |
| `follow_sent` | *(not in `events.HEYREACH_EVENTS` today)* |
| `liked_post` | *(not in `events.HEYREACH_EVENTS` today)* |
| `viewed_profile` | *(not in `events.HEYREACH_EVENTS` today)* |
| `campaign_completed` | `CAMPAIGN_COMPLETED` |
| `lead_tag_updated` | `LEAD_TAG_UPDATED` |
| `lead_auto_tagged_positive` / `_negative` / `_generic` | *(no live webhook registered for any of these — see the gap below)* |

**Registration is available both ways**, contrary to `tools/ingest/CLAUDE.md`'s
comment on `HEYREACH_IGNORED` which frames the dashboard as the only lever:
- **UI**: Integrations → Webhooks → "View and Create", one event type per
  webhook entry.
- **API** (live-verified path, from a real read against this account):
  `POST /webhooks/CreateWebhook` `{webhookName, webhookUrl, eventType,
  campaignIds[]}`, `PATCH /webhooks/UpdateWebhook?webhookId=`, `DELETE
  /webhooks/DeleteWebhook?webhookId=`, and `POST /webhooks/GetAllWebhooks`
  (the one actually called today — see §8's live snapshot). One webhook
  still equals one event type; there's no bulk "subscribe to everything"
  call on either surface.

**No signature or secret of any kind.** Every source checked — HeyReach's
own Help Center webhook page and three independent receiver integrations'
docs — describes zero verification mechanism on the delivery itself. The
only protection is whatever the receiving URL does (this repo's `?k=`
query-token gate, per `tools/web-uploader/api/webhook.ts`). This is a real
security-relevant asymmetry with Smartlead (which HMAC-signs) and worth
remembering: a HeyReach webhook payload proves nothing about its origin
beyond "whoever knew the URL."

**Verbatim payload example** (from `tools/ingest/docs/heyreach-notes.md`'s
already-verified research, reproduced here since it's the exact payload
shape `events.handle_heyreach` parses):

```json
{
  "event_type": "message_sent",
  "correlation_id": "e6bf8960-...",
  "timestamp": "2026-06-19T04:51:13.910Z",
  "sender": {
    "profile_url": "https://www.linkedin.com/in/sender-name",
    "full_name": "Sender Name",
    "email_address": "sender@company.com"
  },
  "lead": {
    "profile_url": "https://www.linkedin.com/in/lead-name",
    "full_name": "Lead Name",
    "email_address": "lead@company.com",
    "company_name": "Company, Inc.",
    "position": "Engineering Manager"
  },
  "campaign": {
    "id": 425166,
    "name": "Q2 Outreach"
  },
  "recent_messages": [
    {
      "message": "Hey Name, thanks for connecting!...",
      "creation_time": "2026-06-19T04:51:13.603Z",
      "is_reply": false
    }
  ]
}
```

**Retries: not officially documented.** One third-party receiver
(OutboundSync) claims "5 retry attempts within 24 hours" as their own
operational note, not sourced to any HeyReach page — treat as anecdotal.

## 6. Campaign object and sequence — live example

Live read of campaign 502268's sequence
(`GET /campaign/GetCampaignSequence?campaignId=502268`), abbreviated (full
tree is ~6 levels, branches on `CHECK_IS_CONNECTION`):

```json
{
  "nodeType": "CHECK_IS_CONNECTION",
  "actionDelay": 0,
  "actionDelayUnit": "HOUR",
  "conditionalNode": {
    "nodeType": "MESSAGE",
    "actionDelay": 3,
    "actionDelayUnit": "HOUR",
    "payload": {
      "messages": ["Hey {FIRST_NAME}, quick question - ..."],
      "fallbackMessage": "Hey, quick question - ..."
    },
    "conditionalNode": { "nodeType": "END", "actionDelay": 1, "actionDelayUnit": "DAY" },
    "unconditionalNode": { "nodeType": "VIEW_PROFILE", "actionDelay": 1, "actionDelayUnit": "DAY", "unconditionalNode": { "...": "more MESSAGE/END nodes" } }
  },
  "unconditionalNode": {
    "nodeType": "CONNECTION_REQUEST",
    "actionDelay": 0,
    "actionDelayUnit": "HOUR",
    "payload": { "messages": [""], "fallbackMessage": "", "toBeWithdrawnAfterDays": 21 },
    "conditionalNode": { "nodeType": "MESSAGE", "...": "..." }
  }
}
```

Confirms: the sequence is a **branching tree**, not a linear list like
Instantly/Smartlead's `Step` tuples — `conditionalNode` follows when the
branch condition (e.g. "already connected") is true, `unconditionalNode`
otherwise or as the default next step. Delays are `actionDelay` (int) +
`actionDelayUnit` (`HOUR`|`DAY`), **not** a single days-int like this repo's
`Step.delay_after_days` — a `HeyReachProvider.set_sequence` would need its
own unit-conversion boundary, exactly the way `smartlead.py` isolates its
own delay-inversion. This tree also **cannot losslessly round-trip through
`provider.Step`** (frozen dataclass, flat tuple, no branching) — representing
a HeyReach sequence in this repo's vocabulary is a real design decision, not
a mechanical mapping.

Confirmed live: campaign create is `POST /campaign/Create` (DRAFT only, per
HeyReach's own blog); a schedule omitted at create time defaults to
Mon–Fri 09:00–17:00 UTC; only DRAFT/SCHEDULED/PAUSED campaigns accept
`UpdateSettings`/`UpdateSequence`/`UpdateAccounts`/`UpdateSchedule`; the lead
list (`linkedInUserListId`) locks permanently after first activation.

## 7. LinkedIn practical limits — detail

| Action | HeyReach hard cap | HeyReach recommended (warmed) | HeyReach recommended (warm-up) |
|---|---|---|---|
| Connection requests | **200/week per sender, enforced** | 25/day (30/day if >1,000 connections) | Week 1: 5/day, Week 2: 10/day, Weeks 3+: 15–20/day |
| Messages (1st-degree) | none documented | 100–150/day | 20–30/day |
| InMail | none documented | ~10/day | ~5/day |
| Profile views | none documented | 80–100/day | 20–30/day |

Both the weekly hard cap and the daily recommendation are from HeyReach's
own Help Center. **The two warm-up ramps in HeyReach's own docs disagree**
(Help Center: 5/10/15-20 over 3 weeks, reach 100 real connections manually
*before* ever connecting to HeyReach; a separate HeyReach blog post: 10-15/day
week one, full volume by week 2-3) — use the Help Center's more conservative
number since it's the dedicated "how limits work" page, not a marketing post.

## 8. Live account snapshot (2026-09-16, all read-only)

**Campaigns — 2 total** (`POST /campaign/GetAll`):

| id | name | status | sender(s) | list | leads |
|---|---|---|---|---|---|
| 502268 | Solar Outreach \| LinkedIn \| MJ | **FAILED** | [210622] | Solar Leads \| Instantly (4,422) | 3,081 read back via `GetLeadsFromCampaign` |
| 476623 | Luka - LinkedIn Outreach | DRAFT | none | none | — |

Campaign 502268's daily activity (`stats/GetOverallStats`, 2026-08-01 to
today) shows real sending through **2026-08-09**, then **zero
`connectionsSent`/`messagesSent` every single day from 2026-08-10 through
2026-09-16** — 5+ weeks with the campaign effectively dead despite reading
`FAILED` rather than `PAUSED`/`FINISHED`. Lifetime totals: 234 connection
requests sent, 12 accepted (5.1%), 21 messages sent, 3 replies.
`totalUsersFailed: 69` includes at least one lead failing with
`errorCode: "CannotViewLeadProfileOrLeadDoesnotExist"`.

**Sender seats — 0**, per `li_account/GetAll` (see §3 for the full
contradiction: the seat `210622` / `lukaericba@gmail.com` is still visibly
attributed as the sender on the campaign and in the inbox, with
`authIsValid: true`, yet does not appear in the seat-list endpoint).

**Lead lists — 2** (`POST /list/GetAll`):
- `Solar Leads | Instantly` (784684) — 4,422 items, attached to campaign 502268.
- `Commercial PM | Instantly` (739722) — **736 items, attached to zero
  campaigns.** This is PM-niche data already sitting in HeyReach, unused —
  worth checking before sourcing a fresh LinkedIn list for today's go-live.

**Webhooks — 9, already registered** (`POST /webhooks/GetAllWebhooks`), every
one scoped to campaign `502268` only (not workspace-wide) and every one
already pointed at this repo's own ingress:
`https://gtm-ingest.vercel.app/api/webhook?source=heyreach&k=<WEBHOOK_SECRET>`
(redacted here; the live value is the real `WEBHOOK_SECRET` from `.env`/the
Vercel project, already deployed):

| Event | Registered? |
|---|---|
| CONNECTION_REQUEST_SENT | yes |
| CONNECTION_REQUEST_ACCEPTED | yes |
| MESSAGE_SENT | yes |
| MESSAGE_REPLY_RECEIVED | yes *(should be removed — this is the first-reply-only variant `events.HEYREACH_IGNORED` exists specifically to discard; it's live and firing duplicate data today)* |
| EVERY_MESSAGE_REPLY_RECEIVED | yes |
| INMAIL_SENT | yes |
| INMAIL_REPLY_RECEIVED | yes |
| CAMPAIGN_COMPLETED | yes |
| LEAD_TAG_UPDATED | yes |
| LEAD_AUTO_TAGGED_POSITIVE | **no** |
| LEAD_AUTO_TAGGED_NEGATIVE | **no** |
| FOLLOW_SENT / LIKED_POST / VIEWED_PROFILE | no (not handled by `events.py` either, so consistent) |

**Gap worth fixing before relying on sentiment automation**:
`events.handle_heyreach` has real branches for `lead_auto_tagged_positive`
and `lead_auto_tagged_negative` (they drive `contact_status`,
`interest_status`, the Engaged freeze and the Slack/task follow-up) but
**neither webhook is actually registered** — only `LEAD_TAG_UPDATED` is,
which the same code also handles via a text-match on the tag string. So
positive/negative auto-tag events, if HeyReach fires them as a genuinely
separate event from `LEAD_TAG_UPDATED`, are silently never delivered today.
Also scoped to consider: all 9 webhooks filter to campaign `502268`
(`campaignIds: [502268]`) — any *new* campaign created for today's go-live
will need its own 9 (or 10, fixing the gap above) webhook registrations, or
the existing ones edited to widen `campaignIds` — a webhook with an empty
`campaignIds[]` list applies to all campaigns account-wide, which is
probably the simpler fix for a workspace this small.

## 9. What the `SendingProvider` adapter needs

Mapping `tools/ingest/provider.py`'s `SendingProvider` Protocol
(`provider.py:127-165`) to HeyReach, based on everything above:

| Protocol method | HeyReach endpoint | Notes |
|---|---|---|
| `campaign(cid)` | `GET /campaign/GetById?campaignId=` | Straightforward |
| `campaigns()` | `POST /campaign/GetAll` | Paginate — 100/page cap |
| `create_campaign(name, config)` | `POST /campaign/Create` | Creates DRAFT only; `StartCampaign` is separate. Name is capped at 50 chars — the existing `sales/Niche/L3/...` naming convention may need truncation or a rename scheme |
| `rename_campaign(cid, name)` | `POST /campaign/UpdateSettings` | Only DRAFT/SCHEDULED/PAUSED; reverts a SCHEDULED campaign to DRAFT as a side effect — same "any edit pauses/reverts" hazard class as Instantly's PATCH-pauses-active bug, needs its own recovery wrapper |
| `update_campaign(cid, patch)` | `POST /campaign/UpdateSettings` (name/list/exclusions) or `POST /campaign/UpdateSchedule` (schedule) — **two different endpoints for what Instantly/Smartlead treat as one PATCH** | The Protocol's single `patch` dict would need routing logic inside the adapter to pick the right HeyReach call per field |
| `activate(cid)` | `POST /campaign/StartCampaign` | *Not live-verified* (see §1 3e) — confirm this exact path before depending on it |
| `set_sequence(cid, steps)` | `POST /campaign/UpdateSequence` (write), `GET /campaign/GetCampaignSequence` (read) | **Real design gap, not just wiring**: HeyReach's sequence is a branching tree (`conditionalNode`/`unconditionalNode`), this repo's `Step`/`Variant` model is a flat tuple. A lossless two-way mapping does not exist without extending the shared dataclasses or accepting a lossy one (e.g. always take the `unconditionalNode` path, dropping the connection-check branch) |
| `accounts()` | `POST /li_account/GetAll` | **Returns empty right now** — see §3/§8. Building `active_pool()`-style logic on this endpoint alone would currently compute zero usable seats despite one seat actively existing; needs the UI cross-check noted in §3 before trusting it |
| `assign_accounts(cid, emails)` | `POST /campaign/UpdateAccounts` | Takes account **ids**, not emails — the adapter needs an id lookup, which itself depends on `accounts()` working (see the gap above) |
| `add_lead(cid, lead)` | `POST /campaign/AddLeadsToCampaignV2` | Identity key is `profileUrl`, not email (contrast every other provider in this repo). Up to 100/call — batch, don't loop one-by-one for a 25-account/100-person batch |
| `campaigns_holding(emails)` | `POST /campaign/GetCampaignsForLead` (by profile, not email — the Protocol's `emails` param name doesn't fit HeyReach's identity model at all) | Would need a name/signature change or a translation shim mapping Attio's `linkedin` field to HeyReach's `profileUrl` before calling this |
| `pause_lead(cid, email)` | `POST /campaign/StopLeadInCampaign` (`leadMemberId`, not email) | *Not live-verified* (write); same identity-key mismatch as above |
| `unsubscribe_lead(email)` | **Not documented anywhere checked.** No workspace-wide "block this person forever" endpoint was found (HeyReach's model is per-campaign `StopLeadInCampaign`, not a global suppression list) | Flag as an open question for Luka — this repo's Smartlead/Instantly adapters both have a real one-shot unsubscribe; HeyReach may not have an equivalent, which changes how "irreversible unsubscribe" gets enforced for LinkedIn leads |
| `analytics()` | `POST /stats/GetOverallStats` | Requires `campaignIds[]` — confirmed live (400 without it). Shape is very different from Instantly/Smartlead's per-campaign analytics dict; the `leads_count`/`contacted_count` convention `SmartleadProvider` added for `preflight.fetch_lead_cap` would need its own translation |
| `lead_cap(incoming)` | **Not documented.** No workspace-wide lead cap or plan-tier limit was found in any source checked (contrast Smartlead's documented 30k Pro-plan cap) | Likely `None` (no cap) by the same convention `SmartleadProvider.lead_cap` uses for an undocumented ceiling — needs Luka's confirmation, not a guess |
| `verify_webhook(headers, raw_body)` | N/A — HeyReach signs nothing | Per §5: this must always return based on the `?k=` URL-token alone (already how `tools/web-uploader/api/webhook.ts` treats `source=heyreach` today) — there is no HeyReach-side signature to check, ever. `events.py` already reflects this correctly; no code change needed here |
| `normalise_event(payload, headers)` | The 10 event types in `events.HEYREACH_EVENTS` | **Already built** — `events.handle_heyreach` (`events.py:818-937`) already does this work end-to-end, including the `HEYREACH_IGNORED` dedupe and the sentiment auto-tag branches. The gap is upstream (§8's missing webhook registrations), not in this function |

**Net assessment for today's go-live**: the event-ingress half
(`events.py`, `webhook.ts`, the Attio side) is already built and verified
against real payload shapes. The provider-adapter half
(`HeyReachProvider`, matching `InstantlyProvider`/`SmartleadProvider`'s
pattern) does not exist yet in `tools/ingest/`, and two facts from this
research directly affect how it should be built:
1. **Sequence writes need a real design decision** (branching tree vs. this
   repo's flat `Step` tuple) before `set_sequence` can be implemented —
   not just a mechanical port.
2. **The seats question needs a UI cross-check before any code trusts
   `accounts()`** — the API says 0 usable seats today; if that's actually
   true, there is no sender to push leads through regardless of how good
   the adapter is, and that's a Luka-facing blocker, not an engineering one.
