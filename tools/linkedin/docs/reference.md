# tools/linkedin reference

Covers: the full original text of sections condensed in
tools/linkedin/CLAUDE.md — the two-real-seats intro and governor/proxy/
premium/Slack-ping details, Steps 6 and 6b, the original Layout/Rules/
Commands prose, the original Module map, and the original Gotchas list.
Moved verbatim from tools/linkedin/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file (condensed form).

## Two real seats: the runbook (Luka, 2026-10-08)

**Where it stands (2026-10-08 night, seat setup pass).**

- Done: copy approved and promoted (`context/strategy/linkedin-copy-2026-10.md`,
  12 sections); 12 Planning LinkedIn rows on the Campaigns tab (the 50/50
  note test, `tools/planner/CLAUDE.md`); `LinkedIn total` still 0.
- Done: Steps 3, 4, 5 and 5b on `fine-ladybug-452`, with `control.dryRun`
  true throughout (backup `snap-1006736b3e51` taken before the seat writes).
  Snapshot: `runs/2026-10-08-two-seats-status.json`.

  | Seat | Unipile account | Handle | Proxy (expected) | Premium | Invites/day | State |
  |---|---|---|---|---|---|---|
  | `luka-main` | `yq3k0xr5T3a58bCuEX6T1Q` | lukaeric | GB (GB) | `["premium"]` | 0 | active |
  | `mahan-main` | `k199MovCTDSyNl5P-wajbQ` | mahan-javaheri-b70430173 | FR (FR) | `[]` (free) | 0 | active |

- `mahan-main` is the record the engine had as `mahan-throwaway` (Luka: it
  is Mahan's MAIN account). `registerSeat` relabelled it in place: same
  document, same Unipile account, one seat record. Its four old drafts
  (`li-*-owner-no-note`, `li-sales-l3-ops-no-note`,
  `li-content-l2-manager-no-note`) came with it; they were never live and
  only Archived tab rows name them.
- The 12 engine campaigns exist as drafts (`live: false`), ids in the tab's
  `LinkedIn id` column, every row still Planning (table in Step 5b).
- Not done: Step 1 (owners), Step 6 (Luka's number), Step 7 (go/no-go).
  Nothing enrolled, nothing sent. Do not connect a new Mahan account.

**What changed.** No trial and no throwaway. Two seats from day one: Luka's
main LinkedIn (`luka-main`) and Mahan's main LinkedIn (`mahan-main`).
LinkedIn is for L4 and L3 only; email and LinkedIn run in parallel on
different people.

- **The planner sets the pace.** The planner tab's `LinkedIn total` is the
  daily number. Luka raises it by hand. Each seat's share goes into the
  engine with `control:setSeatDailyInvites`.
- **No ramp.** A seat registers straight into `active`. The 5/8/12/16 stage
  table no longer caps anything. A `ramping` seat (one back from a halt, a
  long pause or 5 quiet days) sends at the planner's number like an
  `active` one.
- **What the governor still enforces:**
  - 16 invites a day per seat at most (`pacing.ts` `INVITE_DAY_CEILING`).
  - 80 a week, minus 8 kept for the owner's own invites.
  - 25 messages and 30 profile views a day.
  - The send windows, the 90-second gap and the pending-invite ceiling.
  - Every halt: checkpoint, 429/422, status flip, accept rate under 15%.
    The accept-rate floor now applies to `ramping` seats too.
- **Day to day:** each day the engine draws 80 to 100% of the seat's number
  (5 means 4 or 5). Leftovers go out the next weekday.
- **Each seat has its own proxy country, checked every hour** (Luka
  2026-10-08: `luka-main` GB while he is in the UK, `mahan-main` FR).
  - It is the seat's `expectedProxyCountry`, set at registration and changed
    later with `control:setSeatProxyCountry`. A seat registered before this
    setting existed expects AE.
  - `registerSeat` refuses a seat whose Unipile proxy is not that country,
    and writes nothing.
  - The hourly health read pauses a live seat's sending the moment its proxy
    reads anything else. It posts `seat_proxy_mismatch` to #alerts, naming
    both countries and paging the seat's owner.
  - The pause lifts by itself on the first read that shows the seat's
    country again.
  - Why this is needed: Unipile moved the throwaway from AE to France
    silently between 09-18 and 09-24. Its automatic proxy can fall back to
    another country when none is free in the one asked for.
- **Notes need Premium.** A free LinkedIn account sends about 5 notes a
  month. The engine stores each seat's `premiumFeatures` (registration and
  every hourly read). A `note` campaign's order on a seat with none is
  refused `sequence:note_needs_premium` and nothing is enrolled; the seat's
  no-note campaigns run normally. `mahan-main` is free today, so his three
  `/note` rows cannot run until a health read shows Premium (Luka asks
  Mahan to upgrade); keep them Planning anyway.
- **Slack pings.** A prospect's first LinkedIn reply, or a first confirmed
  invite accept, posts one message to #alerts through the Nairon AI Agent
  bot. The layout is the email positive-reply alert's: person, company,
  campaign, seat, time, the reply's own words. Nothing else pings.
  - Replies arrive within about an hour (the messages poll).
  - Accepts arrive within about four hours (the relations poll).
  - The webhook only speeds this up once it covers the new accounts.


### Step 6 · Set the daily number (whenever `LinkedIn total` changes)

Split the planner's `LinkedIn total` between the two seats the way the
Campaigns tab binds the LinkedIn rows (for example 10 → 5 + 5). Then:

- The planner's own split is close to even, not exact: an odd count per
  persona goes to `luka` first (`tools/planner/CLAUDE.md`, "The 50/50 note
  test"). A seat given more than its number sends the rest the next
  weekday.

```bash
npx convex run control:setSeatDailyInvites '{"seatId":"luka-main","invitesPerDay":8,"by":"luka"}'
```

- Above 16 is written as 16, and `clampedFrom` says so.
- **When it bites (`appliesToday` in the reply):**
  - Made before the seat's send window opens (Dubai ~17:00): it applies
    the same evening. Today's plan is redrawn.
  - Made after the window opened: it applies from tomorrow. A mid-window
    redraw would fire every already-past slot at once.
- 0 is allowed and means no invitations that day (both seats sit at 0
  today). It does not stop follow-up messages or reads; to stop every
  write on a seat, use `control:seatPause`.
- Seat verbs that take a Convex id (`seatPause`, `release`) need the `_id`
  from `npx convex data seats`.

### Step 6b · Change a seat's proxy country (when an owner moves)

```bash
npx convex run control:setSeatProxyCountry '{"seatId":"luka-main","country":"AE","by":"luka"}'
```

- Two letters, any case (`UK` is refused: use `GB`). A run row
  `seat:proxy:set:<seat>=<cc>` records it.
- Fail closed: if the seat is sending and its last read showed another
  country, it is paused at once (`unipile:proxy_country_mismatch`) and the
  owner is paged; the next hourly read showing the new country frees it.
- A seat already held for its proxy is freed only by a fresh read, never
  by this verb.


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
- **Slack alerts go through the Nairon Slack app (WPU16, decisions.md 2026-09-24), never an incoming webhook.** Two declared variables: `SLACK_BOT_TOKEN` (the app's bot token, a secret: never logged, printed, returned or written to a run document; it rides only in the `Authorization: Bearer` header) and `SLACK_ALERTS_CHANNEL` (the `#alerts` channel id). `alerts.ts` `postSlack` and `daily.py` `notify_slack` both `POST https://slack.com/api/chat.postMessage` with `{channel, text}`. Delivery is the response BODY's `ok` (Slack answers HTTP 200 with `ok:false` on `not_in_channel`, `channel_not_found`, `invalid_auth`), never the HTTP status; a 429 is recorded undelivered with its Retry-After and never retried inside the action. An undelivered alert's runId carries the error: `alert:<kind>:<rowId>:<at>#<error>[;retry_after=<n>s]` (no schema field for it yet), and `report:daily` lists it under `alerts.undelivered`. The bot must be invited to the channel or every post answers `not_in_channel`. Switching a deployment: set the two new variables, deploy, then `npx convex env remove SLACK_WEBHOOK_URL --deployment <name>` (it cannot be removed while live code still declares it), then `npx convex codegen` so `_generated/server.d.ts` lists the new pair.

## Commands

Every `npx` command below runs from the **repo root**, where `package.json`
and `convex.json` live — never from inside `tools/linkedin/`.

- `npx vitest run --config tools/linkedin/vitest.config.ts governor` — the governor test suite
- `npx vitest run --config tools/linkedin/vitest.config.ts pacing` — the pacing/day-plan test suite
- `npx vitest run --config tools/linkedin/vitest.config.ts timezones` — the timezone lookup and feasibility test suite
- `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json` — typecheck every Convex function under `convex/`
- `python3 -m tools.linkedin.test_reasons` — mirror test, `reasons.py` against `convex/reasons.ts`
- `python3 -m tools.linkedin.test_timezones` — mirror test, `timezones.py` against `convex/timezones.ts`
- `./tools/linkedin/deploy/deploy.sh` — plan only (default), prints the seven declared variables' presence (WPU16: `SLACK_BOT_TOKEN` and `SLACK_ALERTS_CHANNEL` replace `SLACK_WEBHOOK_URL`), the target deployment and the manual removal command for the retired `SLACK_WEBHOOK_URL`, no `npx` call
- `./tools/linkedin/deploy/deploy.sh --deploy` — pushes the seven declared variables and runs the dev push against `fine-ladybug-452`; refuses before any `npx` call if any variable is missing
- `./tools/linkedin/deploy/deploy.sh --dev --smoke` (or `--smoke` alone) — `npx convex run control:status` plus a dry-run two-person slot through the facade; writes `tools/linkedin/runs/<date>-wpu11-smoke.json` whether it passes or fails
- `./tools/linkedin/deploy/deploy.sh --backup` — weekly `npx convex export`, written to `$HOME/backups/linkedin-engine/` (mode 600 in a 700 dir), 8 snapshots retained, oldest deleted on write; never touches git
- `./tools/linkedin/deploy/deploy.sh --release-pause` — guard only, never an operator: refuses (exit 3) while `ENGINE_RESTORED_FROM_SNAPSHOT` is set, otherwise prints (never runs) the manual `control:resume` command
- `./tools/linkedin/deploy/deploy.sh --mark-restored` — stamps the restore marker; only WPU13's rehearsal calls this
- `npx convex run control:registerSeat '{"seatKind":"daily_driver",...}'` — adopt a real seat (runbook Step 5)
- `npx convex run control:setSeatDailyInvites '{"seatId":"luka-main","invitesPerDay":N,"by":"luka"}'` — the planner's number for one seat, 0 to 16 (0 = no invitations); today's plan redrawn only if its window has not opened yet (runbook Step 6)
- `npx convex run control:setSeatProxyCountry '{"seatId":"luka-main","country":"GB","by":"luka"}'` — change a seat's expected proxy country; pauses a sending seat at once if its last read shows another country (runbook Step 6b)

## Module map (original)


- `convex/governor.ts` — the root of trust: `decide(seat, actionType, now, windows, control)` behind the `peek`/`reserve` entry points, the six gate groups, the three verdicts
- `convex/seats.ts` section F — the two real seats (2026-10-08): `DAILY_DRIVER_SEATS` (with `takesOver` for mahan-main), `clampInvitesPerDay` (0..16), `dailyDriverCaps`, `proxyCountryOf`, `premiumFeaturesOf`; `PROXY_MISMATCH_PAUSE` is the engine pause `applyUnipileStatus` takes when a health read shows a proxy outside the seat's own country
- `convex/seats.ts` section G — per-seat proxy country and the note gate: `expectedProxyCountryOf` (absent = "ae"), `normalizeProxyCountry`, `seatSendsNotes`, `NOTE_NEEDS_PREMIUM`; `orders.ts` `create` refuses a `note` campaign's order on a seat without Premium
- `convex/alerts.ts` section G — the prospect pings: `renderProspectAlert` (pure), `loadProspectFacts`, `readAttioPersonFacts` (best-effort, read only), `prospectEvent` (scheduled by `detect.ts` on the first accept and the first reply only)
- `convex/pacing.ts` — the day-plan draw (drawn cap, jittered window, slots, min-gap sweep) and the rolling budget sums the governor reads
- `convex/timezones.ts` — mirror of `timezones.py`: the state-to-IANA lookup and the timezone feasibility check
- `convex/reasons.ts` — mirror of `reasons.py`: the closed reason and flag vocabulary every ledger stop cites

## Gotchas

- `reasons.py` and `timezones.py` are the source and the `.ts` files are mirrors — the `.py` changes first and the mirror test fails until the `.ts` matches.
- `governor.ts` and `pacing.ts` import nothing from `_generated` and never touch `ctx`, `Date.now()` or `env`, which is what makes a simulated week a loop rather than a timer.
- There are no day buckets and no midnight reset — the 24-hour and 7-day windows are true rolling sums off `chargeAt`, and an unresolved row never ages out.
- There is no cross-seat slot de-collision and adding one is a defect (review F14).
- The governor is deliberately not `@convex-dev/rate-limiter`, and PRD §3.4 records why.
- **`npx convex deploy` targets PRODUCTION.** The dev push against
  `fine-ladybug-452` is `npx convex dev --once` (there is no
  `CONVEX_DEPLOY_KEY` in `.env` for it to authenticate as anything else —
  G13). Never run a bare `npx convex deploy` from this repo's tooling.
- **`_generated/api.d.ts` is stale** — it lists only the modules that
  existed when it was last regenerated (which needs a real deploy). A new
  module is reached with `makeFunctionReference("module:function")` by
  name string, never `internal.<module>.<function>`, until the next real
  deploy regenerates it (see `ops.ts`'s own header for the pattern:
  `http.ts`'s `RECEIVE_REF`, `events.ts`'s `PROCESS_REF`).
- **`crons.ts` must never contain the substring `"ops"`** — `ops.test.ts`
  asserts this, because `ops.ts`'s two probes are test/ops-only surface and
  must never become reachable from a cron, a slot, or a route.
- **`deploy.sh` and `test_deploy.sh` changed mid-run on 2026-09-19** (this
  package's own U1 landing the `npx convex dev --once` target-bug fix and
  the `--backup`/`--mark-restored`/`--release-pause` flags) — a live
  reminder that another unit in the same package can publish under you;
  re-read before trusting anything you captured about either file earlier
  in a session.
