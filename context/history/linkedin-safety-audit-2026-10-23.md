# LinkedIn safety audit, 2026-10-23

Source: full Convex snapshot of dev `fine-ladybug-452` (actionEvents 1,857, runs 2,482,
enrollments 120, observedInvitations 310, outbox 100). Window 2026-10-08 (go-live) to 10-23.

## Clean

- Zero 429s, 422s, checkpoints, penalty charges, seat halts. Zero retries (`retriesUsed` 0, no
  `attemptHistory` on any outbox row). Only send-stage stops: the 2 `sequence:unreachable` below.
- Volume: max 10 invites/day/seat, ~37 background reads/day/seat (poll_invites 16,
  poll_messages 16, poll_relations ~5). Writes at least 90 s apart (governor floor), median 25-37 min.
- No person invited twice by the engine; nobody invited from two seats.
- `govern:seat_locked` (2, 10-21 15:27) is the engine's one-write-at-a-time lane lock, not LinkedIn.
- 173 failed `poll_invites` on luka-main 10-08..10-19 were our null-id parse bug (fixed 10-19,
  failures stop that day); LinkedIn served the requests.
- 261 `seat_disconnected` and 2,811 `seat_not_live` runs are the September test probe seat.

## Risks

1. **Accept rate.** Invites >7 days old: mahan-main 0/13, luka-main 2/21, filip-main n/a.
   Overall engine 7/89 accepted. Enforcement is flag-only until 300 invites (Luka 10-19).
2. **Luka's pending pile.** 255 pending; 218 hand-sent, 216 of them older than 90 days (all
   dated ~2026-05). Engine alarm 250, stop 350.
3. **No pending-invite check before inviting.** 3 engine invites targeted people with an open
   hand-sent invite; LinkedIn refused 2 (`cannot_invite_attendee`, 10-22). The engine already
   stores the seat's pending invites in `observedInvitations` but never reads them before an invite.
4. **Proxy vs location.** luka-main GB proxy, seat timezone Dubai; mahan-main FR proxy, Mahan in
   UAE. Both Luka's recorded calls (decisions.md 2026-10-08); D3 originally pinned proxy to the
   human's country.
