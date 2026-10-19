"""
The closed reason and flag vocabulary for the LinkedIn engine
(`context/process/12-linkedin-engine-prd.md` §3.8, the source of truth for
every code below). Data only, no logic beyond the module constants
themselves — modeled on `tools/finder/reasons.py`.

**Python is the source, `convex/reasons.ts` is the mirror**
(`tools/CLAUDE.md`: "Python first, TypeScript mirrors"). A new way to defer
or stop means adding the code HERE first; `tools/linkedin/test_reasons.py`
parses the TypeScript file and fails, in both directions, the moment the
two drift.

**This vocabulary is PRD §3.8 verbatim, with two changes from the prior
draft's ledger vocabulary** (note 04 §3.8):

- `lease:held_elsewhere` is DROPPED. There is no lease in this design (the
  governor's own outbox claim replaces it); the equivalent outcome is an
  OCC retry (invisible and correct) or `outbox:already_claimed`.
- `govern:window_unreadable` is ADDED, for the fail-closed case where a
  window read comes back at its row cap (`WINDOW_ROW_CAP` 2000) and the
  engine must never silently sum a truncated window.

Nine further codes were added across the two architect review passes
(first pass: `govern:no_window_today`, `outbox:seat_attempt_in_flight`,
`send:begin_refused`, `sequence:suppression_stale`,
`sequence:reply_state_stale`; round two: `outbox:retry_armed`,
`sequence:order_cancelled`, `sequence:abandoned_uncertain`,
`sequence:restore_quarantine`) plus `sequence:channel_window_open` from the
second pass's order-time dedupe (§5.7). All are folded in below; PRD §3.8
is the definitive count for each stage, not this docstring's prose.

Ledger stages, per §3.8: `select`, `govern`, `send`, `record`, `events`,
`sequence`. Note 04's `lease` stage is dropped (no lease) and its `budget`
stage is folded into `govern` (the budget gate is one of six gate groups
inside the governor, not a stage of its own).

WPU17 adds a seventh stage, `seat`: the operator's seat-onboarding verbs
(`control:registerSeat`, `control:removeSyntheticSeat`,
`control:rebindCampaigns`). Each step of those verbs is one `runs` document
with one `seat` stage row; a refused live verification writes nothing and
returns its code to the operator instead, which is why the verification
codes live here too.
"""
from __future__ import annotations

LINKEDIN_STAGES = ("select", "govern", "send", "record", "events", "sequence", "seat")

# Per-stage closed set of reasons a stop() may cite, keyed by ledger stage.
# `arrived == passed + stopped` at every stage (PRD §2.2 I3; tools/CLAUDE.md);
# every stop here is one that may appear as a ledger reason.
REASONS: dict[str, frozenset[str]] = {
    "select": frozenset({
        # the global kill switch (`control:pause`): zero writes, reads keep
        # running (PRD §2.4 layer 1).
        "control:paused",
        # the rehearsal switch (`control:setDryRun`): every step runs, only
        # the network write is skipped (PRD §2.4 layer 3).
        "control:dry_run",
        # this row's nextDueAt has not arrived yet.
        "select:not_due",
        # the tick found no row due at all this pass.
        "select:nothing_due",
    }),
    "govern": frozenset({
        # group 1: kill switches and seat state (final and free, PRD §2.3).
        "govern:kill_switch_global",
        "govern:kill_switch_seat",
        "govern:seat_halted",
        "govern:seat_not_live",
        "govern:seat_paused",
        # a seat blocked on an in-flight or unresolved attempt (I6): the
        # write lane is held, not free to reserve.
        "govern:seat_locked",
        # group 2: the clock (PRD §2.3, §7.5).
        "govern:holiday",
        "govern:not_a_send_day",
        "govern:outside_business_hours",
        # the campaign's recipient-local window and the seat's 07:00-02:00
        # sanity range do not intersect for this recipient today (F5).
        # Names a time UNLESS the recipient's cohort has zero usable hours
        # on every day — see GOVERN_DEFERS_WITHOUT_TIME below and I4.
        "govern:no_window_today",
        # the window read came back at its row cap (WINDOW_ROW_CAP, 2000):
        # fail closed rather than sum a truncated window (§3.3, added by
        # this pass over the prior draft's vocabulary).
        "govern:window_unreadable",
        # group 3: the budget (I1) — the expensive query, so it runs after
        # the free/cheap gates above.
        "govern:week_budget_spent",
        "govern:day_cap_spent",
        "govern:total_actions_cap",
        "govern:pending_invites_ceiling",
        # group 4: health (invitations only).
        "govern:accept_rate_floor",
        # group 5: rhythm (last: the only group whose answer changes
        # second by second).
        "govern:poll_cooldown",
        "govern:min_gap",
        "govern:no_slot_yet",
        "govern:no_slots_left",
        "govern:checkpoint_cooldown",
        "govern:ramp_cap_spent",
        # human-sent invitations already consume the week's humanReserve
        # allowance (§6.7); nothing left for a machine reservation.
        "govern:human_reserve_exhausted",
    }),
    "send": frozenset({
        # the outbox row for this step already exists (I13): never attempt
        # a step with a `sent` outbox row again.
        "outbox:already_claimed",
        # the seat's `activeAttemptId` is already set (I6, F1): one write
        # in flight per seat.
        "outbox:seat_attempt_in_flight",
        # a `released` row re-claimed under a new attempt id — the ONLY
        # permitted retry transition (round two F3).
        "outbox:retry_armed",
        "send:api_429",
        "send:provider_429",
        # the conditional beginSend re-check refused after the jitter
        # (F2): attempt ownership, pause/dry-run, seat health, suppression
        # or either time window failed the fresh re-check.
        "send:begin_refused",
        # LinkedIn (or Unipile) checkpoint/CAPTCHA on this call: sticky
        # halt, never auto-retried (I14).
        "send:checkpoint",
        "send:rejected",
    }),
    "record": frozenset({
        # a write that timed out: charge the budget, never retry until
        # verified against the read side (§2.5, "indeterminate").
        "record:maybe_sent",
    }),
    "events": frozenset({
        "events:duplicate",
        "events:bad_signature",
        "events:unknown_account",
    }),
    "sequence": frozenset({
        # note 03 §(c.8)'s original eighteen.
        "sequence:window_closed",
        "sequence:budget_exhausted",
        "sequence:spacing",
        "sequence:seat_halted",
        "sequence:seat_disconnected",
        "sequence:already_connected",
        "sequence:invite_pending",
        "sequence:email_required",
        "sequence:unreachable",
        "sequence:replied",
        "sequence:do_not_contact",
        "sequence:unsubscribed",
        "sequence:indeterminate",
        "sequence:accept_window_expired",
        "sequence:invite_withdrawn",
        "sequence:duplicate_profile",
        "sequence:no_provider_id",
        "sequence:copy_invalid",
        # added by the second pass: the order-time dedupe window (§5.7,
        # G6).
        "sequence:channel_window_open",
        # added by the first review: an observation older than its
        # freshness budget could not be refreshed before the write it
        # would authorise (§6.2, F6).
        "sequence:suppression_stale",
        "sequence:reply_state_stale",
        # added by round two: a create refused by a cancellation
        # tombstone (F5); a human ended an irreducibly uncertain attempt
        # through `control:abandonAttempt` (F9); a step held because a
        # restore could not prove it undelivered (F7).
        "sequence:order_cancelled",
        "sequence:abandoned_uncertain",
        "sequence:restore_quarantine",
        # added by WPU15d: an outbound message on this conversation that we
        # could not match to our own send is still unresolved (F4,
        # `enrollments.attributionHold`). Every step holds until the
        # reconciler classifies it: ours clears the hold, a human's ends
        # the enrollment (§6.7).
        "sequence:attribution_hold",
        # 2026-10-08 (Luka), an order-time refusal like
        # `sequence:duplicate_profile`: a `note` campaign's order on a seat
        # whose LinkedIn account has no Premium (Unipile `premiumFeatures`
        # empty or never read). A free account sends about 5 notes a month,
        # so `orders.ts` `create` enrolls nothing until a health read shows
        # Premium. The seat's no-note campaigns are unaffected.
        "sequence:note_needs_premium",
    }),
    "seat": frozenset({
        # registerSeat's live verification (GET /accounts/{id}). A refusal
        # here writes nothing; the code is returned to the operator.
        # the publicIdentifier argument is not one decisions.md pinned
        # (2026-09-18 09:49); refused before any network call.
        "seat:identifier_not_pinned",
        # a daily-driver registration whose seatId/owner pair is not on the
        # roster (seats.ts DAILY_DRIVER_SEATS, Luka 2026-10-08: luka-main,
        # mahan-main), or whose identifier is a pinned throwaway; refused
        # before any network call.
        "seat:not_on_roster",
        # Unipile answered 404 for the account id.
        "seat:account_not_found",
        # any other failed or malformed read: presence cannot be proven.
        "seat:account_unreadable",
        # sources[].status is not OK on every source.
        "seat:account_not_running",
        # connection_params.im.publicIdentifier differs from the pinned one.
        "seat:identifier_mismatch",
        # registerSeat's create step: a seat already holds this Unipile
        # account (the idempotent re-register).
        "seat:already_registered",
        # the seatId business key is held by a different account.
        "seat:seat_id_taken",
        # registerSeat's connect step (seats.ts completeConnect, the WPU7
        # provisioning -> ramping transition) refused.
        "seat:not_provisioning",
        "seat:locked",
        "seat:first_read_failed",
        "seat:proxy_country_mismatch",
        # removeSyntheticSeat, all refused before any write.
        "seat:unknown",
        # the account id carries no synthetic marker.
        "seat:not_synthetic",
        # Unipile holds the account: it is real, never removed by this verb.
        "seat:real_account",
        # campaigns still reference the seat: re-bind them first.
        "seat:campaigns_bound",
        # a halted seat has no edge to retired; a named human releases it first.
        "seat:not_retirable",
        # rebindCampaigns, one row per campaign considered.
        "seat:campaign_already_bound",
        "seat:campaign_not_on_seat",
        # the target seat is retired.
        "seat:seat_retired",
    }),
}

# Informational markers on the `govern` stage only. A flag never changes a
# row's fate and never enters balance() (PRD §3.8: "never enter balance()").
FLAGS: dict[str, frozenset[str]] = {
    "govern": frozenset({
        "govern:cap_held_low_accept",
        "govern:human_activity_observed",
        "govern:near_day_limit",
        "govern:near_week_limit",
        "govern:penalty_charged",
        "govern:slot_pushed_by_min_gap",
    }),
}

# Per-stage tuples in sorted order — the mirror test (test_reasons.py) and
# the TypeScript mirror (convex/reasons.ts) both compare these lists name by
# name, so they must stay exactly these ten names.
SELECT_STOPS: tuple[str, ...] = tuple(sorted(REASONS["select"]))
GOVERN_STOPS: tuple[str, ...] = tuple(sorted(REASONS["govern"]))
SEND_STOPS: tuple[str, ...] = tuple(sorted(REASONS["send"]))
RECORD_STOPS: tuple[str, ...] = tuple(sorted(REASONS["record"]))
EVENTS_STOPS: tuple[str, ...] = tuple(sorted(REASONS["events"]))
SEQUENCE_STOPS: tuple[str, ...] = tuple(sorted(REASONS["sequence"]))
SEAT_STOPS: tuple[str, ...] = tuple(sorted(REASONS["seat"]))
GOVERN_FLAGS: tuple[str, ...] = tuple(sorted(FLAGS["govern"]))

# Invariant I4 (PRD §2.2, second-pass S15): a `defer` always names a time,
# or names why it cannot. These five are the ONLY defer reasons permitted
# to carry a null `nextEligibleAt`.
#
# `govern:no_window_today` belongs on this list ONLY when the recipient's
# cohort has zero usable hours on ANY day (a true dead cohort, routed to
# Luka as a decision per §7.5) — an ordinary narrowed cohort (the common
# case: Mountain or Pacific squeezed by the seat's sanity range) DOES name
# a time, the next day's intersected open, and that row's defer carries it
# rather than a null.
GOVERN_DEFERS_WITHOUT_TIME: tuple[str, ...] = tuple(sorted({
    "govern:human_reserve_exhausted",
    "govern:no_window_today",
    "govern:pending_invites_ceiling",
    "govern:seat_paused",
    "govern:window_unreadable",
}))
