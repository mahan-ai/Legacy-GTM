# tools/linkedin Unipile v1 API notes

Covers: the live Unipile v1 contract facts (route table, pagination
envelope, DSN quirks) settled against the real API, WPU3b.
Moved verbatim from tools/linkedin/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

## Live contract facts (WPU3b, runs 2026-09-18: part A, 23 and 30)

Settled against the live DSN with the throwaway seat connected
(`tools/linkedin/runs/2026-09-18-wpu3b-30.json` is the authority; the 21
sanitised responses live in `fixtures/unipile/real/`). Applied to the probe
(`probe/http.py`); being applied to `convex/unipile.ts` by WPU3c:

- **We are a Unipile v1 tenant. v2 is a different API we cannot reach.** v1:
  base `UNIPILE_DSN + /api/v1`, header `X-API-KEY`, and the account is chosen
  with `account_id` as a QUERY param on GET/DELETE and a BODY field on POST.
  v2: base `https://api.unipile.com/v2/{account_id}/…`, its own organisation
  and key, beta; our key gets `401 api/invalid_credentials` there. Any
  account-in-path route on our DSN (`/api/v1/{account_id}/users/…`) 404s with
  a bare Nest "Cannot GET" (run 23). The earlier note that "v2 is only a docs
  label" was wrong: it was inferred from `/accounts`, `/webhooks` and `/chats`,
  which exist in both versions. Decision: `context/process/decisions.md`
  2026-09-18 13:43.
- **v1 route table** (each verified against developer.unipile.com/reference,
  all answered live in run 30): `GET /users/{identifier}?account_id` (profile,
  carries `provider_id` and `member_urn`), `GET /users/relations?account_id&limit&cursor`
  (the `cursor` is a string), `GET /users/invite/sent?account_id&limit&cursor`
  (v1 flat `InvitationSent` items: `id`, `invited_user_id`, `invited_user_public_id`,
  `parsed_datetime`; the page carries a `cursor`, PRD Q7 = yes), `POST /users/invite`
  JSON `{account_id, provider_id, message?}` → **HTTP 201** `UserInvitationSent`
  with no `usage` field on a first send (Q5 open), `DELETE /users/invite/sent/{id}?account_id`,
  `GET /chats?account_id`, `GET /chats/{chat_id}/messages` (`is_sender` is an
  int, not a bool), `POST /chats` multipart `{account_id, attendees_ids, text}`
  (422 `Recipient cannot be reached` until the recipient is first degree),
  `POST /chats/{chat_id}/messages` multipart `{text}`, `GET /accounts`,
  `GET /accounts/{id}` (no `status`, `is_locked`, `auto_proxy_country` or
  `metadata` on the live body), `GET /webhooks`, `POST /hosted/accounts/link`.
  There is no v1 webhook delivery log (`/webhooks/conversations/` is v2 only).
- **v1 webhooks are not HMAC-signed.** Ingress verifies a shared-secret header
  we set on the webhook registration (WPU3c); polling stays the source of truth.
- **Prefix is `/api/v1`.** Single source of truth: `API_PREFIX` in `unipile.ts`.
- **The DSN already carries its scheme.** `UNIPILE_DSN` in `.env` is
  `https://host:port`, not bare `host:port` — build the base URL through
  `normalizeBaseUrl()`, never by prepending `https://` yourself, or you get
  `https://https://…`.
- **Pagination envelope is `{object, items, cursor}`**, not `data`/`next_cursor`.
  `/accounts` additionally carries `total_count` and `status_counts`, which
  `Page<T>` models as `totalCount`/`statusCounts` (null on every other route).
- **`/chats` does not validate `account_id`** — a dead or bogus id still 200s
  with an empty list. `/accounts/{id}` does 404 properly on the same id. Never
  infer seat presence/absence from an empty `listChats` page alone; confirm
  via `getAccount` first. See the pitfall comment on `listChats` in `unipile.ts`.
- **`createHostedAuthLink()`** (new WPU3 method) posts to
  `/api/v1/hosted/accounts/link` and returns `{object: "HostedAuthUrl", url}`.
  That `url` is a bearer-token secret on par with `apiKey` — never log it, and
  any run report built from its result must redact it before writing anywhere.

