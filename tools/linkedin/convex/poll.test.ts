// poll.test.ts — WPU5 unit U3's own tests for the one paging action, the
// three governed polls, the high-water-mark fold and the run report. Ground
// truth: PRD §6.1-§6.5, §6.7, §3.6, §2.3's poll cadence row; note 05 §5.2;
// note 02 §(c.2), §(c.3), §(d); note 08 §2.3, §4.1, §8.3.
//
// House style from control.test.ts / detect.test.ts / reconcile.test.ts:
// convexTest(schema, import.meta.glob), FakeUnipile with SYNTHETIC fixtures
// built inline (never a file under tools/linkedin/fixtures/), minimal valid
// docs per table with everything not under test at its smallest valid
// value. `internal.poll.*` is used directly (poll.ts is already in
// `_generated/api.d.ts`'s module list) — every test drives `detect.ts`'s
// sibling mutations (`resolveAccept`, `attributeMessage`) indirectly,
// through `run()`, and checks their effect on `enrollments`/`messages`
// rather than calling them bare (detect.test.ts owns their own contract).
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import { internal } from "./_generated/api";
import type { Id } from "./_generated/dataModel";
import { FakeUnipile } from "./fakeUnipile";
import { makeRng, uniformInt } from "./pacing";
import {
  POLL_INTERVAL_MS,
  POLL_OFFSET_MAX_MS,
  DEEP_WALK_INTERVAL_MS,
  pollCooldownUntil,
  parseCursor,
  formatCursor,
} from "./poll";
import { dedupeKey } from "./http";

const modules = import.meta.glob("./**/*.*s");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;
const FIXED_NOW = Date.UTC(2026, 8, 18, 12, 0, 0); // 2026-09-18T12:00:00Z, a Friday

function iso(ms: number): string {
  return new Date(ms).toISOString();
}

function page(items: unknown[], cursor: string | null = null) {
  return { items, cursor };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
  // `_generated/server`'s `env` is literally `process.env` (unipile.ts's
  // `loadConfigFromEnv` reads `env.UNIPILE_DSN`/`env.UNIPILE_API_KEY`
  // through it) — `run()` calls it once per seat and once more for the
  // reconciler's shared config, so every test that drives `run()` needs
  // these set, whether or not it ends up exercising a real network call
  // (FakeUnipile intercepts `fetch` regardless of what baseUrl/apiKey say).
  vi.stubEnv("UNIPILE_DSN", "api.unipile.test:1234");
  vi.stubEnv("UNIPILE_API_KEY", "test-key");
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

// ---------------------------------------------------------------------------
// Fixtures — one minimal valid document per table, house style matching
// control.test.ts / reconcile.test.ts. Every seat carries real caps: unlike
// those two files' own `caps: {}` default, `decidePoll` ALWAYS builds a
// full `SeatDescriptor` (even for a read), so `validateSeat` requires
// invite/message/profile_view to be well formed on every seat this file
// seeds.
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
    rampStageStartedOn: "2026-09-18",
    timezone: "Asia/Dubai",
    activeDays: [1, 2, 3, 4, 5],
    caps: {
      invite: { dayMax: 16, weekMax: 80, hardStopDay: 20, hardStopWeek: 90, randomisationFloorPct: 80 },
      message: { dayMax: 25, hardStopDay: 30, randomisationFloorPct: 80 },
      profile_view: { dayMax: 30, hardStopDay: 50, randomisationFloorPct: 80 },
    },
    humanReserve: 8,
    proxyCountry: "ae",
    fence: 0,
    attemptsStarted: 0,
    attemptsResolved: 0,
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

async function getSeat(t: T, seatId: Id<"seats">) {
  return await t.run((ctx) => ctx.db.get("seats", seatId));
}

function observedInvitationDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    seatId,
    invitedUserId: "member-1",
    firstSeenAt: FIXED_NOW - DAY,
    sentAt: FIXED_NOW - DAY,
    lastSeenPendingAt: FIXED_NOW - DAY,
    coverageAtLastSeen: "full",
    ...overrides,
  } as any;
}

async function seedObservedInvitation(t: T, seatId: Id<"seats">, overrides: Record<string, unknown> = {}) {
  return await t.run((ctx) => ctx.db.insert("observedInvitations", observedInvitationDoc(seatId, overrides)));
}

function outboxDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    actionKey: "camp-1#person-1#invite",
    seatId,
    actionType: "invite",
    stepId: "invite",
    state: "sent",
    attemptId: "attempt-1",
    fence: 0,
    claimedAt: FIXED_NOW - 2 * HOUR,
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

function enrollmentDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-1",
    state: "invite_sent",
    stateSince: FIXED_NOW - DAY,
    updatedAt: FIXED_NOW - DAY,
    nextDueAt: FIXED_NOW + 100 * DAY,
    publicIdentifier: "public-1",
    profileUrl: "https://linkedin.com/in/person-1",
    steps: [{ stepId: "invite", text: "hi there", bodyHash: "hash-invite" }],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "sha256-1",
    orderAcceptedAt: FIXED_NOW - DAY,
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

async function getEnrollment(t: T, id: Id<"enrollments">) {
  return await t.run((ctx) => ctx.db.get("enrollments", id));
}

function countRows<Table extends "observedInvitations" | "messages" | "decisions" | "actionEvents">(
  t: T,
  table: Table,
) {
  return t.run((ctx) => ctx.db.query(table).collect());
}

// WPU10 U4: same `_scheduled_functions` inspection idiom as attio.test.ts's
// own `scheduledSlackAlerts` — reads back what applyInvitations's
// disappearance pass scheduled, without any network call. `scheduledTime`
// is surfaced too (review fix: overflow mirrors are staggered, not dropped,
// so a test needs to tell an immediate batch from a later one apart).
async function scheduledMirrorEvents(t: T): Promise<Array<{ args: Record<string, unknown>; scheduledTime: number }>> {
  return await t.run(async (ctx) => {
    const rows = await ctx.db.system.query("_scheduled_functions").collect();
    return rows
      .filter((r) => r.name === "attio:mirrorEvent")
      .map((r) => ({
        args: (Array.isArray(r.args) ? (r.args[0] as Record<string, unknown>) : {}) ?? {},
        scheduledTime: r.scheduledTime,
      }));
  });
}

// ===========================================================================
// 0 · Pure helpers
// ===========================================================================

describe("0. pure helpers", () => {
  test("parseCursor/formatCursor round-trip; a malformed cursor throws", () => {
    expect(parseCursor(undefined)).toEqual({ seatIndex: 0, typeIndex: 0 });
    expect(parseCursor(formatCursor(3, 2))).toEqual({ seatIndex: 3, typeIndex: 2 });
    expect(() => parseCursor("nope")).toThrow();
    expect(() => parseCursor("1|-1")).toThrow();
    expect(() => parseCursor("x|1")).toThrow();
  });

  test("pollCooldownUntil: null when never polled; otherwise lastPolledAt + interval + a seeded offset", () => {
    expect(
      pollCooldownUntil({ seatId: "s1", type: "poll_invites", lastPolledAt: null, localDate: "2026-09-18" }),
    ).toBeNull();

    const lastPolledAt = FIXED_NOW - HOUR;
    const result = pollCooldownUntil({
      seatId: "s1",
      type: "poll_invites",
      lastPolledAt,
      localDate: "2026-09-18",
    });
    const rng = makeRng("s1|poll_invites|2026-09-18");
    const expectedOffset = uniformInt(rng, 0, POLL_OFFSET_MAX_MS.poll_invites);
    expect(result).toBe(lastPolledAt + POLL_INTERVAL_MS.poll_invites + expectedOffset);

    // The offset is redrawn every seat-local day — two different dates draw
    // (almost certainly) two different cooldowns for the same seat/type.
    const otherDay = pollCooldownUntil({
      seatId: "s1",
      type: "poll_invites",
      lastPolledAt,
      localDate: "2026-09-19",
    });
    expect(otherDay).not.toBe(result);
  });
});

// ===========================================================================
// 1 · decidePoll — the governed gate
// ===========================================================================

describe("1. decidePoll", () => {
  test("never polled -> allow, inserts an actionEvents row, patches pollState.lastPolledAt", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    const result = await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_invites",
      now: FIXED_NOW,
      localDate: "2026-09-18",
    });

    expect(result.allow).toBe(true);
    expect(result.eventId).not.toBeNull();

    const events = await countRows(t, "actionEvents");
    expect(events).toHaveLength(1);
    expect(events[0].outcome).toBe("reserved");
    expect(events[0].actionType).toBe("poll_invites");

    const seat = await getSeat(t, seatId);
    expect(seat?.pollState.poll_invites?.lastPolledAt).toBe(FIXED_NOW);
  });

  test("ALWAYS inserts a decisions row, allowed or not (invariant I2)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "provisioning" });

    await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_invites",
      now: FIXED_NOW,
      localDate: "2026-09-18",
    });

    const decisions = await countRows(t, "decisions");
    expect(decisions).toHaveLength(1);
    expect(decisions[0].verdict).toBe("halt");
    expect(decisions[0].reason).toBe("govern:seat_not_live");
  });

  test("polled recently -> defer govern:poll_cooldown with the seeded nextEligibleAt", async () => {
    const t = newT();
    const lastPolledAt = FIXED_NOW - MIN; // an hour hasn't passed yet
    const seatId = await seedSeat(t, { pollState: { poll_invites: { coverage: "full", lastPolledAt } } });

    const result = await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_invites",
      now: FIXED_NOW,
      localDate: "2026-09-18",
    });

    expect(result.allow).toBe(false);
    expect(result.reason).toBe("govern:poll_cooldown");
    expect(result.nextEligibleAt).toBe(
      pollCooldownUntil({ seatId: "seat-1", type: "poll_invites", lastPolledAt, localDate: "2026-09-18" }),
    );
  });

  test("a poll keeps running under a global pause AND a halted seat (PRD §2.4, invariant I16)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { governState: "halted" });
    await t.run((ctx) =>
      ctx.db.insert("control", { scope: "global", paused: true, dryRun: false, maxActionsPerTick: 1, updatedAt: FIXED_NOW }),
    );

    const result = await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_invites",
      now: FIXED_NOW,
      localDate: "2026-09-18",
    });

    expect(result.allow).toBe(true);
  });

  test("deepWalkDue is true only once per 24h per seat, for poll_relations only", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    const first = await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_relations",
      now: FIXED_NOW,
      localDate: "2026-09-18",
    });
    expect(first.deepWalkDue).toBe(true); // never walked before

    await t.run((ctx) =>
      ctx.db.patch("seats", seatId, {
        pollState: { poll_relations: { coverage: "full", lastPolledAt: FIXED_NOW, lastDeepWalkAt: FIXED_NOW } },
      }),
    );

    const soonAfter = await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_relations",
      now: FIXED_NOW + DEEP_WALK_INTERVAL_MS - MIN,
      localDate: "2026-09-19",
    });
    expect(soonAfter.deepWalkDue).toBe(false);

    // decidePoll's own ALLOW branch just advanced lastPolledAt (re-arming
    // its own 4h+offset cooldown from that new instant) — reset it directly
    // so the NEXT call below is testing the 24h deep-walk clock alone, not
    // tangled up with the ordinary poll cooldown this test isn't about.
    await t.run((ctx) =>
      ctx.db.patch("seats", seatId, {
        pollState: {
          poll_relations: { coverage: "full", lastPolledAt: FIXED_NOW, lastDeepWalkAt: FIXED_NOW },
        },
      }),
    );

    const dayLater = await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_relations",
      now: FIXED_NOW + DEEP_WALK_INTERVAL_MS + MIN,
      localDate: "2026-09-19",
    });
    expect(dayLater.deepWalkDue).toBe(true);
  });

  test("poll_relations actionEvents in any rolling hour never exceed 4 (48 half-hourly passes over 24h)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    const allowedAt: number[] = [];
    for (let i = 0; i < 48; i++) {
      const now = FIXED_NOW + i * 30 * MIN;
      const localDate = new Date(now).toISOString().slice(0, 10);
      const result = await t.mutation(internal.poll.decidePoll, { seatId, type: "poll_relations", now, localDate });
      if (result.allow) allowedAt.push(now);
    }

    // 4-hour cadence over 24h caps out at 6 total; check every rolling
    // 1-hour window too, directly, since that is the literal invariant.
    expect(allowedAt.length).toBeLessThanOrEqual(6);
    for (const at of allowedAt) {
      const inWindow = allowedAt.filter((x) => x > at - HOUR && x <= at).length;
      expect(inWindow).toBeLessThanOrEqual(4);
    }
  });
});

// ===========================================================================
// 2 · applyInvitations — the high-water-mark fold
// ===========================================================================

describe("2. applyInvitations", () => {
  async function decideAndGetEventId(t: T, seatId: Id<"seats">, now: number): Promise<Id<"actionEvents">> {
    const d = await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_invites",
      now,
      localDate: new Date(now).toISOString().slice(0, 10),
    });
    if (d.eventId === null) {
      throw new Error(`decideAndGetEventId: decidePoll deferred/halted (reason ${d.reason}) — pick a later 'now'`);
    }
    return d.eventId;
  }

  test("2026-10-19 S3: an invitations poll refreshes the seat's 30-day accept rate from observedInvitations", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { acceptRate30d: 0, acceptDenominator30d: 0 });
    for (let i = 0; i < 30; i++) {
      await seedObservedInvitation(t, seatId, {
        invitedUserId: `member-${i}`,
        sentAt: FIXED_NOW - 10 * DAY,
        ...(i < 3 ? { acceptConfirmedAt: FIXED_NOW - 9 * DAY, resolution: "accepted", resolvedAt: FIXED_NOW - 9 * DAY } : {}),
      });
    }
    await seedObservedInvitation(t, seatId, { invitedUserId: "member-old", sentAt: FIXED_NOW - 40 * DAY }); // outside 30 days
    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    await t.mutation(internal.poll.applyInvitations, { seatId, eventId, items: [], cursor: null, coverage: "partial", now: FIXED_NOW });
    const seat = await getSeat(t, seatId);
    expect(seat?.acceptDenominator30d).toBe(30);
    expect(seat?.acceptRate30d).toBeCloseTo(0.1);
  });

  test("re-running the SAME invitation poll writes zero new rows; firstSeenAt is byte-identical", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);

    const items = Array.from({ length: 5 }, (_, i) => ({
      id: `inv-${i}`,
      invitedUserId: `member-${i}`,
      sentAt: FIXED_NOW - HOUR,
    }));

    const first = await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items,
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });
    expect(first.inserted).toBe(5);
    expect(first.updated).toBe(0);

    const firstRows = await countRows(t, "observedInvitations");
    const firstSeenById = new Map(firstRows.map((r) => [r.invitedUserId, r.firstSeenAt]));

    // 2 hours later: safely past poll_invites' 1h cooldown plus its up-to-20m
    // random offset, so the second decidePoll call is guaranteed to allow.
    const laterNow = FIXED_NOW + 2 * HOUR;
    const eventId2 = await decideAndGetEventId(t, seatId, laterNow);
    const second = await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId: eventId2,
      items,
      cursor: null,
      coverage: "full",
      now: laterNow,
    });

    expect(second.inserted).toBe(0); // zero NEW rows
    expect(second.updated).toBe(5);

    const secondRows = await countRows(t, "observedInvitations");
    expect(secondRows).toHaveLength(5);
    for (const row of secondRows) {
      expect(row.firstSeenAt).toBe(firstSeenById.get(row.invitedUserId)); // byte-identical
    }
  });

  test("5 of 30 vanish: count does NOT drop, resolution is set to 'unknown' on those 5, NEVER 'accepted'", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);

    const all30 = Array.from({ length: 30 }, (_, i) => ({
      id: `inv-${i}`,
      invitedUserId: `member-${i}`,
      sentAt: FIXED_NOW - HOUR,
    }));
    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: all30,
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });

    const remaining25 = all30.slice(5); // the first 5 vanished
    const laterNow = FIXED_NOW + 2 * HOUR;
    const eventId2 = await decideAndGetEventId(t, seatId, laterNow);
    const result = await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId: eventId2,
      items: remaining25,
      cursor: null,
      coverage: "full",
      now: laterNow,
    });

    expect(result.resolvedUnknown).toBe(5);

    const rows = await countRows(t, "observedInvitations");
    expect(rows).toHaveLength(30); // COUNT UNCHANGED — no row deleted

    const vanished = rows.filter((r) => Number(r.invitedUserId.split("-")[1]) < 5);
    expect(vanished).toHaveLength(5);
    for (const row of vanished) {
      expect(row.resolution).toBe("unknown"); // NEVER "accepted"
      expect(row.resolvedAt).toBe(FIXED_NOW + 2 * HOUR);
    }
    const stillPending = rows.filter((r) => Number(r.invitedUserId.split("-")[1]) >= 5);
    for (const row of stillPending) {
      expect(row.resolution).toBeUndefined();
    }
  });

  test("a partial page leaves unseen rows in their PREVIOUS state and does NOT advance the cursor", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "member-old",
      lastSeenPendingAt: FIXED_NOW - DAY,
      coverageAtLastSeen: "full",
    });
    await t.run((ctx) =>
      ctx.db.patch("seats", seatId, { pollState: { poll_invites: { coverage: "full", cursor: "prior-cursor" } } }),
    );

    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [{ id: "inv-x", invitedUserId: "member-new", sentAt: FIXED_NOW }],
      cursor: "should-not-be-persisted",
      coverage: "partial",
      now: FIXED_NOW,
    });

    const seat = await getSeat(t, seatId);
    expect(seat?.pollState.poll_invites?.coverage).toBe("partial");
    expect(seat?.pollState.poll_invites?.cursor).toBe("prior-cursor"); // UNCHANGED
    expect(seat?.pollState.poll_invites?.lastCompletedAt).toBeUndefined();

    const rows = await countRows(t, "observedInvitations");
    const old = rows.find((r) => r.invitedUserId === "member-old");
    expect(old?.resolution).toBeUndefined(); // kept its previous (pending) state
    expect(old?.lastSeenPendingAt).toBe(FIXED_NOW - DAY); // untouched, not disappearance
  });

  test("cursor is persisted in the SAME mutation as the rows that page produced (a mid-mutation throw loses both)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);

    // Delete the actionEvents row out from under the mutation so its own
    // final `ctx.db.patch("actionEvents", ...)` throws AFTER the
    // observedInvitations insert and the seats.pollState patch have both
    // already run inside the SAME transaction.
    await t.run((ctx) => ctx.db.delete("actionEvents", eventId));

    await expect(
      t.mutation(internal.poll.applyInvitations, {
        seatId,
        eventId,
        items: [{ id: "inv-1", invitedUserId: "member-1", sentAt: FIXED_NOW }],
        cursor: "new-cursor",
        coverage: "full",
        now: FIXED_NOW,
      }),
    ).rejects.toThrow();

    const rows = await countRows(t, "observedInvitations");
    expect(rows).toHaveLength(0); // the insert did NOT survive

    const seat = await getSeat(t, seatId);
    expect(seat?.pollState.poll_invites?.cursor).toBeUndefined(); // the cursor did NOT advance either
  });

  test("a machine withdraw outbox row marks disappearance withdrawnBy 'machine' / resolution 'withdrawn'", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-9#invite", stepId: "invite", state: "sent" });
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-9#withdraw", stepId: "withdraw", state: "sent" });
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "member-9",
      actionKey: "camp-1#person-9#invite",
    });

    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [], // member-9 is gone this page
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });

    const rows = await countRows(t, "observedInvitations");
    const row = rows.find((r) => r.invitedUserId === "member-9");
    expect(row?.resolution).toBe("withdrawn");
    expect(row?.withdrawnBy).toBe("machine");
  });

  // WPU10 U4 (2026-09-19): closes the WPU4f open issue — a machine
  // withdrawal now schedules the Attio mirror it needs to write §8.1's
  // "withdrawn" row, instead of leaving the fact stranded in `resolution`.
  test("a machine-withdrawn invitation whose enrollment resolves schedules exactly one attio:mirrorEvent", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-9#invite", stepId: "invite", state: "sent" });
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-9#withdraw", stepId: "withdraw", state: "sent" });
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "member-9",
      actionKey: "camp-1#person-9#invite",
    });
    const enrollmentId = await seedEnrollment(t, seatId, {
      enrollmentId: "camp-1#person-9",
      personId: "person-9",
    });

    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [],
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });

    const scheduled = await scheduledMirrorEvents(t);
    expect(scheduled).toHaveLength(1);
    expect(scheduled[0].args.transition).toBe("withdrawn");
    expect(scheduled[0].args.enrollmentId).toBe(enrollmentId);
    // The invitation's own natural key (schema.ts's `by_seat_and_invitedUserId`
    // index), never a synthesized id — review F11: dedupe is on
    // provider_event_id, not content.
    expect(scheduled[0].args.providerEventId).toBe("member-9");
    expect(scheduled[0].args.occurredAt).toBe(FIXED_NOW);
  });

  test("a resolution: 'unknown' disappearance (no machine withdraw outbox row) schedules no mirror", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-10#invite", stepId: "invite", state: "sent" });
    // Deliberately no "#withdraw" outbox row — withdrawnByMachine is false.
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "member-10",
      actionKey: "camp-1#person-10#invite",
    });
    await seedEnrollment(t, seatId, { enrollmentId: "camp-1#person-10", personId: "person-10" });

    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [],
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });

    const rows = await countRows(t, "observedInvitations");
    const row = rows.find((r) => r.invitedUserId === "member-10");
    expect(row?.resolution).toBe("unknown");
    expect(row?.withdrawnBy).toBeUndefined();

    expect(await scheduledMirrorEvents(t)).toHaveLength(0);
  });

  test("a machine-withdrawn row whose actionKey resolves to no enrollment schedules nothing and does not throw", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-11#invite", stepId: "invite", state: "sent" });
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-11#withdraw", stepId: "withdraw", state: "sent" });
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "member-11",
      actionKey: "camp-1#person-11#invite",
    });
    // Deliberately no enrollments row for person-11 at all: a machine
    // withdrawal with no enrollment behind it is a shape that must never
    // fabricate an id or throw — only log and move on.

    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    const result = await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [],
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });
    expect(result.resolvedUnknown).toBe(1); // still resolved as a fact...

    const rows = await countRows(t, "observedInvitations");
    const row = rows.find((r) => r.invitedUserId === "member-11");
    expect(row?.resolution).toBe("withdrawn");
    expect(row?.withdrawnBy).toBe("machine");

    expect(await scheduledMirrorEvents(t)).toHaveLength(0); // ...but nothing to mirror
  });

  test("eleven machine-withdrawn rows in one pass schedule all eleven mirrors, staggered past MIRROR_SCHEDULE_CAP", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    for (let i = 0; i < 11; i++) {
      const personId = `person-cap-${i}`;
      await seedOutbox(t, seatId, { actionKey: `camp-1#${personId}#invite`, stepId: "invite", state: "sent" });
      await seedOutbox(t, seatId, { actionKey: `camp-1#${personId}#withdraw`, stepId: "withdraw", state: "sent" });
      await seedObservedInvitation(t, seatId, {
        invitedUserId: `member-cap-${i}`,
        actionKey: `camp-1#${personId}#invite`,
        sentAt: FIXED_NOW - DAY + i * MIN,
      });
      await seedEnrollment(t, seatId, { enrollmentId: `camp-1#${personId}`, personId });
    }

    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    // `scheduler.runAfter`'s delay is measured off REAL wall-clock time
    // (never `args.now`, which is only ever a data timestamp), so the
    // staggered-batch assertion below brackets real `Date.now()` around the
    // call rather than comparing against FIXED_NOW.
    const before = Date.now();
    const result = await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [],
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });
    const after = Date.now();

    // Every one of the 11 is still resolved — staggering bounds SCHEDULING
    // only, never the resolution write itself.
    expect(result.resolvedUnknown).toBe(11);
    const rows = await countRows(t, "observedInvitations");
    const capRows = rows.filter((r) => r.invitedUserId.startsWith("member-cap-"));
    expect(capRows.every((r) => r.resolution === "withdrawn" && r.withdrawnBy === "machine")).toBe(true);

    // Review fix: nothing is dropped any more — every one of the 11 gets a
    // mirror scheduled, the first 10 (MIRROR_SCHEDULE_CAP) immediately and
    // the 11th one MIRROR_SCHEDULE_STAGGER_MS (2 minutes) later — never all
    // 11 at the same instant, never lost.
    const scheduled = await scheduledMirrorEvents(t);
    expect(scheduled).toHaveLength(11);
    const immediate = scheduled.filter((s) => s.scheduledTime <= after);
    const staggered = scheduled.filter((s) => s.scheduledTime > after);
    expect(immediate).toHaveLength(10);
    expect(staggered).toHaveLength(1);
    expect(staggered[0].scheduledTime).toBeGreaterThanOrEqual(before + 2 * 60_000);
  });

  test("a withdrawn mirror scheduled from run() is a side effect and never changes the run's own ledger balance", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-20#invite", stepId: "invite", state: "sent" });
    await seedOutbox(t, seatId, { actionKey: "camp-1#person-20#withdraw", stepId: "withdraw", state: "sent" });
    await seedObservedInvitation(t, seatId, {
      invitedUserId: "member-20",
      actionKey: "camp-1#person-20#invite",
    });
    await seedEnrollment(t, seatId, { enrollmentId: "camp-1#person-20", personId: "person-20" });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_empty.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].balanced).toBe(true);
    for (const stage of runs[0].stages) {
      expect(stage.passed + stage.stops.length).toBe(stage.arrived);
    }

    const scheduled = await scheduledMirrorEvents(t);
    expect(scheduled).toHaveLength(1);
    expect(scheduled[0].args.transition).toBe("withdrawn");
  });

  test("a hand-sent invitation (no outbox match, no attempt in flight) charges the seat's budget as source 'human'", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);

    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [{ id: "inv-human-1", invitedUserId: "member-human-1", sentAt: FIXED_NOW - HOUR }],
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });

    const observed = await countRows(t, "observedInvitations");
    expect(observed[0].actionKey).toBeUndefined(); // "absent means a human sent it"

    const events = await countRows(t, "actionEvents");
    const humanCharge = events.find((e) => e.source === "human");
    expect(humanCharge).toBeDefined();
    expect(humanCharge?.actionType).toBe("invite");
    expect(humanCharge?.actionKey).toBeUndefined();
    expect(humanCharge?.cost).toBe(1);
    expect(humanCharge?.outcome).toBe("sent");
    expect(humanCharge?.chargeAt).toBe(FIXED_NOW - HOUR); // the observed send time, not poll time

    // decidePoll's own poll_invites reservation is the only other row — it
    // never gets double-counted as a second human charge.
    expect(events.filter((e) => e.source === "human")).toHaveLength(1);
  });

  test("a MATCHED invitation (ours) and an UNRESOLVED one (attempt in flight) never charge as human", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedOutbox(t, seatId, {
      actionKey: "camp-1#person-1#invite",
      stepId: "invite",
      state: "sent",
      providerId: "inv-ours-1",
    });
    await seedOutbox(t, seatId, {
      actionKey: "camp-1#person-2#invite",
      stepId: "invite",
      state: "sending",
    });
    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);

    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [
        { id: "inv-ours-1", invitedUserId: "member-ours-1", sentAt: FIXED_NOW - HOUR },
        { id: "inv-unresolved-1", invitedUserId: "member-unresolved-1", sentAt: FIXED_NOW - HOUR },
      ],
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });

    const events = await countRows(t, "actionEvents");
    expect(events.some((e) => e.source === "human")).toBe(false);
  });

  test("re-polling the SAME already-seen human invitation never charges a second time", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    const items = [{ id: "inv-human-2", invitedUserId: "member-human-2", sentAt: FIXED_NOW - HOUR }];

    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items,
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });

    const laterNow = FIXED_NOW + 2 * HOUR;
    const eventId2 = await decideAndGetEventId(t, seatId, laterNow);
    await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId: eventId2,
      items,
      cursor: null,
      coverage: "full",
      now: laterNow,
    });

    const events = await countRows(t, "actionEvents");
    expect(events.filter((e) => e.source === "human")).toHaveLength(1);
  });

  test("beyond PENDING_SCAN_CAP old resolved history, disappearance detection and pendingCount still see the RECENT still-pending rows (newest-first)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    // 1000 old, already-resolved rows — ascending (oldest-first) would
    // fill the whole 1000-row page with exactly these and never reach
    // anything sent since.
    await t.run(async (ctx) => {
      for (let i = 0; i < 1000; i++) {
        await ctx.db.insert("observedInvitations", {
          seatId,
          invitedUserId: `old-${i}`,
          firstSeenAt: FIXED_NOW - 300 * DAY + i * MIN,
          sentAt: FIXED_NOW - 300 * DAY + i * MIN,
          lastSeenPendingAt: FIXED_NOW - 300 * DAY + i * MIN,
          resolvedAt: FIXED_NOW - 299 * DAY,
          resolution: "accepted",
          resolutionSource: "relations_poll",
          coverageAtLastSeen: "full",
        } as any);
      }
      return null;
    });

    // 3 genuinely recent, still-pending rows.
    for (let i = 0; i < 3; i++) {
      await seedObservedInvitation(t, seatId, {
        invitedUserId: `recent-${i}`,
        firstSeenAt: FIXED_NOW - HOUR,
        sentAt: FIXED_NOW - HOUR,
        lastSeenPendingAt: FIXED_NOW - HOUR,
        resolution: undefined,
      });
    }

    const eventId = await decideAndGetEventId(t, seatId, FIXED_NOW);
    // This page reports only 2 of the 3 recent invitations still pending —
    // the 3rd ("recent-2") vanished and should be caught by disappearance
    // detection, not buried under 1000 rows of ancient history.
    const result = await t.mutation(internal.poll.applyInvitations, {
      seatId,
      eventId,
      items: [
        { id: "recent-0", invitedUserId: "recent-0", sentAt: FIXED_NOW - HOUR },
        { id: "recent-1", invitedUserId: "recent-1", sentAt: FIXED_NOW - HOUR },
      ],
      cursor: null,
      coverage: "full",
      now: FIXED_NOW,
    });

    expect(result.resolvedUnknown).toBe(1); // recent-2, not lost in the 1000 old rows
    expect(result.pending).toBe(2); // recent-0 and recent-1, not 0

    const rows = await countRows(t, "observedInvitations");
    const recent2 = rows.find((r) => r.invitedUserId === "recent-2");
    expect(recent2?.resolution).toBe("unknown");
  });
});

// ===========================================================================
// 3 · run() — scheduling, pagination and the run report
// ===========================================================================

describe("3. run()", () => {
  test("the relations chain is never walked deeper when the first page shows nothing new", async () => {
    const t = newT();
    // A seat whose deep walk ran recently: a brand-new seat's very first
    // relations poll is ALWAYS itself a deep walk (never walked before),
    // which is a different code path (pageCap = DEEP_WALK_PAGE_CAP) from
    // the one this test targets — the ordinary first-page-only cadence.
    // lastPolledAt is 6h back — safely past the 4h cadence plus its full
    // 90-minute max random offset, so this poll is guaranteed due by `now`.
    const seatId = await seedSeat(t, {
      pollState: { poll_relations: { coverage: "full", lastPolledAt: FIXED_NOW - 6 * HOUR, lastDeepWalkAt: FIXED_NOW - HOUR } },
    });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_no_new.json": { status: 200, headers: {}, body: page([], "cursor-2"), _source: "synthetic" },
      "chats_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_no_new.json");
    fake.on("GET", "/chats?", "chats_empty.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const relationsCalls = fake.calls.filter((c) => c.url.includes("/users/relations"));
    expect(relationsCalls).toHaveLength(1); // stopped after page 1 — a cursor existed, but nothing new
  });

  test("a relations item nobody has ever seen before IS new, even before resolveAccept confirms anything", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_page1.json": {
        status: 200,
        headers: {},
        body: page(
          [{ object: "UserRelation", connection_urn: "u1", created_at: FIXED_NOW, first_name: "A", last_name: "B", member_id: "member-unknown", member_urn: "urn:1", public_identifier: "a-b" }],
          null,
        ),
        _source: "synthetic",
      },
      "chats_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_page1.json");
    fake.on("GET", "/chats?", "chats_empty.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const seat = await getSeat(t, seatId);
    expect(seat?.pollState.poll_relations?.coverage).toBe("full");
  });

  test("dropping every webhook for 24h and running only the polls recovers the correct accept state (invariant I16)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, { state: "invite_sent", providerId: "member-42" });
    await seedObservedInvitation(t, seatId, { invitedUserId: "member-42", actionKey: "camp-1#person-1#invite" });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_accept.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "UserRelation",
            connection_urn: "u1",
            created_at: FIXED_NOW - HOUR,
            first_name: "A",
            last_name: "B",
            member_id: "member-42",
            member_urn: "urn:42",
            public_identifier: "a-b",
          },
        ]),
        _source: "synthetic",
      },
      "chats_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_accept.json");
    fake.on("GET", "/chats?", "chats_empty.json");
    vi.stubGlobal("fetch", fake.fetch);

    // No webhook of any kind is delivered anywhere in this test — the poll
    // alone must recover the accept.
    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const enrollment = await getEnrollment(t, enrollmentId);
    // acceptDetectedAt is the POLL's OWN observation instant (detect.ts's
    // resolveAccept sets it to `observedAt`, i.e. `now`) — the relation's
    // own `created_at` survives separately, on `relationCreatedAt`, exactly
    // so the true accept time is not lost behind the poll's own lag.
    expect(enrollment?.acceptDetectedAt).toBe(FIXED_NOW);
    expect(enrollment?.relationCreatedAt).toBe(FIXED_NOW - HOUR);
    expect(enrollment?.acceptSource).toBe("relations_poll");
    expect(enrollment?.state).toBe("connected");
  });

  test("our own INVITATION echo never reads as a reply", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_one.json": {
        status: 200,
        headers: {},
        body: page([{ object: "Chat", id: "chat-1", account_id: "acc-1", account_type: "LINKEDIN", provider_id: "p", attendee_provider_id: "member-1", timestamp: iso(FIXED_NOW), type: 0, folder: [], name: null, muted_until: null, unread: 0, unread_count: 0, archived: 0, read_only: 0, pinned: 0 }]),
        _source: "synthetic",
      },
      "messages_invitation_echo.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "Message",
            id: "msg-echo-1",
            chat_id: "chat-1",
            account_id: "acc-1",
            is_sender: 1,
            message_type: "INVITATION",
            text: "hi, let's connect",
            timestamp: iso(FIXED_NOW),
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
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_one.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_invitation_echo.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const rows = await countRows(t, "messages");
    expect(rows).toHaveLength(1);
    expect(rows[0].source).toBe("ours"); // never "human", never treated as a reply
  });

  test("an unmatched outbound message with an attempt in flight is UNRESOLVED and holds the enrollment (F4)", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { activeAttemptId: "attempt-1" });
    const outboxId = await seedOutbox(t, seatId, {
      actionKey: "camp-1#person-1#m1",
      stepId: "m1",
      state: "sending",
      attemptId: "attempt-1",
    });
    await t.run((ctx) => ctx.db.patch("seats", seatId, { activeAttemptOutboxId: outboxId }));
    const enrollmentId = await seedEnrollment(t, seatId, { state: "connected", chatId: "chat-1" });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_one.json": {
        status: 200,
        headers: {},
        body: page([{ object: "Chat", id: "chat-1", account_id: "acc-1", account_type: "LINKEDIN", provider_id: "p", attendee_provider_id: "member-1", timestamp: iso(FIXED_NOW), type: 0, folder: [], name: null, muted_until: null, unread: 0, unread_count: 0, archived: 0, read_only: 0, pinned: 0 }]),
        _source: "synthetic",
      },
      "messages_unmatched.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "Message",
            id: "msg-unmatched-1",
            chat_id: "chat-1",
            account_id: "acc-1",
            is_sender: 1,
            message_type: "MESSAGE",
            text: "some outbound text we never logged",
            timestamp: iso(FIXED_NOW),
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
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_one.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_unmatched.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const rows = await countRows(t, "messages");
    expect(rows).toHaveLength(1);
    expect(rows[0].source).toBe("unresolved"); // NOT "human" — an attempt of ours is in flight

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.attributionHold?.reason).toBe("sequence:indeterminate");
  });

  test("an unmatched outbound message with NO attempt in flight is human, ending the enrollment like a reply", async () => {
    const t = newT();
    const seatId = await seedSeat(t); // no activeAttemptId at all
    const enrollmentId = await seedEnrollment(t, seatId, { state: "connected", chatId: "chat-1" });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_one.json": {
        status: 200,
        headers: {},
        body: page([{ object: "Chat", id: "chat-1", account_id: "acc-1", account_type: "LINKEDIN", provider_id: "p", attendee_provider_id: "member-1", timestamp: iso(FIXED_NOW), type: 0, folder: [], name: null, muted_until: null, unread: 0, unread_count: 0, archived: 0, read_only: 0, pinned: 0 }]),
        _source: "synthetic",
      },
      "messages_human.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "Message",
            id: "msg-human-1",
            chat_id: "chat-1",
            account_id: "acc-1",
            is_sender: 1,
            message_type: "MESSAGE",
            text: "typed by hand in the LinkedIn app",
            timestamp: iso(FIXED_NOW),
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
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_one.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_human.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const rows = await countRows(t, "messages");
    expect(rows[0].source).toBe("human");

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("replied");
    expect(enrollment?.endedAt).toBe(FIXED_NOW);
  });

  test("stop rule 1: a prospect's own reply (is_sender=0) ends the sequence, source stays 'inbound'", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "m1_sent",
      chatId: "chat-1",
      nextStepId: "m2",
      nextDueAt: FIXED_NOW + DAY,
    });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_one.json": {
        status: 200,
        headers: {},
        body: page([{ object: "Chat", id: "chat-1", account_id: "acc-1", account_type: "LINKEDIN", provider_id: "p", attendee_provider_id: "member-1", timestamp: iso(FIXED_NOW), type: 0, folder: [], name: null, muted_until: null, unread: 0, unread_count: 0, archived: 0, read_only: 0, pinned: 0 }]),
        _source: "synthetic",
      },
      "messages_reply.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "Message",
            id: "msg-reply-1",
            chat_id: "chat-1",
            account_id: "acc-1",
            is_sender: 0,
            message_type: "MESSAGE",
            text: "thanks, not interested",
            timestamp: iso(FIXED_NOW),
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
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_one.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_reply.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const rows = await countRows(t, "messages");
    expect(rows).toHaveLength(1);
    expect(rows[0].source).toBe("inbound"); // never overwritten by resolveReply

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("replied");
    expect(enrollment?.endedAt).toBe(FIXED_NOW);
    expect(enrollment?.terminalOutcome).toBe("replied");
    expect(enrollment?.stopReason).toBe("sequence:replied");
    expect(enrollment?.replyDetectedAt).toBe(FIXED_NOW);
    expect(enrollment?.replyMessageId).toBe("msg-reply-1");
    expect(enrollment?.replyChatId).toBe("chat-1");
    expect(enrollment?.nextStepId).toBeUndefined(); // m2/m3 never dispatch on top of the reply
    expect(enrollment?.nextDueAt).toBeUndefined();
  });

  test("a second inbound message on an already-replied enrollment is not a second stop (replyDetectedAt never moves)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedEnrollment(t, seatId, {
      state: "replied",
      chatId: "chat-1",
      endedAt: FIXED_NOW - HOUR,
      replyDetectedAt: FIXED_NOW - HOUR,
      replyMessageId: "msg-reply-0",
      replyChatId: "chat-1",
      stopReason: "sequence:replied",
      terminalOutcome: "replied",
    });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_one.json": {
        status: 200,
        headers: {},
        body: page([{ object: "Chat", id: "chat-1", account_id: "acc-1", account_type: "LINKEDIN", provider_id: "p", attendee_provider_id: "member-1", timestamp: iso(FIXED_NOW), type: 0, folder: [], name: null, muted_until: null, unread: 0, unread_count: 0, archived: 0, read_only: 0, pinned: 0 }]),
        _source: "synthetic",
      },
      "messages_reply2.json": {
        status: 200,
        headers: {},
        body: page([
          {
            object: "Message",
            id: "msg-reply-2",
            chat_id: "chat-1",
            account_id: "acc-1",
            is_sender: 0,
            message_type: "MESSAGE",
            text: "one more thing",
            timestamp: iso(FIXED_NOW),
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
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_one.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_reply2.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.replyDetectedAt).toBe(FIXED_NOW - HOUR); // unchanged
    expect(enrollment?.replyMessageId).toBe("msg-reply-0"); // unchanged
    expect(enrollment?.endedAt).toBe(FIXED_NOW - HOUR); // unchanged
  });

  test("the same messageId is never inserted twice (dedupe on messageId, not (chatId, timestamp))", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await t.run((ctx) =>
      ctx.db.insert("messages", {
        seatId,
        chatId: "chat-1",
        messageId: "msg-dup",
        isSender: false,
        messageType: "MESSAGE",
        text: "hi",
        sentAt: FIXED_NOW - MIN,
        source: "inbound",
        expiresAt: FIXED_NOW + 365 * DAY,
      }),
    );

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_one.json": {
        status: 200,
        headers: {},
        body: page([{ object: "Chat", id: "chat-1", account_id: "acc-1", account_type: "LINKEDIN", provider_id: "p", attendee_provider_id: "member-1", timestamp: iso(FIXED_NOW), type: 0, folder: [], name: null, muted_until: null, unread: 0, unread_count: 0, archived: 0, read_only: 0, pinned: 0 }]),
        _source: "synthetic",
      },
      "messages_same_id.json": {
        status: 200,
        headers: {},
        body: page([
          { object: "Message", id: "msg-dup", chat_id: "chat-1", account_id: "acc-1", is_sender: 0, message_type: "MESSAGE", text: "hi", timestamp: iso(FIXED_NOW), seen: 0, delivered: 1, hidden: 0, deleted: 0, edited: 0, is_event: 0 },
        ]),
        _source: "synthetic",
      },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_one.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_same_id.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const rows = await countRows(t, "messages");
    expect(rows).toHaveLength(1);
  });

  test("the poll never schedules more than two concurrent jobs", async () => {
    const t = newT();
    await seedSeat(t);

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_empty.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const scheduled = await t.run((ctx) =>
      ctx.db.system
        .query("_scheduled_functions")
        .collect()
        .then((rows) => rows.filter((r) => r.state.kind === "pending" || r.state.kind === "inProgress")),
    );
    expect(scheduled.length).toBeLessThanOrEqual(2);
  });

  // WPU10 review fix: alerts.ts's standing-conditions sweep was previously
  // dead code (nothing scheduled it). `run()` now calls it inline, once per
  // full poll cycle — a disconnected seat must produce a delivered
  // seat_disconnected alert `runs` doc on the SAME poll pass that finds it,
  // with zero new entries in `_scheduled_functions` (it's a direct call,
  // never a schedule) so the "at most two concurrent jobs" budget above is
  // unaffected.
  test("run() sweeps standing alerts inline: a disconnected seat raises seat_disconnected on the same pass", async () => {
    const t = newT();
    await seedSeat(t); // a healthy, pollable seat so the ordinary poll path still runs cleanly
    await seedSeat(t, { seatId: "seat-down", unipileStatus: "disconnected" });
    // WPU16: alerts post through the Nairon Slack app (chat.postMessage).
    vi.stubEnv("SLACK_BOT_TOKEN", "xoxb-test-poll-fixturetoken");
    vi.stubEnv("SLACK_ALERTS_CHANNEL", "C0TESTALERTS");

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "slack_ok.json": { status: 200, headers: {}, body: { ok: true }, _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_empty.json");
    fake.on("POST", "slack.com/api/chat.postMessage", "slack_ok.json"); // the standing-alerts sweep's own Slack POST
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    const alertRuns = runs.filter((r) => r.kind === "alert");
    expect(alertRuns).toHaveLength(1);
    expect(alertRuns[0].runId.startsWith("alert:seat_disconnected:seat-down:")).toBe(true);
    expect(alertRuns[0].applied).toBe(true); // delivered — the stubbed Slack route answers 200 {ok:true}
    const slackPosts = fake.calls.filter((c) => c.method === "POST" && c.url === "https://slack.com/api/chat.postMessage");
    expect(slackPosts).toHaveLength(1);

    const scheduled = await t.run((ctx) => ctx.db.system.query("_scheduled_functions").collect());
    expect(scheduled.filter((r) => r.name === "alerts:sweepStandingAlerts")).toHaveLength(0);
  });

  test("2026-10-19 S1: a sent invitation with invited_user_id null is skipped, the rest of the page still lands", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const invite = (id: string, userId: string | null) => ({
      object: "InvitationSent",
      id,
      date: "Sent today",
      parsed_datetime: iso(FIXED_NOW - HOUR),
      invitation_text: null,
      invited_user: "Someone",
      invited_user_id: userId,
      invited_user_public_id: `pub-${id}`,
    });
    const fake = new FakeUnipile({
      "invites_null_id.json": {
        status: 200,
        headers: {},
        body: page([invite("inv-1", "member-1"), invite("inv-2", null), invite("inv-3", "member-3")]),
        _source: "synthetic",
      },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_null_id.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_empty.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const observed = await countRows(t, "observedInvitations");
    expect(observed.map((r) => r.invitedUserId).sort()).toEqual(["member-1", "member-3"]);
    const events = (await countRows(t, "actionEvents")).filter((e) => e.actionType === "poll_invites");
    expect(events.map((e) => e.outcome)).toEqual(["sent"]);
    const seat = await getSeat(t, seatId);
    expect(seat?.pendingInvites).toBe(2);
  });

  test("2026-10-19 D3/D5: a prospect who writes before m1 (no chatId yet) is joined by the chat's attendee provider id and stops the sequence", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    // 501 newer-indexed rows on the same seat: the old chatId scan (500 rows
    // off by_seat_and_nextDueAt) is not what finds the prospect.
    await t.run(async (ctx) => {
      for (let i = 0; i < 501; i++) {
        await ctx.db.insert("enrollments", enrollmentDoc(seatId, { enrollmentId: `camp-1#filler-${i}`, personId: `filler-${i}`, nextDueAt: 1 }));
      }
    });
    const enrollmentId = await seedEnrollment(t, seatId, {
      enrollmentId: "camp-1#person-d3",
      personId: "person-d3",
      state: "invite_sent",
      providerId: "ACoAA-prospect-d3",
      orderAcceptedAt: FIXED_NOW - 5 * DAY,
    });
    await t.run((ctx) =>
      ctx.db.insert("actionEvents", {
        seatId,
        actionType: "invite",
        reservedAt: FIXED_NOW - 4 * DAY,
        chargeAt: FIXED_NOW - 4 * DAY,
        chargeBasis: "begin_send",
        source: "machine",
        cost: 1,
        outcome: "sent",
        actionKey: "camp-1#person-d3#invite",
        fence: 1,
        targetProviderId: "ACoAA-prospect-d3",
      } as any),
    );
    const chat = {
      object: "Chat",
      id: "chat-d3",
      account_id: "acc-1",
      account_type: "LINKEDIN",
      provider_id: "p",
      attendee_provider_id: "ACoAA-prospect-d3",
      timestamp: iso(FIXED_NOW - 10 * MIN),
      type: 0,
      folder: [],
      name: null,
      muted_until: null,
      unread: 1,
      unread_count: 1,
      archived: 0,
      read_only: 0,
      pinned: 0,
    };
    const msg = {
      object: "Message",
      id: "msg-d3",
      chat_id: "chat-d3",
      account_id: "acc-1",
      is_sender: 0,
      message_type: "MESSAGE",
      text: "saw your invite, what is this about?",
      timestamp: iso(FIXED_NOW - 10 * MIN),
      seen: 0,
      delivered: 1,
      hidden: 0,
      deleted: 0,
      edited: 0,
      is_event: 0,
    };
    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats.json": { status: 200, headers: {}, body: page([chat]), _source: "synthetic" },
      "msgs.json": { status: 200, headers: {}, body: page([msg]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats.json");
    fake.on("GET", "/chats/chat-d3/messages", "msgs.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("replied");
    expect(enrollment?.replyMessageId).toBe("msg-d3");
  });

  test("the run report balances on every stage", async () => {
    const t = newT();
    await seedSeat(t);

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_empty.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].kind).toBe("poll");
    expect(runs[0].balanced).toBe(true);
    for (const stage of runs[0].stages) {
      expect(stage.passed + stage.stops.length).toBe(stage.arrived);
    }
  });

  test("failPoll resolves the actionEvent as failed and marks coverage partial without touching the cursor", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { pollState: { poll_invites: { coverage: "full", cursor: "keep-me" } } });
    const d = await t.mutation(internal.poll.decidePoll, {
      seatId,
      type: "poll_invites",
      now: FIXED_NOW,
      localDate: "2026-09-18",
    });

    await t.mutation(internal.poll.failPoll, {
      seatId,
      type: "poll_invites",
      eventId: d.eventId as Id<"actionEvents">,
      now: FIXED_NOW,
      errorType: "poll:test_injected_failure",
    });

    const event = await t.run((ctx) => ctx.db.get("actionEvents", d.eventId as Id<"actionEvents">));
    expect(event?.outcome).toBe("failed");

    const seat = await getSeat(t, seatId);
    expect(seat?.pollState.poll_invites?.coverage).toBe("partial");
    expect(seat?.pollState.poll_invites?.cursor).toBe("keep-me");
  });

  test("the messages poll walks the chats cursor past the first page — a 21st changed chat is not silently dropped", async () => {
    const t = newT();
    const seatId = await seedSeat(t);

    const chatFixture = (id: string) => ({
      object: "Chat",
      id,
      account_id: "acc-1",
      account_type: "LINKEDIN",
      provider_id: "p",
      attendee_provider_id: `member-${id}`,
      timestamp: iso(FIXED_NOW),
      type: 0,
      folder: [],
      name: null,
      muted_until: null,
      unread: 0,
      unread_count: 0,
      archived: 0,
      read_only: 0,
      pinned: 0,
    });
    const messageFixture = (id: string, chatId: string) => ({
      object: "Message",
      id,
      chat_id: chatId,
      account_id: "acc-1",
      is_sender: 0,
      message_type: "MESSAGE",
      text: "hi",
      timestamp: iso(FIXED_NOW),
      seen: 0,
      delivered: 1,
      hidden: 0,
      deleted: 0,
      edited: 0,
      is_event: 0,
    });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_page1.json": { status: 200, headers: {}, body: page([chatFixture("chat-1")], "cursor-page-2"), _source: "synthetic" },
      "chats_page2.json": { status: 200, headers: {}, body: page([chatFixture("chat-2")], null), _source: "synthetic" },
      "messages_chat1.json": { status: 200, headers: {}, body: page([messageFixture("msg-1", "chat-1")]), _source: "synthetic" },
      "messages_chat2.json": { status: 200, headers: {}, body: page([messageFixture("msg-2", "chat-2")]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    // Registration order IS match order for a standing route (see
    // fakeUnipile.ts's own `on()` doc): the first page's route is armed
    // for exactly one match, so the second /chats? call falls through to
    // the second route below.
    fake.on("GET", "/chats?", "chats_page1.json", { times: 1 });
    fake.on("GET", "/chats?", "chats_page2.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_chat1.json");
    fake.on("GET", "/chats/chat-2/messages", "messages_chat2.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const rows = await countRows(t, "messages");
    expect(rows.map((r) => r.chatId).sort()).toEqual(["chat-1", "chat-2"]); // BOTH pages' chats seen

    const seat = await getSeat(t, seatId);
    expect(seat?.pollState.poll_messages?.coverage).toBe("full");
    expect(seat?.pollState.poll_messages?.lastCompletedAt).toBe(FIXED_NOW);
  });

  test("2026-10-19 D1: a seat's first messages poll reads from now - 14 days, and hitting the chat page cap still advances the mark", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const chat = {
      object: "Chat",
      id: "chat-x",
      account_id: "acc-1",
      account_type: "LINKEDIN",
      provider_id: "p",
      attendee_provider_id: "member-x",
      timestamp: iso(FIXED_NOW),
      type: 0,
      folder: [],
      name: null,
      muted_until: null,
      unread: 0,
      unread_count: 0,
      archived: 0,
      read_only: 0,
      pinned: 0,
    };
    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      // Every page carries a cursor: the walk always ends on the page cap.
      "chats_endless.json": { status: 200, headers: {}, body: page([chat], "more"), _source: "synthetic" },
      "messages_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_endless.json");
    fake.on("GET", "/chats/chat-x/messages", "messages_empty.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const firstChats = fake.calls.find((c) => c.url.includes("/chats?"));
    expect(decodeURIComponent(firstChats!.url)).toContain(`after=${iso(FIXED_NOW - 14 * DAY)}`);
    const seat = await getSeat(t, seatId);
    expect(seat?.pollState.poll_messages?.coverage).toBe("partial");
    expect(seat?.pollState.poll_messages?.lastCompletedAt).toBe(FIXED_NOW);
  });

  test("a failed later chats page marks coverage partial and does NOT advance the messages high-water mark", async () => {
    const t = newT();
    const seatId = await seedSeat(t, { pollState: { poll_messages: { coverage: "full", lastCompletedAt: FIXED_NOW - 10 * HOUR } } });

    const chatFixture = (id: string) => ({
      object: "Chat",
      id,
      account_id: "acc-1",
      account_type: "LINKEDIN",
      provider_id: "p",
      attendee_provider_id: `member-${id}`,
      timestamp: iso(FIXED_NOW),
      type: 0,
      folder: [],
      name: null,
      muted_until: null,
      unread: 0,
      unread_count: 0,
      archived: 0,
      read_only: 0,
      pinned: 0,
    });

    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_page1.json": { status: 200, headers: {}, body: page([chatFixture("chat-1")], "cursor-page-2"), _source: "synthetic" },
      "chats_page2_fail.json": { status: 500, headers: {}, body: { error: "boom" }, _source: "synthetic" },
      "messages_chat1.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_page1.json", { times: 1 });
    fake.on("GET", "/chats?", "chats_page2_fail.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_chat1.json");
    vi.stubGlobal("fetch", fake.fetch);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const seat = await getSeat(t, seatId);
    expect(seat?.pollState.poll_messages?.coverage).toBe("partial");
    // The high-water mark does NOT advance — the next cycle re-reads the
    // same range instead of silently skipping whatever page 2 held.
    expect(seat?.pollState.poll_messages?.lastCompletedAt).toBe(FIXED_NOW - 10 * HOUR);
  });
});

// ===========================================================================
// 4 · WPU15b — a message the webhook stored first still goes through
//     detection. v1 message_received carries no message_type, so
//     events.ts stores a prospect's reply as "unresolved" (it may not call
//     a reply without the type, and it never writes enrollments). The poll
//     is the source of truth (invariant I16, PRD §6.1/§6.3): when it reads
//     that same message it must resolve it exactly as it would a message
//     it saw first. Before WPU15b, applyMessages skipped any messageId
//     already stored, so the reply never reached detect.resolveReply and
//     the sequence kept going. sendpath.test.ts (g) drives the same race
//     through the real reserve and beginSend.
// ===========================================================================

describe("4. webhook-first messages (WPU15b)", () => {
  const SEAT_PROVIDER_ID = "ACoAAA-seat-1";
  const PROSPECT_PROVIDER_ID = "ACoAAA-prospect-1";
  const MSG_AT = FIXED_NOW - 5 * MIN;

  // The flat v1 message_received body http.ts stores (WPU15): no is_sender,
  // no message_type. Sender identity resolves from account_info.user_id vs
  // sender.attendee_provider_id, as events.ts documents.
  function v1Delivery(messageId: string, fromUs: boolean, text: string) {
    return {
      event: "message_received",
      account_id: "acc-1",
      account_type: "LINKEDIN",
      account_info: { type: "LINKEDIN", feature: "classic", user_id: SEAT_PROVIDER_ID },
      chat_id: "chat-1",
      timestamp: iso(MSG_AT),
      webhook_name: "test-ingress",
      message_id: messageId,
      message: text,
      sender: {
        attendee_id: fromUs ? "att-seat" : "att-prospect",
        attendee_provider_id: fromUs ? SEAT_PROVIDER_ID : PROSPECT_PROVIDER_ID,
      },
      attendees: [],
      attachments: [],
    };
  }

  // The real write path behind http.ts: events:receive (the dedupe gate),
  // then events:process. receive schedules process on convex-test's
  // fake-timer-aware setTimeout, which never fires here (no test in this
  // file advances timers), so the scheduled copy is cancelled and process
  // runs once, directly.
  async function deliverWebhook(t: T, body: ReturnType<typeof v1Delivery>): Promise<{ fresh: boolean; outcome: string | null }> {
    const receipt = await t.mutation(internal.events.receive, {
      eventId: dedupeKey(body.event, body.account_id, body.message_id),
      type: "message.new",
      accountId: body.account_id,
      raw: JSON.stringify(body),
      receivedAt: FIXED_NOW,
    });
    if (!receipt.fresh || receipt.receiptId === null) return { fresh: false, outcome: null };
    await t.run(async (ctx) => {
      for (const job of await ctx.db.system.query("_scheduled_functions").collect()) {
        if (job.name === "events:process" && job.state.kind === "pending") await ctx.scheduler.cancel(job._id);
      }
    });
    const processed = await t.mutation(internal.events.process, { receiptId: receipt.receiptId });
    return { fresh: true, outcome: processed.outcome };
  }

  // One chat (chat-1) whose message page is exactly `items`, plus empty
  // invitation and relation pages. Routes are unlimited, so a second
  // poll.run in the same test reads the same page again.
  function armPoll(items: Array<{ id: string; isSender: 0 | 1; text: string }>): FakeUnipile {
    const fake = new FakeUnipile({
      "invites_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "relations_empty.json": { status: 200, headers: {}, body: page([]), _source: "synthetic" },
      "chats_one.json": {
        status: 200,
        headers: {},
        body: page([{ object: "Chat", id: "chat-1", account_id: "acc-1", account_type: "LINKEDIN", provider_id: "p", attendee_provider_id: PROSPECT_PROVIDER_ID, timestamp: iso(FIXED_NOW), type: 0, folder: [], name: null, muted_until: null, unread: 0, unread_count: 0, archived: 0, read_only: 0, pinned: 0 }]),
        _source: "synthetic",
      },
      "messages_chat1.json": {
        status: 200,
        headers: {},
        body: page(
          items.map((m) => ({
            object: "Message",
            id: m.id,
            chat_id: "chat-1",
            account_id: "acc-1",
            is_sender: m.isSender,
            message_type: "MESSAGE",
            text: m.text,
            timestamp: iso(MSG_AT),
            seen: 0,
            delivered: 1,
            hidden: 0,
            deleted: 0,
            edited: 0,
            is_event: 0,
          })),
        ),
        _source: "synthetic",
      },
    });
    fake.on("GET", "/users/invite/sent", "invites_empty.json");
    fake.on("GET", "/users/relations", "relations_empty.json");
    fake.on("GET", "/chats?", "chats_one.json");
    fake.on("GET", "/chats/chat-1/messages", "messages_chat1.json");
    vi.stubGlobal("fetch", fake.fetch);
    return fake;
  }

  async function messageById(t: T, messageId: string) {
    return await t.run((ctx) =>
      ctx.db
        .query("messages")
        .withIndex("by_messageId", (q) => q.eq("messageId", messageId))
        .unique(),
    );
  }

  async function seedM1SentEnrollment(t: T, seatId: Id<"seats">) {
    return await seedEnrollment(t, seatId, {
      state: "m1_sent",
      chatId: "chat-1",
      providerId: PROSPECT_PROVIDER_ID,
      nextStepId: "m2",
      nextDueAt: FIXED_NOW + DAY,
    });
  }

  // A later cycle that re-reads the same range: the messages high-water
  // mark held back, exactly as a partial-coverage cycle leaves it.
  async function rewindPollState(t: T, seatId: Id<"seats">) {
    await t.run((ctx) => ctx.db.patch("seats", seatId, { pollState: {} }));
  }

  test("(1) a prospect's reply the webhook stored first is resolved by the poll: the enrollment stops as replied, once", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedM1SentEnrollment(t, seatId);
    armPoll([{ id: "msg-reply-wh", isSender: 0, text: "yes, let's talk" }]);

    const delivered = await deliverWebhook(t, v1Delivery("msg-reply-wh", false, "yes, let's talk"));
    expect(delivered.outcome).toBe("processed");
    // All the webhook alone can know: stored, not resolved, enrollment untouched.
    const stored = await messageById(t, "msg-reply-wh");
    expect(stored?.source).toBe("unresolved");
    expect(stored?.attributionResolvedAt).toBeUndefined();
    expect((await getEnrollment(t, enrollmentId))?.state).toBe("m1_sent");

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("replied");
    expect(enrollment?.stopReason).toBe("sequence:replied");
    expect(enrollment?.terminalOutcome).toBe("replied");
    expect(enrollment?.replyMessageId).toBe("msg-reply-wh");
    expect(enrollment?.replyChatId).toBe("chat-1");
    expect(enrollment?.replyDetectedAt).toBe(MSG_AT);
    expect(enrollment?.endedAt).toBe(FIXED_NOW);
    expect(enrollment?.nextStepId).toBeUndefined(); // m2/m3 never dispatch on top of the reply
    expect(enrollment?.nextDueAt).toBeUndefined();

    const rows = await countRows(t, "messages");
    expect(rows).toHaveLength(1); // resolved in place, never a second row
    expect(rows[0]).toMatchObject({
      source: "inbound",
      isSender: false,
      messageType: "MESSAGE",
      attributionResolvedAt: FIXED_NOW,
      enrollmentId,
      providerId: PROSPECT_PROVIDER_ID,
    });

    const mirrors = await scheduledMirrorEvents(t);
    expect(mirrors).toHaveLength(1);
    expect(mirrors[0].args).toMatchObject({ providerEventId: "msg-reply-wh", enrollmentId, transition: "replied" });
  });

  test("(2) our own message the webhook stored first is attributed 'ours' by the poll: no stop, no hold", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    await seedOutbox(t, seatId, {
      actionKey: "camp-1#person-1#m1",
      actionType: "message",
      stepId: "m1",
      state: "sent",
      sentAt: MSG_AT,
      providerId: "msg-ours-wh",
    });
    const enrollmentId = await seedM1SentEnrollment(t, seatId);
    armPoll([{ id: "msg-ours-wh", isSender: 1, text: "thanks for connecting" }]);

    await deliverWebhook(t, v1Delivery("msg-ours-wh", true, "thanks for connecting"));
    // No earlier row in chat-1, so the webhook cannot join the enrollment
    // and cannot prove the message ours: stored unresolved.
    const stored = await messageById(t, "msg-ours-wh");
    expect(stored?.isSender).toBe(true);
    expect(stored?.source).toBe("unresolved");
    expect(stored?.attributionResolvedAt).toBeUndefined();

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    expect(await messageById(t, "msg-ours-wh")).toMatchObject({
      source: "ours",
      isSender: true,
      messageType: "MESSAGE",
      attributionResolvedAt: FIXED_NOW,
      enrollmentId,
    });
    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("m1_sent");
    expect(enrollment?.endedAt).toBeUndefined();
    expect(enrollment?.replyDetectedAt).toBeUndefined();
    expect(enrollment?.attributionHold).toBeUndefined();
    expect(await scheduledMirrorEvents(t)).toHaveLength(0);
  });

  test("(3) poll first, webhook second: the webhook dedupes and a later re-read changes nothing (one stop, one mirror)", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedM1SentEnrollment(t, seatId);
    armPoll([{ id: "msg-reply-pf", isSender: 0, text: "yes" }]);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });
    const enrollmentAfterPoll = await getEnrollment(t, enrollmentId);
    const rowAfterPoll = await messageById(t, "msg-reply-pf");
    expect(enrollmentAfterPoll?.state).toBe("replied");
    expect(rowAfterPoll?.source).toBe("inbound");

    const delivered = await deliverWebhook(t, v1Delivery("msg-reply-pf", false, "yes"));
    expect(delivered.outcome).toBe("duplicate_message");

    await rewindPollState(t, seatId);
    await t.action(internal.poll.run, { now: FIXED_NOW + HOUR, skipReconcile: true });

    expect(await getEnrollment(t, enrollmentId)).toEqual(enrollmentAfterPoll);
    expect(await messageById(t, "msg-reply-pf")).toEqual(rowAfterPoll);
    expect(await countRows(t, "messages")).toHaveLength(1);
    expect(await scheduledMirrorEvents(t)).toHaveLength(1);
  });

  test("(4) a redelivered webhook after the poll resolved the message changes nothing", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedM1SentEnrollment(t, seatId);
    armPoll([{ id: "msg-reply-rd", isSender: 0, text: "sounds good" }]);
    const body = v1Delivery("msg-reply-rd", false, "sounds good");

    await deliverWebhook(t, body);
    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });
    const enrollmentResolved = await getEnrollment(t, enrollmentId);
    const rowResolved = await messageById(t, "msg-reply-rd");
    expect(enrollmentResolved?.state).toBe("replied");
    expect(rowResolved?.source).toBe("inbound");

    // Unipile's retry ladder inside the receipt TTL: deduped at the gate.
    expect((await deliverWebhook(t, body)).fresh).toBe(false);

    // After the 30-day receipt sweep the same key is fresh again, and
    // process meets the stored row.
    await t.run(async (ctx) => {
      for (const receipt of await ctx.db.query("webhookReceipts").collect()) {
        await ctx.db.delete("webhookReceipts", receipt._id);
      }
    });
    expect((await deliverWebhook(t, body)).outcome).toBe("duplicate_message");

    // And a poll that re-reads it.
    await rewindPollState(t, seatId);
    await t.action(internal.poll.run, { now: FIXED_NOW + HOUR, skipReconcile: true });

    expect(await getEnrollment(t, enrollmentId)).toEqual(enrollmentResolved);
    expect(await messageById(t, "msg-reply-rd")).toEqual(rowResolved);
    expect(await countRows(t, "messages")).toHaveLength(1);
    expect(await scheduledMirrorEvents(t)).toHaveLength(1);
  });

  test("a reply row a poll stored but never handed to resolveReply (the action died between its two mutations) is re-driven on the next pass", async () => {
    const t = newT();
    const seatId = await seedSeat(t);
    const enrollmentId = await seedM1SentEnrollment(t, seatId);
    // Exactly what applyMessages leaves behind on its own.
    await t.run((ctx) =>
      ctx.db.insert("messages", {
        seatId,
        chatId: "chat-1",
        messageId: "msg-reply-crash",
        enrollmentId,
        isSender: false,
        messageType: "MESSAGE",
        text: "yes",
        sentAt: MSG_AT,
        source: "inbound",
        attributionResolvedAt: FIXED_NOW - HOUR,
        expiresAt: MSG_AT + 365 * DAY,
      }),
    );
    armPoll([{ id: "msg-reply-crash", isSender: 0, text: "yes" }]);

    await t.action(internal.poll.run, { now: FIXED_NOW, skipReconcile: true });

    const enrollment = await getEnrollment(t, enrollmentId);
    expect(enrollment?.state).toBe("replied");
    expect(enrollment?.replyMessageId).toBe("msg-reply-crash");
    // The row was already settled; only the missing reply stop is re-driven.
    expect((await messageById(t, "msg-reply-crash"))?.attributionResolvedAt).toBe(FIXED_NOW - HOUR);
    expect(await scheduledMirrorEvents(t)).toHaveLength(1);
  });
});
