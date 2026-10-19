# LinkedIn bug hunt and fix plan, 2026-10-19

Luka, 2026-10-19: "do a deep analysis of any bugs related to linkedin. look deeper for hidden
ones. verify everything. then we write up an implementation plan and continue".

Method: a full export of every engine table on fine-ladybug-452 (10:00 UTC), four read-only
hunters, each looking from one angle (observation, scheduling, intake and copy, safety and CRM),
then a main-session check of every CONFIRMED claim against the code or the data. Nothing was
written anywhere during the hunt.

## Where LinkedIn stands (verified)

- **Live since:** dryRun off 2026-10-09 13:48 UTC; first real invites 10-10.
- **Invites:** 40 sent (luka-main 23, mahan-main 17) over 6 sending days, about 6.7 a day.
  Cap is 12 a day (6 per seat).
- **Results:** 2 accepted (luka, podcast lane); both got m1. 0 prospect replies. All 16
  inbound messages are pitches or "thanks for connecting".
- **Queue:** 38 planned (luka 37, mahan 1). No new orders since 10-17, because no batches ran.
- **filip-main:** registered at 0 invites a day and has no campaigns (waiting on Luka since 10-13).

## Bugs

### Safety (account risk)

| # | Bug | Evidence | Fix |
|---|---|---|---|
| S1 | luka-main's invite poll fails every run | 172/172 since 10-08: `items[226].invitedUserId: null` fails the validator (`poll.ts:565`); pendingInvites stays 0; no observedInvitations rows for luka | skip rows with no id |
| S2 | Invites are never withdrawn | nothing moves an enrollment out of `invite_sent` (the event only exists in `sequence.test.ts:606`); all 38 rows have no next step; the 21-business-day withdraw (`sequence.ts`) is unreachable | close the accept window from the tick after its days, so the designed withdraw runs |
| S3 | Accept-rate brake is inert | `invitations: []` at `tick.ts:244`, `:795` and `poll.ts:445`; the comment at `tick.ts:46` admits it; seat `acceptRate30d` is written once at registration | feed observedInvitations into the governor and refresh the seat fields |
| S4 | Pending-invite limits blind on luka-main | the 250 alarm (`seats.ts:556`) and 350 stop read pendingInvites, and S1 keeps it 0; Luka's real pending pile is at least 227 | fixed by S1 |

### Silent failures (nobody told)

| # | Bug | Evidence | Fix |
|---|---|---|---|
| A1 | Poll failures never alert | `poll.ts:1571` only marks the event failed; the sweep (`alerts.ts:703-718`) has no "poll failing" case; S1 ran 11 days unseen | alert after N consecutive failures of one poll on one seat |
| A2 | Seat alerts never reach Slack | accept-rate floor, unattended halt, dormancy, checkpoint (`seats.ts:560-600`) show only in `control:status` | map them into the sweep |
| A3 | Attio mirror repair switched off | the cron passes `{}` (`crons.ts:57`), so `scheduleMirrors` is false (`reconcile.ts:2159`) | pass `scheduleMirrors: true` |
| A4 | Accept/reply mirror failures never alert | the detection path passes no event id (`attio.ts:1077`) | pass it |

### Lost capacity (why we sent 28 of 60 possible, 10-12 to 10-16)

| # | Bug | Lost | Fix |
|---|---|---|---|
| C1 | A slot the governor says "wait" on is thrown away, never retried (`tick.ts:842-860`); the day cap is a rolling 24h and the window is about 2h at the same time daily, so yesterday's sends block today's first slots | 6 | keep the slot and retry at the time the oldest send ages out, if still inside today's window |
| C2 | Slots spaced 90 s from start, the governor wants 90 s from finish (`pacing.ts:534-548` vs `governor.ts:601`) | 1 | covered by C1, or space at 120 s |
| C3 | m1/m2 messages use invite slots (`pacing.ts:485`) | 2 so far | add one replacement slot after a message uses one |
| C4 | Cap draw is floored: 6 x 80-100% floored gives 6 only 1 time in 21; averages 81% | 13 | round to nearest |
| C5 | 19 luka orders from 10-09 starve: no `nextDueAt` (the day-one bug) and the tick walks them after every newer due row (`tick.ts:549`) | delays the oldest approved leads, no sends | backfill their due time once and walk recovered rows by age |
| C6 | Mahan's queue is empty, luka's holds 37: upstream routing, not the engine. Mahan has no Premium (no note) and his mentorship campaign is a draft, so the note test doubles luka's share (`tools/planner/allocate.py:319`, ties go to luka's rows) | 11 | **Luka's call:** sheet shares |

### Detection (replies and accepts)

| # | Bug | Evidence | Fix |
|---|---|---|---|
| D1 | Message polls on luka and mahan never complete | the first poll had no `after`, hit 10 pages x 20 chats (`poll.ts:1484`), so `lastCompletedAt` never sets; every 30 min it re-reads 200 chats (about 420 reads an hour on two real accounts); the nightly sweep deletes old rows and the poll re-inserts them | move the high-water mark when the cap is hit; first poll starts at now - 14 days |
| D2 | Old chat history can falsely stop a sequence | `resolveReply` (`detect.ts:662-700`) never checks a message's date against the invite date; seen 0 times so far | ignore messages older than the order |
| D3 | A prospect who messages before m1 is never attributed | inbound messages join only on chatId, which is only set at m1 (`poll.ts:991-997`) | also join on the attendee's provider id |
| D4 | Accept join scans only the oldest 200 `invite_sent` rows across all seats (`detect.ts:436-441`) | fine today (38), breaks around early November | query by seat and provider id |
| D5 | Reply join reads 500 rows per seat from the wrong index (`poll.ts:992-996`) | latent, 61 rows today | a `by_seat_and_chatId` index |
| D6 | Webhooks arrive only for mahan's account | 25/25 receipts are mahan's; polling covers the gap | re-register the webhook for all three accounts |

### Copy and targeting (upstream, shared by both batch systems)

| # | Bug | Evidence | Fix |
|---|---|---|---|
| P1 | Every sales m1 starts its paragraph lowercase ("John,\n\nwas digging into...") | 51 queued, none of their m1s sent yet; breaks the 2026-09-03 rule "Sentences still START with a capital letter" (proper-noun looseness is intended and stays) | sales hooks start with a capital: `tools/research/write.py:69`, `stamp.py:89`, `batch-to-review-v5.js:153`; recapitalise the 51 queued rows |
| P2 | Sensitive openers (family/age/ethnicity) still queued | 6 rows from 10-09 (2 invites already sent) plus 1 SUSPECTED from 10-14; the 10-10 cleanup only caught 2; SALES_RULES lacks the rule | add the rule to SALES_RULES; take the 7 out of the queue; new hooks go to Luka for approval |
| P3 | "Director of Commercial Leasing/Operations" counted as target heads | `persona_for_title` returns Head of leasing/operations (reproduced); 2 invites sent | `\bcommercial\b` excluded for the head personas |
| P4 | Commercial-only firms in the queue | Schottenstein, MCB, Urban Renaissance (Guardian SUSPECTED); 2 invites sent, 4 planned | mark Out, cancel the planned rows; pre-check case for commercial-only |
| P5 | Mahan podcast m1 says "my cofounder Luka hosts" twice | 1 row (Stephanie Haefner), m1 pending | Mahan's hooks say "our podcast"; fix the row |
| P6 | 28 planned LinkedIn picks never reached the engine (hooks left at draft) | listed only as a count in each dispatch report (`picks_not_in_queue`) | find why they never reached approval |
| P7 | Cancelled orders show as "unreachable" (`orders.ts:406`) | 3 rows, all Luka's own cancellations | cosmetic: a `cancelled` outcome |

### Checked and clean

- Message timing: m2 waits 3 business days.
- Proxy-country checks: all three seats match.
- Crons: no gaps, no stuck runs.
- Attio: every invite and accept is logged.
- Slack: both accepts posted.
- No duplicates across seats or campaigns, and no email/LinkedIn overlap.
- No full company names, no placeholders, no dashes, and no opt-out line in follow-ups.
- Greetings match on all 81.
- Notes are at most 145 characters and only go out on Premium.

## Plan

Engine fixes ship to fine-ladybug-452 after vitest + tsc, with a `deploy.sh --backup` first. Upstream fixes ship
with their tool's tests. Both batch systems use the upstream tools, so one fix serves both.

1. **Engine, safety and detection (one builder, sequential: shared files):**
   - S1 (also fixes S4), S2
   - A1-A4
   - D1-D5
   - P7
   - S3 is wired with its halt behind Luka's call 2 (below)
2. **Engine, capacity (same builder, after 1):** C1-C5, including the one-off backfill of the 19 rows.
3. **Upstream copy and targeting (second builder, in parallel; Python files only):**
   - P1 code and P2 rule
   - P3, P4 pre-check, P5 code
   - P6 investigation
4. **Live queue repairs (main session, after 1-3, read back after each):**
   - recapitalise the 51 sales rows
   - take out the 7 sensitive and the 4 commercial-only planned rows
   - fix Stephanie's m1
   - mark the 4 commercial firms Out in Attio
5. **D6:** re-register the webhook for all accounts (one Unipile call, governed by the runbook).

## Luka's calls

1. **Seat routing (C6):** equal shares per sender, so mahan gets fed? Today luka gets about 75%.
2. **Accept-rate brake (S3):** the rule says halt a seat below 15%. luka is 2/23 (9%) and
   mahan 0/17, so once wired both seats would likely halt within about a week. Enforce it
   as written, or flag only while the seats are new?
3. **Send window:** both seats run on Asia/Dubai, which leaves US leads about 2 hours a day.
   Move luka to Europe/London and mahan to Europe/Paris (their proxy countries)?
4. **Filip:** lanes, voice, daily number, or stay parked.
5. **Caps:** stay at 6 a day per seat, or raise (engine limit 16)?

## Outcome (2026-10-19, same day)

**Commits:**
- c0381dcd: the upstream fixes
- aedec9eb: the engine fixes
- e6354db6: `control:amendStepCasing`
- 30fa0d21: the queue repair

**Deploy:**
- **Deployed:** fine-ladybug-452, 12:38 UTC.
- **Backup:** Convex's snapshot export was stuck server-side ("already in progress" for 45+ min), so the backup is a full per-table dump instead (all 15 tables, each under the 10k row limit). It lives at `~/backups/linkedin-engine/2026-10-19-tables-predeploy/`. The deploy is code only, with no schema change.
- **Tests:** vitest 1274 + 2 passing, tsc clean.

**Fixed and verified live:**
- **S1:** luka-main's invite poll completes again. It now sees **238** pending invites; it saw 0 before. Luka's hand-sent invites are now recorded with their real send dates, as human-observed. Today's slots are untouched.
- **D1:** every poll on every seat now reports "full" coverage.
- **S3:** wired. mahan-main's accept-rate count is 6, so it is filling. Halting stays off: `ACCEPT_RATE_ENFORCED = false` until Luka's call 2.
- **P1:** 40 of 40 queued sales m1 texts are capitalised. Only the first letter changed; the guard refuses any other edit. Read back with 0 still lowercase. Log: `tools/linkedin/runs/2026-10-19-bughunt-casing.json`.
- **P2/P3/P4:**
  - 14 orders cancelled (`sequence:order_cancelled`, read back):
    - 7 sensitive openers: Edward, Stewart, Dana E-D, Lucas, Michael D, JJ, Craig.
    - 7 commercial: Guardian x2, Urban Renaissance x2, MCB, Madison Rogers, Kaitlyn O'Toole.
  - Log: `tools/linkedin/runs/2026-10-19-bughunt-cancel.json`.
  - Attio, read back: Guardian moved to Out - Not PM; Urban Renaissance and MCB moved to Out - Commercial.
- **D6:** a new messaging webhook (…MdnA) covers all three seats. The Mahan-only …Ms7g is deleted. Log: `tools/linkedin/runs/2026-10-19-webhook-all-seats.json`.

**Deployed, proven by tests, not yet seen live:**
- S2: accept windows close at 7 days; withdrawals are due about 21 business days after the invite.
- A1-A4.
- D2-D5.
- C1-C5.
- P7.

**Open:**
- P5: Stephanie Haefner's m1 still says "my cofounder Luka hosts" twice. The fix changes words, not only case, so it waits on Luka's go. Brett and Tamra use "our podcast" and are fine.
- P2: the 7 cancelled people need new hooks, written and then approved by Luka.
- P6: a dispatch guard for LinkedIn picks that were never queued. Proposed, waiting on Luka.
- Kyle Kraner (Schottenstein, 534 apartments) stays queued until Luka's call 6.
- The Luka's calls list above, 1-5.
