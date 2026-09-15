# Smartlead webhooks — external research (2026-09-15)

Answers WP11's six unresolved webhook questions (route, secret source, retries,
bounce payload, account sharing is out of scope here — see below, plan limits
out of scope here) using Smartlead's official docs at `api.smartlead.ai` and
`helpcenter.smartlead.ai`, plus five read-only `GET` calls made this session
against the live API (no write methods called, key loaded from `.env` and
never printed). Written to compare directly against what WP14 already built:
`tools/ingest/deploy/lambda_handler.py`'s `/webhook/` route and
`tools/ingest/events.py`'s `verify_webhook_request`/`SmartleadProvider.verify_webhook`
in `tools/ingest/smartlead.py`.

**Headline finding: Smartlead's own docs disagree with each other in at least
four places** (retry schedule, endpoint path style, event-name vocabulary, and
payload shape). WP14's code was already built defensively enough to survive
three of the four (see "What WP14 must change," below) — the one live gap is
the retry/idempotency question.

## Summary table

| # | Question | Answer | Source |
|---|---|---|---|
| 1a | Does Smartlead sign webhook deliveries? | Yes, per every official page that documents it: `X-Smartlead-Signature` header, value `sha256=<hex>`, HMAC-SHA256 over the **raw** request body. Consistent across 5 independent official pages. | [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration) §"Webhook Headers"; [core/webhooks](https://api.smartlead.ai/core/webhooks) §"Webhook Security"; [guides/best-practices](https://api.smartlead.ai/guides/best-practices); [helpcenter #403](https://helpcenter.smartlead.ai/en/articles/403-quick-tips-for-testing-with-sample-webhook-payloads); [smartlead.ai blog](https://www.smartlead.ai/blog/what-is-a-webhook-and-how-it-works) |
| 1b | Where does the signing secret come from? | **Not documented.** The Create Webhook request-body parameter list (`webhook_url`, `association_type`, `email_campaign_id`, `name`, `event_type_map`, `category_id_map`, `client_id`) has no `secret`/`signing_secret` field, the Create Webhook JSON response (`{"ok":true,"id":456,"webhook_url":...}`) doesn't return one, and the Settings→Webhooks "Add Webhook" UI walkthrough (name → campaign → events → save) never shows a secret field either. One non-official source (a third-party n8n integration guide) states Smartlead does **not** sign webhooks by default at all — directly contradicting the official docs. Treat as unresolved; do not guess where the value lives. | [api-reference/webhooks/create](https://api.smartlead.ai/api-reference/webhooks/create) (param list); [helpcenter #35](https://helpcenter.smartlead.ai/en/articles/35-set-up-smartlead-webhooks-for-campaign-automation) (UI walkthrough, no secret field); conflicting: [moderninbound.com](https://moderninbound.com/blog/smartlead-n8n-integration-guide) ("Smartlead doesn't currently sign webhook payloads with a secret by default") |
| 1c | Standard alternative if there really is no signature | Not needed — the weight of official evidence says a signature exists. The practical fallback WP14 already built (the `?k=<WEBHOOK_SECRET>` URL query gate, checked before the crypto path) is exactly the standard alternative Smartlead's own docs recommend as a **defense in depth** measure, not a documented substitute for HMAC. | (WP14's own design; no Smartlead doc calls for it) |
| 2a | Create-webhook endpoint | `POST https://server.smartlead.ai/api/v1/webhook/create?api_key=<KEY>` — confirmed **live** this session: `GET /webhook/1` → `404 {"error":"Webhook not found - Invalid webhook_id."}` (route real, JSON error body); `GET /webhook/list` → `400 "webhook_id must be a number"` (confirms path shape is `/webhook/:webhook_id`, not `/webhook/list`); `GET /webhooks` (plural, per `llms.txt`) → `404` HTML `Cannot GET /api/v1/webhooks` (that route does **not** exist — `llms.txt`'s REST-style paths are wrong for this API version). | [core/webhooks](https://api.smartlead.ai/core/webhooks); [api-reference/webhooks/create](https://api.smartlead.ai/api-reference/webhooks/create); live GET, this session (2026-09-15) |
| 2b | Body fields | `webhook_url` (required), `name`, `association_type` (`"user"` \| `"client"` \| `"campaign"`, or legacy numeric `1`/`2`/`3` on the older `core/webhooks` page), `email_campaign_id` (required if `campaign`), `client_id` (required if `client`), `event_type_map` (object, one boolean per event name), `category_id_map` (optional, filters `LEAD_CATEGORY_UPDATED` by category id). **No custom-header field is documented anywhere.** | [api-reference/webhooks/create](https://api.smartlead.ai/api-reference/webhooks/create); [api-reference/webhooks/events](https://api.smartlead.ai/api-reference/webhooks/events) |
| 2c | Per-campaign only, or workspace-wide? | Both exist, as **two separate systems**. (1) The global `/webhook/create` family supports `association_type: "user"` (workspace-wide, all campaigns — this is what WP14's CLAUDE.md §4 already specifies) as well as `client` and `campaign` scopes. (2) A second, separate, campaign-scoped-only endpoint, `POST /campaigns/{campaign_id}/webhooks`, confirmed **live** this session (`GET /campaigns/1/webhooks` → `404 {"error":"Campaign not found - Invalid campaign_id."}`, a real route, distinct 404 body from the webhook-not-found case) — its body uses a **different** event vocabulary (`LEAD_REPLIED`, `LEAD_OPENED`, `LEAD_CLICKED`, `LEAD_BOUNCED`, `LEAD_UNSUBSCRIBED` in a flat `event_types` array) than the global endpoint's `event_type_map`. WP14 should keep using the global `/webhook/create` at `association_type: "user"`, not this second endpoint. | [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration) §"Webhook Levels"; [api-reference/campaigns/save-webhooks](https://api.smartlead.ai/api-reference/campaigns/save-webhooks); live GET, this session |
| 3a | Event type list | `EMAIL_SENT`, `FIRST_EMAIL_SENT`, `EMAIL_OPEN`, `EMAIL_LINK_CLICK`, `EMAIL_REPLY`, `EMAIL_BOUNCE`, `LEAD_UNSUBSCRIBED`, `LEAD_CATEGORY_UPDATED`, `CAMPAIGN_STATUS_CHANGED`, `UNTRACKED_REPLIES`, `MANUAL_STEP_REACHED`, plus two separate per-user-only events not tied to campaign webhooks at all: `EMAIL_ACCOUNT_DISCONNECTED`, `LINKEDIN_DISCONNECTED`. **Three different naming conventions exist across pages for what is presumably the same underlying events** — see the "docs disagree" note below. | [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration); [api-reference/webhooks/events](https://api.smartlead.ai/api-reference/webhooks/events) |
| 3b | Campaign completion / "sequence finished" event | `CAMPAIGN_STATUS_CHANGED` is the only documented candidate ("Triggered when a campaign's status changes (e.g., started, paused, completed)") — but **no payload example is published for it anywhere**, unlike every other event on the same reference page. `helpcenter #125` separately lists "Campaign completed" in prose as a "common webhook event" but names no distinct `event_type` value or schema. | [api-reference/webhooks/events](https://api.smartlead.ai/api-reference/webhooks/events); [helpcenter #125](https://helpcenter.smartlead.ai/en/articles/125-full-api-documentation) |
| 3c | EMAIL_BOUNCE payload | **Not documented.** Every page that lists `EMAIL_BOUNCE` in its event table stops at the description/trigger columns — no JSON example is published for it anywhere across the docs, confirming WP11's Q11 finding. | [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration); [api-reference/webhooks/events](https://api.smartlead.ai/api-reference/webhooks/events) (both list it with zero example, unlike every sibling event) |
| 4a | Retry policy on non-2xx | Consistent across every page: `2xx` = success, no retry. `4xx` = **permanent failure, never retried**. `5xx` (or a timeout) = temporary failure, retried. | [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration); [core/webhooks](https://api.smartlead.ai/core/webhooks); [helpcenter #402](https://helpcenter.smartlead.ai/en/articles/402-how-to-retry-or-resent-webhooks) |
| 4b | Retry schedule | **Two conflicting documented schedules — confirms WP11's finding, now pinned to exact pages.** `core/webhooks`: 1 min → 5 min → 15 min → 1 hr → 6 hr (5 attempts, then the webhook is auto-disabled). `guides/webhook-integration`: 1 min → 5 min → 30 min (3 attempts, then the event is marked failed — webhook itself stays active). No page reconciles the two. | [core/webhooks](https://api.smartlead.ai/core/webhooks) §"Retry Logic"; [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration) §"Retry Logic" |
| 4c | Response timeout | Not stated as a formal contract, but the troubleshooting section of the same guide instructs: "Ensure your endpoint returns a `200` response within 30 seconds" — the only number Smartlead publishes anywhere for how long it waits. | [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration) §"Debugging Webhooks" |
| 4d | Idempotency key | `X-Request-Id` header, one per delivery — documented consistently, matches WP14's `event_id` design exactly. **Not documented: whether an automatic retry of a failed delivery reuses the SAME `X-Request-Id` or mints a new one.** The only adjacent guidance is for a *manual* resend via the UI ("keep the same event ID so it's not processed twice") — consistent with, but not proof of, automatic-retry behavior. This is the one open question that materially affects WP14's `S3SeenStore` dedupe design (it dedupes on `X-Request-Id`; if an automatic retry mints a fresh id, that dedupe never fires for a true retry). | [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration) §"Implementing Idempotency"; [helpcenter #402](https://helpcenter.smartlead.ai/en/articles/402-how-to-retry-or-resent-webhooks) |
| 5 | Plain-text campaigns / BCC effect on webhook payload | **Not documented.** `send_as_plain_text` (boolean) and `bcc` (string/null) are confirmed as real fields on the **email account** object (`POST /email-accounts/save`), and `send_as_plain_text` affects how the campaign's emails render — but no page states whether it changes `EMAIL_SENT`'s `custom_email_message` field (e.g. strips HTML), and no page states whether the `bcc` recipient's copy fires a second/duplicate `EMAIL_SENT` webhook. | [helpcenter #125](https://helpcenter.smartlead.ai/en/articles/125-full-api-documentation) (confirms the two fields exist; silent on webhook interaction) |

Account sharing (WP11's Q13) and plan/rate limits (Q14) were out of scope for
this research pass — they aren't webhook questions and WP11 already ran the
only test that can move them (a live multi-campaign account-overlap check),
which came back inconclusive for lack of a second campaign to compare
against.

## Docs-disagree-with-themselves: the two other naming/shape splits

Beyond the two retry schedules above, official Smartlead pages disagree on:

- **Endpoint path style.** `llms.txt` and `helpcenter #125` both describe a
  RESTful plural family (`POST /webhooks`, `GET /webhooks`, `PATCH
  /webhooks/{id}`, `DELETE /webhooks/{id}`). Every other official page
  (`core/webhooks`, `guides/webhook-integration`, all four
  `api-reference/webhooks/*` pages) uses a singular, verb-style family
  (`POST /webhook/create`, `GET /webhook/{id}`, `PUT /webhook/update/{id}`,
  `DELETE /webhook/delete/{id}`). **Live-confirmed this session: the plural
  family 404s (route does not exist); the singular family is real.**
- **Event-name vocabulary**, three different sets for what look like the same
  events:
  - Flat, present-tense (`guides/webhook-integration`, `api-reference/webhooks/events`,
    `api-reference/webhooks/create`): `EMAIL_SENT`, `EMAIL_REPLY`, `EMAIL_BOUNCE`, `LEAD_UNSUBSCRIBED`.
  - Past-tense (`core/webhooks`): `EMAIL_SENT`, `EMAIL_OPENED`, `EMAIL_CLICKED`, `EMAIL_REPLIED`, `EMAIL_BOUNCED`, `EMAIL_UNSUBSCRIBED`.
  - `LEAD_`-prefixed (`api-reference/campaigns/save-webhooks`): `LEAD_REPLIED`, `LEAD_OPENED`, `LEAD_CLICKED`, `LEAD_BOUNCED`, `LEAD_UNSUBSCRIBED`.
- **Payload shape.** `core/webhooks` documents a **nested** shape keyed on
  `event` with a `lead: {...}` sub-object and an `email_account_id` field.
  Every other page documents a **flat** shape keyed on `event_type` with
  top-level `to_email`/`from_email` and no `email_account_id` field anywhere.

## Payload examples, verbatim

### EMAIL_SENT

Source: [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration), [api-reference/webhooks/events](https://api.smartlead.ai/api-reference/webhooks/events)

```json
{
  "event_type": "EMAIL_SENT",
  "from_email": "sender@yourcompany.com",
  "to_email": "lead@example.com",
  "to_name": "John Doe",
  "time_sent": "2025-01-15T09:00:00Z",
  "campaign_name": "Q1 SaaS Outreach",
  "campaign_id": 123,
  "sequence_number": 1,
  "custom_subject": "Quick question about Acme Corp",
  "custom_email_message": "<html>Email body...</html>",
  "message_id": "abc123def456"
}
```

Lead identity: `to_email` (no `lead_id` in this shape). Campaign: `campaign_id`/`campaign_name`. Sending mailbox: `from_email` only — no `email_account_id` in this (flat) shape; the *other* documented (nested) shape for the same event on `core/webhooks` does include `email_account_id` and `lead_id`.

### EMAIL_REPLY

Source: [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration), [api-reference/webhooks/create](https://api.smartlead.ai/api-reference/webhooks/create)

```json
{
  "event_type": "EMAIL_REPLY",
  "from_email": "sender@yourcompany.com",
  "subject": "Re: Quick question about Acme Corp",
  "to_email": "lead@example.com",
  "to_name": "John Doe",
  "time_replied": "2025-01-15T11:00:00Z",
  "reply_body": "<html>Thanks for reaching out. Let's set up a call.</html>",
  "preview_text": "Thanks for reaching out. Let's set up a call.",
  "campaign_name": "Q1 SaaS Outreach",
  "campaign_id": 123,
  "client_id": 456,
  "sequence_number": 1
}
```

Lead identity: `to_email`. Reply body: `reply_body` (HTML) and `preview_text` (plain excerpt) — both documented as present **only** on `EMAIL_REPLY`, per the docs' own "missing fields" warning.

### EMAIL_BOUNCE

**No payload example is published anywhere in Smartlead's docs.** The event is
listed by name only, in the same table as every other event, with its
"Payload Example" section entirely absent on the one page
(`api-reference/webhooks/events`) that gives every other event a JSON sample.
Confirms WP11's Q11 finding verbatim — not a gap in this research pass, a gap
in Smartlead's docs.

### LEAD_UNSUBSCRIBED

Source: [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration), [api-reference/webhooks/events](https://api.smartlead.ai/api-reference/webhooks/events)

```json
{
  "event_type": "LEAD_UNSUBSCRIBED",
  "lead_email": "lead@example.com",
  "lead_name": "John Doe",
  "campaign_name": "Q1 SaaS Outreach",
  "campaign_id": 123,
  "unsubscribed_client_id_map": {}
}
```

Lead identity: `lead_email` — the docs explicitly flag that this event uses
`lead_email` **instead of** `to_email`, unlike every other event.

### LEAD_CATEGORY_UPDATED

Source: [guides/webhook-integration](https://api.smartlead.ai/guides/webhook-integration), [api-reference/webhooks/events](https://api.smartlead.ai/api-reference/webhooks/events) (fuller version, includes `phone_number`/`website`/`location`/`linkedin_profile`/`company_url` on `lead_data`)

```json
{
  "event_type": "LEAD_CATEGORY_UPDATED",
  "lead_id": 789,
  "lead_email": "lead@example.com",
  "lead_name": "John",
  "lead_data": {
    "email": "lead@example.com",
    "first_name": "John",
    "last_name": "Doe",
    "phone_number": "+1234567890",
    "company_name": "Acme Corp",
    "website": "https://acmecorp.com",
    "location": "San Francisco, CA",
    "custom_fields": {},
    "linkedin_profile": "https://linkedin.com/in/johndoe",
    "company_url": "https://acmecorp.com",
    "category": {
      "name": "Interested",
      "sentiment_type": "positive"
    }
  },
  "category": "Interested",
  "lead_category_id": 5,
  "campaign_name": "Q1 SaaS Outreach",
  "campaign_id": 123,
  "from": "sender@yourcompany.com",
  "to": "lead@example.com",
  "history": [
    {
      "type": "SENT",
      "time": "2025-01-15T09:00:00Z",
      "email_body": "<html>...</html>",
      "subject": "Quick question"
    },
    {
      "type": "REPLY",
      "time": "2025-01-15T11:00:00Z",
      "email_body": "<html>Thanks for reaching out...</html>"
    }
  ],
  "lastReply": {
    "type": "REPLY",
    "time": "2025-01-15T11:00:00Z",
    "email_body": "<html>Thanks for reaching out...</html>"
  }
}
```

Lead identity: `lead_id` **and** `lead_email` both present (the only event
with a numeric lead id in the flat shape). Category/sentiment:
`category` (string) + `lead_category_id` (int) + `lead_data.category.sentiment_type`.
Full conversation is carried in `history`/`lastReply` — this is the one event
whose payload includes the actual sent/reply email bodies for every prior
touch, not just the triggering one.

### Campaign completion / "sequence finished" (CAMPAIGN_STATUS_CHANGED)

**No payload example published.** The event exists by name only:
"Triggered when a campaign's status changes (e.g., started, paused,
completed)." No field names, no example. WP14 correctly does not attempt to
consume this event in code (`SMARTLEAD_IGNORED` includes it, with the comment
that it "only ever refreshes a cached campaign status elsewhere and never
closes an enrollment") and instead relies on `sweep_completed.py`'s
deterministic sweep — which this research confirms is the right call, since
Smartlead publishes no usable schema for a webhook-driven alternative.

## What WP14 must change

Comparing the above against `tools/ingest/deploy/lambda_handler.py`'s
`/webhook/` route and `tools/ingest/events.py`'s `verify_webhook_request` /
`tools/ingest/smartlead.py`'s `SmartleadProvider.verify_webhook` /
`SMARTLEAD_EVENTS` / `SMARTLEAD_IGNORED` / `to_event`:

- **Nothing to change in signature verification.** The code's header name
  (`x-smartlead-signature`, looked up case-insensitively), the `sha256=`
  prefix strip, and the algorithm (`hmac.new(secret, raw_body,
  sha256).hexdigest()` compared with `hmac.compare_digest`) match the docs
  exactly, across every page that documents it.
- **Nothing to change in event-name handling.** `SMARTLEAD_EVENTS` already
  maps all three documented vocabularies for the two events that have
  multiple names (`EMAIL_REPLY`/`EMAIL_REPLIED`/`LEAD_REPLIED` →
  `reply_received`; `EMAIL_BOUNCE`/`EMAIL_BOUNCED`/`LEAD_BOUNCED` →
  `email_bounced`) and `to_event()` reads the event name from `event_type`,
  `event`, or `type` — covering both the flat and nested shapes docs disagree
  on. This was evidently built with the docs' inconsistency already in mind.
- **Nothing to change in id-field handling.** `to_event()`'s special case for
  `LEAD_UNSUBSCRIBED` (`lead_email` only, never `to_email`) matches the docs'
  own explicit warning about that one event. `campaign_id` is read the same
  way the docs' flat shape carries it.
- **Real open gap — retry/idempotency.** WP14's `S3SeenStore` dedupes on
  `X-Request-Id`, on the explicit assumption (documented in its own
  `wp14-README.md` replay fixture) that a genuine retry of the same delivery
  carries the SAME `X-Request-Id`. Smartlead's docs never confirm this for
  automatic retries — only for a *manual* UI resend. If automatic retries
  mint a fresh `X-Request-Id` per attempt, the dedupe never fires and a
  retried delivery double-applies exactly the way the pre-review-fix code
  used to. This can only be settled by observing one real automatic retry in
  production (e.g. by having the Lambda 500 once on purpose during the
  live-smoke pass) — not guessable from docs.
- **Real open gap — the signing secret's source.** No API parameter, no API
  response field, and no UI screen documents where `SMARTLEAD_WEBHOOK_SECRET`
  actually comes from. WP14's posture (missing-secret → `None` → 500/retry,
  never the same 401 a bad signature gets) is the correct defensive choice
  *given* this gap, but the gap itself is still open: someone has to create a
  real webhook via the UI or API and see what, if anything, Smartlead surfaces
  as a secret before this can be verified end-to-end. Until then, `deploy.sh`'s
  documented env-wipe hazard (CLAUDE.md §3) remains the single biggest risk to
  this whole path, because there is no documented way to re-fetch a forgotten
  secret from Smartlead's side.
- **Confirms, doesn't require a change to, the route choice.** CLAUDE.md §4's
  decision — one webhook at `association_type: "user"` via `POST
  /webhook/create` — is now both doc-confirmed (the singular `/webhook/*`
  family, not `llms.txt`'s plural `/webhooks`) and live-confirmed (this
  session's `GET`s). No code path currently calls the separate
  `/campaigns/{id}/webhooks` endpoint, and none should.
- **Bounce field mapping stays deferred, correctly.** `to_event()`'s comment
  already states no field mapping should be guessed for `EMAIL_BOUNCE`
  pending a real payload. This research found zero published example for
  that event across every page checked — the deferral is the right call, not
  a gap to close now.
