# tools/linkedin — Nairon's LinkedIn engine on Unipile (Convex runtime)

Convex functions live in `convex/` (repo `convex.json` points `functions` here).
Run every `npx convex …` command from the repo root. Dev deployment:
`fine-ladybug-452`. Production is reached only via `CONVEX_DEPLOY_KEY` in
`.env` — never run a bare `npx convex deploy` here (dev push is
`npx convex dev --once`).

Before any Convex work: read `convex/_generated/ai/guidelines.md` first.

Seat onboarding runbook, Unipile v1 API reference, and past bugfix write-ups:
`tools/linkedin/docs/`. Dated build/operational history: `context/history/`.

## Hard invariants

- Dry run is the default; no LinkedIn action happens without the governor's
  decision record. `control:setDryRun` flips it; `control:pause` stops every
  write on every seat (reads continue) — the kill switch.
- Governor caps per seat: 16 invites/day, 80/week (minus 8/week human
  reserve), 25 messages/day, 30 profile views/day, a 90s send gap. Any halt
  (checkpoint, 429/422, status flip, accept rate <15%) requires
  `control:release` with a named human — there is no ramp-back.
- Accept-rate floor is flag-only by default: `governor.ts` `ACCEPT_RATE_ENFORCED = false`
  flags `govern:cap_held_low_accept` and Slack-alerts below 20%; set it `true` and deploy
  to halve below 20% and halt below 15% (Luka's call, open since 2026-10-19).
- Every control verb's `by` must name a real human; `agent`/`engine`/
  `swarm`/`system`/empty are refused.
- A seat's proxy country is checked hourly; a mismatch auto-pauses that
  seat's sending and pages #alerts. Never register a seat on a proxy outside
  its expected country.
- A `note` campaign order is refused on a seat without Premium.
- Secrets live only in `.env`/`.env.local` or the Convex deployment env —
  never print a Unipile hosted-auth link, API key, or webhook secret
  anywhere, run reports included.
- Slack alerts go through the Nairon Slack app (`SLACK_BOT_TOKEN` +
  `SLACK_ALERTS_CHANNEL`), never an incoming webhook; delivery = the
  response body's `ok`, not HTTP status.
- `crons.ts` must never contain the substring `"ops"` (`ops.test.ts` asserts
  this) — `ops.ts`'s probes stay test/ops-only.
- `_generated/api.d.ts` is stale until the next real deploy — reach a new
  module with `makeFunctionReference("module:function")`, not
  `internal.<module>.<function>`.
- We are a Unipile **v1** tenant; v2 is a different API and 401s here.
  Pagination is `{object, items, cursor}`. `UNIPILE_DSN` already carries its
  scheme — build URLs through `normalizeBaseUrl()`. v1 webhooks are not
  HMAC-signed; polling is the source of truth. Full route table:
  `docs/unipile-v1-api-notes.md`.
- **The providerId resolves live, not from upstream.** `sequence.ts` rule 10
  lets an `invite` through without one; `send.ts` fetches and stores the
  classic `provider_id` before inviting. Read `docs/known-fixes.md` before
  editing `send.ts` or `sequence.ts`.
- `campaigns.steps[].delayAfterDays` is the wait AFTER a step, not before —
  `sequence.ts messageStepsFromCampaignSteps` does the shift. Get this
  backwards and the schedule misfires silently. Same doc as above,
  `docs/known-fixes.md`.

## Module map

| Module | What it does |
|---|---|
| `convex/governor.ts` | root of trust: `decide()` behind peek/reserve |
| `convex/seats.ts` | roster, caps, proxy-country + premium checks |
| `convex/pacing.ts` | day-plan draw: cap, jittered window, slots |
| `convex/sequence.ts` | step sequencing, provider-id resolution |
| `convex/send.ts` / `tick.ts` | the send path and the scheduler tick |
| `convex/orders.ts` | campaign/order intake from the facade |
| `convex/control.ts` | operator verbs (seat register/pause/caps) |
| `convex/alerts.ts` | prospect-reply/accept Slack pings |
| `convex/unipile.ts` / `http.ts` | Unipile v1 client + webhook ingress |
| `convex/timezones.ts`, `reasons.ts` | mirrors of the `.py` source files |
| `convex/ops.ts` | test-only race/lateness probes, never route-reachable |

## Commands

- `npx vitest run --config tools/linkedin/vitest.config.ts governor|pacing|timezones`
- `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json`
- `./tools/linkedin/deploy/deploy.sh` — plan only (default)
- `./tools/linkedin/deploy/deploy.sh --deploy` — push to dev; refuses if any declared env var is missing
- `./tools/linkedin/deploy/deploy.sh --smoke` — status + dry-run two-person slot
- `./tools/linkedin/deploy/deploy.sh --backup` — snapshot to `$HOME/backups/linkedin-engine/`, never touches git
- `npx convex run control:status '{"now":<epoch ms>}'`
- `npx convex run control:registerSeat '{...}'` — adopt a seat; see `docs/seat-onboarding-runbook.md`
- `npx convex run control:setSeatDailyInvites '{"seatId":...,"invitesPerDay":N,"by":...}'` (0-16)
- `npx convex run control:setSeatProxyCountry '{"seatId":...,"country":"GB","by":...}'`
- `npx convex run control:setDryRun '{"dryRun":false,"by":...,"reason":...}'`

## Gotchas

- `reasons.py`/`timezones.py` are the source; the `.ts` files are mirrors — edit `.py` first.
- `governor.ts`/`pacing.ts` touch no `_generated`, `ctx`, `Date.now()`, or `env` — that's what makes a simulated week a loop, not a timer.
- No day buckets, no midnight reset: 24h/7d windows are rolling sums off `chargeAt`.
- No cross-seat slot de-collision — adding one is a defect (PRD review F14).
- The governor is deliberately not `@convex-dev/rate-limiter` (PRD §3.4).

## Docs

| File | Covers |
|---|---|
| `docs/known-fixes.md` | The 2026-10-09 providerId + m-step-delay bug write-ups, and the WPU11 review-fix passes |
| `docs/seat-onboarding-runbook.md` | Steps 1-7 of connecting a real seat, after-a-halt notes, the WPU17 seat verbs |
| `docs/unipile-v1-api-notes.md` | The full Unipile v1 route table, pagination envelope, DSN quirks |
| `docs/reference.md` | Original full text of every section condensed above (two-seats intro, governor/proxy/premium detail, Steps 6/6b, Layout/Rules/Commands prose, Module map, Gotchas) |

Read the matching doc before changing the modules it covers.
