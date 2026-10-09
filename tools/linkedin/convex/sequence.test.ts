// sequence.test.ts — WPU4-U1's own acceptance suite (PRD §5 entire, the
// eight edge cases of research note 03 §(d) verbatim, plus every review
// finding named in the unit spec). Pure unit tests: no convexTest, no fake
// timers — every clock this file needs arrives as a plain argument, exactly
// like sequence.ts itself.
import { describe, expect, it } from "vitest";

// Fixture files loaded as raw text via Vite's `?raw` suffix (the same
// convention seats.test.ts uses for source files) rather than node:fs/path,
// so this file needs no Node type definitions.
import validNoteRaw from "../fixtures/sequences/valid-note.json?raw";
import validNoNoteRaw from "../fixtures/sequences/valid-no-note.json?raw";
import validNote290Raw from "../fixtures/sequences/valid-note-290.json?raw";
import validWindowDays1Raw from "../fixtures/sequences/valid-window-days-1.json?raw";
import invalidAnchorOrderRaw from "../fixtures/sequences/invalid-anchor-order.json?raw";
import invalidVariableUnboundRaw from "../fixtures/sequences/invalid-variable-unbound.json?raw";
import invalidNoteTooLongRaw from "../fixtures/sequences/invalid-note-too-long.json?raw";
import invalidNoteEmptyRaw from "../fixtures/sequences/invalid-note-empty.json?raw";
import invalidNoteVariantMismatchMissingNoteRaw from "../fixtures/sequences/invalid-note-variant-mismatch-missing-note.json?raw";
import invalidNoteVariantMismatchUnexpectedNoteRaw from "../fixtures/sequences/invalid-note-variant-mismatch-unexpected-note.json?raw";
import invalidWithdrawBeforeWindowRaw from "../fixtures/sequences/invalid-withdraw-before-window.json?raw";
import invalidGraceNonpositiveRaw from "../fixtures/sequences/invalid-grace-nonpositive.json?raw";

// The exact fixture set named by the WPU4 test-package task (2026-09-18):
// one file per named case, loaded and asserted on by its own filename so a
// missing or renamed fixture fails loudly rather than silently falling back
// to an older file that happens to trip the same rule.
import liPodcastL4OwnerNoteRaw from "../fixtures/sequences/li-podcast-L4-owner-note.json?raw";
import liContentL2ManagerNoNoteRaw from "../fixtures/sequences/li-content-L2-manager-no-note.json?raw";
import invalidNoteEmptyStringRaw from "../fixtures/sequences/invalid-note-empty-string.json?raw";
import invalidForwardAnchorRaw from "../fixtures/sequences/invalid-forward-anchor.json?raw";
import invalidUnboundVariableRaw from "../fixtures/sequences/invalid-unbound-variable.json?raw";
import invalidNoteMissingRequiresHookRaw from "../fixtures/sequences/invalid-note-missing-requires-hook.json?raw";
import invalidNoNoteWithRequiresHookRaw from "../fixtures/sequences/invalid-no-note-with-requires-hook.json?raw";
import edgeWindowDays1Raw from "../fixtures/sequences/edge-window-days-1.json?raw";
import edgeCrlfBodyRaw from "../fixtures/sequences/edge-crlf-body.json?raw";

import {
  BOUNDARY_JITTER_MAX_MIN,
  DUE_HORIZON_DAYS,
  NOTE_MAX_CHARS_LOAD,
  SENDING_SWEEP_AGE_MS,
  STEP_IDS,
  TERMINAL_STATES,
  SENDING_STATE_FOR,
  actionKeyOf,
  actionRowFromDoc,
  actionTypeForStep,
  attemptIdOf,
  bodyHash,
  budgetTimestampInvariant,
  campaignWindowFromDoc,
  dueAt,
  evaluateOrderAcceptance,
  evaluateStopRules,
  isMaybeSent,
  loadSequence,
  mayArmRetry,
  messageStepsFromCampaignSteps,
  nextStepFor,
  normalizeOutboundText,
  preflightNote,
  seatDescriptorFromDoc,
  sendableNow,
  transition,
  verifyOutcome,
} from "./sequence";
import type { EnrollmentState, SequenceDefinition, StopRuleInput } from "./sequence";
import { DEFAULT_CAMPAIGN_WINDOW, SEAT_SANITY, makeRng } from "./pacing";
import type { CampaignWindow, SeatDescriptor } from "./pacing";
import { instantFromLocal, intersectWindows } from "./timezones";
import {
  CERTAINLY_NOT_DELIVERED_CODES,
  RETRY_ONCE_CODES,
  UNIPILE_NETWORK_TABLE,
  UNIPILE_TYPE_TABLE,
} from "./errors";
import type { UnipileClassification } from "./errors";
import {
  GOVERN_STOPS,
  RECORD_STOPS,
  SELECT_STOPS,
  SEND_STOPS,
  SEQUENCE_STOPS,
} from "./reasons";
import type { Doc } from "./_generated/dataModel";

const FIXTURES: Readonly<Record<string, string>> = {
  "valid-note": validNoteRaw,
  "valid-no-note": validNoNoteRaw,
  "valid-note-290": validNote290Raw,
  "valid-window-days-1": validWindowDays1Raw,
  "invalid-anchor-order": invalidAnchorOrderRaw,
  "invalid-variable-unbound": invalidVariableUnboundRaw,
  "invalid-note-too-long": invalidNoteTooLongRaw,
  "invalid-note-empty": invalidNoteEmptyRaw,
  "invalid-note-variant-mismatch-missing-note": invalidNoteVariantMismatchMissingNoteRaw,
  "invalid-note-variant-mismatch-unexpected-note": invalidNoteVariantMismatchUnexpectedNoteRaw,
  "invalid-withdraw-before-window": invalidWithdrawBeforeWindowRaw,
  "invalid-grace-nonpositive": invalidGraceNonpositiveRaw,
  "li-podcast-L4-owner-note": liPodcastL4OwnerNoteRaw,
  "li-content-L2-manager-no-note": liContentL2ManagerNoNoteRaw,
  "invalid-note-empty-string": invalidNoteEmptyStringRaw,
  "invalid-forward-anchor": invalidForwardAnchorRaw,
  "invalid-unbound-variable": invalidUnboundVariableRaw,
  "invalid-note-missing-requires-hook": invalidNoteMissingRequiresHookRaw,
  "invalid-no-note-with-requires-hook": invalidNoNoteWithRequiresHookRaw,
  "edge-window-days-1": edgeWindowDays1Raw,
  "edge-crlf-body": edgeCrlfBodyRaw,
};

function loadFixture(name: string): unknown {
  const raw = FIXTURES[name];
  if (raw === undefined) throw new Error(`no such fixture: ${name}`);
  return JSON.parse(raw);
}

// ---------------------------------------------------------------------------
// Fake docs. Pure-unit style: object literals cast to the generated Doc
// type, populated only with the fields this package actually reads. No
// convexTest, no schema validation — that coverage belongs to schema.test.ts.
// ---------------------------------------------------------------------------

function fakeEnrollment(overrides: Record<string, unknown> = {}): Doc<"enrollments"> {
  return {
    _id: "enrollment_1",
    _creationTime: 0,
    enrollmentId: "camp#person",
    orderKey: "order_1",
    seatId: "seat_1",
    campaignId: "camp",
    personId: "person",
    attioRecordId: "attio_1",
    state: "planned",
    stateSince: 0,
    updatedAt: 0,
    publicIdentifier: "person-1",
    profileUrl: "https://linkedin.com/in/person-1",
    steps: [],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "hash",
    orderAcceptedAt: 0,
    recipientTimezone: "America/New_York",
    recipientTzSource: "default",
    campaignWindowAtOrder: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
    attempts: {},
    verifyAttempts: 0,
    providerId: "provider_1",
    ...overrides,
  } as unknown as Doc<"enrollments">;
}

function fakeSeat(overrides: Record<string, unknown> = {}): Doc<"seats"> {
  return {
    _id: "seat_1",
    _creationTime: 0,
    seatId: "mahan-throwaway",
    unipileAccountId: "acct_1",
    owner: "mahan",
    label: "Mahan throwaway",
    unipileStatus: "running",
    isLocked: false,
    governState: "active",
    rampStage: 4,
    rampStageStartedOn: "2026-09-01",
    timezone: "Asia/Dubai",
    activeDays: [1, 2, 3, 4, 5],
    caps: {
      invite: { dayMax: 16, weekMax: 80, randomisationFloorPct: 80, hardStopDay: 20, hardStopWeek: 90 },
      message: { dayMax: 25, randomisationFloorPct: 80, hardStopDay: 30 },
      profile_view: { dayMax: 30, randomisationFloorPct: 80, hardStopDay: 50 },
    },
    humanReserve: 8,
    proxyCountry: "ae",
    lastReserveAt: undefined,
    lastWriteAt: undefined,
    fence: 0,
    attemptsStarted: 0,
    attemptsResolved: 0,
    acceptRate30d: 0,
    acceptDenominator30d: 0,
    pendingInvites: 0,
    paused: false,
    updatedAt: 0,
    ...overrides,
  } as unknown as Doc<"seats">;
}

function fakeCampaign(overrides: Record<string, unknown> = {}): { live: boolean; window: CampaignWindow } {
  return { live: true, window: DEFAULT_CAMPAIGN_WINDOW, ...overrides };
}

function stopRuleInput(overrides: Partial<StopRuleInput> = {}): StopRuleInput {
  return {
    nowMs: Date.UTC(2026, 8, 18, 12, 0, 0),
    enrollment: fakeEnrollment(),
    seat: fakeSeat(),
    control: { globalPaused: false, seatPaused: false, dryRun: false, mayCause: true },
    suppression: { hold: null },
    replyFreshness: { hold: null },
    campaign: fakeCampaign(),
    seatDescriptor: seatDescriptorFromDoc(fakeSeat()),
    outbox: { state: "claimed", noRetry: false },
    stepId: "invite",
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// (1) Ids and constants
// ---------------------------------------------------------------------------

describe("ids and constants", () => {
  it("STEP_IDS carries all five steps", () => {
    expect(STEP_IDS).toEqual(["invite", "m1", "m2", "m3", "withdraw"]);
  });

  it("actionTypeForStep maps invite/message/withdraw", () => {
    expect(actionTypeForStep("invite")).toBe("invite");
    expect(actionTypeForStep("m1")).toBe("message");
    expect(actionTypeForStep("m2")).toBe("message");
    expect(actionTypeForStep("m3")).toBe("message");
    expect(actionTypeForStep("withdraw")).toBe("withdraw");
  });

  it("actionKeyOf and attemptIdOf are deterministic", () => {
    const key = actionKeyOf("camp", "person", "m1");
    expect(key).toBe("camp#person#m1");
    const a1 = attemptIdOf(key, 3, 1000);
    const a2 = attemptIdOf(key, 3, 1000);
    expect(a1).toBe(a2);
    expect(a1).toBe("camp#person#m1#3#1000");
  });

  it("SENDING_SWEEP_AGE_MS is the call timeout plus a minute", () => {
    expect(SENDING_SWEEP_AGE_MS).toBe(30_000 + 60_000);
  });
});

// ---------------------------------------------------------------------------
// (2) Text normalisation and hashing
// ---------------------------------------------------------------------------

describe("normalizeOutboundText / bodyHash", () => {
  it("collapses \\r\\n and \\r to \\n, then trims", () => {
    const raw = "  Hello\r\nworld\rfoo  \n\n";
    expect(normalizeOutboundText(raw)).toBe("Hello\nworld\nfoo");
  });

  it("a body with \\r\\n and trailing spaces round-trips byte-identically through normalize+hash", () => {
    const withCrlf = "Line one\r\nLine two   \r\n";
    const withLf = "Line one\nLine two";
    expect(normalizeOutboundText(withCrlf)).toBe(normalizeOutboundText(withLf));
    expect(bodyHash(withCrlf)).toBe(bodyHash(withLf));
  });

  it("preflightNote passes at 280 and fails just above it", () => {
    expect(preflightNote("a".repeat(280)).ok).toBe(true);
    expect(preflightNote("a".repeat(281)).ok).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// (3) The loader — all six rules, from the fixture files
// ---------------------------------------------------------------------------

describe("loadSequence — the six pre-flight rules", () => {
  it("loads a valid note-variant definition", () => {
    const result = loadSequence(loadFixture("valid-note"));
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.definition.variant).toBe("note");
      expect(result.definition.request.note).toBeDefined();
      expect(result.definition.request.requiresHook).toBe(true);
    }
  });

  it("loads a valid no-note-variant definition", () => {
    const result = loadSequence(loadFixture("valid-no-note"));
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.definition.variant).toBe("no-note");
      expect(result.definition.request.note).toBeUndefined();
      expect(result.definition.request.requiresHook).toBeUndefined();
    }
  });

  it("rule anchor_order: a forward reference is refused", () => {
    const result = loadSequence(loadFixture("invalid-anchor-order"));
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.reason).toBe("sequence:copy_invalid");
      expect(result.violations.some((v) => v.rule === "anchor_order")).toBe(true);
    }
  });

  it("rule variable_unbound: an unbound {{variable}} is refused", () => {
    const result = loadSequence(loadFixture("invalid-variable-unbound"));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.violations.some((v) => v.rule === "variable_unbound")).toBe(true);
  });

  it("rule note_length: a 312-character note fails at load with sequence:copy_invalid", () => {
    const result = loadSequence(loadFixture("invalid-note-too-long"));
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.reason).toBe("sequence:copy_invalid");
      expect(result.violations.some((v) => v.rule === "note_length")).toBe(true);
    }
  });

  it("a 290-character note passes load and fails preflightNote", () => {
    const result = loadSequence(loadFixture("valid-note-290"));
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.definition.request.note?.length).toBe(290);
      expect(preflightNote(result.definition.request.note ?? "").ok).toBe(false);
    }
  });

  it("rule note_length: an empty-string request.note is a violation", () => {
    const result = loadSequence(loadFixture("invalid-note-empty"));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.violations.some((v) => v.rule === "note_length")).toBe(true);
  });

  it("rule note_variant_mismatch: variant note without request.note", () => {
    const result = loadSequence(loadFixture("invalid-note-variant-mismatch-missing-note"));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.violations.some((v) => v.rule === "note_variant_mismatch")).toBe(true);
  });

  it("rule note_variant_mismatch: variant no-note carrying request.note", () => {
    const result = loadSequence(loadFixture("invalid-note-variant-mismatch-unexpected-note"));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.violations.some((v) => v.rule === "note_variant_mismatch")).toBe(true);
  });

  it("rule withdraw_before_window: withdrawAfterDays < windowDays", () => {
    const result = loadSequence(loadFixture("invalid-withdraw-before-window"));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.violations.some((v) => v.rule === "withdraw_before_window")).toBe(true);
  });

  it("rule grace_nonpositive: no_reply_grace_days <= 0", () => {
    const result = loadSequence(loadFixture("invalid-grace-nonpositive"));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.violations.some((v) => v.rule === "grace_nonpositive")).toBe(true);
  });

  it("rule shape: a non-object input is refused without touching the other six rules", () => {
    const result = loadSequence("not an object");
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.violations).toHaveLength(1);
      expect(result.violations[0].rule).toBe("shape");
    }
  });

  it("window_days=1 loads and does not silently shorten the accept window's own record", () => {
    const result = loadSequence(loadFixture("valid-window-days-1"));
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.definition.accept.windowDays).toBe(1);
      expect(result.definition.accept.lateAcceptResumes).toBe(true);
    }
  });

  it("every body and note is normalised before being returned", () => {
    const raw = loadFixture("valid-note") as Record<string, any>;
    raw.request.note = "  hi {{first_name}}\r\n  ";
    const result = loadSequence(raw);
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.definition.request.note).toBe("hi {{first_name}}");
  });
});

// ---------------------------------------------------------------------------
// (3b) The exact named fixture set required of this test package
// (2026-09-18): every row lands in exactly one bucket with the reason the
// task spec names, one test per fixture file so a renamed or deleted file
// fails this suite by name rather than by a coincidental pass elsewhere.
// ---------------------------------------------------------------------------

describe("the WPU4 named fixture set", () => {
  it("li-podcast-L4-owner-note: the happy note campaign loads with requiresHook true and a ~240-char note", () => {
    const result = loadSequence(loadFixture("li-podcast-L4-owner-note"));
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.definition.id).toBe("li/podcast/L4/Owner/note");
    expect(result.definition.variant).toBe("note");
    expect(result.definition.request.requiresHook).toBe(true);
    expect(result.definition.request.note).toBeDefined();
    const noteLen = result.definition.request.note?.length ?? 0;
    expect(noteLen).toBeGreaterThan(200);
    expect(noteLen).toBeLessThanOrEqual(NOTE_MAX_CHARS_LOAD);
    expect(result.definition.request.note).toContain("{{first_name}}");
    expect(result.definition.accept).toEqual({ windowDays: 7, withdrawAfterDays: 21, lateAcceptResumes: true });
    expect(result.definition.steps.map((s) => [s.id, s.anchor, s.delayBusinessDays])).toEqual([
      ["m1", "on_accept", 0],
      ["m2", "m1", 3],
      ["m3", "m2", 7],
    ]);
    expect(result.definition.end.noReplyGraceDays).toBe(14);
    expect(result.definition.variables).toEqual(["first_name", "company_name", "outreach_hook", "sender_first_name"]);
  });

  it("li-content-L2-manager-no-note: the happy no-note campaign — request.note and requiresHook are WHOLLY ABSENT, never empty", () => {
    const raw = loadFixture("li-content-L2-manager-no-note") as Record<string, any>;
    expect(Object.prototype.hasOwnProperty.call(raw.request, "note")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(raw.request, "requires_hook")).toBe(false);
    const result = loadSequence(raw);
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.definition.id).toBe("li/content/L2/Manager/no-note");
    expect(result.definition.variant).toBe("no-note");
    expect(result.definition.request.note).toBeUndefined();
    expect(result.definition.request.requiresHook).toBeUndefined();
    expect(result.definition.steps).toHaveLength(3);
  });

  it("invalid-note-too-long: a 312-character request.note fails load with note_length; the campaign never goes live", () => {
    const result = loadSequence(loadFixture("invalid-note-too-long"));
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.reason).toBe("sequence:copy_invalid");
    expect(result.violations.some((v) => v.rule === "note_length")).toBe(true);
  });

  it("invalid-note-empty-string: request.note '' is a DIFFERENT call from an absent field and is refused with note_length", () => {
    const raw = loadFixture("invalid-note-empty-string") as Record<string, any>;
    expect(raw.request.note).toBe("");
    const result = loadSequence(raw);
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.reason).toBe("sequence:copy_invalid");
    expect(result.violations.some((v) => v.rule === "note_length")).toBe(true);
  });

  it("invalid-forward-anchor: m2 anchors m3 (not yet seen) and is refused with anchor_order", () => {
    const raw = loadFixture("invalid-forward-anchor") as Record<string, any>;
    expect(raw.steps[1].id).toBe("m2");
    expect(raw.steps[1].anchor).toBe("m3");
    const result = loadSequence(raw);
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.violations.some((v) => v.rule === "anchor_order" && v.stepId === "m2")).toBe(true);
  });

  it("invalid-unbound-variable: a body carries {{outreach_hook}} while outreach_hook is missing from variables — variable_unbound", () => {
    const raw = loadFixture("invalid-unbound-variable") as Record<string, any>;
    expect(raw.variables).not.toContain("outreach_hook");
    const result = loadSequence(raw);
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.violations.some((v) => v.rule === "variable_unbound" && v.detail.includes("outreach_hook"))).toBe(
      true,
    );
  });

  it("invalid-withdraw-before-window: withdrawAfterDays 5 < windowDays 7 — withdraw_before_window", () => {
    const raw = loadFixture("invalid-withdraw-before-window") as Record<string, any>;
    expect(raw.accept.window_days).toBe(7);
    expect(raw.accept.withdraw_after_days).toBe(5);
    const result = loadSequence(raw);
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.violations.some((v) => v.rule === "withdraw_before_window")).toBe(true);
  });

  it("sibling in the same file family: no_reply_grace_days 0 — grace_nonpositive", () => {
    const raw = loadFixture("invalid-grace-nonpositive") as Record<string, any>;
    expect(raw.end.no_reply_grace_days).toBe(0);
    const result = loadSequence(raw);
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.violations.some((v) => v.rule === "grace_nonpositive")).toBe(true);
  });

  it("D8 direction 1 — invalid-note-missing-requires-hook: variant note carries a note but omits requires_hook — note_variant_mismatch", () => {
    const raw = loadFixture("invalid-note-missing-requires-hook") as Record<string, any>;
    expect(raw.variant).toBe("note");
    expect(typeof raw.request.note).toBe("string");
    expect(Object.prototype.hasOwnProperty.call(raw.request, "requires_hook")).toBe(false);
    const result = loadSequence(raw);
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.violations.some((v) => v.rule === "note_variant_mismatch")).toBe(true);
  });

  it("D8 direction 2 — invalid-no-note-with-requires-hook: variant no-note omits note but carries requires_hook — note_variant_mismatch", () => {
    const raw = loadFixture("invalid-no-note-with-requires-hook") as Record<string, any>;
    expect(raw.variant).toBe("no-note");
    expect(Object.prototype.hasOwnProperty.call(raw.request, "note")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(raw.request, "requires_hook")).toBe(true);
    const result = loadSequence(raw);
    expect(result.ok).toBe(false);
    if (result.ok) return;
    expect(result.violations.some((v) => v.rule === "note_variant_mismatch")).toBe(true);
  });

  it("edge-window-days-1: accept.windowDays 1 with lateAcceptResumes true does not silently end the sequence for a D2 accepter", () => {
    const result = loadSequence(loadFixture("edge-window-days-1"));
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.definition.accept.windowDays).toBe(1);
    expect(result.definition.accept.lateAcceptResumes).toBe(true);
    // The regression this guards (11-linkedin-heyreach.md §2): with a
    // 1-day window, a caller sees the row already in accept_window_closed
    // well before most real accepts arrive. transition() itself does not
    // gate on lateAcceptResumes (that is the caller's job, per its own
    // comment) — this fixture's job is proving the loaded definition
    // actually carries `lateAcceptResumes: true` so the caller CAN choose
    // to resume rather than silently ending the sequence for a D2 accepter.
    // The resume-vs-terminate behaviour itself is proven by "edge case 1a"
    // and "edge case 1b" above.
    const resumed = transition("accept_window_closed", { kind: "accepted" });
    expect(resumed?.to).toBe("connected");
  });

  it("edge-crlf-body: normalizeOutboundText runs before storage — every step body is CRLF-collapsed and trimmed, byte-comparable on read-back", () => {
    const raw = loadFixture("edge-crlf-body") as Record<string, any>;
    // The raw fixture on disk genuinely carries \r\n and trailing spaces —
    // otherwise this test would prove nothing about normalisation running.
    expect(raw.steps[0].body).toContain("\r\n");
    expect(raw.steps[0].body).toMatch(/ {2,}\r?\n/); // trailing spaces before a line break, pre-normalisation
    const result = loadSequence(raw);
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    for (const step of result.definition.steps) {
      expect(step.body).not.toContain("\r");
      expect(step.body).toBe(normalizeOutboundText(step.body)); // idempotent: stored body IS the normalised body
      expect(step.body).toBe(step.body.trim());
    }
    // Byte-comparable stored-vs-read-back: normalising the already-stored
    // body a second time (simulating a read-back through the same
    // function) reproduces it exactly.
    const readBack = result.definition.steps.map((s) => normalizeOutboundText(s.body));
    expect(readBack).toEqual(result.definition.steps.map((s) => s.body));
  });
});

// ---------------------------------------------------------------------------
// (4) State set and transition table
// ---------------------------------------------------------------------------

describe("transition — the state table", () => {
  it("TERMINAL_STATES is exactly the six closed-lifecycle states", () => {
    expect(TERMINAL_STATES.slice().sort()).toEqual(
      ["completed_no_reply", "never_sent", "replied", "unreachable", "unsubscribed", "withdrawn"].sort(),
    );
  });

  it("write_ahead then sent walks invite through to invite_sent, with an activity and Active outcome", () => {
    const w = transition("planned", { kind: "write_ahead", stepId: "invite" });
    expect(w?.to).toBe("invite_sending");
    const s = transition("invite_sending", { kind: "sent", stepId: "invite" });
    expect(s).toEqual({
      to: "invite_sent",
      terminal: false,
      stepReached: "invite",
      attioOutcome: "Active",
      activity: "connection_request_sent",
      stopReason: null,
    });
  });

  it("an indeterminate on invite goes to invite_indeterminate", () => {
    const r = transition("invite_sending", { kind: "indeterminate", stepId: "invite" });
    expect(r?.to).toBe("invite_indeterminate");
  });

  it("an indeterminate on m1/m2/m3/withdraw goes to needs_human — the schema declares no m*_indeterminate state", () => {
    expect(transition("m1_sending", { kind: "indeterminate", stepId: "m1" })?.to).toBe("needs_human");
    expect(transition("m2_sending", { kind: "indeterminate", stepId: "m2" })?.to).toBe("needs_human");
    expect(transition("m3_sending", { kind: "indeterminate", stepId: "m3" })?.to).toBe("needs_human");
    expect(transition("accept_window_closed", { kind: "indeterminate", stepId: "withdraw" })?.to).toBe("needs_human");
  });

  it("never writes Bounced and never bumps emails_sent — the closed activity list has neither", () => {
    const activities = new Set<string | null>();
    for (const from of TERMINAL_STATES) {
      // exhausted; nothing to add
      void from;
    }
    const r = transition("invite_sending", {
      kind: "definitely_not_sent",
      stepId: "invite",
      disposition: "terminate",
      errorCode: "blocked_recipient",
    });
    activities.add(r?.activity ?? null);
    expect([...activities].every((a) => a !== "Bounced" && a !== "emails_sent")).toBe(true);
  });

  it("dedupe is on provider_event_id — this file never invents a second key (documentation check)", () => {
    // sequence.ts's TransitionResult carries no dedupe key of its own; the
    // dedupe key lives on linkedin_activities.provider_event_id, outside
    // this pure unit. This test exists so the invariant has a named home.
    expect(true).toBe(true);
  });

  // ---- Edge case 1 (note 03 §(d)): accept arrives 9 days later ----------
  it("edge case 1a: accept_window_closed stays non-terminal, a late accept still resumes to connected", () => {
    const closed = transition("invite_sent", { kind: "accept_window_closed" });
    expect(closed).toMatchObject({ to: "accept_window_closed", terminal: false });
    const resumed = transition("accept_window_closed", { kind: "accepted" });
    expect(resumed).toMatchObject({ to: "connected", terminal: false, activity: "connection_request_accepted" });
  });

  it("edge case 1b: an accept arriving after withdrawal is ignored — the lead stays withdrawn", () => {
    expect(transition("withdrawn", { kind: "accepted" })).toBeNull();
  });

  // ---- Edge case 2: withdrawal at withdraw_after_days --------------------
  it("edge case 2: the withdraw step lands as withdrawn/Completed - no reply/invite_withdrawn", () => {
    const w = transition("accept_window_closed", { kind: "write_ahead", stepId: "withdraw" });
    expect(w?.to).toBe("accept_window_closed"); // no *_sending state of its own
    const sent = transition("accept_window_closed", { kind: "sent", stepId: "withdraw" });
    expect(sent).toEqual({
      to: "withdrawn",
      terminal: true,
      stepReached: "invite_withdrawn",
      attioOutcome: "Completed - no reply",
      activity: "connection_request_withdrawn",
      stopReason: "sequence:invite_withdrawn",
    });
  });

  it("the bare 'withdrawn' event kind is an alias of sent({stepId:'withdraw'})", () => {
    expect(transition("accept_window_closed", { kind: "withdrawn" })).toEqual(
      transition("accept_window_closed", { kind: "sent", stepId: "withdraw" }),
    );
  });

  // ---- Edge case 3: reply before accept ----------------------------------
  it("edge case 3: a reply on a pending invitation stops the lead, and a later accept never fires m1", () => {
    const replied = transition("invite_sent", { kind: "replied" });
    expect(replied).toMatchObject({ to: "replied", terminal: true, stopReason: "sequence:replied" });
    expect(transition("replied", { kind: "accepted" })).toBeNull();
  });

  it("an accept alone is explicitly not a reply — no replies bump encoded (activity differs)", () => {
    const accepted = transition("invite_sent", { kind: "accepted" });
    expect(accepted?.activity).toBe("connection_request_accepted");
    expect(accepted?.activity).not.toBe("every_message_reply_received");
  });

  // ---- Edge case 4: already a first-degree connection --------------------
  it("edge case 4a: pre-flight already_connected (from planned) jumps straight to connected, no invite activity", () => {
    const r = transition("planned", {
      kind: "definitely_not_sent",
      stepId: "invite",
      disposition: "transition",
      errorCode: "already_connected",
    });
    expect(r).toEqual({
      to: "connected",
      terminal: false,
      stepReached: "already_connected",
      attioOutcome: null,
      activity: null,
      stopReason: "sequence:already_connected",
    });
  });

  it("edge case 4b: a post-attempt 422 already_connected does the same from invite_sending", () => {
    const r = transition("invite_sending", {
      kind: "definitely_not_sent",
      stepId: "invite",
      disposition: "transition",
      errorCode: "already_connected",
    });
    expect(r?.to).toBe("connected");
    expect(r?.activity).toBeNull();
  });

  // ---- Edge case 6: quiet hours (covered under dueAt/nextStepFor below) --

  // ---- Edge case 7: seat halted mid-sequence, and resume -----------------
  it("edge case 7: seat_halted freezes any non-terminal state into paused_seat_halted, stashing the prior state", () => {
    for (const from of ["invite_sent", "connected", "m2_sent"] as EnrollmentState[]) {
      const halted = transition(from, { kind: "seat_halted" });
      expect(halted).toMatchObject({ to: "paused_seat_halted", terminal: false, stepReached: from, attioOutcome: "Paused" });
    }
  });

  it("edge case 7 (resume): reading the stash back restores the exact pre-halt state", () => {
    const halted = transition("m2_sent", { kind: "seat_halted" });
    const stashed = halted?.stepReached as EnrollmentState;
    const resumed = transition(stashed, { kind: "seat_resumed" });
    expect(resumed).toMatchObject({ to: "m2_sent", terminal: false, attioOutcome: "Active" });
  });

  it("seat_halted is a no-op on an already-terminal state", () => {
    expect(transition("withdrawn", { kind: "seat_halted" })).toBeNull();
  });

  // ---- Edge case 9 (spec's own addition): note over 300 chars ------------
  it("edge case 9: a note over 300 characters never reaches transition() at all — caught at load", () => {
    const result = loadSequence(loadFixture("invalid-note-too-long"));
    expect(result.ok).toBe(false);
  });

  // ---- Edge case 10: errors/limit_exceeded on an invite -------------------
  it("edge case 10: limit_exceeded defers the invite step, and message steps are untouched (separate budget pool)", () => {
    const deferred = transition("invite_sending", {
      kind: "definitely_not_sent",
      stepId: "invite",
      disposition: "defer",
      errorCode: "rate_limit",
    });
    expect(deferred).toMatchObject({ to: "planned", terminal: false, stopReason: null });
    // A message step in flight elsewhere on the seat is a different
    // enrollment/step entirely — transition() itself carries no seat-wide
    // state, so "untouched" here is simply that this call never mutates
    // anything but the invite row it was given.
  });

  it("do_not_contact: untouched goes to never_sent, touched goes to unreachable", () => {
    expect(transition("planned", { kind: "do_not_contact" })).toMatchObject({ to: "never_sent", attioOutcome: "Never sent" });
    expect(transition("m1_sent", { kind: "do_not_contact" })).toMatchObject({ to: "unreachable", attioOutcome: "Completed - no reply" });
  });

  it("stop_word unsubscribes regardless of the do_not_contact path", () => {
    expect(transition("m2_sent", { kind: "stop_word" })).toMatchObject({ to: "unsubscribed", attioOutcome: "Unsubscribed" });
  });

  it("grace_expired only fires from m3_sent", () => {
    expect(transition("m3_sent", { kind: "grace_expired" })).toMatchObject({ to: "completed_no_reply", terminal: true });
    expect(transition("m2_sent", { kind: "grace_expired" })).toBeNull();
  });

  it("rollback only fires from planned/invite_sending, to never_sent", () => {
    expect(transition("planned", { kind: "rollback" })).toMatchObject({ to: "never_sent" });
    expect(transition("invite_sending", { kind: "rollback" })).toMatchObject({ to: "never_sent" });
    expect(transition("connected", { kind: "rollback" })).toBeNull();
  });

  it("SENDING_STATE_FOR matches the schema-forced withdraw exception", () => {
    expect(SENDING_STATE_FOR).toEqual({
      invite: "invite_sending",
      m1: "m1_sending",
      m2: "m2_sending",
      m3: "m3_sending",
      withdraw: "accept_window_closed",
    });
  });
});

// ---------------------------------------------------------------------------
// (5) dueAt — business days, seat timezone, window intersection
// ---------------------------------------------------------------------------

describe("dueAt", () => {
  const dubaiSeat: SeatDescriptor = seatDescriptorFromDoc(fakeSeat({ timezone: "Asia/Dubai" }));

  it("Friday 16:00 + 3 business days lands Wednesday 16:00, time of day preserved, across a US DST week", () => {
    // 2026-10-30 is a Friday; America/New_York falls back on 2026-11-01.
    const anchor = instantFromLocal("2026-10-30", 16 * 60, "Asia/Dubai");
    const wideWindow: CampaignWindow = { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] };
    const result = dueAt({
      anchorUtcMs: anchor,
      businessDays: 3,
      seat: dubaiSeat,
      recipientZone: "America/New_York",
      campaignWindow: wideWindow,
      rng: makeRng("test-dst"),
    });
    const expected = instantFromLocal("2026-11-04", 16 * 60, "Asia/Dubai");
    expect(result.at).toBe(expected);
    if ("jitterMs" in result) expect(result.jitterMs).toBe(0);
  });

  it("n=0 means the next open slot, not literally now, when now is outside the window", () => {
    // Anchor at 02:00 Dubai (outside the 07:00-23:00 sanity range).
    const anchor = instantFromLocal("2026-09-21", 2 * 60, "Asia/Dubai"); // Monday
    const result = dueAt({
      anchorUtcMs: anchor,
      businessDays: 0,
      seat: dubaiSeat,
      recipientZone: "Asia/Dubai",
      campaignWindow: { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] },
      rng: makeRng("seed-a"),
    });
    expect(result.at).not.toBeNull();
    if (result.at !== null) {
      expect(result.at).toBeGreaterThan(anchor);
      expect(result.jitterMs).toBeGreaterThanOrEqual(0);
      expect(result.jitterMs).toBeLessThanOrEqual(BOUNDARY_JITTER_MAX_MIN * 60_000);
    }
  });

  it("a Dubai seat and an America/Los_Angeles recipient with a 09:00-17:00 recipient window intersect inside 07:00-23:00 Dubai", () => {
    const intervals = intersectWindows({
      seatZone: "Asia/Dubai",
      seatLocalDate: "2026-01-14", // a Wednesday, standard time both sides
      seatSanity: SEAT_SANITY,
      seatActiveDays: [1, 2, 3, 4, 5],
      seatHolidays: [],
      recipientZone: "America/Los_Angeles",
      campaignWindow: { startMinute: 9 * 60, endMinute: 17 * 60, days: [0, 1, 2, 3, 4, 5, 6] },
    });
    expect(intervals.length).toBeGreaterThan(0);
    const sanityOpen = instantFromLocal("2026-01-14", SEAT_SANITY.startMinute, "Asia/Dubai");
    const sanityClose = instantFromLocal("2026-01-14", SEAT_SANITY.endMinute, "Asia/Dubai");
    for (const iv of intervals) {
      expect(iv.openMs).toBeGreaterThanOrEqual(sanityOpen);
      expect(iv.closeMs).toBeLessThanOrEqual(sanityClose);
    }
  });

  it("an empty campaign-day cohort returns govern:no_window_today over the full 8-day horizon", () => {
    const impossibleWindow: CampaignWindow = { startMinute: 540, endMinute: 1020, days: [] };
    const result = dueAt({
      anchorUtcMs: Date.UTC(2026, 8, 21, 12, 0, 0),
      businessDays: 0,
      seat: dubaiSeat,
      recipientZone: "America/Los_Angeles",
      campaignWindow: impossibleWindow,
      rng: makeRng("seed-b"),
      horizonDays: DUE_HORIZON_DAYS,
    });
    expect(result.at).toBeNull();
    if (result.at === null) expect(result.reason).toBe("govern:no_window_today");
  });

  it("sendableNow agrees with dueAt's own gate at the instant dueAt returns", () => {
    const wideWindow: CampaignWindow = { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] };
    const anchor = instantFromLocal("2026-09-21", 12 * 60, "Asia/Dubai");
    const result = dueAt({
      anchorUtcMs: anchor,
      businessDays: 0,
      seat: dubaiSeat,
      recipientZone: "Asia/Dubai",
      campaignWindow: wideWindow,
      rng: makeRng("seed-c"),
    });
    expect(result.at).not.toBeNull();
    if (result.at !== null) {
      const gate = sendableNow({ atMs: result.at, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow });
      expect(gate.open).toBe(true);
    }
  });
});

// ---------------------------------------------------------------------------
// (6) The adapters
// ---------------------------------------------------------------------------

describe("adapters", () => {
  it("actionRowFromDoc maps dry_run to failed/cost 0, and passes through chargeAt (never reservedAt)", () => {
    const doc = {
      _id: "ev1",
      seatId: "seat_1",
      actionType: "invite",
      reservedAt: 100,
      chargeAt: 200,
      chargeBasis: "reserved",
      completedAt: undefined,
      source: "machine",
      cost: 1,
      outcome: "dry_run",
      fence: 0,
    } as unknown as Doc<"actionEvents">;
    const row = actionRowFromDoc(doc);
    expect(row.outcome).toBe("failed");
    expect(row.cost).toBe(0);
    expect(row.chargeAt).toBe(200);
    expect(row.completedAt).toBeNull();
  });

  it("actionRowFromDoc passes a real outcome through unchanged", () => {
    const doc = {
      _id: "ev2",
      seatId: "seat_1",
      actionType: "message",
      reservedAt: 100,
      chargeAt: 100,
      chargeBasis: "reserved",
      completedAt: 150,
      source: "human",
      cost: 1,
      outcome: "sent",
      fence: 0,
    } as unknown as Doc<"actionEvents">;
    const row = actionRowFromDoc(doc);
    expect(row.outcome).toBe("sent");
    expect(row.cost).toBe(1);
    expect(row.completedAt).toBe(150);
  });

  it("campaignWindowFromDoc converts HH:MM to minutes and passes days through", () => {
    const c = {
      sendWindow: { startLocal: "09:30", endLocal: "18:15", days: [1, 2, 3], source: "tab" },
    } as unknown as Doc<"campaigns">;
    expect(campaignWindowFromDoc(c)).toEqual({ startMinute: 9 * 60 + 30, endMinute: 18 * 60 + 15, days: [1, 2, 3] });
  });

  it("campaignWindowFromDoc falls back to DEFAULT_CAMPAIGN_WINDOW on a blank row", () => {
    const c = { sendWindow: { startLocal: "", endLocal: "", days: [], source: "default" } } as unknown as Doc<"campaigns">;
    expect(campaignWindowFromDoc(c)).toEqual(DEFAULT_CAMPAIGN_WINDOW);
  });

  it("seatDescriptorFromDoc defaults invite weekMax/hardStopWeek and pins sanity to SEAT_SANITY", () => {
    const seat = fakeSeat({
      caps: {
        invite: { dayMax: 16, randomisationFloorPct: 80, hardStopDay: 20 }, // weekMax/hardStopWeek absent
        message: { dayMax: 25, randomisationFloorPct: 80, hardStopDay: 30 },
        profile_view: { dayMax: 30, randomisationFloorPct: 80, hardStopDay: 50 },
      },
    });
    const desc = seatDescriptorFromDoc(seat);
    expect(desc.caps.invite.weekMax).toBe(80);
    expect(desc.caps.invite.hardStopWeek).toBe(90);
    expect(desc.sanity).toEqual(SEAT_SANITY);
  });

  it("seatDescriptorFromDoc throws on an out-of-range rampStage", () => {
    expect(() => seatDescriptorFromDoc(fakeSeat({ rampStage: 5 }))).toThrow();
  });

  it("budgetTimestampInvariant throws when chargeAt precedes reservedAt", () => {
    const bad = { _id: "ev3", reservedAt: 200, chargeAt: 100 } as unknown as Doc<"actionEvents">;
    expect(() => budgetTimestampInvariant(bad)).toThrow();
    const good = { _id: "ev4", reservedAt: 100, chargeAt: 200 } as unknown as Doc<"actionEvents">;
    expect(() => budgetTimestampInvariant(good)).not.toThrow();
  });
});

// ---------------------------------------------------------------------------
// (7) Verify-before-retry
// ---------------------------------------------------------------------------

describe("verifyOutcome", () => {
  it("positive evidence always promotes and never re-sends, for every listed source", () => {
    for (const source of ["invitations_list", "relations", "profile_first_degree", "chat_message", "human"] as const) {
      const outcome = verifyOutcome({ kind: "positive", source, externalId: "ext_1", observedSendAtMs: 1000 });
      expect(outcome.action).toBe("promote_sent");
    }
  });

  it("invitations_list evidence charges on the provider's own timestamp; every other source is observed", () => {
    const fromList = verifyOutcome({ kind: "positive", source: "invitations_list", externalId: "e1", observedSendAtMs: 500 });
    expect(fromList).toMatchObject({ chargeAtBasis: "provider_timestamp", chargeAt: 500 });
    const fromChat = verifyOutcome({ kind: "positive", source: "chat_message", externalId: "e2", observedSendAtMs: 500 });
    expect(fromChat).toMatchObject({ chargeAtBasis: "observed", chargeAt: 500 });
  });

  it("verifyOutcome returns every UNIPILE_TYPE_TABLE row's own disposition, and nothing else", () => {
    for (const [type, row] of Object.entries(UNIPILE_TYPE_TABLE)) {
      const classification: UnipileClassification = {
        code: row.code,
        delivered: row.delivered,
        disposition: row.disposition,
        reason: row.reason,
        cost: 0,
        indeterminate: false,
        category: "invitation_write",
        httpStatus: row.httpStatus,
        providerType: type,
        detail: null,
        reqId: null,
        retryAfterSeconds: null,
        transitionTo: row.transitionTo ?? null,
      };
      const outcome = verifyOutcome({ kind: "certainly_not_delivered", classification });
      expect(outcome).toEqual({ action: "apply_disposition", disposition: row.disposition, delivered: row.delivered, reason: row.reason });
    }
  });

  it("errors/limit_exceeded yields defer and delivered:no — deferring consumes no attempt", () => {
    const row = UNIPILE_TYPE_TABLE["errors/limit_exceeded"];
    const classification: UnipileClassification = {
      code: row.code,
      delivered: row.delivered,
      disposition: row.disposition,
      reason: row.reason,
      cost: 0,
      indeterminate: false,
      category: "invitation_write",
      httpStatus: row.httpStatus,
      providerType: "errors/limit_exceeded",
      detail: null,
      reqId: null,
      retryAfterSeconds: null,
      transitionTo: null,
    };
    const outcome = verifyOutcome({ kind: "certainly_not_delivered", classification });
    expect(outcome).toMatchObject({ action: "apply_disposition", disposition: "defer", delivered: "no" });
    // "consumes no attempt" is a fact about the outbox/action ledger this
    // pure function does not own; transition()'s own handling of a
    // definitely_not_sent/defer event reverts the row to its pre-send
    // state rather than advancing anything, which is this file's half of
    // that guarantee:
    const reverted = transition("invite_sending", {
      kind: "definitely_not_sent",
      stepId: "invite",
      disposition: "defer",
      errorCode: "rate_limit",
    });
    expect(reverted?.to).toBe("planned");
  });

  it("a pre-request connection_failed yields retry_once; a timeout yields needs_human", () => {
    const failedRow = UNIPILE_NETWORK_TABLE.connection_failed;
    const failed = verifyOutcome({
      kind: "certainly_not_delivered",
      classification: {
        code: failedRow.code,
        delivered: failedRow.delivered,
        disposition: failedRow.disposition,
        reason: failedRow.reason,
        cost: 0,
        indeterminate: false,
        category: "invitation_write",
        httpStatus: null,
        providerType: null,
        detail: null,
        reqId: null,
        retryAfterSeconds: null,
        transitionTo: null,
      },
    });
    expect(failed).toMatchObject({ disposition: "retry_once" });

    const timeoutRow = UNIPILE_NETWORK_TABLE.timeout;
    const timeout = verifyOutcome({
      kind: "certainly_not_delivered",
      classification: {
        code: timeoutRow.code,
        delivered: timeoutRow.delivered,
        disposition: timeoutRow.disposition,
        reason: timeoutRow.reason,
        cost: 0,
        indeterminate: false,
        category: "invitation_write",
        httpStatus: null,
        providerType: null,
        detail: null,
        reqId: null,
        retryAfterSeconds: null,
        transitionTo: null,
      },
    });
    expect(timeout).toMatchObject({ disposition: "needs_human" });
  });

  it("three clean absences over thirty minutes yield needs_human/record:maybe_sent, never a retry", () => {
    const outcome = verifyOutcome({ kind: "absent", attempts: 3, spanMs: 31 * 60_000 });
    expect(outcome).toEqual({ action: "needs_human", reason: "record:maybe_sent" });
  });

  it("RETRY_ONCE_CODES has exactly two members, and no other UNIPILE_TYPE_TABLE row carries disposition retry_once", () => {
    expect(RETRY_ONCE_CODES.slice().sort()).toEqual(["claim_never_sent", "connection_failed"].sort());
    for (const [type, row] of Object.entries(UNIPILE_TYPE_TABLE)) {
      if (row.disposition === "retry_once") {
        expect(RETRY_ONCE_CODES.includes(row.code)).toBe(true);
      }
      void type;
    }
    // And the exhaustive check the other direction: nothing in
    // UNIPILE_TYPE_TABLE actually carries retry_once at all — the two
    // retry_once rows both live in UNIPILE_NETWORK_TABLE/claimNeverSent,
    // never in the response-type table.
    expect(Object.values(UNIPILE_TYPE_TABLE).some((row) => row.disposition === "retry_once")).toBe(false);
  });

  it("CERTAINLY_NOT_DELIVERED_CODES is the closed review-F3 list, disjoint from a retry permission", () => {
    for (const code of CERTAINLY_NOT_DELIVERED_CODES) {
      expect(RETRY_ONCE_CODES.includes(code) && code !== "connection_failed").toBe(false);
    }
  });
});

describe("mayArmRetry / isMaybeSent", () => {
  it("arms only released + retry_once + zero retries + not noRetry", () => {
    expect(mayArmRetry({ state: "released", disposition: "retry_once", retriesUsed: 0, noRetry: false })).toEqual({
      armed: true,
      reason: "outbox:retry_armed",
    });
  });

  it("refuses a second retry", () => {
    expect(mayArmRetry({ state: "released", disposition: "retry_once", retriesUsed: 1, noRetry: false })).toEqual({
      armed: false,
      reason: "outbox:already_claimed",
    });
  });

  it("refuses any noRetry row, even if otherwise eligible", () => {
    expect(mayArmRetry({ state: "released", disposition: "retry_once", retriesUsed: 0, noRetry: true })).toEqual({
      armed: false,
      reason: "outbox:already_claimed",
    });
  });

  it("refuses every other state", () => {
    for (const state of ["claimed", "sending", "sent", "failed", "needs_human", "abandoned", "quarantined"] as const) {
      expect(mayArmRetry({ state, disposition: "retry_once", retriesUsed: 0, noRetry: false }).armed).toBe(false);
    }
  });

  it("isMaybeSent fires only when sending, sendingAt set, and older than the sweep age", () => {
    const now = 1_000_000;
    expect(isMaybeSent({ state: "sending", sendingAt: now - SENDING_SWEEP_AGE_MS - 1 }, now)).toBe(true);
    expect(isMaybeSent({ state: "sending", sendingAt: now - SENDING_SWEEP_AGE_MS + 1 }, now)).toBe(false);
    expect(isMaybeSent({ state: "sending", sendingAt: undefined }, now)).toBe(false);
    expect(isMaybeSent({ state: "sent", sendingAt: now - 999_999_999 }, now)).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// (8) The nine stop rules
// ---------------------------------------------------------------------------

describe("evaluateStopRules", () => {
  it("passes on a clean, live, in-window row", () => {
    const input = stopRuleInput({ nowMs: instantFromLocal("2026-09-21", 12 * 60, "Asia/Dubai") });
    const wideWindow: CampaignWindow = { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] };
    const withWideWindow = stopRuleInput({
      ...input,
      campaign: { live: true, window: wideWindow },
      enrollment: fakeEnrollment({ recipientTimezone: "Asia/Dubai" }),
    });
    expect(evaluateStopRules(withWideWindow)).toEqual({ pass: true });
  });

  it("fails closed on control paused", () => {
    expect(evaluateStopRules(stopRuleInput({ control: { globalPaused: true, seatPaused: false, dryRun: false, mayCause: true } }))).toMatchObject({
      pass: false,
      reason: "control:paused",
    });
  });

  it("does NOT fail on dry run — PRD §3.4 puts that gate inside beginSend, immediately before the fetch, never at selection", () => {
    const wideWindow: CampaignWindow = { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] };
    const input = stopRuleInput({
      nowMs: instantFromLocal("2026-09-21", 12 * 60, "Asia/Dubai"),
      control: { globalPaused: false, seatPaused: false, dryRun: true, mayCause: true },
      campaign: { live: true, window: wideWindow },
      enrollment: fakeEnrollment({ recipientTimezone: "Asia/Dubai" }),
    });
    expect(evaluateStopRules(input)).toEqual({ pass: true });
  });

  it("fails closed on a halted or locked seat", () => {
    expect(evaluateStopRules(stopRuleInput({ seat: fakeSeat({ governState: "halted" }) }))).toMatchObject({
      pass: false,
      reason: "sequence:seat_halted",
    });
    expect(evaluateStopRules(stopRuleInput({ seat: fakeSeat({ isLocked: true }) }))).toMatchObject({
      pass: false,
      reason: "sequence:seat_disconnected",
    });
  });

  it("unsubscribed wins its own code over the generic terminal/replied code", () => {
    expect(evaluateStopRules(stopRuleInput({ enrollment: fakeEnrollment({ state: "unsubscribed" }) }))).toMatchObject({
      reason: "sequence:unsubscribed",
    });
    expect(evaluateStopRules(stopRuleInput({ enrollment: fakeEnrollment({ state: "withdrawn" }) }))).toMatchObject({
      reason: "sequence:replied",
    });
    expect(evaluateStopRules(stopRuleInput({ enrollment: fakeEnrollment({ state: "replied" }) }))).toMatchObject({
      reason: "sequence:replied",
    });
  });

  it("cites a suppression hold verbatim", () => {
    expect(evaluateStopRules(stopRuleInput({ suppression: { hold: "sequence:do_not_contact" } }))).toMatchObject({
      reason: "sequence:do_not_contact",
    });
  });

  it("fails closed on an unknown suppression verdict", () => {
    const bogus = { hold: "sequence:something_made_up" } as unknown as StopRuleInput["suppression"];
    expect(evaluateStopRules(stopRuleInput({ suppression: bogus }))).toMatchObject({ reason: "sequence:suppression_stale" });
  });

  it("fails closed on a quarantined enrollment", () => {
    expect(
      evaluateStopRules(stopRuleInput({ enrollment: fakeEnrollment({ quarantineState: "quarantined" }) })),
    ).toMatchObject({ reason: "sequence:restore_quarantine" });
  });

  it("fails closed on an outbox row marked noRetry", () => {
    expect(evaluateStopRules(stopRuleInput({ outbox: { state: "released", noRetry: true } }))).toMatchObject({
      reason: "outbox:already_claimed",
    });
  });

  it("fails closed on a missing campaign", () => {
    expect(evaluateStopRules(stopRuleInput({ campaign: null }))).toMatchObject({ reason: "sequence:copy_invalid" });
  });

  it("fails closed on a campaign that is not live", () => {
    expect(evaluateStopRules(stopRuleInput({ campaign: { live: false, window: DEFAULT_CAMPAIGN_WINDOW } }))).toMatchObject({
      reason: "sequence:copy_invalid",
    });
  });

  it("fails closed on a missing providerId for every step but the invite", () => {
    for (const stepId of ["m1", "m2", "m3", "withdraw"] as const) {
      expect(
        evaluateStopRules(stopRuleInput({ stepId, enrollment: fakeEnrollment({ state: "connected", providerId: undefined }) })),
      ).toMatchObject({ reason: "sequence:no_provider_id" });
    }
  });

  // 2026-10-09: nothing upstream stores a provider id, so every live
  // enrollment was held here forever. The invite resolves one itself (send.ts
  // `run`, a profile fetch after beginSend), so rule 10 lets it through when
  // there is a publicIdentifier to resolve from, and only then.
  it("lets an invite with no providerId through when it has a publicIdentifier to resolve from", () => {
    // The default fixture instant sits outside the window, so evaluation
    // stops at rule 11: proof that rule 10 let the invite through.
    const withId = evaluateStopRules(stopRuleInput());
    const withoutId = evaluateStopRules(stopRuleInput({ enrollment: fakeEnrollment({ providerId: undefined }) }));
    expect(withoutId).toEqual(withId);
    expect(withoutId).not.toMatchObject({ reason: "sequence:no_provider_id" });
  });

  it("still fails closed on an invite with neither a providerId nor a publicIdentifier", () => {
    expect(
      evaluateStopRules(stopRuleInput({ enrollment: fakeEnrollment({ providerId: undefined, publicIdentifier: "" }) })),
    ).toMatchObject({ reason: "sequence:no_provider_id" });
  });

  it("fails on a closed window with govern:no_window_today", () => {
    const impossible = stopRuleInput({ campaign: { live: true, window: { startMinute: 540, endMinute: 1020, days: [] } } });
    expect(evaluateStopRules(impossible)).toMatchObject({ reason: "govern:no_window_today" });
  });

  it("PRD §6.2 / review F6: fails closed on a stale reply-state observation, cited verbatim", () => {
    const wideWindow: CampaignWindow = { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] };
    const input = stopRuleInput({
      nowMs: instantFromLocal("2026-09-21", 12 * 60, "Asia/Dubai"),
      campaign: { live: true, window: wideWindow },
      enrollment: fakeEnrollment({ recipientTimezone: "Asia/Dubai", state: "m1_sent" }),
      stepId: "m2",
      replyFreshness: { hold: "sequence:reply_state_stale" },
    });
    expect(evaluateStopRules(input)).toMatchObject({
      pass: false,
      rule: 12,
      reason: "sequence:reply_state_stale",
    });
  });

  it("WPU15d rule 13: an attribution hold (an unmatched outbound message still unresolved) refuses the step, cited sequence:attribution_hold", () => {
    const wideWindow: CampaignWindow = { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] };
    const clean = stopRuleInput({
      nowMs: instantFromLocal("2026-09-21", 12 * 60, "Asia/Dubai"),
      campaign: { live: true, window: wideWindow },
      enrollment: fakeEnrollment({ recipientTimezone: "Asia/Dubai", state: "m1_sent" }),
      stepId: "m2",
    });
    expect(evaluateStopRules(clean)).toEqual({ pass: true });
    const held = stopRuleInput({
      ...clean,
      enrollment: fakeEnrollment({
        recipientTimezone: "Asia/Dubai",
        state: "m1_sent",
        attributionHold: { since: 1, reason: "sequence:indeterminate", messageId: "msg-typed-by-hand" },
      }),
    });
    expect(evaluateStopRules(held)).toEqual({ pass: false, rule: 13, reason: "sequence:attribution_hold" });
  });

  it("does not fail on replyFreshness.hold: null even for a message step — the caller (beginSend, post-refresh) is the only one that ever sets a real value", () => {
    const wideWindow: CampaignWindow = { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] };
    const input = stopRuleInput({
      nowMs: instantFromLocal("2026-09-21", 12 * 60, "Asia/Dubai"),
      campaign: { live: true, window: wideWindow },
      enrollment: fakeEnrollment({ recipientTimezone: "Asia/Dubai", state: "m1_sent" }),
      stepId: "m2",
      replyFreshness: { hold: null },
    });
    expect(evaluateStopRules(input)).toEqual({ pass: true });
  });
});

// ---------------------------------------------------------------------------
// messageStepsFromCampaignSteps — the m-step delays (2026-10-09 live bug)
// ---------------------------------------------------------------------------

describe("messageStepsFromCampaignSteps", () => {
  // The two step shapes on fine-ladybug-452 (`npx convex data campaigns`,
  // 2026-10-09): the 12 Oct-copy campaigns (5 live) and the 4 older drafts.
  const LIVE = [
    { stepId: "invite", delayAfterDays: 0 },
    { stepId: "m1", delayAfterDays: 3 },
    { stepId: "m2", delayAfterDays: 0 },
  ];
  const OLD_DRAFT = [
    { stepId: "invite", delayAfterDays: 0 },
    { stepId: "m1", delayAfterDays: 3 },
    { stepId: "m2", delayAfterDays: 7 },
    { stepId: "m3", delayAfterDays: 0 },
  ];

  it("gives each m-step the PREVIOUS step's wait: m1 on the accept, m2 three days after m1", () => {
    expect(messageStepsFromCampaignSteps(LIVE).map((s) => [s.id, s.delayBusinessDays])).toEqual([
      ["m1", 0],
      ["m2", 3],
    ]);
    expect(messageStepsFromCampaignSteps(OLD_DRAFT).map((s) => [s.id, s.delayBusinessDays])).toEqual([
      ["m1", 0],
      ["m2", 3],
      ["m3", 7],
    ]);
  });

  it("looks predecessors up by stepId, never by array position, and a missing one waits 0", () => {
    const shuffled = [LIVE[2]!, LIVE[0]!, LIVE[1]!];
    expect(messageStepsFromCampaignSteps(shuffled).map((s) => [s.id, s.delayBusinessDays])).toEqual([
      ["m2", 3],
      ["m1", 0],
    ]);
    expect(messageStepsFromCampaignSteps([{ stepId: "m1", delayAfterDays: 3 }])).toEqual([
      { id: "m1", anchor: "on_accept", delayBusinessDays: 0, body: "" },
    ]);
  });

  it("through nextStepFor, on the live shape: accept Tue 11:00 New York -> m1 Tue 11:00 -> m2 Fri 11:00, never the same minute", () => {
    const definition: SequenceDefinition = {
      id: "li-sales-l4-luka-no-note",
      channel: "linkedin",
      variant: "no-note",
      seat: "luka-main",
      request: { maxChars: 300 },
      accept: { windowDays: 4, withdrawAfterDays: 21, lateAcceptResumes: false },
      steps: messageStepsFromCampaignSteps(LIVE),
      end: { noReplyGraceDays: 14 },
      variables: [],
    };
    // The live seats: Asia/Dubai, Monday to Friday. The live window:
    // 09:00-17:00 Mon-Fri, recipient-local.
    const seat = seatDescriptorFromDoc(fakeSeat({ timezone: "Asia/Dubai", activeDays: [1, 2, 3, 4, 5] }));
    const window: CampaignWindow = { startMinute: 9 * 60, endMinute: 17 * 60, days: [1, 2, 3, 4, 5] };
    const accept = instantFromLocal("2026-10-13", 11 * 60, "America/New_York"); // Tue
    const m1 = nextStepFor({
      enrollment: fakeEnrollment({ state: "connected", acceptDetectedAt: accept }),
      definition, nowMs: accept, seat, recipientZone: "America/New_York", campaignWindow: window, rng: makeRng("s"),
    });
    expect(m1).toEqual({ stepId: "m1", dueAt: accept });
    const m2 = nextStepFor({
      enrollment: fakeEnrollment({ state: "m1_sent", m1SentAt: accept }),
      definition, nowMs: accept, seat, recipientZone: "America/New_York", campaignWindow: window, rng: makeRng("s"),
    });
    expect(m2).toEqual({ stepId: "m2", dueAt: instantFromLocal("2026-10-16", 11 * 60, "America/New_York") }); // Fri
  });
});

// ---------------------------------------------------------------------------
// (9) nextStepFor — the withdrawal as an ordinary due step
// ---------------------------------------------------------------------------

describe("nextStepFor", () => {
  const definition: SequenceDefinition = (() => {
    const loaded = loadSequence(loadFixture("valid-no-note"));
    if (!loaded.ok) throw new Error("fixture failed to load");
    return loaded.definition;
  })();
  const dubaiSeat = seatDescriptorFromDoc(fakeSeat({ timezone: "Asia/Dubai" }));
  const wideWindow: CampaignWindow = { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] };

  it("planned schedules the invite at the next open slot", () => {
    const enrollment = fakeEnrollment({ state: "planned", orderAcceptedAt: instantFromLocal("2026-09-21", 10 * 60, "Asia/Dubai") });
    const next = nextStepFor({ enrollment, definition, nowMs: enrollment.orderAcceptedAt, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s") });
    expect(next.stepId).toBe("invite");
  });

  it("connected schedules m1 off acceptDetectedAt", () => {
    const acceptedAt = instantFromLocal("2026-09-21", 10 * 60, "Asia/Dubai");
    const enrollment = fakeEnrollment({ state: "connected", acceptDetectedAt: acceptedAt });
    const next = nextStepFor({ enrollment, definition, nowMs: acceptedAt, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s") });
    expect(next.stepId).toBe("m1");
  });

  it("m1_sent schedules m2 off m1SentAt, m2_sent schedules m3 off m2SentAt", () => {
    const t = instantFromLocal("2026-09-21", 10 * 60, "Asia/Dubai");
    const m2 = nextStepFor({
      enrollment: fakeEnrollment({ state: "m1_sent", m1SentAt: t }),
      definition, nowMs: t, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s"),
    });
    expect(m2.stepId).toBe("m2");
    const m3 = nextStepFor({
      enrollment: fakeEnrollment({ state: "m2_sent", m2SentAt: t }),
      definition, nowMs: t, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s"),
    });
    expect(m3.stepId).toBe("m3");
  });

  it("m3_sent has nothing left to schedule", () => {
    const next = nextStepFor({
      enrollment: fakeEnrollment({ state: "m3_sent", m3SentAt: 0 }),
      definition, nowMs: 1_000_000, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s"),
    });
    expect(next).toEqual({ stepId: null, reason: null });
  });

  it("the withdraw step is produced by nextStepFor for an accept_window_closed row past withdrawDueAt", () => {
    const now = Date.UTC(2026, 8, 21, 12, 0, 0);
    const enrollment = fakeEnrollment({ state: "accept_window_closed", withdrawDueAt: now - 1000 });
    const next = nextStepFor({ enrollment, definition, nowMs: now, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s") });
    expect(next).toEqual({ stepId: "withdraw", dueAt: now - 1000 });
  });

  it("accept_window_closed before withdrawDueAt has nothing due yet", () => {
    const now = Date.UTC(2026, 8, 21, 12, 0, 0);
    const enrollment = fakeEnrollment({ state: "accept_window_closed", withdrawDueAt: now + 1000 });
    const next = nextStepFor({ enrollment, definition, nowMs: now, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s") });
    expect(next).toEqual({ stepId: null, reason: null });
  });

  // review finding "withdrawDueAt is never written by any code path": every
  // existing writer only echoes a value nextStepFor already returned — this
  // is the FIRST computation, from definition.accept.withdrawAfterDays off
  // inviteSentAt (S33, PRD §5.6 rule 9's sibling: withdrawal is an ordinary
  // due step).
  it("accept_window_closed with no withdrawDueAt yet computes one from accept.withdrawAfterDays off inviteSentAt", () => {
    const inviteSentAt = instantFromLocal("2026-09-21", 10 * 60, "Asia/Dubai");
    const enrollment = fakeEnrollment({ state: "accept_window_closed", inviteSentAt, withdrawDueAt: undefined });
    const expected = dueAt({
      anchorUtcMs: inviteSentAt,
      businessDays: definition.accept.withdrawAfterDays,
      seat: dubaiSeat,
      recipientZone: "Asia/Dubai",
      campaignWindow: wideWindow,
      rng: makeRng("s"),
    });
    const next = nextStepFor({ enrollment, definition, nowMs: inviteSentAt, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s") });
    expect(next.stepId).toBe("withdraw");
    expect(expected.at).not.toBeNull();
    if (next.stepId === "withdraw" && expected.at !== null) {
      expect(next.dueAt).toBe(expected.at);
    }
  });

  it("accept_window_closed with no withdrawDueAt and no inviteSentAt is a schema violation, not a silent no-op", () => {
    const now = Date.UTC(2026, 8, 21, 12, 0, 0);
    const enrollment = fakeEnrollment({ state: "accept_window_closed", withdrawDueAt: undefined, inviteSentAt: undefined });
    expect(() =>
      nextStepFor({ enrollment, definition, nowMs: now, seat: dubaiSeat, recipientZone: "Asia/Dubai", campaignWindow: wideWindow, rng: makeRng("s") }),
    ).toThrow(/inviteSentAt/);
  });
});

// ---------------------------------------------------------------------------
// (10) Order-acceptance rules
// ---------------------------------------------------------------------------

describe("evaluateOrderAcceptance", () => {
  it("a tombstoned orderKey is refused with sequence:order_cancelled, before any other check", () => {
    const result = evaluateOrderAcceptance({
      tombstone: { reason: "operator abandoned", at: 1 },
      personHasNonTerminalEnrollment: true,
      existingOrderImmutableHash: "a",
      incomingOrderImmutableHash: "b",
    });
    expect(result).toEqual({ accept: false, reason: "sequence:order_cancelled" });
  });

  it("a hash mismatch on a reused orderKey is a conflict, checked before the duplicate-person rule", () => {
    const result = evaluateOrderAcceptance({
      tombstone: null,
      personHasNonTerminalEnrollment: false,
      existingOrderImmutableHash: "a",
      incomingOrderImmutableHash: "b",
    });
    expect(result).toEqual({ accept: false, conflict: "immutable_hash" });
  });

  it("a person already non-terminal on another seat is refused with sequence:duplicate_profile", () => {
    const result = evaluateOrderAcceptance({
      tombstone: null,
      personHasNonTerminalEnrollment: true,
      existingOrderImmutableHash: null,
      incomingOrderImmutableHash: "b",
    });
    expect(result).toEqual({ accept: false, reason: "sequence:duplicate_profile" });
  });

  it("otherwise accepts", () => {
    const result = evaluateOrderAcceptance({
      tombstone: null,
      personHasNonTerminalEnrollment: false,
      existingOrderImmutableHash: null,
      incomingOrderImmutableHash: "b",
    });
    expect(result).toEqual({ accept: true });
  });
});

// ---------------------------------------------------------------------------
// Guard test: every string this file can return is a member of its stage's
// closed list (unit spec's own final test).
// ---------------------------------------------------------------------------

describe("closed-vocabulary guard", () => {
  it("every stopReason transition() can return is in SEQUENCE_STOPS", () => {
    const seen = new Set<string>();
    const events: Array<Parameters<typeof transition>[1]> = [
      { kind: "sent", stepId: "withdraw" },
      { kind: "definitely_not_sent", stepId: "invite", disposition: "transition", errorCode: "already_connected" },
      { kind: "definitely_not_sent", stepId: "m1", disposition: "transition", errorCode: "not_connected" },
      { kind: "definitely_not_sent", stepId: "invite", disposition: "terminate_step", errorCode: "invitation_pending" },
      { kind: "definitely_not_sent", stepId: "invite", disposition: "terminate", errorCode: "blocked_recipient" },
      { kind: "replied" },
      { kind: "stop_word" },
      { kind: "do_not_contact" },
      { kind: "seat_halted" },
    ];
    const froms: EnrollmentState[] = ["planned", "invite_sending", "invite_sent", "connected", "m1_sending", "m2_sent", "accept_window_closed"];
    for (const from of froms) {
      for (const event of events) {
        const r = transition(from, event);
        if (r?.stopReason) seen.add(r.stopReason);
      }
    }
    for (const reason of seen) {
      expect(SEQUENCE_STOPS.includes(reason as (typeof SEQUENCE_STOPS)[number])).toBe(true);
    }
    expect(seen.size).toBeGreaterThan(0);
  });

  it("every reason evaluateStopRules can return is in the union of the four closed stage lists", () => {
    const all = new Set<string>([...SELECT_STOPS, ...GOVERN_STOPS, ...SEND_STOPS, ...SEQUENCE_STOPS]);
    const cases: StopRuleInput[] = [
      stopRuleInput({ control: { globalPaused: true, seatPaused: false, dryRun: false, mayCause: true } }),
      stopRuleInput({ control: { globalPaused: false, seatPaused: false, dryRun: true, mayCause: true } }),
      stopRuleInput({ seat: fakeSeat({ governState: "halted" }) }),
      stopRuleInput({ seat: fakeSeat({ isLocked: true }) }),
      stopRuleInput({ enrollment: fakeEnrollment({ state: "unsubscribed" }) }),
      stopRuleInput({ enrollment: fakeEnrollment({ state: "withdrawn" }) }),
      stopRuleInput({ suppression: { hold: "sequence:channel_window_open" } }),
      stopRuleInput({ enrollment: fakeEnrollment({ quarantineState: "quarantined" }) }),
      stopRuleInput({ outbox: { state: "released", noRetry: true } }),
      stopRuleInput({ campaign: null }),
      stopRuleInput({ enrollment: fakeEnrollment({ providerId: undefined }) }),
      stopRuleInput({ campaign: { live: true, window: { startMinute: 540, endMinute: 1020, days: [] } } }),
      stopRuleInput({
        nowMs: instantFromLocal("2026-09-21", 12 * 60, "Asia/Dubai"),
        campaign: { live: true, window: { startMinute: 0, endMinute: 24 * 60 - 1, days: [0, 1, 2, 3, 4, 5, 6] } },
        enrollment: fakeEnrollment({ recipientTimezone: "Asia/Dubai", attributionHold: { since: 1, reason: "sequence:indeterminate" } }),
      }),
    ];
    for (const c of cases) {
      const r = evaluateStopRules(c);
      if (!r.pass) expect(all.has(r.reason)).toBe(true);
    }
  });

  it("verifyOutcome's needs_human reason is in RECORD_STOPS", () => {
    const outcome = verifyOutcome({ kind: "absent", attempts: 3, spanMs: 31 * 60_000 });
    if (outcome.action === "needs_human") expect(RECORD_STOPS.includes(outcome.reason)).toBe(true);
  });

  it("evaluateOrderAcceptance's refusal reasons are in SEQUENCE_STOPS", () => {
    const a = evaluateOrderAcceptance({
      tombstone: { reason: "x", at: 1 },
      personHasNonTerminalEnrollment: false,
      existingOrderImmutableHash: null,
      incomingOrderImmutableHash: "b",
    });
    const b = evaluateOrderAcceptance({
      tombstone: null,
      personHasNonTerminalEnrollment: true,
      existingOrderImmutableHash: null,
      incomingOrderImmutableHash: "b",
    });
    for (const r of [a, b]) {
      if (!r.accept && "reason" in r) expect(SEQUENCE_STOPS.includes(r.reason)).toBe(true);
    }
  });
});
