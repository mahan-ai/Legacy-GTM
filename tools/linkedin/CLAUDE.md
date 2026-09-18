# tools/linkedin — Nairon's LinkedIn engine on Unipile (Convex runtime)

Status 2026-09-18 19:29: WPU1 governor, WPU2 schema/control/sweep, WPU3 transport, WPU3b live contract validation (runs 30 and 32 on the throwaway; 25 real fixtures; 147 probe checks), WPU3c transport on Unipile v1 + shared-secret webhook auth, WPU4 sequence engine (with the three send-path gate conditions), WPU5 detection, WPU6 webhook ingress, WPU7 seat lifecycle, WPU11a deploy tooling built and green (845 vitest across 20 files, tsc clean); WPU8 rendering + Attio mirror and WPU4i send-path integration building; nothing deployed to the dev deployment yet beyond the schema bindings (WPU11).
(Convex addendum pending note 08), setup: `context/process/13-linkedin-engine-setup.md`.

## Layout

- Convex functions live here in `convex/` because the repo root `convex.json` sets
  `"functions": "tools/linkedin/convex/"` (repo rule: one directory per tool). Run every
  `npx convex …` command from the repo root, where `package.json` and `convex.json` are.
- `convex/_generated/` is committed (types the code imports).
- Dev deployment: `fine-ladybug-452` (team Nairon, project gtm-hub, US East), recorded in the
  git-ignored `.env.local` as `CONVEX_DEPLOYMENT`, `CONVEX_URL`, `CONVEX_SITE_URL`.
  Production is a separate deployment reached with `CONVEX_DEPLOY_KEY` in `.env`.
- Python side (facade, tests, run reports) arrives with the work packages WPU1–WPU12.

## Rules

- Dry run is the default; no LinkedIn action without the governor's decision record.
- Secrets only in `.env` / `.env.local` and the Convex deployment's environment variables.
- Reports under `runs/`, committed; every run balances under the ledger law (`tools/CLAUDE.md`).

## Commands

Every `npx` command below runs from the **repo root**, where `package.json`
and `convex.json` live — never from inside `tools/linkedin/`.

- `npx vitest run --config tools/linkedin/vitest.config.ts governor` — the governor test suite
- `npx vitest run --config tools/linkedin/vitest.config.ts pacing` — the pacing/day-plan test suite
- `npx vitest run --config tools/linkedin/vitest.config.ts timezones` — the timezone lookup and feasibility test suite
- `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json` — typecheck every Convex function under `convex/`
- `python3 -m tools.linkedin.test_reasons` — mirror test, `reasons.py` against `convex/reasons.ts`
- `python3 -m tools.linkedin.test_timezones` — mirror test, `timezones.py` against `convex/timezones.ts`

## Module map

- `convex/governor.ts` — the root of trust: `decide(seat, actionType, now, windows, control)` behind the `peek`/`reserve` entry points, the six gate groups, the three verdicts
- `convex/pacing.ts` — the day-plan draw (drawn cap, jittered window, slots, min-gap sweep) and the rolling budget sums the governor reads
- `convex/timezones.ts` — mirror of `timezones.py`: the state-to-IANA lookup and the timezone feasibility check
- `convex/reasons.ts` — mirror of `reasons.py`: the closed reason and flag vocabulary every ledger stop cites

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

## Gotchas

- `reasons.py` and `timezones.py` are the source and the `.ts` files are mirrors — the `.py` changes first and the mirror test fails until the `.ts` matches.
- `governor.ts` and `pacing.ts` import nothing from `_generated` and never touch `ctx`, `Date.now()` or `env`, which is what makes a simulated week a loop rather than a timer.
- There are no day buckets and no midnight reset — the 24-hour and 7-day windows are true rolling sums off `chargeAt`, and an unresolved row never ages out.
- There is no cross-seat slot de-collision and adding one is a defect (review F14).
- The governor is deliberately not `@convex-dev/rate-limiter`, and PRD §3.4 records why.
