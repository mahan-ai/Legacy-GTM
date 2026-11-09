# UAE OpenHour LinkedIn launch, 2026-11-02 to 2026-11-09

The hand-off for the next agent. What we built, why, what happened, the state at
2026-11-09 10:08 Dubai, and what is open. Every number traces to the engine
(Convex `fine-ladybug-452`), the run folders named below, or `decisions.md`.

**State in one line:** all LinkedIn outreach is STOPPED by Luka's kill switch
(2026-11-09 10:08 Dubai). Luka wants a completely new target list; who the new
targets are is not decided yet.

---

## 1 · Why: the new product and the method

- **Product:** OpenHour by Nairon AI, https://nairon.ae. Self-showing for UAE
  rentals: a tenant books on WhatsApp, verifies with UAE PASS, gets a timed
  lobby pass and door code for a vacant unit; entry and exit are logged and
  shared with the owner. For agents and property managers.
- **Method:** Rob Snyder's *The Power of Pull* (book + Lenny's Podcast,
  2026-10-25). Playbook, call script and per-call scorecard:
  `context/strategy/power-of-pull.md` (paraphrased; the full podcast transcript
  is kept local only, gitignored under `context/research/power-of-pull/`).
  - Core idea: demand is a project already on a buyer's to-do list (Project,
    Unavoidable, List of options, Limitations). Outreach only gets the
    conversation; the call finds pull. Review every 5 calls.

## 2 · What Luka decided (grill, 2026-11-02; full record in `decisions.md`)

- **Goal:** conversations booked. Bar: 8 booked by Mon 2026-11-16.
- **Who (old list):** Dubai firms with 10+ staff, all segments (brokerages,
  property managers, holiday homes), minus the giant developers. C-suite,
  directors, heads of leasing.
- **Hypothesis (Luka):** throughput. Getting to a lead fast and showing a
  property the same day closes deals. Not yet earned from a real person; a
  ride-along is "later".
- **Channel:** LinkedIn first, from Luka's and Mahan's seats. Email was to
  join the week of 2026-11-09 (not started).
- **Copy, Luka's own words, never mentions the product** ("i'm a founder, my
  profile carries me"). File: `tools/linkedin/uae_network_copy.json`.
  - Note: "Hi {first_name}, I just moved to Dubai from Miami, open to a coffee?"
    (Mahan: Toronto)
  - m1 note arm: "Thanks for connecting {first_name}. Open to a coffee? A quick
    call works too if that's easier."
  - m1 no-note arm: the move line, then the same ask.
  - m2 (3 business days later): "Hey {first_name}, last touch from me, don't
    want to be a bother. Happy to meet you wherever for a coffee, anytime that
    works for you. Looking to network."
- **A/B:** connection request with vs without a note, split 50/50 inside each
  seat (hash of the Attio record id).
- **Calls:** Snyder's way (listen; pitch only if they describe the project;
  book a next step), 30 min, coffee or call their pick. No auto replies; each
  founder answers and meets his own. Luka records in person with Granola.
- **Volume:** "30 per day per account ... everytday moving forward"
  (2026-11-03). US LinkedIn campaigns on both seats paused (Filip's untouched).

## 3 · What was built

| Piece | Where | Notes |
|---|---|---|
| Account map + people search | `tools/linkedin/runs/uae-network-2026-11-02/` (`accounts.csv`, `people.csv`, `mapping_report.md`, `pipeline/`) | Property Finder directory (free) for firms with 10+ agents, then treg HarvestAPI LinkedIn current-company search, every profile re-checked. 364 people at 218 firms, $5.25. |
| Bank into Attio | `tools/ingest` run reports `tools/ingest/runs/2026-11-02-uae-network*.json` | `--no-llm --no-queue`, so no niche is written and the US planner never picks these firms. |
| Review list | Attio list "UAE network review" (slug `uae_network_review`) | One row per person: Review (To review / Drop / Sent), Seat, A/B arm, Title, Company, Firm size, LinkedIn, Connection note, Message 1, Message 2. The text on the row is exactly what the engine sends. |
| Sender | `tools/linkedin/uae_network.py` | `campaigns`, `review PEOPLE.csv`, `orders`; dry by default, `--apply` writes; `orders --apply` refuses without Luka's quote in the copy file. Campaigns `li-uae-network-{luka,mahan}-{note,no-note}`, Asia/Dubai, Mon-Fri 09:00-17:00. |
| Engine: 30 a day | `tools/linkedin/convex/pacing.ts`, `control.ts`, `seats.ts`, `sequence.ts` | `INVITE_DAY_CEILING` 16 -> 30; `setSeatDailyInvites` takes `randomisationFloorPct` (50-100, honoured by the draw) and `invitesPerWeek` (weekMax, hard stop +10). Both seats: 30/day, floor 100, weekMax 158. |
| Engine: note-echo fix | `tools/linkedin/convex/detect.ts`, `poll.ts` | An accepted note echoed by Unipile as a plain MESSAGE used to read as Luka typing by hand, ending the sequence as "replied" before m1. Now matched against the enrollment's own invite note. |
| Old-invite withdrawal | `tools/linkedin/withdraw_old_invites.py` | Hand-sent pending invites older than 60 days on luka-main, 50 a day after the send window, 60-120 s apart. |

Commits on main: `9abfbe46` (launch + 30/day), `8aef94cc` (note-echo fix),
`cd6689d1` (withdrawal retry), plus this hand-off. Engine deployed to
`fine-ladybug-452`; backup before the first engine change: `snap-1e9088648596`.

## 4 · What happened

- **Mon 11-02:** grill, book distilled, list built, Mahan bought Premium and
  reconnected (hosted-auth reconnect link). Copy approved by Luka in chat.
- **Tue 11-03:** Luka reviewed the Attio list: "all approved go". 364 orders
  submitted. Day plans had been drawn before the orders (US window), so they
  were redrawn to the Dubai window (`plan:redrawDay`). Ceiling raised to 30 and
  deployed mid-morning; first invites 09:51 (Luka) and 09:53 (Mahan). Rafiq's
  accept exposed the note-echo bug; fixed and deployed 15:00.
- **Wed 11-04 to Fri 11-06:** about 25 invites per seat per weekday (the 30 is a
  rolling 24 h cap and hand-sent invites count against it). Accepts, m1s and the
  first real replies.
- **Mon 11-09 10:08 Dubai:** Luka: "stop all linkedin outreach". Kill switch on
  (`control:pause`), 59 open slots cancelled.

### Results at the stop (cohort = the day the invite went out)

Accept rate (accepted / invited)

| Invite day | Luka, note | Luka, no note | Mahan, note | Mahan, no note |
|---|---|---|---|---|
| Tue 11-03 | 3/17 = 18% | 4/13 = 31% | 2/12 = 17% | 5/17 = 29% |
| Wed 11-04 | 5/17 = 29% | 4/11 = 36% | 6/16 = 38% | 3/10 = 30% |
| Thu 11-05 | 0/10 = 0% | 5/19 = 26% | 3/13 = 23% | 2/14 = 14% |
| Fri 11-06 | 0/10 = 0% | 2/17 = 12% | 1/13 = 8% | 0/11 = 0% |
| Mon 11-09 | 0/1 | 0/1 | 0/1 | - |
| **Total** | **8/55 = 15%** | **15/61 = 25%** | **12/55 = 22%** | **10/52 = 19%** |

Reply rate (replied / accepted)

| | Luka, note | Luka, no note | Mahan, note | Mahan, no note |
|---|---|---|---|---|
| **Total** | **3/8 = 38%** | 0/15 | **2/12 = 17%** | 0/10 |

- Invited 223 of 364; 141 never invited. States: 178 invite pending, 30 m1 sent,
  7 m2 sent, 2 connected (m1 held by the stop), 6 replied.
- **Real replies (5, all from the note arm):** Jake Fletcher (moved to
  WhatsApp, Luka handling), Kazi Zeeshan ("why not ... is there any agenda?"),
  Liam Hole ("how are you?"), Hamid Amanullah to Mahan ("Welcome to the city"),
  Mohsin Shabbir to Mahan ("Hi, Mahan", 11-08). Rafiq's "replied" is the
  pre-fix false stop; Luka messaged him by hand.
- **Conversations booked:** 0 confirmed in the engine; Jake and Kazi were the
  warmest. Whatever Luka and Mahan booked by hand is not tracked here.
- **Volume used:** last 7 days to 11-09: Luka 104 invites (100 engine + 4 by
  hand), Mahan 100. Mon 11-09 before the stop: Luka 2 invites / 6 messages,
  Mahan 1 / 8.
- **Withdrawals:** 105 of 212 old invites (11-03: 51, 11-04: 4, 11-06: 50);
  107 left; no job running. Pending invites at the stop: luka-main 241,
  mahan-main 118 (engine stops at 350).

## 5 · Open issues for the next agent

1. **Luka's note arm stopped getting accepts on Thu/Fri: 0 of 20**, while every
   other column sat at 8-36%. Not investigated. First check: were those
   invites actually delivered with the note (LinkedIn's limits on personalised
   invites, a Unipile error the engine counted as sent)? Read the outbox rows
   and the Unipile sent-invitations list for those people.
2. **Inbound replies are stored without `enrollmentId`.** Detection works (the
   enrollment goes to `replied`, Slack alerts), but `messages` rows from the
   prospect are unlinked, so any count that joins messages by enrollment
   misses them. Join by `chatId` instead, or fix the poll's join.
3. **The 30 a day lands at about 25.** The cap is a rolling 24 h window and
   human invites count; blocked slots expire (`govern:no_slot_yet`). If Luka
   wants a true 30 per calendar day, the cap needs to sit above 30 or the
   window logic needs a look.
4. **Unipile parses some old hand-sent invite dates into the future**
   (actionEvents charged 11-19 and 12-19). Harmless today; it would wrongly
   eat weekly budget on those dates.
5. **Note vs no-note is not readable yet:** ~55 invites per arm against the
   ~150 the playbook asks for. Early signal: accepts are similar, all 5
   replies came from the note arm.
6. **treg and Gojiberry MCP connections** were logged out on 11-02 (treg CLI
   works after `treg login`; the MCP needs `treg mcp install`). Bayut blocks
   scraping.
7. **The withdrawal loop runs inside a chat session** and dies with it.

## 6 · How to pick this up

- **Status:** `npx convex run control:status '{"now":<epoch ms>}'` from the repo
  root (`.env.local` points at `fine-ladybug-452`).
- **Turn LinkedIn back on:** `npx convex run control:resume '{"by":"luka","reason":"..."}'`.
  This resumes everything still queued: the 141 old-list people and the m1/m2
  follow-ups. Cancel what Luka no longer wants first (`orders:cancel` per order,
  or set the four `li-uae-network-*` campaigns not live with
  `EngineClient.activate_campaign(cid, live=False, ...)`).
- **A new list** reuses the same path: build `people.csv` -> ingest
  `--no-llm --no-queue --apply` -> `uae_network review PEOPLE.csv --apply` (needs
  a new list slug and campaign ids if the old ones should stay separate) ->
  Luka reviews in Attio -> `campaigns --apply` -> `orders --apply`.
- **After any new-timezone orders,** redraw today's plan before the window
  opens (`plan:redrawDay`), or the day keeps the old window.
- **Finish the withdrawals:** `python3 -m tools.linkedin.withdraw_old_invites
  --seat-name Luka --apply --limit 50` (one day's batch; run after 16:25 Dubai).
- **Seat caps:** `control:setSeatDailyInvites '{"seatId":"luka-main","invitesPerDay":30,"by":"luka","randomisationFloorPct":100,"invitesPerWeek":158}'`.
