// convex/sequence.ts — WPU4-U1, "sequence.ts: the pure spine" (loader, state
// table, dueAt, windows, budget adapters, dispositions, the nine stop rules,
// order-acceptance rules). PRD §5 entire (context/process/12-linkedin-engine-prd.md);
// research note 03 §(c), §(d); decisions.md 2026-09-17 19:40 (F5 windows);
// review round two F3/F4/F9.
//
// THIS IS THE WPU4 EQUIVALENT OF governor.ts. Pure TypeScript, ZERO Convex
// function registrations: no `ctx`, no `Date.now()`, no `env`, no `fetch`.
// Every other WPU4 unit imports from this file; it imports from nobody in
// WPU4. That purity is what makes a simulated week a loop rather than a
// timer, and it is what lets U3 (send.ts) and U4 (tick.ts/plan.ts) be
// written against a fixed contract while this file's own tests run offline.
//
// PERMITTED IMPORTS, and nothing else: `./pacing` (types plus the
// rolling/spacing helpers and its re-exported timezone helpers), `./timezones`
// directly for the three helpers `pacing.ts` does not re-export
// (`addDaysToDateKey`, `weekdayOfDateKey`, `zonedFields`), `./errors` (types
// only — `UnipileClassification`, `Disposition`, `Delivered`,
// `UnipileErrorCode`), `./reasons` (the closed code types), and TYPE-ONLY
// `Doc`/`Id` from `./_generated/dataModel`. Never `./_generated/server`,
// never `./control`, never `./unipile`.
//
// THE NINE STOP RULES, all in one place (PRD §5.6), so the split across this
// file is visible in one comment rather than discovered by grepping three
// files: rules 1-5 (reply, accepted-then-replied, reply-to-pending,
// stop-words, do_not_contact) are encoded in `transition()`'s event handling
// plus `evaluateStopRules`'s enrollment/suppression checks below; rule 8
// (seat halt) is `evaluateStopRules`'s seat-health checks. Rules 6 (bounce
// equivalents), 7 (copy failure) and 9 (quota) act on ERROR CLASSIFICATION,
// not on enrollment/seat state, so they live in `verifyOutcome` below via
// `errors.ts`'s disposition table (`terminate`, `halt_campaign`, `defer`
// respectively) — never re-decided here.
//
// THE HALT/RESUME STASH CONVENTION (documented once, referenced from
// `transition()`). `paused_seat_halted` is one schema state shared by every
// non-terminal enrollment a seat halt can interrupt, so it carries no
// substate of its own. `transition(from, {kind:"seat_halted"})` stashes the
// pre-halt `from` value into `stepReached` (a free-text field elsewhere used
// for step ids and error codes) precisely so a resume can recover it: the
// caller persists both `state: "paused_seat_halted"` and that stashed
// `stepReached`, and on resume calls `transition(<the stashed value>,
// {kind:"seat_resumed"})` — never `transition("paused_seat_halted", ...)`
// directly, which has no way to know which of the thirteen resumable states
// to return to.

import type {
  ActionRow,
  ActionType,
  CampaignWindow,
  SeatDescriptor,
} from "./pacing";
import {
  DEFAULT_CAMPAIGN_WINDOW,
  SEAT_SANITY,
  instantFromLocal,
  intersectWindows,
  isOpenAt,
  localDateKey,
  seatDayKey,
  uniformInt,
} from "./pacing";
import { addDaysToDateKey, weekdayOfDateKey, zonedFields } from "./timezones";
import type { Delivered, Disposition, UnipileClassification, UnipileErrorCode } from "./errors";
import type { GovernStop, SelectStop, SendStop, SequenceStop } from "./reasons";
// `Id` is imported per the unit's required import surface even though no
// signature below names an `Id<...>` directly (every id this file touches
// arrives already resolved inside a `Doc<...>`).
// eslint-disable-next-line @typescript-eslint/no-unused-vars
import type { Doc, Id } from "./_generated/dataModel";

// ---------------------------------------------------------------------------
// (1) Ids and constants — the cross-unit contract. Do not rename, do not
// change arity.
// ---------------------------------------------------------------------------

export type StepId = "invite" | "m1" | "m2" | "m3" | "withdraw";

export const STEP_IDS: readonly StepId[] = ["invite", "m1", "m2", "m3", "withdraw"];

export const NOTE_MAX_CHARS_LOAD = 300; // PRD §5.1: checked at load
export const NOTE_MAX_CHARS_PREFLIGHT = 280; // our own gate
export const CALL_TIMEOUT_MS = 30_000; // unipile.ts's own default (unipile.ts line ~494)
export const SENDING_SWEEP_AGE_MS = CALL_TIMEOUT_MS + 60_000; // "call timeout plus a minute"
export const BOUNDARY_JITTER_MAX_MIN = 45; // PRD §5.4 window-boundary jitter, 0..45
export const DUE_HORIZON_DAYS = 8;

export function actionTypeForStep(stepId: StepId): "invite" | "message" | "withdraw" {
  if (stepId === "invite") return "invite";
  if (stepId === "withdraw") return "withdraw";
  return "message"; // m1 | m2 | m3
}

export function actionKeyOf(campaignId: string, personId: string, stepId: StepId): string {
  return `${campaignId}#${personId}#${stepId}`;
}

/** Deterministic inside one transaction, so an OCC retry produces the same
 * id rather than minting a second attempt for the same intent. */
export function attemptIdOf(actionKey: string, fence: number, nowMs: number): string {
  return `${actionKey}#${fence}#${nowMs}`;
}

// ---------------------------------------------------------------------------
// (2) Text normalisation — runs BEFORE a body is stored, so stored and
// read-back bodies are byte-comparable. This is what makes the verifier
// work at all (PRD §5.1, §5.5).
// ---------------------------------------------------------------------------

export function normalizeOutboundText(text: string): string {
  return text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
}

// FNV-1a, same shape as pacing.ts's private fnv1aHash (32-bit, Math.imul
// fold) — reused as a style, not imported, since pacing.ts does not export
// it and this file may not add a dependency or use crypto.subtle (async).
function fnv1aHex(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(16).padStart(8, "0");
}

export function bodyHash(text: string): string {
  return fnv1aHex(normalizeOutboundText(text));
}

export function preflightNote(note: string): { ok: boolean } {
  return { ok: normalizeOutboundText(note).length <= NOTE_MAX_CHARS_PREFLIGHT };
}

// ---------------------------------------------------------------------------
// (3) The sequence definition and its loader — the six pre-flight rules
// (PRD §5.1). Input is already-parsed JSON (`unknown`): there is no YAML
// parser in this runtime and none may be added here; the YAML→JSON step is
// Python's, in WPU8/WPU9. The wire shape below mirrors the PRD §5.1 YAML
// block field for field (snake_case on the wire, the same spelling
// `context/strategy/linkedin-sequences-2026-09-16.md`'s parser emits),
// translated into the camelCase `SequenceDefinition` this package stores.
// ---------------------------------------------------------------------------

export type SequenceStepDef = {
  id: "m1" | "m2" | "m3";
  anchor: "on_accept" | "m1" | "m2";
  delayBusinessDays: number;
  body: string;
};

export type SequenceDefinition = {
  id: string;
  channel: "linkedin";
  variant: "note" | "no-note";
  seat: string;
  request: { note?: string; maxChars: number; requiresHook?: boolean };
  accept: { windowDays: number; withdrawAfterDays: number; lateAcceptResumes: boolean };
  steps: readonly SequenceStepDef[];
  end: { noReplyGraceDays: number };
  variables: readonly string[];
};

export type LoadRule =
  | "anchor_order"
  | "variable_unbound"
  | "note_length"
  | "note_variant_mismatch"
  | "withdraw_before_window"
  | "grace_nonpositive"
  | "shape";

export type LoadViolation = { rule: LoadRule; stepId: string | null; detail: string };

export type LoadResult =
  | { ok: true; definition: SequenceDefinition }
  | { ok: false; reason: "sequence:copy_invalid"; violations: readonly LoadViolation[] };

function isRecord(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

const VARIABLE_PATTERN = /\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g;

function findVariableRefs(text: string): string[] {
  const out: string[] = [];
  VARIABLE_PATTERN.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = VARIABLE_PATTERN.exec(text)) !== null) out.push(m[1]);
  return out;
}

function shapeFailure(detail: string): LoadResult {
  return {
    ok: false,
    reason: "sequence:copy_invalid",
    violations: [{ rule: "shape", stepId: null, detail }],
  };
}

export function loadSequence(raw: unknown): LoadResult {
  if (!isRecord(raw)) return shapeFailure("top-level value is not an object");

  const id = raw["id"];
  const channel = raw["channel"];
  const variant = raw["variant"];
  const seat = raw["seat"];
  const request = raw["request"];
  const accept = raw["accept"];
  const steps = raw["steps"];
  const end = raw["end"];
  const variables = raw["variables"];

  if (typeof id !== "string" || id.length === 0) return shapeFailure("id must be a non-empty string");
  if (channel !== "linkedin") return shapeFailure('channel must be "linkedin"');
  if (variant !== "note" && variant !== "no-note") {
    return shapeFailure('variant must be "note" or "no-note"');
  }
  if (typeof seat !== "string" || seat.length === 0) return shapeFailure("seat must be a non-empty string");
  if (!isRecord(request)) return shapeFailure("request must be an object");
  if (typeof request["max_chars"] !== "number") return shapeFailure("request.max_chars must be a number");
  if (typeof request["note"] !== "undefined" && typeof request["note"] !== "string") {
    return shapeFailure("request.note must be a string when present");
  }
  if (typeof request["requires_hook"] !== "undefined" && typeof request["requires_hook"] !== "boolean") {
    return shapeFailure("request.requires_hook must be a boolean when present");
  }
  if (!isRecord(accept)) return shapeFailure("accept must be an object");
  if (
    typeof accept["window_days"] !== "number" ||
    typeof accept["withdraw_after_days"] !== "number" ||
    typeof accept["late_accept_resumes"] !== "boolean"
  ) {
    return shapeFailure("accept.window_days/withdraw_after_days/late_accept_resumes malformed");
  }
  if (!Array.isArray(steps)) return shapeFailure("steps must be an array");
  for (const s of steps) {
    if (
      !isRecord(s) ||
      typeof s["id"] !== "string" ||
      typeof s["anchor"] !== "string" ||
      typeof s["delay_business_days"] !== "number" ||
      typeof s["body"] !== "string"
    ) {
      return shapeFailure("each step needs id, anchor, delay_business_days, body");
    }
    if (s["id"] !== "m1" && s["id"] !== "m2" && s["id"] !== "m3") {
      return shapeFailure(`unknown step id ${JSON.stringify(s["id"])}`);
    }
  }
  if (!isRecord(end) || typeof end["no_reply_grace_days"] !== "number") {
    return shapeFailure("end.no_reply_grace_days must be a number");
  }
  if (!Array.isArray(variables) || !variables.every((v) => typeof v === "string")) {
    return shapeFailure("variables must be an array of strings");
  }

  // Shape is sound enough to run the six semantic rules; collect every one
  // that fires rather than stopping at the first (PRD §5.1: "each a
  // violation and never a runtime surprise").
  const violations: LoadViolation[] = [];
  const stepDefs = steps as Array<Record<string, unknown>>;
  const hasNote = typeof request["note"] !== "undefined";
  const hasRequiresHook = typeof request["requires_hook"] !== "undefined";
  const noteText = hasNote ? (request["note"] as string) : "";

  // (a) anchor_order — on_accept or the id of an EARLIER step. No forward
  // references, no absolute days.
  const seenIds = new Set<string>();
  for (const s of stepDefs) {
    const stepId = s["id"] as string;
    const anchor = s["anchor"] as string;
    if (anchor !== "on_accept" && !seenIds.has(anchor)) {
      violations.push({
        rule: "anchor_order",
        stepId,
        detail: `anchor "${anchor}" is not on_accept or an earlier step`,
      });
    }
    seenIds.add(stepId);
  }

  // (b) variable_unbound — every {{name}} in every step body AND inside
  // request.note is present in `variables`.
  const varSet = new Set(variables as string[]);
  const texts: Array<{ text: string; stepId: string | null }> = [
    { text: noteText, stepId: null },
    ...stepDefs.map((s) => ({ text: s["body"] as string, stepId: s["id"] as string })),
  ];
  for (const { text, stepId } of texts) {
    for (const name of findVariableRefs(text)) {
      if (!varSet.has(name)) {
        violations.push({ rule: "variable_unbound", stepId, detail: `{{${name}}} is not in variables` });
      }
    }
  }

  // (c) note_length — over 300 fails at load; an EMPTY STRING is a
  // different call from an absent field and must never be sent.
  if (hasNote) {
    if (noteText.length === 0) {
      violations.push({ rule: "note_length", stepId: null, detail: "request.note is an empty string" });
    } else if (noteText.length > NOTE_MAX_CHARS_LOAD) {
      violations.push({
        rule: "note_length",
        stepId: null,
        detail: `request.note is ${noteText.length} chars, over ${NOTE_MAX_CHARS_LOAD}`,
      });
    }
  }

  // (d) note_variant_mismatch — variant "note" REQUIRES request.note and
  // request.requires_hook; "no-note" requires BOTH keys wholly absent.
  if (variant === "note" && (!hasNote || !hasRequiresHook)) {
    violations.push({
      rule: "note_variant_mismatch",
      stepId: null,
      detail: 'variant "note" requires request.note and request.requires_hook',
    });
  }
  if (variant === "no-note" && (hasNote || hasRequiresHook)) {
    violations.push({
      rule: "note_variant_mismatch",
      stepId: null,
      detail: 'variant "no-note" must omit request.note and request.requires_hook',
    });
  }

  // (e) withdraw_before_window
  const windowDays = accept["window_days"] as number;
  const withdrawAfterDays = accept["withdraw_after_days"] as number;
  if (!(withdrawAfterDays >= windowDays) || !(windowDays >= 1 && windowDays <= 30)) {
    violations.push({
      rule: "withdraw_before_window",
      stepId: null,
      detail: `withdraw_after_days=${withdrawAfterDays}, window_days=${windowDays}`,
    });
  }

  // (f) grace_nonpositive
  const graceDays = end["no_reply_grace_days"] as number;
  if (!(graceDays > 0)) {
    violations.push({ rule: "grace_nonpositive", stepId: null, detail: `no_reply_grace_days=${graceDays}` });
  }

  if (violations.length > 0) {
    return { ok: false, reason: "sequence:copy_invalid", violations };
  }

  const definition: SequenceDefinition = {
    id,
    channel: "linkedin",
    variant,
    seat,
    request: {
      ...(hasNote ? { note: normalizeOutboundText(noteText) } : {}),
      maxChars: request["max_chars"] as number,
      ...(hasRequiresHook ? { requiresHook: request["requires_hook"] as boolean } : {}),
    },
    accept: { windowDays, withdrawAfterDays, lateAcceptResumes: accept["late_accept_resumes"] as boolean },
    steps: stepDefs.map((s) => ({
      id: s["id"] as "m1" | "m2" | "m3",
      anchor: s["anchor"] as "on_accept" | "m1" | "m2",
      delayBusinessDays: s["delay_business_days"] as number,
      body: normalizeOutboundText(s["body"] as string),
    })),
    end: { noReplyGraceDays: graceDays },
    variables: variables as string[],
  };

  return { ok: true, definition };
}

// ---------------------------------------------------------------------------
// (4) The per-lead state set and transition table (PRD §5.3, note 03
// §(c.3)). The 20 states are exactly `Doc<"enrollments">["state"]` — derived,
// never re-declared.
// ---------------------------------------------------------------------------

export type EnrollmentState = Doc<"enrollments">["state"];

export const TERMINAL_STATES: readonly EnrollmentState[] = [
  "replied",
  "withdrawn",
  "completed_no_reply",
  "unsubscribed",
  "unreachable",
  "never_sent",
];

// The thirteen states a seat halt can interrupt and a resume can restore —
// every non-terminal state except paused_seat_halted itself. See the
// halt/resume stash convention in the module comment.
const RESUMABLE_STATES: readonly EnrollmentState[] = [
  "planned",
  "invite_sending",
  "invite_sent",
  "invite_indeterminate",
  "accept_window_closed",
  "connected",
  "m1_sending",
  "m1_sent",
  "m2_sending",
  "m2_sent",
  "m3_sending",
  "m3_sent",
  "needs_human",
];

function isTerminal(s: EnrollmentState): boolean {
  return TERMINAL_STATES.includes(s);
}

/** invite -> invite_sending, m1|m2|m3 -> their own *_sending state, withdraw
 * -> accept_window_closed (a withdraw has no *_sending state of its own; it
 * is guarded by the outbox row, not the enrollment's own state). */
export const SENDING_STATE_FOR: Readonly<Record<StepId, EnrollmentState>> = {
  invite: "invite_sending",
  m1: "m1_sending",
  m2: "m2_sending",
  m3: "m3_sending",
  withdraw: "accept_window_closed",
};

/** The state a step's own attempt starts FROM — the exact inverse of
 * `SENDING_STATE_FOR` read as "what did this row look like a moment ago",
 * and also what a failed-to-send attempt reverts back TO. */
function preSendStateFor(stepId: StepId): EnrollmentState {
  switch (stepId) {
    case "invite":
      return "planned";
    case "m1":
      return "connected";
    case "m2":
      return "m1_sent";
    case "m3":
      return "m2_sent";
    case "withdraw":
      return "accept_window_closed";
  }
}

export type SequenceEvent =
  | { kind: "write_ahead"; stepId: StepId }
  | { kind: "sent"; stepId: StepId }
  | { kind: "indeterminate"; stepId: StepId }
  | { kind: "definitely_not_sent"; stepId: StepId; disposition: Disposition; errorCode: UnipileErrorCode }
  | { kind: "accepted" }
  | { kind: "accept_window_closed" }
  | { kind: "withdrawn" }
  | { kind: "replied" }
  | { kind: "stop_word" }
  | { kind: "do_not_contact" }
  | { kind: "seat_halted" }
  | { kind: "seat_resumed" }
  | { kind: "grace_expired" }
  | { kind: "rollback" };

export type TransitionResult = {
  to: EnrollmentState;
  terminal: boolean;
  stepReached: string | null;
  attioOutcome: "Active" | "Completed - no reply" | "Never sent" | "Unsubscribed" | "Paused" | null;
  activity:
    | "connection_request_sent"
    | "connection_request_accepted"
    | "connection_request_withdrawn"
    | "message_sent"
    | "every_message_reply_received"
    | null;
  stopReason: SequenceStop | null;
};

function tr(partial: Omit<TransitionResult, "stopReason"> & { stopReason?: SequenceStop | null }): TransitionResult {
  return { stopReason: null, ...partial };
}

/**
 * PRD §5.3's table, row for row, plus the generic dispositions of §5.5/§5.6
 * that were not given their own named row (halt_campaign/halt_seat/defer/
 * retry_once all "nothing was sent, keep this row's place" — see the
 * `definitely_not_sent` branch below). `null` means this event does not
 * apply in this state — the caller writes nothing, which is what makes an
 * accept arriving after a withdrawal (edge case 1's second case) and a
 * duplicate accept both safe no-ops.
 */
export function transition(from: EnrollmentState, event: SequenceEvent): TransitionResult | null {
  switch (event.kind) {
    case "write_ahead": {
      if (from !== preSendStateFor(event.stepId)) return null;
      return tr({ to: SENDING_STATE_FOR[event.stepId], terminal: false, stepReached: null, attioOutcome: null, activity: null });
    }

    case "sent": {
      if (from !== SENDING_STATE_FOR[event.stepId]) return null;
      if (event.stepId === "invite") {
        return tr({
          to: "invite_sent",
          terminal: false,
          stepReached: "invite",
          attioOutcome: "Active",
          activity: "connection_request_sent",
        });
      }
      if (event.stepId === "withdraw") {
        return tr({
          to: "withdrawn",
          terminal: true,
          stepReached: "invite_withdrawn",
          attioOutcome: "Completed - no reply",
          activity: "connection_request_withdrawn",
          stopReason: "sequence:invite_withdrawn",
        });
      }
      const to: EnrollmentState = event.stepId === "m1" ? "m1_sent" : event.stepId === "m2" ? "m2_sent" : "m3_sent";
      return tr({ to, terminal: false, stepReached: event.stepId, attioOutcome: null, activity: "message_sent" });
    }

    case "indeterminate": {
      if (from !== SENDING_STATE_FOR[event.stepId]) return null;
      // The schema declares no m*_indeterminate state (only
      // invite_indeterminate exists), so an indeterminate on m1/m2/m3/
      // withdraw goes to needs_human instead. A schema-forced rule, not a
      // choice (unit spec item 4).
      const to: EnrollmentState = event.stepId === "invite" ? "invite_indeterminate" : "needs_human";
      return tr({ to, terminal: false, stepReached: event.stepId, attioOutcome: null, activity: null });
    }

    case "definitely_not_sent": {
      const { disposition, errorCode, stepId } = event;
      // The one case that skips the write-ahead pipeline entirely: a
      // pre-flight FIRST_DEGREE read on "planned" carries the SAME evidence
      // ("already_connected") as a post-attempt 422 on "invite_sending" —
      // no invitation budget token is consumed on that path either way
      // (PRD §5.3 row 4).
      const preflightAlreadyConnected =
        stepId === "invite" && disposition === "transition" && errorCode === "already_connected" && from === "planned";
      if (from !== SENDING_STATE_FOR[stepId] && !preflightAlreadyConnected) return null;

      if (disposition === "transition") {
        if (errorCode === "already_connected") {
          return tr({
            to: "connected",
            terminal: false,
            stepReached: "already_connected",
            attioOutcome: null,
            activity: null,
            stopReason: "sequence:already_connected",
          });
        }
        // "not_connected" (no_connection_with_recipient): the accept
        // detection was wrong. Revert to invite_sent once (§5.6 rule 6) —
        // a SECOND occurrence is the caller's job to escalate to
        // `terminate`, since this pure function has no attempt counter of
        // its own to know "once" has already happened.
        return tr({
          to: "invite_sent",
          terminal: false,
          stepReached: "invite_pending",
          attioOutcome: null,
          activity: null,
          stopReason: "sequence:invite_pending",
        });
      }

      if (disposition === "terminate_step") {
        // A pending invitation to this target already exists (note 03's
        // telemetry reading). The step ends; the lead is untouched, not
        // terminated (§5.5).
        const to = stepId === "invite" ? "invite_sent" : from;
        return tr({
          to,
          terminal: false,
          stepReached: "invite_pending",
          attioOutcome: null,
          activity: null,
          stopReason: "sequence:invite_pending",
        });
      }

      if (disposition === "terminate") {
        const touched = from !== "planned" && from !== "invite_sending";
        return tr({
          to: "unreachable",
          terminal: true,
          stepReached: errorCode,
          attioOutcome: touched ? "Completed - no reply" : "Never sent",
          activity: null,
          stopReason: "sequence:unreachable",
        });
      }

      // halt_campaign | halt_seat | defer | retry_once: nothing was sent
      // (or nothing may be inferred to have been sent). The step keeps its
      // place — revert to the state that existed before this attempt so a
      // later tick tries again. The send-stage ledger code
      // (send:rejected/send:checkpoint/send:provider_429/outbox:retry_armed)
      // is the CALLER's to record; this function's own stopReason is a
      // SequenceStop only, so it stays null here.
      return tr({ to: preSendStateFor(stepId), terminal: false, stepReached: null, attioOutcome: null, activity: null });
    }

    case "accepted": {
      // Late-accept resumption (accept_window_closed -> connected) is
      // gated by the definition's `lateAcceptResumes` flag, which this
      // pure function does not see — the caller decides whether to emit
      // this event at all for a closed-window row (edge case 1).
      if (from !== "invite_sent" && from !== "accept_window_closed") return null;
      return tr({ to: "connected", terminal: false, stepReached: null, attioOutcome: null, activity: "connection_request_accepted" });
    }

    case "accept_window_closed": {
      if (from !== "invite_sent") return null;
      return tr({ to: "accept_window_closed", terminal: false, stepReached: null, attioOutcome: null, activity: null });
    }

    case "withdrawn": {
      // Alias of sent({stepId:"withdraw"}) for a caller that already knows
      // the withdrawal landed without replaying the write-ahead event kind
      // (e.g. control:resolveAttempt outcome:"sent" on a withdraw row).
      if (from !== "accept_window_closed") return null;
      return tr({
        to: "withdrawn",
        terminal: true,
        stepReached: "invite_withdrawn",
        attioOutcome: "Completed - no reply",
        activity: "connection_request_withdrawn",
        stopReason: "sequence:invite_withdrawn",
      });
    }

    case "replied": {
      // Stop rule 1: resolves a NON-terminal lead only. Rule 3 (reply to a
      // pending invitation) is the same check applied while from is
      // invite_sent/accept_window_closed — both are plain non-terminal
      // states here, so no special case is needed for it.
      if (isTerminal(from)) return null;
      return tr({
        to: "replied",
        terminal: true,
        stepReached: null,
        attioOutcome: null, // D5: outcome stays Active until a human classifies it
        activity: "every_message_reply_received",
        stopReason: "sequence:replied",
      });
    }

    case "stop_word": {
      if (isTerminal(from)) return null;
      return tr({
        to: "unsubscribed",
        terminal: true,
        stepReached: null,
        attioOutcome: "Unsubscribed",
        activity: null,
        stopReason: "sequence:unsubscribed",
      });
    }

    case "do_not_contact": {
      if (isTerminal(from)) return null;
      const touched = from !== "planned" && from !== "invite_sending";
      return tr({
        to: touched ? "unreachable" : "never_sent",
        terminal: true,
        stepReached: null,
        attioOutcome: touched ? "Completed - no reply" : "Never sent",
        activity: null,
        stopReason: "sequence:do_not_contact",
      });
    }

    case "seat_halted": {
      if (!RESUMABLE_STATES.includes(from)) return null; // already terminal, or already halted
      return tr({
        to: "paused_seat_halted",
        terminal: false,
        stepReached: from, // the stash — see the module comment
        attioOutcome: "Paused",
        activity: null,
        stopReason: "sequence:seat_halted",
      });
    }

    case "seat_resumed": {
      // See the halt/resume stash convention: `from` here is the STASHED
      // pre-halt state the caller read back off stepReached, never the
      // literal "paused_seat_halted".
      if (!RESUMABLE_STATES.includes(from)) return null;
      return tr({ to: from, terminal: false, stepReached: null, attioOutcome: "Active", activity: null });
    }

    case "grace_expired": {
      if (from !== "m3_sent") return null;
      return tr({
        to: "completed_no_reply",
        terminal: true,
        stepReached: "m3",
        attioOutcome: "Completed - no reply",
        activity: null,
      });
    }

    case "rollback": {
      if (from !== "planned" && from !== "invite_sending") return null;
      return tr({ to: "never_sent", terminal: true, stepReached: null, attioOutcome: "Never sent", activity: null });
    }

    default: {
      const exhaustive: never = event;
      return exhaustive;
    }
  }
}

// ---------------------------------------------------------------------------
// (5) Due-step computation (PRD §5.4). Counts FORWARD in business days in
// the SEAT's timezone with the time of day preserved; the gate is the
// INTERSECTION of the campaign's window evaluated in the RECIPIENT's zone
// with the seat's 07:00-26:00 sanity range (02:00 the next seat-local morning); an empty intersection over an
// eight-day horizon returns govern:no_window_today. The rng is INJECTED so
// a replay is byte-identical.
// ---------------------------------------------------------------------------

/**
 * Walks the anchor forward `businessDays` seat-local calendar days,
 * counting only days that are both a seat active day AND not a seat
 * holiday, then re-applies the anchor's own local time-of-day (hour,
 * minute, second) on the landing date. Calendar-date arithmetic rather
 * than millisecond arithmetic is what keeps the time of day correct across
 * a DST transition in the seat's zone.
 */
function walkBusinessDaysForward(anchorUtcMs: number, businessDays: number, seat: SeatDescriptor): number {
  const zone = seat.timezone;
  const fields = zonedFields(anchorUtcMs, zone);
  const secondOfMinute = fields.second;

  // Walk SEAT days (2026-10-19): an anchor at 00:30 Dubai Saturday is
  // Friday's seat day, so its time of day is carried as 24:30 on that day and
  // lands at 24:30 of the target seat day, not a calendar day early.
  let dateKey = seatDayKey(anchorUtcMs, zone, seat.sanity);
  const minuteOfDay =
    fields.hour * 60 + fields.minute + (dateKey === localDateKey(anchorUtcMs, zone) ? 0 : 1440);
  let counted = 0;
  while (counted < businessDays) {
    dateKey = addDaysToDateKey(dateKey, 1);
    const isHoliday = seat.holidays.includes(dateKey);
    const weekday = weekdayOfDateKey(dateKey, zone);
    if (!isHoliday && seat.activeDays.includes(weekday)) counted++;
  }

  return instantFromLocal(dateKey, minuteOfDay, zone) + secondOfMinute * 1000;
}

export function dueAt(input: {
  anchorUtcMs: number;
  businessDays: number;
  seat: SeatDescriptor;
  recipientZone: string;
  campaignWindow: CampaignWindow;
  rng: () => number;
  horizonDays?: number;
}): { at: number; jitterMs: number } | { at: null; reason: "govern:no_window_today" } {
  // businessDays === 0 means "the next open slot", not "now": the walk is a
  // no-op and the gate below starts its search from the anchor itself.
  const cursor = walkBusinessDaysForward(input.anchorUtcMs, input.businessDays, input.seat);
  const horizon = input.horizonDays ?? DUE_HORIZON_DAYS;

  let dateKey = seatDayKey(cursor, input.seat.timezone, input.seat.sanity);
  for (let day = 0; day < horizon; day++) {
    const intervals = intersectWindows({
      seatZone: input.seat.timezone,
      seatLocalDate: dateKey,
      seatSanity: input.seat.sanity,
      seatActiveDays: input.seat.activeDays,
      seatHolidays: input.seat.holidays,
      recipientZone: input.recipientZone,
      campaignWindow: input.campaignWindow,
    });
    for (const iv of intervals) {
      if (cursor <= iv.openMs) {
        // Never exactly the open: 0..45 minutes of boundary jitter.
        const jitterMs = uniformInt(input.rng, 0, BOUNDARY_JITTER_MAX_MIN) * 60_000;
        return { at: iv.openMs + jitterMs, jitterMs };
      }
      if (cursor < iv.closeMs) {
        return { at: cursor, jitterMs: 0 }; // already open — time of day preserved, no jitter
      }
      // cursor is at or past this interval's close: try the next interval
      // on the same date, then the next date.
    }
    dateKey = addDaysToDateKey(dateKey, 1);
  }
  return { at: null, reason: "govern:no_window_today" };
}

// ---------------------------------------------------------------------------
// (6) The sendability gate and the pinned-row budget adapters.
// ---------------------------------------------------------------------------

export function sendableNow(input: {
  atMs: number;
  seat: SeatDescriptor;
  recipientZone: string;
  campaignWindow: CampaignWindow;
}): { open: true } | { open: false; reason: "govern:no_window_today" } {
  const dateKey = seatDayKey(input.atMs, input.seat.timezone, input.seat.sanity);
  const intervals = intersectWindows({
    seatZone: input.seat.timezone,
    seatLocalDate: dateKey,
    seatSanity: input.seat.sanity,
    seatActiveDays: input.seat.activeDays,
    seatHolidays: input.seat.holidays,
    recipientZone: input.recipientZone,
    campaignWindow: input.campaignWindow,
  });
  // intersectWindows already sweeps the seat-local date before/after to
  // catch a recipient window crossing the seat's own midnight, so one
  // date's intervals are enough here.
  return isOpenAt(input.atMs, intervals) ? { open: true } : { open: false, reason: "govern:no_window_today" };
}

/** pacing.ActionRow. chargeAt := doc.chargeAt (NEVER doc.reservedAt);
 * completedAt := doc.completedAt ?? null; outcome "dry_run" maps to
 * "failed" with cost 0 so it never counts against the budget
 * (pacing.countsAgainstBudget treats "failed" as never-counting except for
 * a penalty row, and a dry run is never a penalty). */
export function actionRowFromDoc(doc: Doc<"actionEvents">): ActionRow {
  if (doc.outcome === "dry_run") {
    return {
      eventId: doc._id,
      actionType: doc.actionType as ActionType,
      source: doc.source,
      cost: 0,
      outcome: "failed",
      chargeAt: doc.chargeAt,
      completedAt: doc.completedAt ?? null,
    };
  }
  return {
    eventId: doc._id,
    actionType: doc.actionType as ActionType,
    source: doc.source,
    cost: doc.cost,
    outcome: doc.outcome,
    chargeAt: doc.chargeAt,
    completedAt: doc.completedAt ?? null,
  };
}

function minutesFromHHMM(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

/** "HH:MM" startLocal/endLocal -> minutes; days passed through VERBATIM,
 * empty array included. A blank row (missing/empty startLocal or endLocal)
 * is DEFAULT_CAMPAIGN_WINDOW. In practice `campaigns.sendWindow` is always
 * populated by the time this runs (PRD §3.3: blank on the tab is written
 * out explicitly at load, `source: "default"`), so that branch is a
 * defensive fallback, not the common case.
 *
 * `days: []` is NOT a blank row — it is a deliberately, always-closed
 * window (tick.test.ts's "camp-closed" fixture) and must read through as
 * one: `intersectWindows` then correctly finds no active weekday, ever, and
 * `evaluateStopRules`/`sendableNow` report govern:no_window_today for that
 * row without blocking any other row in the same queue (PRD §5.4, review
 * F5). Folding an empty `days` into the default here would silently reopen
 * a campaign someone closed on purpose. */
export function campaignWindowFromDoc(c: Doc<"campaigns">): CampaignWindow {
  const sw = c.sendWindow;
  if (!sw || !sw.startLocal || !sw.endLocal) {
    return DEFAULT_CAMPAIGN_WINDOW;
  }
  return {
    startMinute: minutesFromHHMM(sw.startLocal),
    endMinute: minutesFromHHMM(sw.endLocal),
    days: sw.days,
  };
}

// The all-types day cap (PRD §2.3's numbers table) is a fixed engine
// constant, not a per-seat schema field — `seats.caps` carries only the
// three write types that have their own configured number (invite,
// message, profile_view). Ship 100, hard stop 150 (note 02 §(d),
// re-verified against a non-self-contradictory vendor source).
const TOTAL_DAY_MAX = 100;
const TOTAL_HARD_STOP_DAY = 150;

// invite.weekMax/hardStopWeek are declared optional on the schema
// (`seats.caps`); Luka's accepted ceiling is 80/week, hard stop 90 (PRD
// §2.3), used whenever a seat row leaves them unset.
const DEFAULT_INVITE_WEEK_MAX = 80;
const DEFAULT_INVITE_HARD_STOP_WEEK = 90;

function requireCap(
  caps: Doc<"seats">["caps"],
  key: "invite" | "message" | "profile_view",
): { dayMax: number; hardStopDay: number; weekMax?: number; hardStopWeek?: number } {
  const c = caps[key];
  if (!c) throw new Error(`seatDescriptorFromDoc: seat.caps is missing "${key}"`);
  return c;
}

/** The ONE adapter; plan.ts and tick.ts both call it. caps.invite/message/
 * profile_view from seat.caps with the schema's optional weekMax/
 * hardStopWeek defaulted; sanity := SEAT_SANITY; state := seat.governState;
 * rampStage narrowed to 1..4 (throw on anything else). */
function floorOf(cap: object): number | undefined {
  const v = (cap as { randomisationFloorPct?: unknown }).randomisationFloorPct;
  return typeof v === "number" ? v : undefined;
}

export function seatDescriptorFromDoc(
  seat: Doc<"seats">,
  opts?: { holidays?: readonly string[] },
): SeatDescriptor {
  const rampStage = seat.rampStage;
  if (rampStage !== 1 && rampStage !== 2 && rampStage !== 3 && rampStage !== 4) {
    throw new Error(`seatDescriptorFromDoc: rampStage must be 1..4, got ${String(rampStage)}`);
  }

  const invite = requireCap(seat.caps, "invite");
  const message = requireCap(seat.caps, "message");
  const profileView = requireCap(seat.caps, "profile_view");

  return {
    seatId: seat.seatId,
    timezone: seat.timezone,
    state: seat.governState,
    rampStage,
    caps: {
      invite: {
        dayMax: invite.dayMax,
        hardStopDay: invite.hardStopDay,
        weekMax: invite.weekMax ?? DEFAULT_INVITE_WEEK_MAX,
        hardStopWeek: invite.hardStopWeek ?? DEFAULT_INVITE_HARD_STOP_WEEK,
        // Only a pinned floor rides along; the default 80 adds no key.
        ...(floorOf(invite) !== undefined && floorOf(invite) !== 80 ? { randomisationFloorPct: floorOf(invite) } : {}),
      },
      message: { dayMax: message.dayMax, hardStopDay: message.hardStopDay },
      profile_view: { dayMax: profileView.dayMax, hardStopDay: profileView.hardStopDay },
    },
    totalDayMax: TOTAL_DAY_MAX,
    totalHardStopDay: TOTAL_HARD_STOP_DAY,
    humanReserve: seat.humanReserve,
    activeDays: seat.activeDays,
    holidays: opts?.holidays ?? [],
    sanity: SEAT_SANITY,
  };
}

/** Throws if chargeAt < reservedAt (chargeAt moves FORWARD only). Called by
 * U4's record; exported here so the rule has one home. */
export function budgetTimestampInvariant(doc: Doc<"actionEvents">): void {
  if (doc.chargeAt < doc.reservedAt) {
    throw new Error(
      `budgetTimestampInvariant: chargeAt (${doc.chargeAt}) is before reservedAt (${doc.reservedAt}) for event ${doc._id}`,
    );
  }
}

// ---------------------------------------------------------------------------
// (7) Verify-before-retry and the two-field certainty/disposition rule (PRD
// §5.5 as the reviews rewrote it, round two F3).
// ---------------------------------------------------------------------------

export type VerifyEvidence =
  | {
      kind: "positive";
      source: "invitations_list" | "relations" | "profile_first_degree" | "chat_message" | "human";
      externalId: string | null;
      observedSendAtMs: number | null;
    }
  | { kind: "certainly_not_delivered"; classification: UnipileClassification }
  | { kind: "absent"; attempts: number; spanMs: number };

export type VerifyOutcome =
  | { action: "promote_sent"; externalId: string | null; chargeAtBasis: "provider_timestamp" | "observed"; chargeAt: number | null }
  | { action: "apply_disposition"; disposition: Disposition; delivered: Delivered; reason: string }
  | { action: "needs_human"; reason: "record:maybe_sent" };

export function verifyOutcome(e: VerifyEvidence): VerifyOutcome {
  if (e.kind === "positive") {
    // invitations_list carries Unipile's own parsed_datetime — an actual
    // provider timestamp. Every other positive source (a relation, a
    // first-degree profile read, a chat message, or a human's own report)
    // is an OBSERVATION of the fact, not the provider's own clock.
    const chargeAtBasis = e.source === "invitations_list" ? "provider_timestamp" : "observed";
    return { action: "promote_sent", externalId: e.externalId, chargeAtBasis, chargeAt: e.observedSendAtMs };
  }
  if (e.kind === "certainly_not_delivered") {
    const c = e.classification;
    return { action: "apply_disposition", disposition: c.disposition, delivered: c.delivered, reason: c.reason };
  }
  // "absent" — including three clean absences over thirty minutes — is
  // ALWAYS needs_human. Repeated absence from a cached, pending-only or
  // incompletely paginated read is weak evidence, never grounds for a
  // retry (the review-F3 rewrite: PRD §5.5).
  return { action: "needs_human", reason: "record:maybe_sent" };
}

export type RetryArm = { armed: true; reason: "outbox:retry_armed" } | { armed: false; reason: "outbox:already_claimed" };

/** armed ONLY when state === "released" && disposition === "retry_once" &&
 * retriesUsed === 0 && noRetry === false. Every other state, and every
 * second retry, is outbox:already_claimed. */
export function mayArmRetry(row: Pick<Doc<"outbox">, "state" | "disposition" | "retriesUsed" | "noRetry">): RetryArm {
  if (row.state === "released" && row.disposition === "retry_once" && row.retriesUsed === 0 && row.noRetry === false) {
    return { armed: true, reason: "outbox:retry_armed" };
  }
  return { armed: false, reason: "outbox:already_claimed" };
}

/** state === "sending" && sendingAt !== undefined && now - sendingAt >
 * SENDING_SWEEP_AGE_MS. The crash sweep changes what we believe about the
 * attempt and NEVER frees the seat's lane (invariant I6) — that release is
 * send.record's or the reconciler's job exclusively, never this
 * predicate's. */
export function isMaybeSent(row: Pick<Doc<"outbox">, "state" | "sendingAt">, nowMs: number): boolean {
  return row.state === "sending" && row.sendingAt !== undefined && nowMs - row.sendingAt > SENDING_SWEEP_AGE_MS;
}

// ---------------------------------------------------------------------------
// (8) The nine stop rules, as ONE pure function beginSend calls immediately
// before the fetch and the tick calls at selection time. FAILS CLOSED: an
// unknown or missing input is a stop, never a pass.
// ---------------------------------------------------------------------------

export type StopRuleInput = {
  nowMs: number;
  enrollment: Doc<"enrollments">;
  seat: Doc<"seats">;
  control: { globalPaused: boolean; seatPaused: boolean; dryRun: boolean; mayCause: boolean };
  suppression: {
    hold: null | "sequence:suppression_stale" | "sequence:do_not_contact" | "sequence:unsubscribed" | "sequence:channel_window_open";
  };
  // PRD §6.2's 5-minute per-conversation reply-state budget (review F6,
  // gate condition 1: "beginSend authorised a follow-up on an hour-old
  // reply observation", decisions.md 2026-09-18 18:07). Precomputed by the
  // CALLER, exactly like `suppression.hold` above — this function only
  // cites it, it never re-derives the freshness budget itself. A caller at
  // SELECTION time (tick.ts) always passes `hold: null` here: nothing
  // before a reserve ever refreshes `replyStateAsOf`, so blocking selection
  // on staleness would make the row unreservable forever, identically to
  // the reasoning tick.ts's own comment gives for a merely-stale
  // suppression verdict. Only `beginSend` (send.ts), called AFTER its own
  // inline refresh, passes a real value here.
  replyFreshness: { hold: null | "sequence:reply_state_stale" };
  campaign: { live: boolean; window: CampaignWindow } | null;
  seatDescriptor: SeatDescriptor;
  outbox: Pick<Doc<"outbox">, "state" | "noRetry"> | null;
  stepId: StepId;
};

export type StopRuleResult = { pass: true } | { pass: false; rule: number; reason: SequenceStop | SendStop | GovernStop | SelectStop };

const KNOWN_SUPPRESSION_HOLDS: ReadonlySet<string> = new Set([
  "sequence:suppression_stale",
  "sequence:do_not_contact",
  "sequence:unsubscribed",
  "sequence:channel_window_open",
]);

/**
 * Order and codes, all from the closed lists (rule 13's
 * `sequence:attribution_hold` was added to them by WPU15d). Rules 6 (bounce
 * equivalents), 7 (copy failure) and 9 (quota) act on
 * ERROR CLASSIFICATION and therefore live in `verifyOutcome` above, not
 * here — see the module comment's full nine-rule cross-reference.
 */
export function evaluateStopRules(i: StopRuleInput): StopRuleResult {
  const fail = (rule: number, reason: SequenceStop | SendStop | GovernStop | SelectStop): StopRuleResult => ({
    pass: false,
    rule,
    reason,
  });

  // 1: global or seat control paused, or this call is not permitted to
  // cause an effect right now. Dry run is DELIBERATELY not a check here:
  // PRD §3.4 puts that gate inside `beginSend`, immediately before the
  // fetch, not at candidate selection — this function is called from BOTH
  // places (tick.ts at select time, send.ts's beginSend right before the
  // fetch), so a dry-run check here would fail every candidate closed at
  // selection and a rehearsal day would never produce a decision, an
  // actionEvents row or a run report (review finding "dry run refuses at
  // select time"). `beginSend` still has its own explicit, earlier
  // dry-run branch that runs before it ever calls this function.
  if (i.control.globalPaused || i.control.seatPaused || !i.control.mayCause) {
    return fail(1, "control:paused");
  }

  // 2/3: seat health. Halted is the sticky governor state; locked or
  // disconnected is Unipile's own account-level signal.
  if (i.seat.governState === "halted") return fail(2, "sequence:seat_halted");
  if (i.seat.isLocked || i.seat.unipileStatus === "disconnected") return fail(3, "sequence:seat_disconnected");

  // 4/5: the enrollment already ended. Unsubscribed gets its own, more
  // specific code; every other terminal state (replied included) reports
  // sequence:replied — checking unsubscribed FIRST is what lets the more
  // specific code win, since unsubscribed is itself one of TERMINAL_STATES.
  if (i.enrollment.state === "unsubscribed") return fail(4, "sequence:unsubscribed");
  if (isTerminal(i.enrollment.state) || i.enrollment.state === "replied") return fail(5, "sequence:replied");

  // 6: suppression hold, cited verbatim. An unrecognised value fails
  // closed to the "stale, re-check it" code rather than either crashing or
  // silently passing a value nothing here vouches for.
  if (i.suppression.hold !== null) {
    const reason = KNOWN_SUPPRESSION_HOLDS.has(i.suppression.hold) ? i.suppression.hold : "sequence:suppression_stale";
    return fail(6, reason as SequenceStop);
  }

  // 7: quarantine.
  if (i.enrollment.quarantineState === "quarantined") return fail(7, "sequence:restore_quarantine");

  // 8: an outbox row marked permanently non-retryable.
  if (i.outbox !== null && i.outbox.noRetry) return fail(8, "outbox:already_claimed");

  // 9: campaign missing or not live. Fails closed: no campaign is exactly
  // as refused as a paused one.
  if (i.campaign === null || !i.campaign.live) return fail(9, "sequence:copy_invalid");

  // 10: no resolved LinkedIn identifier to write to. The INVITE is the one
  // exception (2026-10-09): nothing upstream ever stores a provider id, and
  // the order's publicIdentifier (a vanity slug, or the finder's Sales
  // Navigator `ACw…` member id) is not one a classic invite accepts. So the
  // invite resolves it itself: send.ts `run` makes the profile fetch right
  // after beginSend authorises the step and before the invite, and stores
  // the classic `provider_id` it returns (PRD §7.1 "provider_id from the
  // preceding profile fetch"). Every later step needs it already stored.
  if (!i.enrollment.providerId && !(i.stepId === "invite" && i.enrollment.publicIdentifier)) {
    return fail(10, "sequence:no_provider_id");
  }

  // 11: both time windows open right now, for THIS recipient.
  const gate = sendableNow({
    atMs: i.nowMs,
    seat: i.seatDescriptor,
    recipientZone: i.enrollment.recipientTimezone,
    campaignWindow: i.campaign.window,
  });
  if (!gate.open) return fail(11, gate.reason);

  // 12: reply-state freshness on this conversation (PRD §6.2). Cited
  // verbatim from the caller's precomputed verdict — see the field comment
  // on `replyFreshness` above for why selection time always passes null
  // and only `beginSend`'s post-refresh re-check can fail this.
  if (i.replyFreshness.hold !== null) return fail(12, i.replyFreshness.hold);

  // 13: an unresolved attribution hold (PRD §6.7, review F4). An outbound
  // message on this conversation that we could not match to our own send
  // (Luka typing in the LinkedIn app, or our own send whose record has not
  // landed yet) sets `attributionHold`; every step waits until the
  // reconciler classifies it (detect.ts `reattributeHeld`): ours clears the
  // hold, a human's ends the enrollment. Checked at selection and again in
  // beginSend, so a held row is never reserved and never sent.
  if (i.enrollment.attributionHold !== undefined) return fail(13, "sequence:attribution_hold");

  return { pass: true };
}

/**
 * The m-step delays `nextStepFor` reads, from a campaign row's
 * `steps[].delayAfterDays` (2026-10-09 fix). The two files read the number
 * in opposite directions, so it is translated here, once:
 *
 *   - `campaigns.steps[].delayAfterDays` is the wait AFTER that step, last
 *     step 0 (copy_doc.py writes `[invite 0, m1 3, m2 0]` from "Message 2
 *     (+3 days)"; unipile_provider.py documents it as the engine's contract).
 *   - `delayBusinessDays` is the wait BEFORE that step, from its anchor
 *     (`nextStepFor`: m1 from the accept, m2 from m1, m3 from m2).
 *
 * So each m-step takes the PREVIOUS step's `delayAfterDays`: m1 <- invite's,
 * m2 <- m1's, m3 <- m2's. A missing predecessor waits 0. Looked up by
 * stepId, never by array position (orders.ts does not validate the order).
 * Mapping the number straight across (the old code) sent m1 three business
 * days after the accept and m2 in the same minute as m1.
 */
export function messageStepsFromCampaignSteps(
  steps: readonly { stepId: string; delayAfterDays: number }[],
): { id: "m1" | "m2" | "m3"; anchor: "on_accept"; delayBusinessDays: number; body: string }[] {
  const waitAfter = (stepId: string): number => steps.find((s) => s.stepId === stepId)?.delayAfterDays ?? 0;
  const previous = { m1: "invite", m2: "m1", m3: "m2" } as const;
  return steps
    .filter((s): s is { stepId: "m1" | "m2" | "m3"; delayAfterDays: number } => s.stepId === "m1" || s.stepId === "m2" || s.stepId === "m3")
    .map((s) => ({ id: s.stepId, anchor: "on_accept" as const, delayBusinessDays: waitAfter(previous[s.stepId]), body: "" }));
}

// ---------------------------------------------------------------------------
// (9) The withdrawal as an ordinary due step (second pass S33 — there is no
// fifth cron and never will be).
// ---------------------------------------------------------------------------

export function nextStepFor(input: {
  enrollment: Doc<"enrollments">;
  definition: SequenceDefinition;
  nowMs: number;
  seat: SeatDescriptor;
  recipientZone: string;
  campaignWindow: CampaignWindow;
  rng: () => number;
}): { stepId: StepId; dueAt: number } | { stepId: null; reason: SequenceStop | "govern:no_window_today" | null } {
  const { enrollment, definition, nowMs, seat, recipientZone, campaignWindow, rng } = input;

  function delayFor(stepId: "m1" | "m2" | "m3"): number {
    const def = definition.steps.find((s) => s.id === stepId);
    if (!def) throw new Error(`nextStepFor: definition "${definition.id}" has no step "${stepId}"`);
    return def.delayBusinessDays;
  }

  function due(
    anchorUtcMs: number,
    businessDays: number,
    stepId: StepId,
  ): { stepId: StepId; dueAt: number } | { stepId: null; reason: "govern:no_window_today" } {
    const result = dueAt({ anchorUtcMs, businessDays, seat, recipientZone, campaignWindow, rng });
    if (result.at === null) return { stepId: null, reason: result.reason };
    return { stepId, dueAt: result.at };
  }

  // The campaign's LAST message ends the schedule (2026-10-09): every live
  // campaign is [invite, m1, m2], and `delayFor("m3")` used to throw on an
  // m2_sent row, so `send.record` rolled back after m2 had gone out (the row
  // stuck in m2_sending, the seat's lane never cleared). No such step in the
  // definition = nothing left to schedule, exactly like m3_sent below.
  const hasStep = (stepId: "m1" | "m2" | "m3"): boolean => definition.steps.some((s) => s.id === stepId);

  switch (enrollment.state) {
    case "planned":
      return due(enrollment.orderAcceptedAt, 0, "invite");

    case "connected": {
      if (enrollment.acceptDetectedAt === undefined) {
        throw new Error("nextStepFor: a connected enrollment must carry acceptDetectedAt");
      }
      if (!hasStep("m1")) return { stepId: null, reason: null };
      return due(enrollment.acceptDetectedAt, delayFor("m1"), "m1");
    }

    case "m1_sent": {
      if (enrollment.m1SentAt === undefined) {
        throw new Error("nextStepFor: an m1_sent enrollment must carry m1SentAt");
      }
      if (!hasStep("m2")) return { stepId: null, reason: null };
      return due(enrollment.m1SentAt, delayFor("m2"), "m2");
    }

    case "m2_sent": {
      if (enrollment.m2SentAt === undefined) {
        throw new Error("nextStepFor: an m2_sent enrollment must carry m2SentAt");
      }
      if (!hasStep("m3")) return { stepId: null, reason: null };
      return due(enrollment.m2SentAt, delayFor("m3"), "m3");
    }

    case "m3_sent":
      // Nothing left to schedule. Grace-period expiry is a plain date
      // comparison the caller makes against noReplyGraceDays (calendar
      // days), not a due-step computation — there is no window to
      // intersect for "stop waiting for a reply".
      return { stepId: null, reason: null };

    case "accept_window_closed": {
      // The rule that matters (S33): an enrollment here whose
      // withdrawDueAt has passed gets stepId "withdraw" at exactly
      // withdrawDueAt, so by_seat_and_nextDueAt picks it up like any other
      // due step and note 02's "5 to 10 per session, oldest first, charged
      // to the daily action budget" falls out of the queue for free.
      if (enrollment.withdrawDueAt !== undefined) {
        if (nowMs >= enrollment.withdrawDueAt) {
          return { stepId: "withdraw", dueAt: enrollment.withdrawDueAt };
        }
        return { stepId: null, reason: null };
      }
      // review finding "withdrawDueAt is never written by any code path":
      // every existing writer of withdrawDueAt only ECHOES a value this
      // branch already returned — nothing ever computed the FIRST one from
      // `definition.accept.withdrawAfterDays`. Compute it here, the same
      // way `connected`/`m1_sent`/`m2_sent` above compute their own first
      // due date from the definition — business days forward from
      // `inviteSentAt` (the same anchor `accept.windowDays`'s own
      // acceptance countdown uses; `loadSequence`'s withdraw_before_window
      // rule already guarantees withdrawAfterDays >= windowDays). The
      // caller persists the result onto `enrollment.withdrawDueAt`
      // (tick.ts's recovery-scan backfill, send.ts's "sent" transition) —
      // this function only computes it, never writes it, and never
      // recomputes it again once written (due is never re-anchored).
      if (enrollment.inviteSentAt === undefined) {
        throw new Error("nextStepFor: an accept_window_closed enrollment must carry inviteSentAt");
      }
      return due(enrollment.inviteSentAt, definition.accept.withdrawAfterDays, "withdraw");
    }

    default:
      // invite_sending/invite_sent/invite_indeterminate/m1_sending/
      // m2_sending/m3_sending/needs_human/paused_seat_halted/every terminal
      // state — nothing to schedule from here: either the row is mid
      // attempt, still waiting on a milestone with no due arithmetic of its
      // own, or already ended.
      return { stepId: null, reason: null };
  }
}

// ---------------------------------------------------------------------------
// (10) Order-acceptance rules, PURE, consumed later by WPU9's
// convex/orders.ts (which this unit MUST NOT create).
// ---------------------------------------------------------------------------

export type OrderAcceptance =
  | { accept: true }
  | { accept: false; reason: "sequence:order_cancelled" | "sequence:duplicate_profile" }
  | { accept: false; conflict: "immutable_hash" };

/** Tombstone wins first, then a hash mismatch on a reused orderKey
 * (`conflict` — WPU9 turns that into a 409; no ledger code is invented for
 * it here), then the cross-seat duplicate person. */
export function evaluateOrderAcceptance(i: {
  tombstone: { reason: string; at: number } | null;
  personHasNonTerminalEnrollment: boolean;
  existingOrderImmutableHash: string | null;
  incomingOrderImmutableHash: string;
}): OrderAcceptance {
  if (i.tombstone !== null) return { accept: false, reason: "sequence:order_cancelled" };
  if (i.existingOrderImmutableHash !== null && i.existingOrderImmutableHash !== i.incomingOrderImmutableHash) {
    return { accept: false, conflict: "immutable_hash" };
  }
  if (i.personHasNonTerminalEnrollment) return { accept: false, reason: "sequence:duplicate_profile" };
  return { accept: true };
}
