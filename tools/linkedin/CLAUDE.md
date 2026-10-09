# tools/linkedin — Nairon's LinkedIn engine on Unipile (Convex runtime)

## Two live bugs fixed 2026-10-09 (read before touching send.ts / tick.ts)

- **The invite resolves its own provider id.** Nothing upstream stores
  `enrollments.providerId`; the order's `publicIdentifier` is the finder's
  Sales Navigator `ACw…` id (or a vanity slug). Neither works on a classic
  invite, and an `ACw…` id would never match the accept join (relations
  `member_id` is classic). So:
  - `sequence.ts` rule 10 lets an `invite` through without a providerId when
    there is a publicIdentifier; every other step still needs one.
  - `tick.ts` asks the governor about the profile view too (`profile_view`
    caps, 30/day) before reserving such an invite.
  - `send.ts` `run`, after `beginSend` authorises: one
    `GET /users/{publicIdentifier}?notify=false`, then
    `send:storeResolvedProvider` charges a `profile_view` actionEvents row and
    stores the classic `provider_id`, then the invite goes with it.
  - A fetch that yields no classic id (an `ACw…`/`AE…` echo, a 404, a network
    error) never invites: the invite is recorded `failed`, nothing sent, the
    row parked `needs_human` with `sequence:no_provider_id`. Seat-level
    errors keep `halt_seat`.
- **m-step delays read the other way.** `campaigns.steps[].delayAfterDays` is
  the wait AFTER a step (copy_doc: `[invite 0, m1 3, m2 0]`); `nextStepFor`
  wants the wait BEFORE. `sequence.ts` `messageStepsFromCampaignSteps` gives
  each m-step the previous step's number: m1 on the accept, m2 three business
  days after m1. Both `definitionFromCampaign` copies (tick.ts, send.ts) call it.
- Tests: `convex/livefix.test.ts` (both bugs, through the real tick/send path).
- **Same day, review fixes** (`livefix.test.ts` group (c), each fails on the old code):
  - `orders.ts` inserts every order with `nextDueAt: now` (it was undefined "for the
    tick to set", which nothing did: the first live day sent zero invites). The tick's
    recovery scan, now also reading `planned`, stays as a safety net for the 22 rows
    created before; it reads 25 rows across BOTH seats, so it is not a queue.
  - Messages first: a slot walks due m1/m2/m3 rows (read by state, so past the 50-row
    due scan) before any invite or withdrawal. Slots come from the invite number, so a
    fresh accept used to wait behind every older due invite.
  - The last message ends the schedule: `nextStepFor` returns no step when the
    campaign has no next m-step. On the live `[invite, m1, m2]` shape, recording a
    sent m2 used to throw "has no step m3" and roll back (row stuck in m2_sending,
    the seat's lane never cleared).
  - A lane taken over during the invite's profile fetch: `run` records the attempt
    `failed` / `delivered: no` / `retry_once` / `send:begin_refused` instead of
    leaving the event reserved and the outbox sending for the reconciler.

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

### Step 1 · Before connecting (each owner, 10 min)

1. **Luka only:** disconnect your LinkedIn from HeyReach (seat 210622).
   Disconnect the account itself, not just its campaigns. Two tools on one
   account is the strongest restriction signal we know of (PRD §9.5 rule 3).
2. **Both:** on LinkedIn go to Settings → Sign in & security → Where you're
   signed in.
   - End every session that is not your own phone or laptop.
   - Note whether any automation tool showed up there.
3. **Both:** be on your normal network, with no VPN. Unipile picks the
   proxy country from where you log in unless told otherwise, and that
   country becomes the seat's `expectedProxyCountry` at Step 5.

### Step 2 · Connect the seat in Unipile (operator mints, owner logs in, 10 min)

The operator (the agent, on Luka's go) mints a single-use Hosted Auth link.

- It is a bearer secret. Send it to the owner privately, never in a channel
  or a commit.
- Links die at Unipile's daily restart, so mint one right before use.

```bash
set -a; source .env; set +a   # from the repo root; prints nothing
curl -sS -X POST "$UNIPILE_DSN/api/v1/hosted/accounts/link" \
  -H "X-API-KEY: $UNIPILE_API_KEY" -H "Content-Type: application/json" \
  -d "{\"type\":\"create\",\"providers\":[\"LINKEDIN\"],\"api_url\":\"$UNIPILE_DSN\",\"expiresOn\":\"$(date -u -v+2H +%Y-%m-%dT%H:%M:%S.000Z)\",\"name\":\"luka-main\",\"success_redirect_url\":\"https://www.linkedin.com/feed/\",\"config\":{\"linkedin\":{\"auto_proxy_config\":{\"country\":\"ae\"}}}}"
```

Use `"name":"mahan-main"` for Mahan.

- The `auto_proxy_config` field is the v2 docs' shape. On our v1 tenant it
  did not stick on the throwaway's 09-29 reconnect. Step 3 is what actually
  confirms the country.

The owner opens the link on their own computer, in the browser where they
already use LinkedIn, and picks LinkedIn.

- **Prefer the cookie option** if the wizard offers it.
  - Cookie auth rides your existing session, so LinkedIn sees no second
    login (PRD §4.1).
  - Copy the `li_at` cookie: Chrome DevTools → Application → Cookies →
    linkedin.com.
  - If the wizard asks for a user agent, use the same browser's. A wrong
    one can log your own browser out.
- **Otherwise, use email and password.** Expect a 2FA or in-app prompt, and
  solve it within 5 minutes.
  - This adds one "Unipile" session under Where you're signed in. Leave
    that one; it is the engine.

### Step 3 · Check the connection (operator, read only, 2 min)

```bash
curl -sS "$UNIPILE_DSN/api/v1/accounts?limit=20" -H "X-API-KEY: $UNIPILE_API_KEY" | python3 -c '
import sys, json
for a in json.load(sys.stdin)["items"]:
    im = (a.get("connection_params") or {}).get("im") or {}
    print(a["id"], im.get("publicIdentifier"), (im.get("proxy") or {}).get("country"), [s.get("status") for s in a.get("sources", [])], im.get("premiumFeatures"), im.get("premiumId"))'
```

The new account must show:

- every source `OK`;
- the owner's own public identifier (the part after `linkedin.com/in/`);
- the proxy country the seat should have (2026-10-08: `GB` for luka-main,
  `FR` for mahan-main). Unipile reports ISO codes: the UK is `GB`, never
  `UK` (`normalizeProxyCountry` refuses `UK`);
- `premiumFeatures`: not empty (for example `premium` or
  `sales_navigator`) means the seat's `/note` campaigns may run. An empty
  list is a free account: a free account sends about 5 notes a month
  (Unipile; PRD §7.2), so the engine refuses that seat's note orders
  (`sequence:note_needs_premium`) until a read shows Premium. This read is
  Unipile account metadata, not a LinkedIn-visible call.

Read 2026-10-08 (this pass): exactly two accounts, `luka-main` GB
`["premium"]`, `mahan-main` FR `[]`, both sources `OK`. No new Mahan account
was connected, and none should be.

**Proxy not in the seat's country.** Never register on it.
`registerSeat` refuses anyway, and nothing is written. If the owner has
really moved, register with (or change to) the new country instead
(`control:setSeatProxyCountry`). Otherwise fix the proxy, then re-run
Step 3:

1. **Ask Unipile to move the proxy:** `PATCH /api/v1/accounts/{id}` with
   `{"country":"<CC>"}`.
   - Unipile's v1 "Update account proxy" route picks a new automatic proxy in
     that country. It is a Unipile setting, not a LinkedIn action.
   - Not tried on our tenant yet. Make one call by hand and read the account
     back.
   - It does not work while the account is disconnected or paused.
2. **Or the owner reconnects** from their normal network. Mint the link
   with `"type":"reconnect","reconnect_account":"<id>"`.
3. **Or ask Unipile support** to pin the country for this account.

### Step 4 · Deploy this code (operator, on Luka's go, 15 min)

Run from the repo root, against the dev deployment `fine-ladybug-452`:

```bash
./tools/linkedin/deploy/deploy.sh            # plan only: variables present, target, no npx call
./tools/linkedin/deploy/deploy.sh --deploy   # the push (npx convex dev --once)
npx convex codegen
./tools/linkedin/deploy/deploy.sh --smoke    # control:status + a dry-run two-person slot
./tools/linkedin/deploy/deploy.sh --backup   # same-day snapshot, outside git
```

### Step 5 · Register each seat (operator, after Step 3 shows the seat's country) — DONE 2026-10-08

These two calls ran on 2026-10-08 (the planner number is 0 until Luka sets
`LinkedIn total`):

```bash
npx convex run control:registerSeat '{"seatKind":"daily_driver","unipileAccountId":"yq3k0xr5T3a58bCuEX6T1Q","publicIdentifier":"lukaeric","seatId":"luka-main","owner":"luka","timezone":"Asia/Dubai","invitesPerDay":0,"expectedProxyCountry":"GB","by":"luka"}'
npx convex run control:registerSeat '{"seatKind":"daily_driver","unipileAccountId":"k199MovCTDSyNl5P-wajbQ","publicIdentifier":"mahan-javaheri-b70430173","seatId":"mahan-main","owner":"mahan","timezone":"Asia/Dubai","invitesPerDay":0,"expectedProxyCountry":"FR","by":"luka"}'
```

**Expect (and got):**

- `registered: true` and `reason: null`.
- Steps `verify`, `create`, `connect`, `activate`, all passed. For
  `mahan-main` the `create` detail reads `relabelled mahan-throwaway ->
  mahan-main (same Unipile account, one seat record; 4 campaign(s) stay
  bound)`.
- `seat.governState: "active"`.
- `verification.proxyCountry` equal to `verification.expectedProxyCountry`
  (`gb`, `fr`), and `verification.premiumFeatures` (`["premium"]`, `[]`).
- `dailyCap: {invitesPerDay: 0, clampedFrom: null}`.

**Arguments:** `expectedProxyCountry` is required for a daily driver (two
letters, any case; stored lower-case). `invitesPerDay` is 0 to 16; 0 means
no invitations (the day plan draws no slot).

**The takeover.** `seats.ts` `DAILY_DRIVER_SEATS` gives `mahan-main` a
`takesOver: {seatId: "mahan-throwaway", publicIdentifier:
"mahan-javaheri-b70430173"}`. When the account already holds that record
and it is still `provisioning` (it never wrote to LinkedIn), registration
relabels it in place: seatId, owner, label, caps, human reserve, timezone,
expected country, premium list; its campaigns, runs and any seat-scoped
control row stay with it. A record that ever left `provisioning` is not
taken over (`seat:not_provisioning`). The pinned throwaway identifier is
refused for any other daily driver.

**Defaults:** human reserve 8, Monday to Friday, caps from PRD §2.3 with
the invite day cap set to the planner's number. A re-run answers
`seat:already_registered` and changes nothing.

**Refusals, and what to do:**

| Code | Fix |
|---|---|
| `seat:proxy_country_mismatch` | Step 3's fix. The detail names the country Unipile reports and the one the seat expects. |
| `seat:identifier_mismatch` | Wrong handle or wrong account. |
| `seat:not_on_roster` | Only `luka-main`/luka and `mahan-main`/mahan; a new seat is a decisions.md entry first, then a row in `seats.ts` `DAILY_DRIVER_SEATS`. |
| `seat:account_not_running` | A source is not `OK`: reconnect. |
| `seat:not_provisioning` (takeover) | The old record already ran; a human decides before anything is relabelled. |

From here the 30-minute poll reads the account. Reads continue in dry run;
writes do not.

### Step 5b · Create the 12 engine campaigns (operator, after both seats register) — DONE 2026-10-08

Created on 2026-10-08, all `live: false`, status `draft`, ids written into
column Q (`LinkedIn id`) of the Campaigns tab by row name, every row still
Planning:

| Tab row | Engine id | Seat | Runs today? |
|---|---|---|---|
| `li/sales/L4/luka/no-note` | `li-sales-l4-luka-no-note` | luka-main | yes, once Live |
| `li/sales/L4/luka/note` | `li-sales-l4-luka-note` | luka-main | yes, once Live |
| `li/sales/L4/mahan/no-note` | `li-sales-l4-mahan-no-note` | mahan-main | yes, once Live |
| `li/sales/L4/mahan/note` | `li-sales-l4-mahan-note` | mahan-main | no: `sequence:note_needs_premium` |
| `li/podcast/L4/luka/no-note` | `li-podcast-l4-luka-no-note` | luka-main | yes, once Live |
| `li/podcast/L4/luka/note` | `li-podcast-l4-luka-note` | luka-main | yes, once Live |
| `li/podcast/L4/mahan/no-note` | `li-podcast-l4-mahan-no-note` | mahan-main | yes, once Live |
| `li/podcast/L4/mahan/note` | `li-podcast-l4-mahan-note` | mahan-main | no: `sequence:note_needs_premium` |
| `li/mentorship/L4/luka/no-note` | `li-mentorship-l4-luka-no-note` | luka-main | yes, once Live |
| `li/mentorship/L4/luka/note` | `li-mentorship-l4-luka-note` | luka-main | yes, once Live |
| `li/mentorship/L4/mahan/no-note` | `li-mentorship-l4-mahan-no-note` | mahan-main | yes, once Live |
| `li/mentorship/L4/mahan/note` | `li-mentorship-l4-mahan-note` | mahan-main | no: `sequence:note_needs_premium` |

The recipe, for a re-run (PUT is idempotent by content):

One engine campaign per Campaigns-tab LinkedIn row, as a draft
(`live: false`). The name is the copy heading (`_attach_copy` joins on it),
the id is the name lowercased with `/` as `-`, and the seat comes from the
name. `campaignUpsert` refuses an unknown seat, so this waits for Step 5.

```bash
set -a; source .env; set +a
ENGINE_URL=https://fine-ladybug-452.convex.site python3 - <<'PY'
import time
from tools.ingest import copy_doc
from tools.linkedin.engine_client import EngineClient
c = EngineClient(dry_run=False)          # dry_run=True first to see the 12 rows
now = int(time.time() * 1000)
for name, spec in copy_doc.parse_linkedin().items():
    sender, variant = name.split("/")[3], name.split("/")[4]
    steps = [{"stepId": ["invite", "m1", "m2", "m3"][m.index], "delayAfterDays": m.delay_after_days}
             for m in spec.messages]
    row = {"name": name, "channel": "linkedin", "seatId": f"{sender}-main", "live": False,
           "steps": steps, "variant": variant, "noteRequiresHook": False,
           "copyApprovedAt": now, "updatedBy": "luka"}
    print(name, c.put_campaign(name.lower().replace("/", "-"), row))
PY
```

Then write each id into the tab's `LinkedIn id` cell, found by the row's
name (header-resolved, never by row number). Rows stay Planning until Luka's
go.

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

### Step 7 · Go/no-go before the first real invite (Luka)

0. **What is left before the first real invite (2026-10-08).**
   1. Owners do Step 1 (Luka: HeyReach disconnected; both: Where you're
      signed in checked).
   2. Luka sets `LinkedIn total` on the month tab (today 0), and the
      operator carries each seat's share in with Step 6 (today 0/0).
   3. Luka flips the rows he wants to Live. Mahan's three `/note` rows stay
      Planning until his account shows Premium (the engine refuses their
      orders anyway, `sequence:note_needs_premium`).
   4. A dry day green with dryRun on (item 4 below).
   5. Luka's go: `control:setDryRun` false (the switch below). Only then
      can anything reach LinkedIn.
1. **Seats.**
   - `npx convex run control:status '{"now":<epoch ms>}'` shows both seats
     `active`, `running`, not locked, `proxyCountry` equal to
     `expectedProxyCountry` (`gb`, `fr`), no `pauseReason`, the planner's
     number in `caps.invite.dayMax`, and `notesAllowed` (true for
     luka-main; false for mahan-main until he has Premium).
2. **One session per account.** Luka's HeyReach is disconnected. Both
   owners checked Where you're signed in after connecting.
3. **What the planner sends, and in what words.** These are the go-live
   plan's planner and copy items, not this tool:
   - Each owner's copy is approved by Luka, in that owner's own voice.
   - Per-seat engine campaigns exist, bound to `luka-main`/`mahan-main`
     (`engine_client.put_campaign` with `seatId`).
   - The Live LinkedIn rows are on the Campaigns tab.
   - The planner sends only L4/L3 to LinkedIn.
4. **Dry day green with dryRun on.**
   - One batch dispatched: every send stops `control:dry_run`.
   - The ledger balances.
   - Message 1 renders with no `{{braces}}` and the right sender name.
5. **Wiring.**
   - A test alert lands in #alerts (the bot is in the channel).
   - `deploy.sh --backup` was taken the same day.
   - The kill switch was rehearsed: `control:pause` stops writes,
     `control:resume` with a named human brings them back.
6. **People.** The owners are reachable during the first send window
   (US mornings are Dubai ~17:00 to 23:00).

**The switch** (Luka's go):

```bash
npx convex run control:setDryRun '{"dryRun":false,"by":"luka","reason":"first real invites, Luka go <date>"}'
```

**Undo:**

- `control:setDryRun` with `dryRun: true`, or
- `npx convex run control:pause '{"by":"luka","reason":"..."}'`. This stops
  every write on every seat; reads continue.

### After a halt

1. Follow PRD §9.3's human steps first: open LinkedIn directly, screenshot,
   no appeal on an automated-activity suspension.
2. **Lower that seat's number before releasing it.** There is no ramp
   anymore to bring it back slowly, so the planner number is the brake
   (for example 5 a day for a week).
3. Release only with a named human, through `control:release`.
4. A seat halted for an accept rate under 15% halts again at once until its
   30-day rate recovers. This is by design.

### Not used for these seats

- `control:connectSeat`: the Hosted Auth / handoff-attestation path, which
  has no seat-insert step.
- The `mahan-throwaway` seat no longer exists: on 2026-10-08 it became
  `mahan-main` (same document, same Unipile account). There was never a
  separate throwaway account to delete: k199MovCTDSyNl5P-wajbQ is Mahan's
  main LinkedIn. Do not delete it in Unipile.
- `wpu11-probe-seat` was already removed from dev on 2026-09-24. Dev now
  has exactly two seats, `luka-main` and `mahan-main`.
- The `throwaway` kind of `registerSeat` (WPU17 below) is history; nothing
  registers as a throwaway any more.

---

**DEPLOYED FOR THE FIRST TIME, 2026-09-19 (WPU11 execution pass).** The
engine's functions are live on the DEV deployment `fine-ladybug-452` and
nowhere else. 105 functions pushed (94 Convex functions across 15 modules +
11 HTTP routes), all six PRD §3.7 variables set on the deployment, four crons
running. `./tools/linkedin/deploy/deploy.sh --deploy` did the whole thing;
`npx convex codegen` was run separately afterwards (deploy.sh disables codegen
on purpose) and `_generated/api.d.ts` is no longer stale — every module,
`ops.js` included, is listed, so the `makeFunctionReference`-by-name pattern
those files use is now belt-and-braces rather than load-bearing.

**What was proven live, with reports under `runs/`:**
- **Q19, CONCLUSIVE** (`2026-09-19-wpu11-q19-race-live.json`). Lane race: 50
  rounds, 100 concurrent claims, exactly one allow per round, 50 refusals ALL
  `outbox:seat_attempt_in_flight`, zero violations, zero round errors, lane
  clean on exit. F1 suspended-attempt branch: the second reservation refused
  and wrote NOTHING (activeAttemptId, state, fence, attemptsStarted,
  attemptsResolved all unchanged), and resolving the first freed the lane
  exactly once. Draw race: 50 rounds, 50 plans, exactly one per round, zero
  violations. Re-run identically as the acceptance command afterwards.
- **Q20, CONCLUSIVE, and the published metric is broken**
  (`2026-09-19-wpu11-q20-lateness-live.json`). `_scheduled_functions.
  completedTime` on this deployment lags to the PREVIOUS job's timestamp, so
  `ops:latenessMeasure`'s `completedTime - scheduledTime` converges to MINUS
  ONE inter-job interval — reproduced at -36000 ms (36 s spacing) and -9000 ms
  (9 s spacing). The real answer comes from the deployment's own function log
  (`npx convex logs --history N --success --jsonl`, filter `ops:probeTick`
  Completion): **p50 18 ms, p90 45 ms, p99 52 ms, max 52 ms**, every sample in
  the [0, 1 s) bucket. `latenessMeasure` was NOT rewritten to hide the
  artifact; `LATENESS_NOTES` and its header now carry the finding.
  Consequence for review F14: scheduler jitter is three to four orders of
  magnitude inside the 90-second write gap, so nothing here justifies
  cross-seat de-collision.
- **Env-removal, CONCLUSIVE, both directions** (`…-env-removal.json`). A
  declared variable CANNOT be removed from the deployment at all — `npx convex
  env remove ATTIO_API_KEY` returns `400 RequiredEnvironmentVariable`. An
  UNDECLARED variable set/removed on the same deployment proves the refusal is
  specific to the declaration. And a push whose app definition declares a
  variable the deployment lacks fails with `400 MissingEnvironmentVariables`
  and ships nothing.
- **Smoke, PASSED twice** (`…-smoke-10.json`, `…-smoke-11.json`). A1-A5 all
  true; `select` arrived 2 = passed 0 + stopped 2 `control:dry_run`; both
  fixture orders answered `order:malformed` (not `engine:unauthorized`), which
  is what proves `ENGINE_FACADE_KEY` matches on both sides of the facade.
- **Webhook Ms7g registered** (`…-webhook.json`). ONE v1 webhook, source
  `messaging`, `account_ids` scoped to the throwaway seat alone, header
  `x-nairon-webhook-secret`, pointing at
  `https://fine-ladybug-452.convex.site/unipile`. **No real delivery has
  arrived, so nothing is pinned** — `fixtures/unipile/real/webhook_delivery_*`
  stays empty. The ingress itself was proven with five synthetic POSTs (no
  Unipile, no LinkedIn action): 401 without the header, 401 on a wrong
  same-length secret, 202 on the shape `http.ts` expects, 200 on a replay
  (deduped), and **400 on the envelope Unipile v1 actually documents
  (`{event_id, event, account_id}`)**. `wpu3c:unpinned_shape` is now a
  MEASURED risk: if v1 delivers its own spelling, every delivery 400s and
  polling carries the load (invariant I16).
  **Superseded by WPU15 (commit 88f52e6, NOT DEPLOYED):** `http.ts` now
  parses the flat v1 delivery Unipile's v1 pages document (`event`,
  `account_id`, fields at the top level, dedupe key
  `<event>:<account_id>:<natural id>`), and answers 200 for every
  authenticated delivery with the outcome in the body (only a bad secret
  is 401). The envelope is parsed but still **unpinned**: no real delivery
  has arrived yet, so the first one goes under
  `fixtures/unipile/real/webhook_delivery_*` and gets checked against the
  parser before anyone trusts it. v1 `message_received` carries no
  `message_type`, so the webhook stores a prospect's reply `unresolved`;
  since WPU15b the messages poll resolves any stored row detection has not
  settled (`poll.ts` `applyMessages`), whoever stored it first.
- **Backup, PASSED** (`…-backup-live.json`). Snapshot outside git, mode 600 in
  a 700 directory, retained 1 of 8, no export artefact anywhere in the repo.
  **The `messages` table is EMPTY**, so the "no body text in the repo" half is
  proven only in mechanism, not on real content.

**Two defects found live and fixed in this package's own files:**
1. `deploy.sh --backup` died on a same-day re-run — `npx convex export --path`
   refuses an existing path, AFTER taking the server-side snapshot, so the
   operator burned an export and got no file. `run_backup` now stages the
   export in a hidden `$dir/.staging-$$` and moves it into place; the
   `YYYY-MM-DD-<deployment>.zip` name `prune_backups` sorts on is unchanged,
   a half-finished download can no longer land at the real path, and a failed
   export exits 4 leaving any existing snapshot untouched. `test_deploy.sh`
   case 14 is new and pins it (20 passed, 0 failed).
2. `ops.ts` now documents the `completedTime` artifact above.

**One constraint deviation, contained and reported**
(`…-poll-cron-unipile-reads.json`). Deploying starts the crons. With a seeded
seat at `governState: "active"`, the 04:14:41Z "poll unipile" pass made real
Unipile GETs with a synthetic account id. **The global pause did NOT stop it:
governor.ts group 1 returns early for READ actions before the kill-switch
check — "reads keep running under a pause and under a halt" (PRD §2.4, I10).**
No LinkedIn action, no real account named, and the pass stopped at
`sequence:seat_disconnected` before any relations/invites/messages walk. Fixed
by re-importing the seat as `governState: "provisioning"`, which halts at
`govern:seat_not_live` ahead of the read branch; verified on the next pass
(govern arrived 3, passed 0, three × `govern:seat_not_live`). **Carry this into
stage 0: a global pause is not a Unipile mute.**

**State left on `fine-ladybug-452`:** `control.dryRun` true, `control.paused`
true, one SYNTHETIC seat `wpu11-probe-seat` (governState `provisioning`,
unipileAccountId `SYNTHETIC-NOT-A-REAL-UNIPILE-ACCOUNT`), one synthetic
webhookReceipt, `messages` empty. **Delete that seat before a real seat is
created here** — `ops:probeSeatState` auto-resolves only when EXACTLY ONE seat
exists, so a second one makes `npx convex run ops:raceProbe '{"repeats":50}'`
refuse `probe:seat_unknown` until a `seatId` is passed explicitly. There is no
shipped function that inserts a `seats` row anywhere in the codebase; this one
went in with `npx convex import --table seats`. **Superseded by WPU17 (not
deployed yet):** `control:registerSeat` now inserts a seat, and the order is
register the throwaway, re-bind the campaigns, then remove the probe seat
(see "Seat onboarding (WPU17)" below). `ops:raceProbe` now refuses any seat
bound to a real Unipile account (`probe:seat_not_synthetic`), so once the probe
seat is gone it can no longer auto-resolve onto the throwaway.

**Stale acceptance line, for whoever owns `wp-specs.json`:** WPU11's
acceptance command `npx convex run control:status` cannot pass as written —
`control:status` requires `now` (a query must not read the wall clock). It
should read `npx convex run control:status '{"now":<epoch ms>}'`. The function
is correct; `smoke.py` already calls it properly.

**Still failing, NOT ours:** `convex/send.test.ts` (9) and `convex/tick.test.ts`
(8) — 17 failures, 1032 passing. Re-proved pre-existing this pass by reverting
the one TypeScript-visible change (`_generated/api.d.ts`) and getting the
identical 17.


**Third review-fixes pass (2026-09-19), deploy env wiring + slot-mode race
release + bash 3.2:** five confirmed findings fixed. `smoke.py`: (1, high)
`--smoke`'s `EngineClient` was built with no `base_url`, so it fell back to
the unset `ENGINE_URL` env var — not one of PRD §3.7's six declared
variables, never exported by `deploy.sh` — and `_do_request` then built a
relative `urllib.request.Request("/orders", ...)`, raising `ValueError:
unknown url type` before a single HTTP call, so call 2 could never reach
the facade even once the three missing secrets land. Fixed by deriving
`https://<deployment>.convex.site` from the already-resolved `deployment`
(http.ts's `FACADE_ROUTES` mount at that host's root — `/orders`,
`/report/daily`, never `/unipile`, the separate webhook ingress route) and
passing it as `base_url` explicitly — never a new env var. (3, medium)
`run_two_person_dry_slot` caught only `EngineRejected`/`EngineUnknown` per
person, contradicting its own docstring's "one fixture person's outcome
never stops the other's ... never raised past this function" — any other
exception (this same `ValueError`, a `json` error, a bad response shape)
escaped the loop, skipped person 2, and left `run_smoke`'s report with no
`order_outcomes` for the exact failure class A5 exists to catch. Now a
catch-all records a `pipe_ok: false, outcome: "error"` row and the loop
continues. `deploy.sh`: (4, medium) `${arg,,}`/`${prefix,,}` are bash 4+
case-conversion expansions; the shebang resolves to Homebrew bash 5.3 here
but to `/bin/bash` 3.2.57 (the macOS system bash, verified live on this
machine) elsewhere, where they are a syntax error — the production-refusal
scan silently never ran, `--PROD` exiting 1 with "bad substitution" instead
of exit 2 with the G13 refusal message. Replaced with a portable `to_lower()`
(`tr '[:upper:]' '[:lower:]'`) at both sites; `/bin/bash tools/linkedin/
deploy/deploy.sh --PROD` now exits 2 with the refusal text, verified live
under the real system bash. `ops.ts`: (2, high) `raceProbe` mode `slot`
used to force-release a winning round's lane via `clearActiveAttemptIf`
immediately, while `tick:runSlot`'s own scheduled `send:run` was still
asleep in its 400-1500ms jitter — when it woke, `beginSend`'s identity/
fence check ran before the dryRun branch, found the lane already cleared,
and returned `attempt_or_fence_mismatch`; `record` then filed the row
`needs_human`, `noRetry: true`, on a real enrollment for every win raced.
Fixed by waiting (bounded, 8s budget, well past the jitter ceiling) for
`send:run` to release the lane naturally through its own dryRun branch,
falling back to a force release — recorded as a `roundErrors` entry — only
if it never lands. (5, medium) `raceProbe`'s `refuse()` closure hardcoded
`laneCleanOnExit: true` on every refusal, including `probe:seat_lane_
occupied` — raised precisely because the lane is NOT clean — so a refused
run's own evidence JSON claimed the opposite of its own reason. Now read
from the real `activeAttemptId` on the already-fetched seat state. `npx tsc
--noEmit -p tools/linkedin/convex/tsconfig.json` clean; `npx vitest run
--config tools/linkedin/vitest.config.ts crons ops alerts` — 3 files, 61
tests passed (2 new: `laneCleanOnExit` asserted both false on `probe:seat_
lane_occupied` and true on `probe:bad_bounds`); `python3 tools/linkedin/
deploy/test_smoke.py` 19/19; `bash tools/linkedin/deploy/test_deploy.sh`
19/19. `send.test.ts` (9 failing) and `tick.test.ts` (8 failing) are
unchanged, pre-existing regressions from the parallel package's work on
`send.ts`/`tick.ts` in this same tree — confirmed via `git stash` that both
fail identically without this pass's changes applied; neither file is in
this package's `files_allowed`. The mode "slot" winning-round race itself
still cannot be proven by `convex-test` (RACE_NOTES' own caveat: no OCC/
scheduler simulation) — this fix is evidence-backed by reading `beginSend`/
`record`'s real source, not run live, because the three missing PRD §3.7
secrets (`UNIPILE_WEBHOOK_SECRET`, `ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL`)
are still absent from `.env` as of this pass. **Open issue for Luka:**
supplying those three secrets is the only way to actually re-run `--smoke`
and `ops:raceProbe {mode:"slot"}` live against `fine-ladybug-452` and prove
both fixes against the real scheduler/jitter, not just against source.

**Rerun 2026-09-19 (WPU11, session 3, test-writer-and-runner pass):** same
blocker, now confirmed literal. All FIXTURES REQUIRED for this pass were
already present (test_smoke.py's `FIXTURE_PERSON_IDS`/success/refusal/
unbalanced fixtures, test_deploy.sh cases 10-12, ops.ts's `mode:"draw"`
today+365-day fixture, and the crons.test.ts case 6/7 functional-sweep
coverage — which already lives in `alerts.test.ts`'s own
`sweepStandingAlerts — end-to-end wiring` block); nothing was added or
edited in this pass. The brief's own re-ask to wire a fifth cron for the
standing-alert sweep was declined again — that cron was a confirmed defect
removed earlier today (see this file's next section) and re-adding it would
reintroduce double-firing. `npx tsc` clean; `test_smoke.py` 19/19;
`test_deploy.sh` 19/19; `crons`/`ops`/`alerts` vitest suites green, but
**`send.test.ts` now fails 9 tests + 1 unhandled `convexTest` rejection**
(outside this package's file list — a regression from the parallel package
in the same tree, flagged for whoever owns `send.ts`). Live: `control:status`,
`ops:raceProbe` and `ops:latenessProbe` all return the identical real
server error `Could not find function for '<name>'. ... No functions
found.` against `fine-ladybug-452` — the deployment has zero code pushed,
not merely a gated `--deploy`. Q19/Q20 stay INCONCLUSIVE; no attempt was
made to guess the three missing secrets or bypass `deploy.sh`'s gate.
`python3 -m tools.linkedin.test_daily` passes (10 checks, offline). Full
account: `tools/linkedin/runs/2026-09-19-wpu11-rerun-2.md`.

Status 2026-09-19 09:17: built and green through WPU11 (1049 vitest across 26 files, tsc clean, Python suites green); running on the dev deployment fine-ladybug-452 (105 functions, four crons, smoke and probes green, one webhook registered, envelope still unpinned; WPU15 since parses the v1 envelope, still awaiting a first real delivery to pin); WPU10b dry day parked on setup items, WPU13 restore rehearsal parked on the usage budget; nothing on production; stage 0 not started. Hand-off: context/process/loop-ledger.md 2026-09-19.
found 3 of the 6 PRD §3.7 variables absent from `.env`
(`UNIPILE_WEBHOOK_SECRET`, `ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL`), so per
the unit's own instruction the run stopped and executed only the steps that
do not need a deploy: `deploy.sh` plan mode and its `--deploy` refusal (both
confirmed pre-npx-call, `npx convex env list` reads empty on
`fine-ladybug-452`, `_generated/` untouched, and plan mode now shows the
correct `npx convex dev --once` push — U1 landed the target-bug fix mid-run),
the real (failing) `--smoke` run, real (failing) `ops:raceProbe`/
`ops:latenessProbe` calls, a real `npx convex deployment token create`/
`delete` round-trip that settles Q22 independent of the blocker, and — also
independent of the blocker — a real `deploy.sh --backup` (snapshot landed
outside git, mode 600/700, retained 1) and `deploy.sh --release-pause`
(correctly printed the manual resume command rather than running it, no
restore marker set). **Q19 and Q20 are INCONCLUSIVE, not answered — nothing
was deployed to race or measure against.** Reports:
`tools/linkedin/runs/2026-09-19-wpu11-{deploy,smoke,q19-race,q20-lateness}.json`,
`…-q22-deploy-key.md`. WPU1–WPU10 remain built and green offline (incl. 3b
live contract validation, 3c v1 transport, 4i/4f send-path integration, 11a
deploy tooling). Nothing is on production. Resume order: Luka supplies the
three missing variables, then re-run Steps 1, 2, 3, 4, 5 for real (6 and 7
are done).

**Same run, review-fixes pass** (`2026-09-19-wpu11-review-fixes-patch.md`):
a review found `crons.ts` had briefly grown a fifth (10-minute) cron that
double-fired the standing-alert sweep against `poll.ts`'s pre-existing
inline call to it — fixed by removing the fifth cron and its wrapper, back
to the original four (`crons.test.ts` pins the count); and `ops.ts`'s
`raceProbe` had three bugs — mode `slot` ignored `repeats` and raced n=1,
mode `slot` hardcoded `laneCleanOnExit: true` without actually releasing the
lane it took, and mode `draw` misread an ineligible seat's legitimate
zero-plan no-op as an atomicity violation — all three fixed (`slotPairs`
array + `probe:slot_pairs_mismatch`, real `probeRelease` after each round,
`probe:seat_not_eligible` pre-check). `npx tsc --noEmit -p
tools/linkedin/convex/tsconfig.json` clean; `npx vitest run --config
tools/linkedin/vitest.config.ts crons ops alerts send` — 5 files, 104 tests
passed (one pre-existing, unrelated `convexTest` scheduled-function warning
in `sendpath.test.ts`, not caused by this pass) — both re-verified again in
this later pass. The PRD-patch note's §3.6 text is corrected to match: PRD
stays "four crons," no edit needed there. Open issue for whoever owns
`decisions.md`: its 2026-09-19 04:22 entry authorized the fifth cron on the
now-disproven premise that the sweep "has no caller."
(Convex addendum pending note 08), setup: `context/process/13-linkedin-engine-setup.md`.

**Second review-fixes pass (2026-09-19), smoke.py + ops.ts race probes:**
six confirmed findings fixed. `smoke.py`: (1, high) `run_two_person_dry_slot`
used to fold every `submit_order` outcome into a free-text ledger `detail`
and always stop `control:dry_run` regardless — nothing read the outcome, so
A1-A3 were true by construction and `--run` could never fail even on a real
`engine:unauthorized` (wrong `ENGINE_FACADE_KEY`). Now each order's outcome
is recorded structurally (`order_outcomes`, `pipe_ok`) and a new A5 gates
`passed` on it — pipe-ok means a real success or the one expected rejection
(`order:malformed`, this smoke's own fixture campaign/seat never being
created on the target deployment); anything else (auth error, conflict,
unresolved/unknown) fails the run. (4, medium) `deploy.sh` stripped the
real `dev:`/`local:` prefix before calling `smoke.py --deployment`, so
`resolve_deployment_pin` always guessed `dev:` — a declared `local:`
deployment was silently re-pinned to a different one in every real `npx`
subprocess. Fixed with a new `--deployment-pin` flag `run_smoke()` now
passes `$RAW_VALUE` through explicitly. (6, medium) `_write_failure_report`
built an early-failure report from an empty `Ledger`, so `balanced: true`
looked identical to a pass; now folds the failure in via `ledger_errors` so
`balanced: false` on every early-exit path. `ops.ts`: (2, high) `raceProbe`
mode `draw` shared one try/catch across the draw and its teardown, so an
OCC conflict (or any throw) skipped `probeResetDay` and left a real plan
behind — every following round then read that leftover as `plans: 0` and
recorded up to `repeats - 1` spurious atomicity violations. The draw and
its teardown are now separate try/catches, teardown runs unconditionally,
and a teardown that itself fails stops the loop rather than racing a
contaminated seat-day further. (3, medium) mode `slot` had no structured
violation channel — a double reserve (`reservedCount === 2`, the exact
failure this probe exists to catch) only ever showed up as a free-text
`roundErrors` string while `slotConclusive` could still read `true`; added
a structured `slotViolations` array and `slotConclusive` now requires it
empty. (5, medium) mode `slot` never checked a supplied slot's own `seatId`
against the probe's resolved seat before racing it — `tick:runSlot`
resolves its seat from the slot itself, so a mismatched pair would reserve
on a DIFFERENT seat while this probe's release/teardown targets only its
own. New `probeSlotSeats` query + `probe:slot_seat_mismatch` refusal, added
to `PROBE_REFUSALS`, checked before anything races. `npx tsc --noEmit -p
tools/linkedin/convex/tsconfig.json` clean; `npx vitest run --config
tools/linkedin/vitest.config.ts crons ops alerts send` — 5 files, 107 tests
passed (three new: `probe:slot_seat_mismatch`, `probe:seat_not_eligible` on
mode `draw`, a clean multi-round `draw` teardown proof; same one
pre-existing `sendpath.test.ts` warning, unrelated); `python3
tools/linkedin/deploy/test_smoke.py` 19/19 and `bash
tools/linkedin/deploy/test_deploy.sh` 19/19, both up from their prior
counts with new cases for A5, `--deployment-pin`, and the failure-report
shape. The four already-committed `2026-09-19-wpu11-smoke*.json` reports
were left as-is — they are the honest record of what the OLD code actually
produced at the time, not rewritten to match the fix.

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

## Seat onboarding (WPU17)

Three operator verbs in `convex/control.ts`, internal only (the facade can
never create a seat, PRD §4 F9). Run from the repo root against the dev
deployment `.env.local` names, after the deploy that ships them. `by` must name
the human whose decision authorises the act (`requireNamedHuman` refuses
`agent`, `engine`, `swarm`, `system` and empty); for tonight that is Luka's go
of 2026-09-24 17:53. **Run them in this order**: the removal refuses while any
campaign still points at the probe seat.

1. **Register the throwaway.** Reads `GET /accounts/{id}` live first: the
   account must exist, every `sources[].status` must be `OK`, and
   `connection_params.im.publicIdentifier` must equal the pinned identifier
   (`seats.ts` `PINNED_PUBLIC_IDENTIFIERS`, the code copy of decisions.md
   2026-09-18 09:49). Any failure returns its code and writes nothing. Then it
   inserts the seat in `provisioning` and moves it through `completeConnect`
   to `ramping` stage 1, the state the governor lets act. Caps default to PRD
   §2.3 (invites 16/day, 80/week; messages 25; profile views 30), human
   reserve 0, Mon to Fri. Idempotent on the Unipile account id: a re-run
   answers `registered: true, reason: "seat:already_registered"` and changes
   nothing.

   ```
   npx convex run control:registerSeat '{"unipileAccountId":"k199MovCTDSyNl5P-wajbQ","publicIdentifier":"mahan-javaheri-b70430173","seatId":"mahan-throwaway","owner":"mahan","timezone":"Asia/Dubai","by":"luka"}'
   ```

   Expect `registered: true`, `reason: null`, steps `verify`, `create`,
   `connect` all passed, `seat.governState: "ramping"`, `rampStage: 1`,
   `verification.proxyCountry: "ae"`. Orders for this seat carry
   `seatId: "mahan-throwaway"`. From here the poll cron reads the account
   (allowed by Luka's 17:53 go) and webhook Ms7g's deliveries match a seat.
2. **Re-bind the four draft campaigns.** Moves every campaign bound to the
   probe seat; only `seatId`, `updatedAt` and `updatedBy` change, the
   campaign ids stay. Enrollments keep their own seat. A re-run stops each
   campaign `seat:campaign_already_bound` and changes nothing.

   ```
   npx convex run control:rebindCampaigns '{"fromSeatId":"wpu11-probe-seat","toSeatId":"mahan-throwaway","by":"luka"}'
   ```

   Expect `rebound` to list `li-podcast-l4-owner-no-note`,
   `li-mentorship-l4-owner-no-note`, `li-sales-l3-ops-no-note`,
   `li-content-l2-manager-no-note`. The facade's `PUT /campaigns/{id}` also
   moves a binding (same id, `orders:campaignUpsert` patches `seatId`), so any
   later PUT of these rows must carry `seatId: "mahan-throwaway"`, or it
   re-binds them to the probe seat (or answers 400 once that seat is gone).
3. **Remove the synthetic probe seat.** Refuses unless the seat's account id
   carries the `SYNTHETIC-` marker, no campaign points at it, it is not
   halted, and Unipile answers **404** for its account (a 200 is
   `seat:real_account`, anything else `seat:account_unreadable`; nothing is
   written on any refusal). Then it retires the seat, deletes every row keyed
   to it (slots, cancelling any pending slot job, day plans, decisions,
   outbox, action events, observed invitations, enrollments, messages, its
   control rows) and the seat itself. `runs` rows stay: they are the ledger
   (90-day expiry). A run that stops half way leaves the seat `retired`;
   re-running continues.

   ```
   npx convex run control:removeSyntheticSeat '{"seatId":"wpu11-probe-seat","by":"luka"}'
   ```

   Expect `removed: true`, steps `verify`, `retire`, `purge`, `delete`, and
   `purged` counting what went (mostly `decisions` from the poll passes).

Every step that writes is one `runs` document, kind `seat`, with one balanced
`seat` stage row; its stop codes are `SEAT_STOPS` in `reasons.py` (source)
and `convex/reasons.ts` (mirror). **Superseded on 2026-10-08:** a daily driver
is adopted by the same verb with `seatKind: "daily_driver"`, against the
`seats.ts` `DAILY_DRIVER_SEATS` roster, and lands in `active` (see "Two real
seats: the runbook" at the top). That adds the stop `seat:not_on_roster`
(seat stage, 20 codes) and a fourth `activate` step. `control:connectSeat`'s
handoff gate is not on that path.

## Module map

- `convex/governor.ts` — the root of trust: `decide(seat, actionType, now, windows, control)` behind the `peek`/`reserve` entry points, the six gate groups, the three verdicts
- `convex/seats.ts` section F — the two real seats (2026-10-08): `DAILY_DRIVER_SEATS` (with `takesOver` for mahan-main), `clampInvitesPerDay` (0..16), `dailyDriverCaps`, `proxyCountryOf`, `premiumFeaturesOf`; `PROXY_MISMATCH_PAUSE` is the engine pause `applyUnipileStatus` takes when a health read shows a proxy outside the seat's own country
- `convex/seats.ts` section G — per-seat proxy country and the note gate: `expectedProxyCountryOf` (absent = "ae"), `normalizeProxyCountry`, `seatSendsNotes`, `NOTE_NEEDS_PREMIUM`; `orders.ts` `create` refuses a `note` campaign's order on a seat without Premium
- `convex/alerts.ts` section G — the prospect pings: `renderProspectAlert` (pure), `loadProspectFacts`, `readAttioPersonFacts` (best-effort, read only), `prospectEvent` (scheduled by `detect.ts` on the first accept and the first reply only)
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
