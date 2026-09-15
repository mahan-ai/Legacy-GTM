# wp14- fixtures — webhook ingress, event categories, HMAC-over-Lambda-shapes

WP14's own fixtures, prefixed `wp14-` per the parallel-run rule (three
packages share `fixtures/smartlead/`; each owns only its own prefix). The
sibling `README.md` (WP11's) documents every other file in this directory
and is never edited here. All of these are consumed by `events.selftest`
(`python3 -m tools.ingest.events --selftest`), never by a live vendor call.

**No real secret appears anywhere below.** Every signature here is
re-derived from `webhook_hmac.json`'s own throwaway value,
`secret: "zz-smoke-webhook-secret"` — the same one WP11's smoke test used
and threw away. `SMARTLEAD_WEBHOOK_SECRET` never appears in a fixture file;
`events.selftest` sets it into `os.environ` for the duration of one check
and restores whatever was there before, never printing it.

## Category fixtures — `LEAD_CATEGORY_UPDATED` with a mapped category

| File | `lead_category` | Maps to (via `smartlead_categories.json`) |
|---|---|---|
| `wp14-event-category-meeting.json` | `Meeting Request` | `lead_meeting_booked` |
| `wp14-event-category-not-interested.json` | `Not Interested` | `lead_not_interested` |

Same shape as WP11's `event_lead_category_updated.json` (`lead_category:
"Interested"`) — only the category and timestamp differ. Together the three
files exercise all three `_INTEREST` outcomes end to end through
`handle_smartlead` → `apply_event`.

## Replay pair — proves dedupe keys on the delivery id, not the payload

| File | `sequence_number` | `X-Request-Id` |
|---|---|---|
| `wp14-replay-delivery-1.json` | 1 | `wp14-req-001` |
| `wp14-replay-delivery-2.json` | 2 | `wp14-req-001` |

Each file is `{"headers": {...}, "payload": {...EMAIL_SENT...}}`. The two
payloads deliberately DIFFER (`sequence_number` 1 vs 2, distinct
timestamps) while the `X-Request-Id` is the SAME — the fixture that proves
`handle()`'s dedupe guard keys on the delivery id, not on a hash of the
payload body (a payload-hash key would treat these as two different events
and double-write; the correct behaviour is a no-op on the second delivery).
`X-Smartlead-Signature` on each is a real HMAC-SHA256 of that payload's own
`json.dumps(payload, separators=(",", ":"))`, computed with the
`zz-smoke-webhook-secret` throwaway value — included for shape completeness
(a real delivery carries both headers together) but not itself
byte-verified by `events.selftest`'s replay check, which calls `handle()`
with an explicit `event_id=` the way §3's spec names it. The byte-level HMAC
proof lives in the `wp14-lambda-url-*.json` fixtures below.

## Lambda Function-URL shapes — the raw-bytes proof

Built from `webhook_hmac.json`'s `body` (a single-line JSON string) and
`webhook_hmac_bad.json`'s signature, wrapped in the shape a Lambda Function
URL actually delivers: `requestContext.http`, `queryStringParameters`,
`headers`, `body`, `isBase64Encoded`. Exercises `events.raw_body` and
`events.verify_webhook_request`.

| File | `body` | `isBase64Encoded` | `x-smartlead-signature` | Expected `verify_webhook_request` |
|---|---|---|---|---|
| `wp14-lambda-url-plain.json` | `webhook_hmac.json`'s string, verbatim | `false` | `webhook_hmac.json`'s signature (good) | `True` |
| `wp14-lambda-url-base64.json` | the SAME bytes, base64-encoded | `true` | same good signature | `True` — `raw_body` on this file must equal `raw_body` on the plain file byte-for-byte |
| `wp14-lambda-url-badsig.json` | the same plain body | `false` | `webhook_hmac_bad.json`'s signature (one hex character flipped) | `False` |
| `wp14-lambda-url-reserialised.json` | `json.dumps(json.loads(body), indent=2)` — same JSON object, different whitespace and key order | `false` | the ORIGINAL good signature | `False` — this is the fixture that proves why the raw bytes are never round-tripped through `json.loads`/`json.dumps` before the HMAC check: re-serialising a byte-identical-looking payload changes the bytes the signature was computed over, and a verifier that parses-then-reserialises before checking would wrongly pass a payload that never actually matched |
| `wp14-lambda-url-nosig.json` | same plain body | `false` | absent entirely (no `x-smartlead-signature` key) | Depends on `SMARTLEAD_WEBHOOK_SECRET`: `False` when a secret IS configured (a configured secret means every delivery must sign), `True` when it is not (token-only auth — `webhook_auth_flag` returns `events:token_only_auth` for this one) — see the 2026-09-15 23:51 decision in `context/process/decisions.md` |

All five share `x-request-id: wp14-req-100` and
`queryStringParameters.k: wp14-url-secret` (the outer `?k=` gate — checked
before any of this, by the Lambda, not by `verify_webhook_request` itself,
which only ever answers the signature question).

Re-derive any of the above with the same one-liner the sibling README uses:

```bash
python3 -c "import hmac,hashlib; print(hmac.new(b'zz-smoke-webhook-secret', b'<body>', hashlib.sha256).hexdigest())"
```
