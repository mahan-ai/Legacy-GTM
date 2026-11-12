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
- Governor caps per seat: invites/day never above `INVITE_DAY_CEILING` (30 since 2026-11-03;
  luka-main + mahan-main run 30/day, floor 100%, 158/week, Luka "30 per day per account ...
  everytday moving forward"), weekly cap minus 8/week human reserve, 25 messages/day, 30 profile views/day, a 90s send gap. Any halt
  (checkpoint, 429/422, status flip, accept rate <15%) requires
  `control:release` with a named human — there is no ramp-back.
- Accept-rate floor is flag-only: `governor.ts` `ACCEPT_RATE_ENFORCED = false` flags
  `govern:cap_held_low_accept` below 20% and `control:status` shows the rate, but the
  Slack alert stays silent until a seat has sent `ACCEPT_RATE_REVIEW_AFTER_INVITES` (300)
  engine invites since `ACCEPT_RATE_REVIEW_FROM` (2026-10-19). Luka, 10-19: "no need for
  now. need to let 300 requests since then". Enforcing (halve <20%, halt <15%) is his call.
- Copy edits to a queued step: `control:amendStepCasing` (case only) or
  `control:amendStepText` (any words; needs `by` + `approval` = Luka's quoted words).
  Both refuse once the step has an outbox row or the enrollment has ended.
- Every control verb's `by` must name a real human; `agent`/`engine`/
  `swarm`/`system`/empty are refused.
- A seat's proxy country is checked hourly; a mismatch auto-pauses that
  seat's sending and pages #alerts. Never register a seat on a proxy outside
  its expected country.
- A `note` campaign order is refused on a seat without Premium.
- Secrets live only in `.env`/`.env.local` or the Convex deployment env —
  never print a Unipile hosted-auth link, API key, or webhook secret
  anywhere, run reports included.
- **Only replies and accepts post to Slack** (Luka 2026-11-10: "keep replies and connects. delete
  all seat problems all other garbage"): deployment env `SLACK_ALERT_KINDS=prospect_replied,prospect_accepted`.
  Every other kind (seat problems included) is recorded in `runs`/report:daily with a muted note, never
  posted. Unset the var to post everything again.
- **Warm-path lookups are read-only and budgeted on their own** (Luka 2026-11-12, "30 per seat"):
  `network.ts` counts them in `networkLookups`, never as `profile_view`, so they cannot eat the
  invite path's profile reads. 30 per seat per rolling 24h, 60 s apart, seat-local 08:00-21:00,
  refused while the engine is paused or dry or the seat is paused/halted/locked/not running; a 429
  or checkpoint stops the seat's lookups for 24h; repeats within 7 days are served from the table.
  Grok reaches it only through `tools/riverwell/outreach.py network`, never Unipile directly.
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
| `convex/network.ts` | warm-path lookup (facade `POST /network/lookup`): a person's degree + the seat's mutuals, or the seat's connections at a company; own budget |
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
- `npx convex run control:setSeatDailyInvites '{"seatId":...,"invitesPerDay":N,"by":...}'` (0-30; optional
  `randomisationFloorPct` 50-100, `invitesPerWeek` 1-200 = weekMax, week hard stop +10)
- `npx convex run control:setSeatProxyCountry '{"seatId":...,"country":"GB","by":...}'`
- `npx convex run control:setDryRun '{"dryRun":false,"by":...,"reason":...}'`

## Gotchas

- `reasons.py`/`timezones.py` are the source; the `.ts` files are mirrors — edit `.py` first.
- `governor.ts`/`pacing.ts` touch no `_generated`, `ctx`, `Date.now()`, or `env` — that's what makes a simulated week a loop, not a timer.
- No day buckets, no midnight reset: 24h/7d windows are rolling sums off `chargeAt`.
- The seat day runs 07:00 to 02:00 seat-local (`SEAT_SANITY` 420-1560, 2026-10-19). 00:00-02:00
  belongs to the day before: key "today" with `seatDayKey`, never `localDateKey(now, seat.timezone)`.
- No cross-seat slot de-collision — adding one is a defect (PRD review F14).
- A day plan's window comes from the live campaigns + the modal recipient zone AT DRAW TIME. Orders for a new
  zone added after the draw (UAE, 2026-11-03) sit outside today's slots: redraw before the window opens with
  `npx convex run plan:redrawDay '{"seatId":<Convex _id>,"localDate":"YYYY-MM-DD","reason":"plan:redraw_..."}'`.
- UAE network lane (`li-uae-network-*`, Asia/Dubai, no planner): `python3 -m tools.linkedin.uae_network campaigns|review|orders`.
- A prospect's inbound `messages` rows can carry no `enrollmentId` (the reply is still detected: the enrollment
  goes `replied` and Slack alerts). Count replies by `chatId`, never by joining messages on enrollmentId (2026-11-05).
- The governor is deliberately not `@convex-dev/rate-limiter` (PRD §3.4).

## Docs

| File | Covers |
|---|---|
| `docs/known-fixes.md` | The 2026-10-09 providerId + m-step-delay bug write-ups, and the WPU11 review-fix passes |
| `docs/seat-onboarding-runbook.md` | Steps 1-7 of connecting a real seat, after-a-halt notes, the WPU17 seat verbs |
| `docs/unipile-v1-api-notes.md` | The full Unipile v1 route table, pagination envelope, DSN quirks |
| `docs/reference.md` | Original full text of every section condensed above (two-seats intro, governor/proxy/premium detail, Steps 6/6b, Layout/Rules/Commands prose, Module map, Gotchas) |

Read the matching doc before changing the modules it covers.
