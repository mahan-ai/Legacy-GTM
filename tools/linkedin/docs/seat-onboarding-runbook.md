# tools/linkedin seat onboarding runbook

Covers: Steps 1-7 of the two-real-seats onboarding procedure, the
after-a-halt / not-used-for-these-seats notes, and the WPU17 seat
onboarding verbs (registerSeat / rebindCampaigns / removeSyntheticSeat).
Moved verbatim from tools/linkedin/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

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
   (the US working day is Dubai ~17:00 to 02:00).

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
