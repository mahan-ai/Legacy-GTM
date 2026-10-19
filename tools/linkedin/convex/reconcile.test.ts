// reconcile.test.ts — WPU5 unit U2: proves reconcile.ts's maybe-sent
// resolution, freshness refresh, restore quarantine, mirror repair and
// instrumentation against the unit spec's mandatory proofs. Ground truth:
// PRD §5.5, §6.2, §6.6, §6.7, §3.7 step 4, §3.8; review F1, F3, F4, F6,
// F12; round two F4, F6, F7.
//
// Drives `reconcilePass` directly via `t.action((ctx) => reconcilePass(ctx,
// ...))` — the same pattern `suppression.test.ts` uses for
// `refreshSuppressionIfStale`, another plain-ActionCtx helper with no
// registered action of its own. Every other registered function this file
// calls directly (`instrumentation`, `repairMirrors`, `applyAttemptResolution`)
// is reached through a local `makeFunctionReference`, exactly like
// `events.test.ts`'s `RECEIVE_REF`/`PROCESS_REF` — `_generated/api.d.ts`
// has no `reconcile` entry (see reconcile.ts's own header).
//
// FakeUnipile serves SYNTHETIC fixtures built inline in this file — the
// real corpus under `fixtures/unipile/fake/` redacts every
// `invited_user_id` to one placeholder string, so it cannot supply the
// distinct-invitation volume the withdrawal test needs, and
// `tools/linkedin/fixtures/` is not in this package's allowed files.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { FakeUnipile } from "./fakeUnipile";
import { rollingCost, type ActionRow } from "./pacing";
import {
  reconcilePass,
  RECONCILE_MIRROR_CAP,
  RECONCILE_ATTEMPT_CAP,
  RECONCILE_INDETERMINATE_LEG_CAP,
  type Instrumentation,
  type ReconcileReport,
  type AttemptRow,
} from "./reconcile";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const FIXED_NOW = 1_760_000_000_000;
const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;
const HORIZON = 30 * MIN;

function iso(ms: number): string {
  return new Date(ms).toISOString();
}

const UNIPILE_CFG = { baseUrl: "https://fake.unipile.test", apiKey: "test-key", timeoutMs: 5000 };

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------
// Self-reference handles this test drives directly (see file header).
// ---------------------------------------------------------------------------

const INSTRUMENTATION_REF = makeFunctionReference<
  "query",
  { now: number; windowDays?: number; controlledAccepts?: readonly { providerId: string; loggedAcceptAt: number }[] },
  Instrumentation
>("reconcile:instrumentation");

const REPAIR_MIRRORS_REF = makeFunctionReference<
  "mutation",
  { now: number; horizonMs: number; cap: number; schedule?: boolean },
  { arrived: number; scheduled: number; candidates: Id<"actionEvents">[] }
>("reconcile:repairMirrors");

const APPLY_ATTEMPT_RESOLUTION_REF = makeFunctionReference<
  "mutation",
  {
    outboxId: Id<"outbox">;
    resolution: "sent" | "not_sent" | "unresolved";
    externalId?: string;
    observedSentAt?: number;
    disposition?: string;
    now: number;
    detail?: string;
  },
  {
    outboxState: string;
    eventOutcome: string | null;
    chargeAt: number | null;
    chargeBasis: string | null;
    resolvedAtSet: boolean;
    laneCleared: boolean;
    enrollmentState: string | null;
    stop: string | null;
  }
>("reconcile:applyAttemptResolution");

const SELECT_ATTEMPTS_REF = makeFunctionReference<"query", { now: number; horizonMs: number; cap: number }, AttemptRow[]>(
  "reconcile:selectAttempts",
);

const SELECT_QUARANTINED_REF = makeFunctionReference<
  "query",
  { now: number; cap: number },
  Array<{
    enrollmentId: Id<"enrollments">;
    enrollmentKey: string;
    seatId: Id<"seats">;
    unipileAccountId: string;
    campaignId: string;
    personId: string;
    providerId: string | null;
    chatId: string | null;
    quarantinedAt: number | null;
    dueSteps: { stepId: string; expectedAt: number; text: string }[];
    hasSurvivingOutboxRow: boolean;
  }>
>("reconcile:selectQuarantined");

// ---------------------------------------------------------------------------
// Fixtures — one minimal valid document per table, house style from
// control.test.ts / detect.test.ts / events.test.ts.
// ---------------------------------------------------------------------------

function seatDoc(overrides: Record<string, unknown> = {}) {
  return {
    seatId: "seat-1",
    unipileAccountId: "acc-1",
    owner: "test",
    label: "Test seat",
    unipileStatus: "running",
    isLocked: false,
    governState: "active",
    rampStage: 1,
    rampStageStartedOn: "2026-09-17",
    timezone: "Asia/Dubai",
    activeDays: [1, 2, 3, 4, 5],
    caps: {},
    humanReserve: 8,
    proxyCountry: "ae",
    fence: 0,
    attemptsStarted: 0,
    attemptsResolved: 0,
    // Fresh by default so a test not aimed at the seat_health clock never
    // trips an unplanned getAccount call.
    healthCheckedAt: FIXED_NOW,
    pollState: {},
    acceptRate30d: 0,
    acceptDenominator30d: 0,
    pendingInvites: 0,
    paused: false,
    updatedAt: FIXED_NOW,
    ...overrides,
  } as any;
}

async function seedSeat(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"seats">> {
  return await t.run((ctx) => ctx.db.insert("seats", seatDoc(overrides)));
}

function enrollmentDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "planned",
    stateSince: FIXED_NOW,
    updatedAt: FIXED_NOW,
    // Far in the future by default so a test not aimed at the reply_state
    // clock never trips an unplanned freshness selection.
    nextDueAt: FIXED_NOW + 100 * DAY,
    publicIdentifier: "public-1",
    profileUrl: "https://linkedin.com/in/person-1",
    steps: [{ stepId: "invite", text: "hi there", bodyHash: "hash-invite" }],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "sha256-1",
    orderAcceptedAt: FIXED_NOW,
    recipientTimezone: "America/New_York",
    recipientTzSource: "state",
    campaignWindowAtOrder: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
    attempts: {},
    verifyAttempts: 0,
    ...overrides,
  } as any;
}

async function seedEnrollment(t: T, seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return await t.run((ctx) => ctx.db.insert("enrollments", enrollmentDoc(seatId, overrides)));
}

function outboxDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    actionKey: "camp-1#person-1#invite",
    seatId,
    actionType: "invite",
    stepId: "invite",
    state: "sending",
    attemptId: "attempt-1",
    fence: 0,
    claimedAt: FIXED_NOW - 45 * MIN,
    sendingAt: FIXED_NOW - 40 * MIN,
    retriesUsed: 0,
    noRetry: false,
    attemptHistory: [] as unknown[],
    bodyHash: "hash-invite",
    ...overrides,
  } as any;
}

async function seedOutbox(t: T, seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return await t.run((ctx) => ctx.db.insert("outbox", outboxDoc(seatId, overrides)));
}

function actionEventDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    actionType: "invite",
    reservedAt: FIXED_NOW - 45 * MIN,
    chargeAt: FIXED_NOW - 45 * MIN,
    chargeBasis: "reserved",
    source: "machine",
    cost: 1,
    outcome: "reserved",
    actionKey: "camp-1#person-1#invite",
    fence: 0,
    attemptId: "attempt-1",
    ...overrides,
  } as any;
}

async function seedActionEvent(t: T, seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId, overrides)));
}

function observedInvitationDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    invitedUserId: "invited-1",
    firstSeenAt: FIXED_NOW - 10 * DAY,
    sentAt: FIXED_NOW - 10 * DAY,
    lastSeenPendingAt: FIXED_NOW - 10 * DAY,
    coverageAtLastSeen: "full",
    ...overrides,
  } as any;
}

async function seedObservedInvitation(t: T, seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return await t.run((ctx) => ctx.db.insert("observedInvitations", observedInvitationDoc(seatId, overrides)));
}

function webhookReceiptDoc(overrides: Record<string, unknown> = {}) {
  const receivedAt = (overrides.receivedAt as number | undefined) ?? FIXED_NOW;
  return {
    eventId: `evt-${Math.random().toString(36).slice(2)}`,
    type: "relation.new",
    accountId: "acc-1",
    raw: JSON.stringify({ event: "relation.new" }),
    receivedAt,
    expiresAt: receivedAt + 30 * DAY,
    ...overrides,
  } as any;
}

async function seedWebhookReceipt(t: T, overrides: Record<string, unknown> = {}) {
  return await t.run((ctx) => ctx.db.insert("webhookReceipts", webhookReceiptDoc(overrides)));
}

// scope: "global" or a seat's own seatId string (never the Convex Id).
async function seedControl(t: T, scope: string, overrides: Record<string, unknown> = {}) {
  return await t.run((ctx) =>
    ctx.db.insert("control", {
      scope,
      paused: false,
      dryRun: false,
      maxActionsPerTick: 1,
      updatedAt: FIXED_NOW,
      ...overrides,
    }),
  );
}

async function getSeat(t: T, seatId: Id<"seats">) {
  return await t.run((ctx) => ctx.db.get("seats", seatId));
}
async function getEnrollment(t: T, enrollmentId: Id<"enrollments">) {
  return await t.run((ctx) => ctx.db.get("enrollments", enrollmentId));
}
async function getOutbox(t: T, outboxId: Id<"outbox">) {
  return await t.run((ctx) => ctx.db.get("outbox", outboxId));
}
async function getActionEvent(t: T, eventId: Id<"actionEvents">) {
  return await t.run((ctx) => ctx.db.get("actionEvents", eventId));
}

function driveReconcile(t: T, overrides: Partial<Parameters<typeof reconcilePass>[1]> = {}): Promise<ReconcileReport> {
  return t.action((ctx) =>
    reconcilePass(ctx, {
      now: FIXED_NOW,
      horizonMs: HORIZON,
      unipile: UNIPILE_CFG,
      scheduleMirrors: false,
      ...overrides,
    }),
  );
}

// A page envelope every listSentInvitations/listRelations/listChats/
// listChatMessages fixture uses — `{items, cursor}` (unipile.ts's
// `requestPage` reads exactly these two fields, `total_count`/
// `status_counts` are optional).
function page(items: unknown[]) {
  return { items, cursor: null };
}

// ===========================================================================
// 1 · MAYBE-SENT ATTEMPTS
// ===========================================================================

describe("1. maybe-sent attempts (F1, F3, round two F4)", () => {
  test("an attempt the reconciler cannot resolve becomes needs_human AND the seat's activeAttemptId STAYS SET", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-1" });
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "invite_sending",
      providerId: "provider-1",
    });
    const outboxId = await seedOutbox(t, seatId);
    const eventId = await seedActionEvent(t, seatId);

    const fakeReal = new FakeUnipile({
      "empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "profile_second_degree.json": {
        status: 200,
        headers: {},
        body: {
          object: "UserProfile",
          provider: "LINKEDIN",
          provider_id: "provider-1",
          public_identifier: "provider-1",
          member_urn: "urn:1",
          first_name: "A",
          last_name: "B",
          network_distance: "SECOND_DEGREE",
          is_relationship: false,
          is_self: false,
        },
        _source: "synthetic",
      },
    });
    fakeReal.on("GET", "/users/invite/sent", "empty.json");
    fakeReal.on("GET", "/users/relations", "empty.json");
    fakeReal.on("GET", "provider-1", "profile_second_degree.json");
    vi.stubGlobal("fetch", fakeReal.fetch);

    const report = await driveReconcile(t);

    expect(report.attempts.arrived).toBe(1);
    expect(report.attempts.passed).toBe(0);
    expect(report.attempts.stops).toEqual([{ id: outboxId, reason: "record:maybe_sent", detail: expect.any(String) }]);

    const seat = await getSeat(t, seatId);
    expect(seat?.activeAttemptId).toBe("attempt-1"); // STAYS SET
    expect(seat?.activeAttemptState).toBe("uncertain");

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("needs_human");
    expect(enrollment?.stopReason).toBe("record:maybe_sent");

    const outbox = await getOutbox(t, outboxId);
    expect(outbox?.state).toBe("needs_human");

    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("indeterminate");
    expect(event?.resolvedAt).toBeUndefined(); // NEVER ages out
  });

  test("DELIVERY-THEN-CRASH: an outbound message is found and resolved to OUR OWN message, never a human takeover", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-2" });
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "m1_sent",
      chatId: "chat-1",
      steps: [
        { stepId: "invite", text: "hi", bodyHash: "h0" },
        { stepId: "m1", text: "thanks for connecting", bodyHash: "h1" },
        { stepId: "m2", text: "Hey — following up on this", bodyHash: "h2" },
      ],
    });
    const outboxId = await seedOutbox(t, seatId, {
      actionKey: "camp-1#person-1#m2",
      stepId: "m2",
      attemptId: "attempt-2",
      claimedAt: FIXED_NOW - 45 * MIN,
      sendingAt: FIXED_NOW - 40 * MIN,
      bodyHash: "h2",
    });
    const eventId = await seedActionEvent(t, seatId, {
      actionType: "message",
      actionKey: "camp-1#person-1#m2",
      attemptId: "attempt-2",
      chargeAt: FIXED_NOW - 45 * MIN,
    });

    const fake = new FakeUnipile({
      "m2_delivered.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "Message",
            id: "msg-delivered-1",
            chat_id: "chat-1",
            account_id: "acc-1",
            is_sender: 1,
            message_type: "MESSAGE",
            text: "Hey — following up on this",
            timestamp: iso(FIXED_NOW - 35 * MIN),
            seen: 0,
            delivered: 1,
            hidden: 0,
            deleted: 0,
            edited: 0,
            is_event: 0,
          },
        ]),
        _source: "synthetic",
      },
    });
    fake.on("GET", "/messages", "m2_delivered.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.attempts.arrived).toBe(1);
    expect(report.attempts.passed).toBe(1);
    expect(report.attempts.stops).toEqual([]);

    const outbox = await getOutbox(t, outboxId);
    expect(outbox?.state).toBe("sent");
    expect(outbox?.providerId).toBe("msg-delivered-1");

    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("sent");
    expect(event?.resolvedAt).toBe(FIXED_NOW);
    expect(event?.chargeAt).toBe(FIXED_NOW - 35 * MIN); // re-anchored FORWARD

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("m2_sent"); // advanced normally — never "replied"/cancelled

    const seat = await getSeat(t, seatId);
    expect(seat?.activeAttemptId).toBeUndefined(); // lane cleared after a terminal outcome
  });

  test("chargeAt moves FORWARD and never backwards; an unresolved row stays in a 30-day rolling window however old it is", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-3" });
    await seedEnrollment(t, seatId, { state: "invite_sending", providerId: "provider-3" });
    await seedOutbox(t, seatId, { attemptId: "attempt-3", actionKey: "camp-1#person-1#invite" });
    const eventId = await seedActionEvent(t, seatId, { attemptId: "attempt-3", chargeAt: FIXED_NOW - 45 * MIN });

    const fake = new FakeUnipile({ "empty.json": { status: 200, headers: {}, body: page([]), _source: "s" } });
    fake.on("GET", "/users/invite/sent", "empty.json");
    fake.on("GET", "/users/relations", "empty.json");
    fake.on("GET", "provider-3", "empty.json"); // malformed (not a profile) -> read fails -> still unresolved
    vi.stubGlobal("fetch", fake.fetch);

    await driveReconcile(t);

    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("indeterminate");
    expect(event?.resolvedAt).toBeUndefined();

    // pacing.rollingCost, 30 days later: an unresolved row never ages out
    // (round two F4) — asserted against pacing's own function, not a
    // re-implementation of its rule.
    const row: ActionRow = {
      eventId: String(eventId),
      actionType: "invite",
      source: "machine",
      cost: 1,
      outcome: event!.outcome as ActionRow["outcome"],
      chargeAt: event!.chargeAt,
      completedAt: event!.completedAt ?? null,
    };
    expect(isUnresolvedLocal(row)).toBe(true);
    const cost30DaysLater = rollingCost([row], { at: FIXED_NOW + 30 * DAY, windowMs: 30 * DAY });
    expect(cost30DaysLater).toBe(1);

    function isUnresolvedLocal(r: ActionRow): boolean {
      return r.outcome === "reserved" || r.outcome === "indeterminate";
    }
  });

  test("applyAttemptResolution 'not_sent': the charge stays, the row is released, the enrollment reverts", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-4" });
    const enrollmentId = await seedEnrollment(t, seatId, { state: "invite_sending" });
    const outboxId = await seedOutbox(t, seatId, { attemptId: "attempt-4" });
    const eventId = await seedActionEvent(t, seatId, { attemptId: "attempt-4", chargeAt: FIXED_NOW - 45 * MIN });

    const result = await t.mutation(APPLY_ATTEMPT_RESOLUTION_REF, {
      outboxId,
      resolution: "not_sent",
      disposition: "transition",
      now: FIXED_NOW,
      detail: "test:not_sent",
    });

    expect(result.outboxState).toBe("released");
    expect(result.eventOutcome).toBe("failed");
    expect(result.chargeAt).toBe(FIXED_NOW - 45 * MIN); // UNCHANGED
    expect(result.laneCleared).toBe(true);

    const outbox = await getOutbox(t, outboxId);
    expect(outbox?.state).toBe("released");
    expect(outbox?.disposition).toBe("transition");

    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("failed");
    expect(event?.chargeAt).toBe(FIXED_NOW - 45 * MIN);

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("planned"); // STEP_NOT_SENT_STATE["invite"]

    const seat = await getSeat(t, seatId);
    expect(seat?.activeAttemptId).toBeUndefined();
  });

  test("late evidence from a RETIRED attempt records the fact but never touches enrollment state or the seat's lane", async () => {
    const t = newT();
    // The seat has already moved on to a different attempt.
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-current" });
    const enrollmentId = await seedEnrollment(t, seatId, { state: "needs_human", stopReason: "record:maybe_sent" });
    const outboxId = await seedOutbox(t, seatId, { attemptId: "attempt-retired", state: "needs_human" });
    const eventId = await seedActionEvent(t, seatId, { attemptId: "attempt-retired", outcome: "indeterminate" });

    const result = await t.mutation(APPLY_ATTEMPT_RESOLUTION_REF, {
      outboxId,
      resolution: "sent",
      externalId: "late-invite-id",
      observedSentAt: FIXED_NOW,
      now: FIXED_NOW,
    });

    expect(result.laneCleared).toBe(false); // clearActiveAttemptIf no-ops for a retired attempt

    const outbox = await getOutbox(t, outboxId);
    expect(outbox?.state).toBe("sent"); // the fact IS recorded
    expect(outbox?.providerId).toBe("late-invite-id");

    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("sent");

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("needs_human"); // untouched — never advanced by a retired attempt

    const seat = await getSeat(t, seatId);
    expect(seat?.activeAttemptId).toBe("attempt-current"); // untouched
  });
});

// ===========================================================================
// 1a · WPU4f: `send.record` ALREADY parked the row (PRD §5.5 late evidence)
// ===========================================================================
//
// `send.record`'s own "unresolved" branch moves an ambiguous send straight to
// outbox `needs_human` / actionEvent `outcome: "indeterminate"` before
// `reconcilePass` ever runs — the row never passes through `sending` or
// `reserved` again. `selectAttempts`'s third leg is what makes that row
// reachable at all (sendpath.test.ts (d)/(f)); these tests drive that leg
// directly through `reconcilePass`, exactly like section 1 above.

// A synthetic mirror of `fixtures/unipile/real/invitations_sent_page_after.json`
// (this package owns no fixtures directory) — same envelope, same redacted
// `invited_user_id` placeholder and the same real invitation id it captured.
const OURS_LUKA_PROVIDER_ID = "<ours:nairon-luka>";
const OBSERVED_INVITATION_ID = "7506655919657693184";

function invitationsSentPageAfterFixture(matches: boolean) {
  return {
    "invitations_sent_page_after.json": {
      status: 200,
      headers: {},
      body: page(
        matches
          ? [
              {
                object: "InvitationSent",
                id: OBSERVED_INVITATION_ID,
                date: "Sent today",
                parsed_datetime: iso(FIXED_NOW - 35 * MIN),
                invitation_text: null,
                invited_user: "<redacted:invited_user>",
                invited_user_id: OURS_LUKA_PROVIDER_ID,
                invited_user_public_id: OURS_LUKA_PROVIDER_ID,
              },
            ]
          : [],
      ),
      _source: "synthetic",
    },
  };
}

describe("1a. WPU4f: an unresolved attempt send.record already parked is selected and resolved (PRD §5.5)", () => {
  test("THE FIX: a needs_human/indeterminate row past the horizon is picked up and resolved from the sent-invitations page", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "A", activeAttemptState: "uncertain" });
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "invite_indeterminate",
      providerId: OURS_LUKA_PROVIDER_ID,
    });
    const outboxId = await seedOutbox(t, seatId, {
      state: "needs_human",
      attemptId: "A",
      stepId: "invite",
      sendingAt: FIXED_NOW - 40 * MIN,
    });
    const eventId = await seedActionEvent(t, seatId, {
      outcome: "indeterminate",
      attemptId: "A",
      chargeAt: FIXED_NOW - 40 * MIN,
    });

    const fake = new FakeUnipile(invitationsSentPageAfterFixture(true));
    fake.on("GET", "/users/invite/sent", "invitations_sent_page_after.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t); // the real 30-minute horizon (HORIZON, default arg)

    expect(report.attempts.arrived).toBe(1);
    expect(report.attempts.passed).toBe(1);
    expect(report.attempts.stops).toEqual([]);

    const outbox = await getOutbox(t, outboxId);
    expect(outbox?.state).toBe("sent");
    expect(outbox?.providerId).toBe(OBSERVED_INVITATION_ID);

    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("sent");
    expect(event?.chargeBasis).toBe("observed");
    expect(event?.resolvedAt).toBeDefined();

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("invite_sent");

    const seat = await getSeat(t, seatId);
    expect(seat?.activeAttemptId).toBeUndefined();
  });

  test("NO EVIDENCE LEAVES IT HELD: no matching invitation, relation or profile still parks the row and never retries", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "A", activeAttemptState: "uncertain" });
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "invite_indeterminate",
      providerId: OURS_LUKA_PROVIDER_ID,
    });
    const outboxId = await seedOutbox(t, seatId, {
      state: "needs_human",
      attemptId: "A",
      stepId: "invite",
      sendingAt: FIXED_NOW - 40 * MIN,
    });
    const eventId = await seedActionEvent(t, seatId, {
      outcome: "indeterminate",
      attemptId: "A",
      chargeAt: FIXED_NOW - 40 * MIN,
    });

    const fake = new FakeUnipile({
      ...invitationsSentPageAfterFixture(false),
      "empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "profile_second_degree.json": {
        status: 200,
        headers: {},
        body: {
          object: "UserProfile",
          provider: "LINKEDIN",
          provider_id: OURS_LUKA_PROVIDER_ID,
          public_identifier: OURS_LUKA_PROVIDER_ID,
          member_urn: "urn:1",
          first_name: "A",
          last_name: "B",
          network_distance: "SECOND_DEGREE",
          is_relationship: false,
          is_self: false,
        },
        _source: "synthetic",
      },
    });
    fake.on("GET", "/users/invite/sent", "invitations_sent_page_after.json");
    fake.on("GET", "/users/relations", "empty.json");
    fake.on("GET", encodeURIComponent(OURS_LUKA_PROVIDER_ID), "profile_second_degree.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.attempts.arrived).toBe(1);
    expect(report.attempts.passed).toBe(0);
    expect(report.attempts.stops).toEqual([{ id: outboxId, reason: "record:maybe_sent", detail: expect.any(String) }]);

    const outbox = await getOutbox(t, outboxId);
    expect(outbox?.state).toBe("needs_human");

    const event = await getActionEvent(t, eventId);
    expect(event?.resolvedAt).toBeUndefined();

    const seat = await getSeat(t, seatId);
    expect(seat?.activeAttemptId).toBe("A"); // unchanged

    const enrollment = await getEnrollment(t, enrollmentId);
    void enrollment;

    expect(fake.calls.every((c) => c.method === "GET")).toBe(true); // no retry — never a POST
  });

  test("A DEFINITE FAILURE IS NOT REOPENED: outbox needs_human/halt_campaign with a resolved failed event is never selected", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "A" });
    await seedEnrollment(t, seatId, { state: "needs_human", providerId: OURS_LUKA_PROVIDER_ID });
    await seedOutbox(t, seatId, {
      state: "needs_human",
      attemptId: "A",
      stepId: "invite",
      sendingAt: FIXED_NOW - 40 * MIN,
      disposition: "halt_campaign",
    });
    await seedActionEvent(t, seatId, {
      outcome: "failed",
      attemptId: "A",
      chargeAt: FIXED_NOW - 40 * MIN,
      resolvedAt: FIXED_NOW - 39 * MIN,
    });

    // No route armed at all — a definite failure must never be selected in
    // the first place, so no fetch of any kind should be attempted.
    const fake = new FakeUnipile({});
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.attempts.arrived).toBe(0);
    expect(fake.calls).toEqual([]);
  });

  test("AN ALREADY-RESOLVED OUTBOX IS NOT REOPENED: outcome indeterminate but the outbox row already moved to sent", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "A" });
    await seedEnrollment(t, seatId, { state: "invite_sent", providerId: OURS_LUKA_PROVIDER_ID });
    await seedOutbox(t, seatId, {
      state: "sent",
      attemptId: "A",
      stepId: "invite",
      sendingAt: FIXED_NOW - 40 * MIN,
      sentAt: FIXED_NOW - 39 * MIN,
      providerId: OBSERVED_INVITATION_ID,
    });
    await seedActionEvent(t, seatId, {
      outcome: "indeterminate", // a stale actionEvent write an earlier pass never got to
      attemptId: "A",
      chargeAt: FIXED_NOW - 40 * MIN,
    });

    const fake = new FakeUnipile({});
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.attempts.arrived).toBe(0);
    expect(fake.calls).toEqual([]);
  });

  test("HORIZON STILL APPLIES: the same fixture as THE FIX, but chargeAt is only 5 minutes old", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "A", activeAttemptState: "uncertain" });
    await seedEnrollment(t, seatId, {
      state: "invite_indeterminate",
      providerId: OURS_LUKA_PROVIDER_ID,
    });
    await seedOutbox(t, seatId, {
      state: "needs_human",
      attemptId: "A",
      stepId: "invite",
      sendingAt: FIXED_NOW - 5 * MIN,
    });
    await seedActionEvent(t, seatId, {
      outcome: "indeterminate",
      attemptId: "A",
      chargeAt: FIXED_NOW - 5 * MIN,
    });

    const fake = new FakeUnipile(invitationsSentPageAfterFixture(true));
    fake.on("GET", "/users/invite/sent", "invitations_sent_page_after.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.attempts.arrived).toBe(0);
    expect(fake.calls).toEqual([]); // not even inside the horizon — never verified
  });
});

// ===========================================================================
// 1b · THE RECONCILER RUNS UNDER AN EXPLICIT PAUSE (PRD §2.4)
// ===========================================================================

describe("1b. control has no gating effect on the reconciler (PRD §2.4)", () => {
  test("an EXPLICIT global AND seat pause (real control rows, not a missing-row default) does not stop attempt resolution", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-paused" });
    await seedControl(t, "global", { paused: true });
    await seedControl(t, "seat-1", { paused: true });

    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "invite_sending",
      providerId: "provider-paused",
    });
    const outboxId = await seedOutbox(t, seatId, { attemptId: "attempt-paused" });
    const eventId = await seedActionEvent(t, seatId, { attemptId: "attempt-paused" });

    const fake = new FakeUnipile({
      "empty.json": { status: 200, headers: {}, body: page([]), _source: "s" },
      "profile.json": {
        status: 200,
        headers: {},
        body: {
          object: "UserProfile",
          provider: "LINKEDIN",
          provider_id: "provider-paused",
          public_identifier: "provider-paused",
          member_urn: "urn:paused",
          first_name: "A",
          last_name: "B",
          network_distance: "FIRST_DEGREE",
          is_relationship: true,
          is_self: false,
        },
        _source: "s",
      },
    });
    fake.on("GET", "/users/invite/sent", "empty.json");
    fake.on("GET", "/users/relations", "empty.json");
    fake.on("GET", "provider-paused", "profile.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    // The attempt still resolves — a pause is never a reason to leave a
    // seat's lane stuck or a rolling window over-counting an old charge.
    expect(report.attempts.arrived).toBe(1);
    expect(report.attempts.passed).toBe(1);

    const outbox = await getOutbox(t, outboxId);
    expect(outbox?.state).toBe("sent");
    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("sent");
    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("invite_sent"); // STEP_SENT_STATE["invite"]
    const seat = await getSeat(t, seatId);
    expect(seat?.activeAttemptId).toBeUndefined(); // lane cleared despite the pause
  });
});

describe("1c. orphaned poll reservations (review finding: leaked forever, starved the attempt reconciler)", () => {
  test("a stale poll reservation (no actionKey) is swept to a terminal outcome and never reaches selectAttempts", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    // decidePoll's own reservation shape: actionType a poll type, source
    // machine, no actionKey, no attemptId — and stuck `reserved` because
    // the action died before failPoll/applyX ever ran.
    const eventId = await seedActionEvent(t, seatId, {
      actionType: "poll_messages",
      actionKey: undefined,
      attemptId: undefined,
      chargeAt: FIXED_NOW - HORIZON - MIN, // older than the reconcile horizon
      reservedAt: FIXED_NOW - HORIZON - MIN,
    });

    const report = await driveReconcile(t);

    expect(report.orphanedPolls.arrived).toBe(1);
    expect(report.orphanedPolls.resolved).toBe(1);
    // It never occupied the attempts page — a real send/withdraw attempt
    // always carries an actionKey, so this row was never one of those.
    expect(report.attempts.arrived).toBe(0);

    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("failed");
    expect(event?.errorType).toBe("reconcile:orphaned_poll_reservation");
    expect(event?.resolvedAt).toBe(FIXED_NOW);
  });

  test("clearing the orphan BEFORE the attempts step means a real attempt is no longer starved off the same page", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-real" });

    // The oldest reserved row is an orphaned poll — without the fix this
    // fills selectAttempts' own cap page and the real attempt below is
    // never even read this pass.
    await seedActionEvent(t, seatId, {
      actionType: "poll_invites",
      actionKey: undefined,
      attemptId: undefined,
      chargeAt: FIXED_NOW - HORIZON - 2 * MIN,
      reservedAt: FIXED_NOW - HORIZON - 2 * MIN,
    });

    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "invite_sending",
      providerId: "provider-real",
    });
    const outboxId = await seedOutbox(t, seatId, { attemptId: "attempt-real" });
    await seedActionEvent(t, seatId, { attemptId: "attempt-real" });

    const fake = new FakeUnipile({
      "empty.json": { status: 200, headers: {}, body: page([]), _source: "s" },
      "profile.json": {
        status: 200,
        headers: {},
        body: {
          object: "UserProfile",
          provider: "LINKEDIN",
          provider_id: "provider-real",
          public_identifier: "provider-real",
          member_urn: "urn:real",
          first_name: "A",
          last_name: "B",
          network_distance: "FIRST_DEGREE",
          is_relationship: true,
          is_self: false,
        },
        _source: "s",
      },
    });
    fake.on("GET", "/users/invite/sent", "empty.json");
    fake.on("GET", "/users/relations", "empty.json");
    fake.on("GET", "provider-real", "profile.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.orphanedPolls.resolved).toBe(1);
    expect(report.attempts.arrived).toBe(1); // the real attempt WAS read this pass
    expect(report.attempts.passed).toBe(1);

    const outbox = await getOutbox(t, outboxId);
    expect(outbox?.state).toBe("sent");
    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("invite_sent");
  });

  test("a row that resolved between selection and this pass's write is never clobbered", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const eventId = await seedActionEvent(t, seatId, {
      actionType: "poll_messages",
      actionKey: undefined,
      attemptId: undefined,
      chargeAt: FIXED_NOW - HORIZON - MIN,
      reservedAt: FIXED_NOW - HORIZON - MIN,
      // Already resolved by the poll action itself finishing late.
      outcome: "sent",
      resolvedAt: FIXED_NOW - MIN,
      completedAt: FIXED_NOW - MIN,
    });

    const report = await driveReconcile(t);

    expect(report.orphanedPolls.arrived).toBe(0); // no longer "reserved" — never selected
    const event = await getActionEvent(t, eventId);
    expect(event?.outcome).toBe("sent"); // untouched
    expect(event?.resolvedAt).toBe(FIXED_NOW - MIN);
  });
});

// ===========================================================================
// 1d · selectAttempts CAPS AND ORDERING (review findings: "selectAttempts
// can return up to 3x the attempt cap"; "indeterminate attempts are
// re-verified every 30 minutes forever... a newly indeterminate attempt is
// never selected"). Driven directly against the query — no FakeUnipile
// needed, `selectAttempts` makes no network call.
// ===========================================================================

describe("1d. selectAttempts caps and ordering (review findings)", () => {
  test("the union across legs never exceeds `cap`, and the survivors are the OLDEST-overdue rows across ALL legs combined (fix for 'selectAttempts can return up to 3x the attempt cap')", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const cap = 5;

    // Leg 1 ("sending"): 5 rows, the OLDEST candidates of the whole set.
    for (let i = 0; i < 5; i++) {
      await seedOutbox(t, seatId, {
        actionKey: `sending#${i}`,
        attemptId: `sending-attempt-${i}`,
        state: "sending",
        sendingAt: FIXED_NOW - (200 + i) * MIN,
      });
    }
    // Leg 2 ("reserved" actionEvents, each with its own outbox row): 5
    // rows, all NEWER than every leg-1 row above but still past the
    // horizon.
    for (let i = 0; i < 5; i++) {
      const actionKey = `reserved#${i}`;
      await seedOutbox(t, seatId, { actionKey, attemptId: `reserved-attempt-${i}`, state: "claimed" });
      await seedActionEvent(t, seatId, {
        actionKey,
        attemptId: `reserved-attempt-${i}`,
        outcome: "reserved",
        chargeAt: FIXED_NOW - (50 + i) * MIN,
      });
    }

    const rows = await t.query(SELECT_ATTEMPTS_REF, { now: FIXED_NOW, horizonMs: HORIZON, cap });

    // Never more than `cap`, however many candidates exist across legs —
    // 10 real candidates here, `cap` is 5.
    expect(rows.length).toBe(cap);
    // Every survivor is one of the 5 leg-1 rows (the OLDEST-overdue), none
    // of the newer leg-2 rows made the cut.
    expect(rows.every((r) => r.actionKey.startsWith("sending#"))).toBe(true);
  });

  test("a growing backlog of permanently-stuck indeterminate rows never starves a freshly-indeterminate one out of selection (fix for 'a newly indeterminate attempt is never selected')", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    // A backlog bigger than RECONCILE_INDETERMINATE_LEG_CAP, all far older
    // than the fresh row below — under the OLD ascending/oldest-first
    // selection these alone would fill the leg's own capped window every
    // single pass.
    const backlogSize = RECONCILE_INDETERMINATE_LEG_CAP + 5;
    for (let i = 0; i < backlogSize; i++) {
      const actionKey = `stuck#${i}`;
      await seedOutbox(t, seatId, { actionKey, attemptId: `stuck-attempt-${i}`, state: "needs_human" });
      await seedActionEvent(t, seatId, {
        actionKey,
        attemptId: `stuck-attempt-${i}`,
        outcome: "indeterminate",
        chargeAt: FIXED_NOW - (365 * 24 * 60 + i) * MIN, // ~a year old, staggered
      });
    }
    // The fresh row: indeterminate, past the horizon, but far more recent
    // than every backlog row above.
    await seedOutbox(t, seatId, { actionKey: "fresh#0", attemptId: "fresh-attempt-0", state: "needs_human" });
    await seedActionEvent(t, seatId, {
      actionKey: "fresh#0",
      attemptId: "fresh-attempt-0",
      outcome: "indeterminate",
      chargeAt: FIXED_NOW - HORIZON - MIN,
    });

    const rows = await t.query(SELECT_ATTEMPTS_REF, { now: FIXED_NOW, horizonMs: HORIZON, cap: RECONCILE_ATTEMPT_CAP });

    expect(rows.length).toBe(RECONCILE_INDETERMINATE_LEG_CAP); // the leg's own cap, not the whole backlog
    expect(rows.some((r) => r.actionKey === "fresh#0")).toBe(true); // never starved out
    // At least one ancient backlog row was left behind THIS pass — the
    // backlog is bigger than the leg's cap, so it cannot all fit.
    expect(rows.some((r) => r.actionKey.startsWith("stuck#"))).toBe(true);
    expect(rows.length).toBeLessThan(backlogSize + 1);
  });
});

// ===========================================================================
// 2 · FRESHNESS
// ===========================================================================

describe("2. freshness (F6, round two F1)", () => {
  test("a reply-state observation staler than 5 minutes forces a refresh; a FAILED refresh HOLDS the write with sequence:reply_state_stale and writes NOTHING", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "connected",
      chatId: "chat-stale",
      nextDueAt: FIXED_NOW + 10 * MIN, // due within 15 minutes
      replyStateAsOf: FIXED_NOW - 10 * MIN, // stale (budget is 5 min)
    });

    // No route armed for /chats/chat-stale/messages — FakeUnipile throws,
    // unipile.ts's request() turns that into ok:false. No attempts/quarantine
    // rows exist, so this is the only provider call reconcilePass makes.
    const fake = new FakeUnipile({});
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.freshness.arrived).toBe(1);
    expect(report.freshness.passed).toBe(0);
    expect(report.freshness.stops).toEqual([
      { id: `reply_state:${enrollmentId}`, reason: "sequence:reply_state_stale" },
    ]);

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.replyStateAsOf).toBe(FIXED_NOW - 10 * MIN); // UNCHANGED — nothing written
  });

  test("a fresh successful refresh patches replyStateAsOf to the read instant", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "m1_sent",
      chatId: "chat-ok",
      nextDueAt: FIXED_NOW + 5 * MIN,
      replyStateAsOf: FIXED_NOW - 6 * MIN,
    });

    const fake = new FakeUnipile({ "msgs.json": { status: 200, headers: {}, body: page([]), _source: "s" } });
    fake.on("GET", "/messages", "msgs.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.freshness.passed).toBe(1);
    expect(report.freshness.stops).toEqual([]);

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.replyStateAsOf).toBe(FIXED_NOW);
  });

  // 2026-10-08: the hourly seat-health read carries the proxy country. The
  // throwaway's proxy moved AE -> FR silently between 09-18 and 09-24, so a
  // real seat is checked on every read, not only at registration.
  function accountWithCountry(id: string, country: string | null) {
    return {
      object: "Account",
      id,
      name: "<redacted:name>",
      type: "LINKEDIN",
      created_at: "2026-10-08T05:00:00.000Z",
      sources: [{ id: `${id}_MESSAGING`, status: "OK" }],
      groups: [],
      connection_params: { im: { publicIdentifier: "luka-eric-main", ...(country === null ? {} : { proxy: { country } }) } },
    };
  }

  test("a stale seat-health read that shows the proxy in FR pauses the seat's writes (reads go on) and records the country", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileAccountId: "acc-luka", healthCheckedAt: FIXED_NOW - 2 * 60 * MIN });
    const fake = new FakeUnipile({ "acct.json": { status: 200, headers: {}, body: accountWithCountry("acc-luka", "FR"), _source: "s" } });
    fake.on("GET", "/api/v1/accounts/acc-luka", "acct.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.freshness.passed).toBe(1); // the observation itself is fresh
    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("paused");
    expect(seat?.pauseReason).toBe("unipile:proxy_country_mismatch");
    expect(seat?.proxyCountry).toBe("fr");
    expect(seat?.healthCheckedAt).toBe(FIXED_NOW);
  });

  test("the same read showing AE leaves an active seat sending", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { unipileAccountId: "acc-luka", healthCheckedAt: FIXED_NOW - 2 * 60 * MIN });
    const fake = new FakeUnipile({ "acct.json": { status: 200, headers: {}, body: accountWithCountry("acc-luka", "AE"), _source: "s" } });
    fake.on("GET", "/api/v1/accounts/acc-luka", "acct.json");
    vi.stubGlobal("fetch", fake.fetch);

    await driveReconcile(t);

    const seat = await t.run((ctx) => ctx.db.get("seats", seatId));
    expect(seat?.governState).toBe("active");
    expect(seat?.pauseReason).toBeUndefined();
    expect(seat?.proxyCountry).toBe("ae");
  });
});

// ===========================================================================
// 2b · WPU15d: THE ATTRIBUTION HOLD IS RECONCILED
// ===========================================================================
//
// Luka typed a message by hand between m1 and m2. The pre-send read saw it
// while our own m2 claim was in flight, so it was "unresolved" (F4), the
// enrollment was held and beginSend refused m2 (send.test.ts WPU15d (a)).
// The next pass must finish the job: with no attempt of ours left in flight
// the message is a human's, and the enrollment ends.

describe("2b. WPU15d: the attribution hold is reconciled (PRD §6.7, F4)", () => {
  const LUKA_ID = "msg-typed-by-luka";
  const M1_ID = "msg-m1-ours";

  function wireMessage(id: string, isSender: 0 | 1, atMs: number, text: string) {
    return { object: "Message", id, chat_id: "chat-1", account_id: "acc-1", is_sender: isSender, message_type: "MESSAGE", text, timestamp: iso(atMs) };
  }

  /** m1 sent three days ago, m2 due and held on Luka's message; m2's own
   * outbox row released (beginSend refused it on the hold). */
  async function seedHeld(t: T) {
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "m1_sent",
      chatId: "chat-1",
      nextStepId: "m2",
      nextDueAt: FIXED_NOW - 1000,
      replyStateAsOf: FIXED_NOW - 10 * MIN,
      orderAcceptedAt: FIXED_NOW - 10 * DAY,
      acceptDetectedAt: FIXED_NOW - 6 * DAY,
      m1SentAt: FIXED_NOW - 3 * DAY,
      m1MessageId: M1_ID,
      attributionHold: { since: FIXED_NOW - 20 * MIN, reason: "sequence:indeterminate", messageId: LUKA_ID },
      steps: [
        { stepId: "invite", text: "", bodyHash: "h0" },
        { stepId: "m1", text: "thanks for connecting", bodyHash: "h1" },
        { stepId: "m2", text: "following up on this", bodyHash: "h2" },
      ],
    });
    await seedOutbox(t, seatId, {
      actionKey: "camp-1#person-1#m1",
      actionType: "message",
      stepId: "m1",
      state: "sent",
      attemptId: "attempt-m1",
      claimedAt: FIXED_NOW - 3 * DAY,
      sendingAt: FIXED_NOW - 3 * DAY,
      sentAt: FIXED_NOW - 3 * DAY,
      providerId: M1_ID,
      bodyHash: "h1",
    });
    await seedOutbox(t, seatId, {
      actionKey: "camp-1#person-1#m2",
      actionType: "message",
      stepId: "m2",
      state: "released",
      attemptId: "attempt-m2",
      claimedAt: FIXED_NOW - 20 * MIN,
      sendingAt: undefined,
      bodyHash: "h2",
    });
    await t.run((ctx) =>
      ctx.db.insert("messages", {
        seatId,
        chatId: "chat-1",
        messageId: LUKA_ID,
        enrollmentId,
        isSender: true,
        messageType: "MESSAGE",
        text: "saw your post on turnover, free for a quick call?",
        sentAt: FIXED_NOW - 25 * MIN,
        source: "unresolved",
        attributionResolvedAt: FIXED_NOW - 20 * MIN,
        expiresAt: FIXED_NOW + 365 * DAY,
      }),
    );
    const fake = new FakeUnipile({
      "chat.json": {
        status: 200,
        headers: {},
        body: page([
          wireMessage(LUKA_ID, 1, FIXED_NOW - 25 * MIN, "saw your post on turnover, free for a quick call?"),
          wireMessage(M1_ID, 1, FIXED_NOW - 3 * DAY, "thanks for connecting"),
        ]),
        _source: "synthetic",
      },
    });
    fake.on("GET", "/chats/chat-1/messages", "chat.json");
    vi.stubGlobal("fetch", fake.fetch);
    return { seatId, enrollmentId, fake };
  }

  test("(c) no attempt of ours left in flight: the held message is a human's, the enrollment ends in human takeover, no further steps", async () => {
    const t = newT();
    const { enrollmentId, fake } = await seedHeld(t);

    const report = await driveReconcile(t);

    expect(fake.calls.filter((c) => c.method === "GET")).toHaveLength(1);
    expect(fake.calls.filter((c) => c.method === "POST")).toHaveLength(0);
    expect(report.freshness.passed).toBe(1);

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.attributionHold).toBeUndefined();
    expect(enrollment?.state).toBe("replied"); // PRD §6.7: treated exactly like a reply
    expect(enrollment?.stopReason).toBe("sequence:replied");
    expect(enrollment?.endedAt).toBe(FIXED_NOW);
    expect(enrollment?.nextStepId).toBeUndefined(); // nothing left for the tick to pick
    expect(enrollment?.nextDueAt).toBeUndefined();
    const luka = await t.run((ctx) => ctx.db.query("messages").withIndex("by_messageId", (q) => q.eq("messageId", LUKA_ID)).unique());
    expect(luka?.source).toBe("human");
  });
});

// ===========================================================================
// 3 · THE RESTORE QUARANTINE
// ===========================================================================

describe("3. the restore quarantine (round two F7)", () => {
  test("a quarantined step with NO surviving outbox row is never cleared by elapsed time and is never re-sent without positive evidence (100 passes over 30 days)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "connected",
      quarantineState: "quarantined",
      quarantinedAt: FIXED_NOW,
      nextStepId: "m1",
      nextDueAt: FIXED_NOW - 1000,
      providerId: "provider-q",
      chatId: undefined,
      steps: [
        { stepId: "invite", text: "hi", bodyHash: "h0" },
        { stepId: "m1", text: "thanks for connecting", bodyHash: "h1" },
      ],
    });
    // Deliberately NO outbox row for this actionKey — proves the set holds
    // even with hasSurvivingOutboxRow === false.

    const preCheck = await t.query(SELECT_QUARANTINED_REF, { now: FIXED_NOW, cap: 25 });
    const row = preCheck.find((r) => r.enrollmentId === enrollmentId);
    expect(row?.hasSurvivingOutboxRow).toBe(false);
    expect(row?.dueSteps).toEqual([{ stepId: "m1", expectedAt: FIXED_NOW - 1000, text: "thanks for connecting" }]);

    const fake = new FakeUnipile({ "empty.json": { status: 200, headers: {}, body: page([]), _source: "s" } });
    fake.on("GET", "/chats", "empty.json"); // no chat ever found for provider-q
    vi.stubGlobal("fetch", fake.fetch);

    for (let i = 0; i < 100; i++) {
      vi.setSystemTime(FIXED_NOW + Math.floor((i * 30 * DAY) / 100));
      const now = Date.now();
      // Re-seed a fresh seat health clock every iteration so the seat_health
      // freshness path (irrelevant to this test) never surfaces a spurious
      // stop that would pollute the ledger-law shape being exercised here.
      await t.run((ctx) => ctx.db.patch("seats", seatId, { healthCheckedAt: now }));
      await driveReconcile(t, { now });
    }

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.quarantineState).toBe("quarantined"); // NEVER cleared by a clock
    expect(enrollment?.state).toBe("connected"); // never moved

    const survivingOutbox = await t.run((ctx) =>
      ctx.db
        .query("outbox")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", "camp-1#person-1#m1"))
        .unique(),
    );
    expect(survivingOutbox).toBeNull(); // never re-sent
  });

  test("positive provider evidence clears the quarantined step with no second send", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "connected",
      quarantineState: "quarantined",
      quarantinedAt: FIXED_NOW,
      nextStepId: "m1",
      nextDueAt: FIXED_NOW - 1000,
      providerId: "provider-q2",
      steps: [
        { stepId: "invite", text: "hi", bodyHash: "h0" },
        { stepId: "m1", text: "thanks for connecting", bodyHash: "h1" },
      ],
    });

    const fake = new FakeUnipile({
      "chats.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "Chat",
            id: "chat-found",
            account_id: "acc-1",
            account_type: "LINKEDIN",
            provider_id: "acc-1",
            attendee_provider_id: "provider-q2",
            timestamp: iso(FIXED_NOW - 2 * DAY),
            type: 0,
            folder: [],
            name: null,
            muted_until: null,
            unread: 0,
            unread_count: 0,
            archived: 0,
            read_only: 0,
            pinned: 0,
          },
        ]),
        _source: "s",
      },
      "messages.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "Message",
            id: "msg-q-1",
            chat_id: "chat-found",
            account_id: "acc-1",
            is_sender: 1,
            message_type: "MESSAGE",
            text: "thanks for connecting",
            timestamp: iso(FIXED_NOW - DAY),
            seen: 0,
            delivered: 1,
            hidden: 0,
            deleted: 0,
            edited: 0,
            is_event: 0,
          },
        ]),
        _source: "s",
      },
    });
    fake.on("GET", "/messages", "messages.json");
    fake.on("GET", "/chats", "chats.json");
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    expect(report.quarantine.arrived).toBe(1);
    expect(report.quarantine.passed).toBe(1);
    expect(report.quarantine.stops).toEqual([]);

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.quarantineState).toBe("cleared");
    expect(enrollment?.state).toBe("m1_sent");

    const outbox = await t.run((ctx) =>
      ctx.db
        .query("outbox")
        .withIndex("by_actionKey", (q) => q.eq("actionKey", "camp-1#person-1#m1"))
        .unique(),
    );
    expect(outbox?.state).toBe("sent");
    expect(outbox?.noRetry).toBe(true); // NO SECOND SEND, ever
    expect(outbox?.providerId).toBe("msg-q-1");
  });
});

// ===========================================================================
// 4 · THE ATTIO MIRROR REPAIR
// ===========================================================================

describe("4. the Attio mirror repair (second-pass G4/G9)", () => {
  test("repairMirrors is a mutation, issues zero fetches, selects oldest-first, bounded, and schedules at most RECONCILE_MIRROR_CAP jobs", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const oldest = await seedActionEvent(t, seatId, {
      outcome: "sent",
      actionKey: "camp-1#p1#invite",
      chargeAt: FIXED_NOW - 55 * MIN,
    });
    const middle = await seedActionEvent(t, seatId, {
      outcome: "sent",
      actionKey: "camp-1#p2#invite",
      chargeAt: FIXED_NOW - 45 * MIN,
    });
    const newest = await seedActionEvent(t, seatId, {
      outcome: "sent",
      actionKey: "camp-1#p3#invite",
      chargeAt: FIXED_NOW - 35 * MIN,
    });

    const fetchMock = vi.fn(() => {
      throw new Error("repairMirrors must never fetch — it is a mutation");
    });
    vi.stubGlobal("fetch", fetchMock);

    const full = await t.mutation(REPAIR_MIRRORS_REF, { now: FIXED_NOW, horizonMs: HORIZON, cap: 10, schedule: false });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(full.arrived).toBe(3);
    expect(full.candidates).toEqual([oldest, middle, newest]); // oldest first

    const capped = await t.mutation(REPAIR_MIRRORS_REF, {
      now: FIXED_NOW,
      horizonMs: HORIZON,
      cap: RECONCILE_MIRROR_CAP,
      schedule: true,
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(capped.arrived).toBe(RECONCILE_MIRROR_CAP);
    expect(capped.scheduled).toBe(RECONCILE_MIRROR_CAP);
    expect(capped.candidates).toEqual([oldest]);
  });

  test("2026-10-19 A3: an older poll actionEvent in the window never takes the one repair slot from a send", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedActionEvent(t, seatId, { outcome: "sent", actionType: "poll_invites", actionKey: undefined, chargeAt: FIXED_NOW - 58 * MIN });
    await seedActionEvent(t, seatId, { outcome: "sent", actionType: "profile_view", chargeAt: FIXED_NOW - 57 * MIN });
    const invite = await seedActionEvent(t, seatId, { outcome: "sent", actionKey: "camp-1#p9#invite", chargeAt: FIXED_NOW - 40 * MIN });

    const r = await t.mutation(REPAIR_MIRRORS_REF, { now: FIXED_NOW, horizonMs: HORIZON, cap: RECONCILE_MIRROR_CAP, schedule: true });
    expect(r.candidates).toEqual([invite]);
    expect(r.scheduled).toBe(1);
  });
});

// ===========================================================================
// 5 · INSTRUMENTATION
// ===========================================================================

describe("5. instrumentation (F12, round two F6)", () => {
  test("withdrawing seventy of a hundred pending invitations leaves the measured accept rate UNCHANGED; withdrawals report on their own line; an immature invitation is in neither numerator nor denominator", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    for (let i = 0; i < 30; i++) {
      await seedObservedInvitation(t, seatId, {
        invitedUserId: `accepted-${i}`,
        sentAt: FIXED_NOW - 10 * DAY,
        resolution: "accepted",
        resolutionSource: "relations_poll",
        acceptConfirmedAt: FIXED_NOW - 9 * DAY,
      });
    }
    for (let i = 0; i < 70; i++) {
      await seedObservedInvitation(t, seatId, {
        invitedUserId: `withdrawn-${i}`,
        sentAt: FIXED_NOW - 10 * DAY,
        resolution: "withdrawn",
        withdrawnBy: "human",
        resolvedAt: FIXED_NOW - 8 * DAY,
      });
    }
    // One immature invitation: too young to be mature, never accepted.
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "immature-1",
      sentAt: FIXED_NOW - 1 * DAY,
      resolution: "unknown",
    });

    const instr = await t.query(INSTRUMENTATION_REF, { now: FIXED_NOW, windowDays: 30, controlledAccepts: [] });

    expect(instr.acceptCohort.denominator).toBe(100); // 30 accepted + 70 withdrawn, immature excluded
    expect(instr.acceptCohort.numerator).toBe(30);
    expect(instr.acceptCohort.value).toBeCloseTo(0.3); // UNCHANGED by the withdrawals
    expect(instr.acceptCohort.withdrawnInDenominator).toBe(70);
    expect(instr.acceptCohort.immatureExcluded).toBe(1);

    expect(instr.withdrawnBy).toEqual({ machine: 0, human: 70 }); // its own reported line
  });

  test("an accept confirmed by poll with no webhook inside 24 hours is counted in the webhook loss rate, denominator printed, never rendered as a percent", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    // 3 accepts confirmed straight from the webhook path — never checked
    // against webhookReceipts at all.
    for (let i = 0; i < 3; i++) {
      await seedObservedInvitation(t, seatId, {
        invitedUserId: `webhook-${i}`,
        sentAt: FIXED_NOW - 5 * DAY,
        resolution: "accepted",
        resolutionSource: "webhook",
        acceptConfirmedAt: FIXED_NOW - 4 * DAY,
      });
    }
    // 1 accept confirmed by poll with NO matching webhook receipt anywhere.
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "poll-only-1",
      sentAt: FIXED_NOW - 5 * DAY,
      resolution: "accepted",
      resolutionSource: "relations_poll",
      acceptConfirmedAt: FIXED_NOW - 4 * DAY,
    });

    const instr = await t.query(INSTRUMENTATION_REF, { now: FIXED_NOW, windowDays: 30 });

    expect(instr.acceptsConfirmed).toBe(4);
    expect(instr.acceptsConfirmedByPollOnly).toBe(1);
    expect(instr.webhookLoss).toEqual({ numerator: 1, denominator: 4, text: "1 of 4" });
    expect(instr.webhookLoss.text).not.toContain("%");
  });

  test("detection lag is computed ONLY from controlled accepts with logged acceptance times, never mixed with organic invite-to-accept time", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    const loggedAcceptAt = FIXED_NOW - 4 * DAY;
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "controlled-1",
      sentAt: FIXED_NOW - 5 * DAY,
      resolution: "accepted",
      resolutionSource: "already_connected",
      acceptConfirmedAt: loggedAcceptAt + 90_000, // 90s detection lag
    });
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "organic-1",
      sentAt: FIXED_NOW - 6 * DAY,
      resolution: "accepted",
      resolutionSource: "relations_poll",
      acceptConfirmedAt: FIXED_NOW - 3 * DAY, // 3 days invite-to-accept, pure recipient behaviour
    });

    const instr = await t.query(INSTRUMENTATION_REF, {
      now: FIXED_NOW,
      windowDays: 30,
      controlledAccepts: [{ providerId: "controlled-1", loggedAcceptAt }],
    });

    expect(instr.detectionLag.n).toBe(1);
    expect(instr.detectionLag.recipients).toBe(1);
    expect(instr.detectionLag.samples).toEqual([90_000]);
    expect(instr.detectionLag.p50).toBe(90_000);

    expect(instr.inviteToAcceptOrganic.n).toBe(1);
    expect(instr.inviteToAcceptOrganic.samples).not.toContain(90_000);
    expect(instr.inviteToAcceptOrganic.samples[0]).toBe(3 * DAY);
  });

  test("a genuine relation.new receipt naming this providerId within 24h removes that accept from webhook loss; a receipt for someone else does not (real join, not the resolutionSource shortcut)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    // All 4 confirmed by POLL (never by the "resolutionSource === webhook"
    // shortcut) so every one of them actually walks receiptReferencesProvider.
    for (let i = 0; i < 4; i++) {
      await seedObservedInvitation(t, seatId, {
        invitedUserId: `mature-${i}`,
        sentAt: FIXED_NOW - 8 * DAY,
        resolution: "accepted",
        resolutionSource: "relations_poll",
        acceptConfirmedAt: FIXED_NOW - 7 * DAY,
      });
    }
    // Three genuine matches: type relation.new, providerId embedded in the
    // raw payload, receivedAt inside 24h of acceptConfirmedAt.
    for (let i = 0; i < 3; i++) {
      await seedWebhookReceipt(t, {
        type: "relation.new",
        raw: JSON.stringify({ event: "relation.new", data: { invited_user_id: `mature-${i}` } }),
        receivedAt: FIXED_NOW - 7 * DAY + 60_000,
      });
    }
    // A receipt that exists but names someone else — must not accidentally
    // clear mature-3's loss count.
    await seedWebhookReceipt(t, {
      type: "relation.new",
      raw: JSON.stringify({ event: "relation.new", data: { invited_user_id: "someone-else" } }),
      receivedAt: FIXED_NOW - 7 * DAY,
    });

    const instr = await t.query(INSTRUMENTATION_REF, { now: FIXED_NOW, windowDays: 30 });

    expect(instr.acceptsConfirmed).toBe(4);
    expect(instr.acceptsConfirmedByPollOnly).toBe(1); // only mature-3 has no matching receipt
    expect(instr.webhookLoss).toEqual({ numerator: 1, denominator: 4, text: "1 of 4" });
  });

  test("a webhookReceipts row with malformed JSON raw is treated as unknown (never a match) and never throws", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    await seedObservedInvitation(t, seatId, {
      invitedUserId: "mature-broken",
      sentAt: FIXED_NOW - 8 * DAY,
      resolution: "accepted",
      resolutionSource: "relations_poll",
      acceptConfirmedAt: FIXED_NOW - 7 * DAY,
    });
    // Deliberately malformed — receiptReferencesProvider must catch the
    // JSON.parse throw and answer false, never propagate.
    await seedWebhookReceipt(t, {
      type: "relation.new",
      raw: "{not valid json",
      receivedAt: FIXED_NOW - 7 * DAY,
    });

    await expect(t.query(INSTRUMENTATION_REF, { now: FIXED_NOW, windowDays: 30 })).resolves.not.toThrow();
    const instr = await t.query(INSTRUMENTATION_REF, { now: FIXED_NOW, windowDays: 30 });
    expect(instr.acceptsConfirmed).toBe(1);
    expect(instr.acceptsConfirmedByPollOnly).toBe(1); // malformed receipt never counts as a match
    expect(instr.webhookLoss).toEqual({ numerator: 1, denominator: 1, text: "1 of 1" });
  });
});

// ===========================================================================
// 6 · THE LEDGER LAW
// ===========================================================================

describe("6. the ledger law", () => {
  test("every stage's arrived === passed + stops.length", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-ok" });

    // One attempt that resolves.
    await seedEnrollment(t, seatId, { state: "invite_sending", providerId: "provider-ok" });
    await seedOutbox(t, seatId, { attemptId: "attempt-ok" });
    await seedActionEvent(t, seatId, { attemptId: "attempt-ok" });

    // One stale freshness row that fails to refresh.
    const enrollment2 = await seedEnrollment(t, seatId, {
      enrollmentId: "camp-1#person-2",
      personId: "person-2",
      state: "connected",
      chatId: "chat-2",
      nextDueAt: FIXED_NOW + 1 * MIN,
      replyStateAsOf: undefined,
      steps: [{ stepId: "invite", text: "hi", bodyHash: "h0" }],
    });

    const fake = new FakeUnipile({
      "invites.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "InvitationSent",
            id: "inv-ok-1",
            date: "Sent today",
            parsed_datetime: iso(FIXED_NOW - 44 * MIN),
            invitation_text: null,
            invited_user: "provider-ok",
            invited_user_id: "provider-ok",
            invited_user_public_id: "provider-ok",
          },
        ]),
        _source: "s",
      },
    });
    fake.on("GET", "/users/invite/sent", "invites.json");
    // No route for /messages -> the reply_state refresh fails -> a stop.
    vi.stubGlobal("fetch", fake.fetch);

    const report = await driveReconcile(t);

    for (const stage of [report.attempts, report.freshness, report.quarantine]) {
      expect(stage.arrived).toBe(stage.passed + stage.stops.length);
    }
    expect(report.attempts.arrived).toBe(1);
    expect(report.attempts.passed).toBe(1);
    expect(report.freshness.arrived).toBe(1);
    expect(report.freshness.stops[0]?.reason).toBe("sequence:reply_state_stale");
    void enrollment2;
  });
});
