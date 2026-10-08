// The closed reason and flag vocabulary for the LinkedIn engine
// (context/process/12-linkedin-engine-prd.md §3.8).
//
// MIRROR ONLY. tools/linkedin/reasons.py is the source of truth
// (tools/CLAUDE.md: "Python first, TypeScript mirrors"); a new way to defer
// or stop is added there first. tools/linkedin/test_reasons.py parses this
// file with a regex and fails, in both directions, the moment the two
// lists differ — so every exported list below stays a top-level `as const`
// array literal, one quoted code per line, sorted, exactly as reasons.py
// sorts its tuples. (Do not write another such array literal inside a
// comment in this file — the parser's non-greedy match will swallow the
// real one that follows it.)
//
// governor.ts (WPU4) imports GovernStop, GovernFlag and
// GOVERN_DEFERS_WITHOUT_TIME from this file by exactly these names — do
// not rename them.

export const LINKEDIN_STAGES = [
  "select",
  "govern",
  "send",
  "record",
  "events",
  "sequence",
  "seat",
] as const;
export type LinkedInStage = (typeof LINKEDIN_STAGES)[number];

export const SELECT_STOPS = [
  "control:dry_run",
  "control:paused",
  "select:not_due",
  "select:nothing_due",
] as const;
export type SelectStop = (typeof SELECT_STOPS)[number];

export const GOVERN_STOPS = [
  "govern:accept_rate_floor",
  "govern:checkpoint_cooldown",
  "govern:day_cap_spent",
  "govern:holiday",
  "govern:human_reserve_exhausted",
  "govern:kill_switch_global",
  "govern:kill_switch_seat",
  "govern:min_gap",
  "govern:no_slot_yet",
  "govern:no_slots_left",
  "govern:no_window_today",
  "govern:not_a_send_day",
  "govern:outside_business_hours",
  "govern:pending_invites_ceiling",
  "govern:poll_cooldown",
  "govern:ramp_cap_spent",
  "govern:seat_halted",
  "govern:seat_locked",
  "govern:seat_not_live",
  "govern:seat_paused",
  "govern:total_actions_cap",
  "govern:week_budget_spent",
  "govern:window_unreadable",
] as const;
export type GovernStop = (typeof GOVERN_STOPS)[number];

export const SEND_STOPS = [
  "outbox:already_claimed",
  "outbox:retry_armed",
  "outbox:seat_attempt_in_flight",
  "send:api_429",
  "send:begin_refused",
  "send:checkpoint",
  "send:provider_429",
  "send:rejected",
] as const;
export type SendStop = (typeof SEND_STOPS)[number];

export const RECORD_STOPS = [
  "record:maybe_sent",
] as const;
export type RecordStop = (typeof RECORD_STOPS)[number];

export const EVENTS_STOPS = [
  "events:bad_signature",
  "events:duplicate",
  "events:unknown_account",
] as const;
export type EventsStop = (typeof EVENTS_STOPS)[number];

export const SEQUENCE_STOPS = [
  "sequence:abandoned_uncertain",
  "sequence:accept_window_expired",
  "sequence:already_connected",
  "sequence:attribution_hold",
  "sequence:budget_exhausted",
  "sequence:channel_window_open",
  "sequence:copy_invalid",
  "sequence:do_not_contact",
  "sequence:duplicate_profile",
  "sequence:email_required",
  "sequence:indeterminate",
  "sequence:invite_pending",
  "sequence:invite_withdrawn",
  "sequence:no_provider_id",
  "sequence:note_needs_premium",
  "sequence:order_cancelled",
  "sequence:replied",
  "sequence:reply_state_stale",
  "sequence:restore_quarantine",
  "sequence:seat_disconnected",
  "sequence:seat_halted",
  "sequence:spacing",
  "sequence:suppression_stale",
  "sequence:unreachable",
  "sequence:unsubscribed",
  "sequence:window_closed",
] as const;
export type SequenceStop = (typeof SEQUENCE_STOPS)[number];

// WPU17: the operator's seat-onboarding verbs (control.ts registerSeat,
// removeSyntheticSeat, rebindCampaigns). One runs document per step, one
// "seat" stage row each; a refused live verification writes nothing and
// returns its code instead.
export const SEAT_STOPS = [
  "seat:account_not_found",
  "seat:account_not_running",
  "seat:account_unreadable",
  "seat:already_registered",
  "seat:campaign_already_bound",
  "seat:campaign_not_on_seat",
  "seat:campaigns_bound",
  "seat:first_read_failed",
  "seat:identifier_mismatch",
  "seat:identifier_not_pinned",
  "seat:locked",
  "seat:not_on_roster",
  "seat:not_provisioning",
  "seat:not_retirable",
  "seat:not_synthetic",
  "seat:proxy_country_mismatch",
  "seat:real_account",
  "seat:seat_id_taken",
  "seat:seat_retired",
  "seat:unknown",
] as const;
export type SeatStop = (typeof SEAT_STOPS)[number];

// Informational markers on the `govern` stage only. A flag never changes a
// row's fate and never enters balance().
export const GOVERN_FLAGS = [
  "govern:cap_held_low_accept",
  "govern:human_activity_observed",
  "govern:near_day_limit",
  "govern:near_week_limit",
  "govern:penalty_charged",
  "govern:slot_pushed_by_min_gap",
] as const;
export type GovernFlag = (typeof GOVERN_FLAGS)[number];

// Invariant I4 (PRD §2.2, second-pass S15): the only defer reasons
// permitted to carry a null nextEligibleAt. govern:no_window_today belongs
// here only when the recipient's cohort has zero usable hours on every
// day — an ordinary narrowed cohort names the next day's intersected open
// instead.
export const GOVERN_DEFERS_WITHOUT_TIME = [
  "govern:human_reserve_exhausted",
  "govern:no_window_today",
  "govern:pending_invites_ceiling",
  "govern:seat_paused",
  "govern:window_unreadable",
] as const;

export const REASONS = {
  select: SELECT_STOPS,
  govern: GOVERN_STOPS,
  send: SEND_STOPS,
  record: RECORD_STOPS,
  events: EVENTS_STOPS,
  sequence: SEQUENCE_STOPS,
  seat: SEAT_STOPS,
} as const;

export const FLAGS = {
  govern: GOVERN_FLAGS,
} as const;
