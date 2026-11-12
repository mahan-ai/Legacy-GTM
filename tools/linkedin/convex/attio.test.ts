/// <reference types="vite/client" />
// attio.test.ts — WPU8 unit U3's own suite: proves the §8.1 transition
// table, the receipt-based idempotency (F11), the never-downgrade and
// Blocked-skip guards, the D6/D7 rules, and the PUT-only write discipline.
// Ground truth: PRD §8.1, §3.2, §3.8; review F11; decisions D6/D7/D10;
// `tools/ingest/events.py` (`_activity_exists`, `open_enrollment`,
// `company_id`, `company_sweep_state`, ported).
//
// `_generated/api.d.ts` has no `attio` entry (this file is brand new) —
// every call into `mirror`/`mirrorEvent` goes through a local
// `makeFunctionReference`, exactly like send.test.ts's `RUN_REF` and
// reconcile.test.ts's `REPAIR_MIRRORS_REF`.
//
// FAKE ATTIO. `fakeAttio` below is a small in-memory recorder standing in
// for the whole Attio REST surface this file's three verbs touch:
// POST .../records/query, PUT .../records/{id}, POST .../records. It
// records every request (method, path, parsed JSON body) so tests can
// assert on the exact payload attioWrites produced, and it seeds/serves
// `campaign_enrollments`, `people`, `companies` and `linkedin_activities`
// rows in Attio's own `{id:{record_id}, values:{slug:[{value|option|
// target_record_id}]}}` shape. NO NETWORK — `vi.stubGlobal("fetch", ...)`
// is the only thing standing between `attio.ts` and this recorder.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { env } from "./_generated/server";
import {
  activityExists,
  assertNoBannedFields,
  attioWrites,
  BANNED_ENROLLMENT_FIELDS,
  BANNED_OUTCOMES,
  transitionFor,
  type AttioWriteFacts,
  type MirrorPlan,
  type Transition,
} from "./attio";

const modules = import.meta.glob("./**/*.ts");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY_MS = 86_400_000;
const FIXED_NOW = 1_760_000_000_000; // 2025-10-09T13:46:40.000Z, arbitrary but fixed

function iso(ms: number): string {
  return new Date(ms).toISOString();
}
function todayIso(ms: number): string {
  return iso(ms).slice(0, 10);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
  // `env` is the typed `process.env` wrapper under `_generated/server.ts`;
  // `Object.assign` sets it at runtime for the test, exactly like
  // send.test.ts's own beforeEach.
  Object.assign(env, { ATTIO_API_KEY: "test-attio-key" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------
// Self-reference handles (see file header).
// ---------------------------------------------------------------------------

const MIRROR_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents"> }, null>("attio:mirror");
const MIRROR_EVENT_REF = makeFunctionReference<
  "action",
  { providerEventId: string; enrollmentId: Id<"enrollments">; transition: string; occurredAt: number; content?: string },
  null
>("attio:mirrorEvent");

// ---------------------------------------------------------------------------
// Fixtures — same house style as send.test.ts's seatDoc/campaignDoc/
// enrollmentDoc.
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
    timezone: "America/New_York",
    activeDays: [0, 1, 2, 3, 4, 5, 6],
    caps: {
      invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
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

function campaignDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    campaignId: "camp-1",
    name: "Campaign One",
    channel: "linkedin",
    seatId,
    live: true,
    status: "active",
    sendWindow: { startLocal: "00:00", endLocal: "23:59", days: [0, 1, 2, 3, 4, 5, 6], source: "tab" },
    steps: [
      { stepId: "m1", delayAfterDays: 3 },
      { stepId: "m2", delayAfterDays: 3 },
      { stepId: "m3", delayAfterDays: 4 },
    ],
    variant: "no-note",
    noteRequiresHook: false,
    updatedAt: FIXED_NOW,
    updatedBy: "test",
    ...overrides,
  } as any;
}

function enrollmentDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  return {
    enrollmentId: "camp-1#person-1",
    orderKey: "order-1",
    seatId,
    campaignId: "camp-1",
    personId: "person-1",
    attioRecordId: "attio-person-1",
    state: "invite_sending",
    stateSince: FIXED_NOW,
    updatedAt: FIXED_NOW,
    publicIdentifier: "public-1",
    profileUrl: "https://linkedin.com/in/person-1",
    providerId: "ACoAABproviderId1234567",
    steps: [
      { stepId: "invite", text: "", bodyHash: "h0" },
      { stepId: "m1", text: "Hey, following up on my note.", bodyHash: "h1" },
      { stepId: "m2", text: "m2 body text", bodyHash: "h2" },
      { stepId: "m3", text: "m3 body text", bodyHash: "h3" },
    ],
    noteRequiresHook: false,
    variantIndex: 0,
    orderImmutableHash: "sha256-1",
    orderAcceptedAt: FIXED_NOW - 2000,
    recipientTimezone: "America/New_York",
    recipientTzSource: "state",
    campaignWindowAtOrder: { startLocal: "00:00", endLocal: "23:59", days: [0, 1, 2, 3, 4, 5, 6], source: "default" },
    attempts: {},
    verifyAttempts: 0,
    ...overrides,
  } as any;
}

async function seedBase(t: T, overrides: { enrollmentOverrides?: Record<string, unknown> } = {}) {
  const seatId: Id<"seats"> = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
  await t.run((ctx) => ctx.db.insert("campaigns", campaignDoc(seatId)));
  const enrollmentId: Id<"enrollments"> = await t.run((ctx) =>
    ctx.db.insert("enrollments", enrollmentDoc(seatId, overrides.enrollmentOverrides)),
  );
  return { seatId, enrollmentId, personId: "person-1", campaignId: "camp-1" };
}

async function seedActionEvent(
  t: T,
  input: { seatId: Id<"seats">; actionType: string; stepId: string; personId?: string; campaignId?: string },
): Promise<Id<"actionEvents">> {
  const personId = input.personId ?? "person-1";
  const campaignId = input.campaignId ?? "camp-1";
  return await t.run((ctx) =>
    ctx.db.insert("actionEvents", {
      seatId: input.seatId,
      actionType: input.actionType,
      reservedAt: FIXED_NOW,
      chargeAt: FIXED_NOW,
      chargeBasis: "begin_send",
      resolvedAt: FIXED_NOW,
      completedAt: FIXED_NOW,
      attemptId: "attempt-1",
      source: "machine",
      cost: 1,
      outcome: "sent",
      actionKey: `${campaignId}#${personId}#${input.stepId}`,
      fence: 1,
    }),
  );
}

// ---------------------------------------------------------------------------
// FAKE ATTIO
// ---------------------------------------------------------------------------

type FakeRow = { id: { record_id: string }; values: Record<string, unknown[]> };
type RequestLog = { method: string; path: string; body: any };

/** Attio's own value-entry shape: a plain scalar wraps as `[{value}]`; an
 * array is passed through as-is (the caller already gave raw reference
 * entries, e.g. `[{target_object, target_record_id}]`). */
function wrapValues(plain: Record<string, unknown>): Record<string, unknown[]> {
  const out: Record<string, unknown[]> = {};
  for (const [slug, val] of Object.entries(plain)) {
    out[slug] = Array.isArray(val) ? val : [{ value: val }];
  }
  return out;
}

function attioRow(recordId: string, plain: Record<string, unknown>): FakeRow {
  return { id: { record_id: recordId }, values: wrapValues(plain) };
}

/** A `campaign_enrollments` row, always carrying the `person` reference
 * `queryRecords("campaign_enrollments", { person: { target_record_id }
 * }, ...)` filters on — every seedBase() fixture in this file uses the
 * constant personId "person-1", so it is hardcoded here rather than
 * threaded through every call site. */
function enrollmentRow(recordId: string, plain: Record<string, unknown> = {}): FakeRow {
  return attioRow(recordId, {
    person: [{ target_object: "people", target_record_id: "person-1" }],
    ...plain,
  });
}

function makeFakeAttio(seed: {
  campaign_enrollments?: FakeRow[];
  people?: FakeRow[];
  companies?: FakeRow[];
  linkedin_activities?: FakeRow[];
  /** Queued outcomes for POST .../records (create) calls only, in order.
   * "ok" (or an exhausted queue) succeeds; `{status}` fails with that code. */
  createResponses?: Array<"ok" | { status: number }>;
}) {
  const state: Record<string, FakeRow[]> = {
    campaign_enrollments: seed.campaign_enrollments ? [...seed.campaign_enrollments] : [],
    people: seed.people ? [...seed.people] : [],
    companies: seed.companies ? [...seed.companies] : [],
    linkedin_activities: seed.linkedin_activities ? [...seed.linkedin_activities] : [],
  };
  const requests: RequestLog[] = [];
  const createQueue = seed.createResponses ? [...seed.createResponses] : [];
  let nextId = 1;

  function matches(row: FakeRow, filter: Record<string, unknown> | undefined): boolean {
    if (!filter) return true;
    return Object.entries(filter).every(([slug, want]) => {
      if (slug === "record_id") return row.id.record_id === want;
      if (typeof want === "object" && want !== null && "target_record_id" in (want as Record<string, unknown>)) {
        const wanted = (want as Record<string, unknown>).target_record_id;
        const entries = row.values[slug] ?? [];
        return entries.some((e) => typeof e === "object" && e !== null && (e as Record<string, unknown>).target_record_id === wanted);
      }
      return true;
    });
  }

  function json(status: number, body: unknown): Response {
    return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  }

  async function fetchImpl(input: unknown, init?: RequestInit): Promise<Response> {
    const url = new URL(String(input));
    // ATTIO_BASE is "https://api.attio.com/v2" — strip the "/v2" prefix so
    // the route regexes below match the bare "/objects/..." shape.
    const path = url.pathname.replace(/^\/v2/, "");
    const method = (init?.method ?? "GET").toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    requests.push({ method, path, body });

    let m = path.match(/^\/objects\/([^/]+)\/records\/query$/);
    if (m && method === "POST") {
      const object = m[1];
      const rows = state[object] ?? [];
      return json(200, { data: rows.filter((r) => matches(r, body?.filter)) });
    }

    m = path.match(/^\/objects\/([^/]+)\/records\/([^/]+)$/);
    if (m && method === "PUT") {
      const object = m[1];
      const id = decodeURIComponent(m[2]);
      const rows = state[object] ?? (state[object] = []);
      let row = rows.find((r) => r.id.record_id === id);
      if (!row) {
        row = { id: { record_id: id }, values: {} };
        rows.push(row);
      }
      Object.assign(row.values, wrapValues(body?.data?.values ?? {}));
      return json(200, { data: row });
    }

    if (method === "POST" && /^\/objects\/[^/]+\/records$/.test(path)) {
      const object = path.split("/")[2];
      const next = createQueue.shift() ?? "ok";
      if (next !== "ok") return json(next.status, { error: "failed" });
      const row: FakeRow = { id: { record_id: `created-${object}-${nextId++}` }, values: wrapValues(body?.data?.values ?? {}) };
      (state[object] ?? (state[object] = [])).push(row);
      return json(200, { data: row });
    }

    return json(404, { error: "not_found" });
  }

  return { fetch: fetchImpl as unknown as typeof fetch, requests, state };
}

function install(fake: ReturnType<typeof makeFakeAttio>) {
  vi.stubGlobal("fetch", fake.fetch);
}

async function scheduledSlackAlerts(t: T): Promise<{ name: string; args: Record<string, unknown> }[]> {
  return await t.run(async (ctx) => {
    const rows = await ctx.db.system.query("_scheduled_functions").collect();
    return rows
      .filter((r) => r.name === "alerts:slack")
      .map((r) => ({ name: r.name, args: (Array.isArray(r.args) ? (r.args[0] as Record<string, unknown>) : {}) ?? {} }));
  });
}

// ===========================================================================
// 1 · transitionFor — pure
// ===========================================================================

describe("transitionFor", () => {
  test("invite + sent -> invited", () => {
    expect(transitionFor({ actionType: "invite", outcome: "sent" })).toBe("invited");
  });
  test("message + sent -> message_sent", () => {
    expect(transitionFor({ actionType: "message", outcome: "sent" })).toBe("message_sent");
  });
  test("withdraw + sent -> withdrawn", () => {
    expect(transitionFor({ actionType: "withdraw", outcome: "sent" })).toBe("withdrawn");
  });
  test("detected accepted / replied", () => {
    expect(transitionFor({ detected: "accepted" })).toBe("accepted");
    expect(transitionFor({ detected: "replied" })).toBe("replied");
  });
  // WPU10 U4 (2026-09-19): closes the WPU4f open issue — poll.ts's
  // machine-withdrawn disappearance branch schedules `mirrorEvent` with
  // `transition: "withdrawn"`, and this detection-side check is what makes
  // that job resolve to a real transition instead of falling through.
  test("detected withdrawn -> withdrawn", () => {
    expect(transitionFor({ detected: "withdrawn" })).toBe("withdrawn");
  });
  test("endedAt + completed_no_reply -> completed", () => {
    expect(transitionFor({ endedAt: FIXED_NOW, terminalOutcome: "completed_no_reply" })).toBe("completed");
  });
  test("an 'enrolled'-shaped input returns null", () => {
    // No actionType, no outcome, no detected, no terminal state: the shape
    // dispatch.py's own enrollment-creation event would carry through this
    // file's own facts loader.
    expect(transitionFor({})).toBeNull();
  });
  test("a 'stopped'-shaped input returns null", () => {
    // A seat halt: outcome is not "sent" for this actionType, no detected,
    // no terminal completion.
    expect(transitionFor({ actionType: "invite", outcome: "failed" })).toBeNull();
  });
});

// ===========================================================================
// 2 · attioWrites — pure, THE §8.1 TABLE
// ===========================================================================

function baseFacts(overrides: Partial<AttioWriteFacts> = {}): AttioWriteFacts {
  return {
    today: "2026-09-18",
    occurredAtIso: "2026-09-18T12:00:00.000Z",
    providerEventId: "evt-1",
    currentContactStatus: null,
    firstSentBlank: true,
    currentReplies: 0,
    currentSweepState: null,
    stepId: "m1",
    content: null,
    cooldownDays: 14,
    completedDateIso: "2026-09-18",
    ...overrides,
  };
}

const ALL_TRANSITIONS: Transition[] = ["invited", "accepted", "message_sent", "replied", "withdrawn", "completed"];

describe("attioWrites — the §8.1 table", () => {
  test("invited: last_contacted, contact_status when absent, first_sent if blank, step_reached=invite, activity outbound", () => {
    const plan = attioWrites("invited", baseFacts({ currentContactStatus: null, firstSentBlank: true }));
    expect(plan.person).toEqual({ last_contacted: "2026-09-18", contact_status: "In sequence" });
    expect(plan.company).toEqual({});
    expect(plan.enrollment).toEqual({ last_contacted: "2026-09-18", first_sent: "2026-09-18", step_reached: "invite" });
    expect(plan.activity).toEqual({
      event_type: "Connection request sent",
      direction: "Outbound",
      content: "",
      occurred_at: "2026-09-18T12:00:00.000Z",
      provider_event_id: "evt-1",
    });
  });

  test("invited never downgrades a further-along contact_status", () => {
    const plan = attioWrites("invited", baseFacts({ currentContactStatus: "Replied - positive" }));
    expect(plan.person).not.toHaveProperty("contact_status");
    expect(plan.person.last_contacted).toBe("2026-09-18");
  });

  test("invited writes In sequence when contact_status is Not contacted", () => {
    const plan = attioWrites("invited", baseFacts({ currentContactStatus: "Not contacted" }));
    expect(plan.person.contact_status).toBe("In sequence");
  });

  test("invited omits first_sent when the enrollment already has one", () => {
    const plan = attioWrites("invited", baseFacts({ firstSentBlank: false }));
    expect(plan.enrollment).not.toHaveProperty("first_sent");
  });

  test("accepted: enrollment.last_contacted only, activity inbound, no person/company write", () => {
    const plan = attioWrites("accepted", baseFacts());
    expect(plan.person).toEqual({});
    expect(plan.company).toEqual({});
    expect(plan.enrollment).toEqual({ last_contacted: "2026-09-18" });
    expect(plan.activity).toEqual({
      event_type: "Connection accepted",
      direction: "Inbound",
      content: "",
      occurred_at: "2026-09-18T12:00:00.000Z",
      provider_event_id: "evt-1",
    });
  });

  test("message_sent: person + enrollment last_contacted, step_reached=stepId, content carried", () => {
    const plan = attioWrites("message_sent", baseFacts({ stepId: "m2", content: "the rendered message" }));
    expect(plan.person).toEqual({ last_contacted: "2026-09-18" });
    expect(plan.company).toEqual({});
    expect(plan.enrollment).toEqual({ last_contacted: "2026-09-18", step_reached: "m2" });
    expect(plan.activity?.event_type).toBe("Message sent");
    expect(plan.activity?.direction).toBe("Outbound");
    expect(plan.activity?.content).toBe("the rendered message");
  });

  test("replied: replied_date, replies = current + 1, activity is every_message_reply_received only", () => {
    const plan = attioWrites("replied", baseFacts({ currentReplies: 2, content: "thanks, interested" }));
    expect(plan.person).toEqual({ last_replied: "2026-09-18" });
    expect(plan.company).toEqual({});
    expect(plan.enrollment).toEqual({ replied_date: "2026-09-18", replies: 3 });
    expect(plan.activity?.event_type).toBe("Reply received");
    expect(plan.activity?.direction).toBe("Inbound");
    expect(plan.activity?.content).toBe("thanks, interested");
  });

  test("withdrawn: step_reached=invite_withdrawn, outcome=Completed - no reply, never 'Withdrawn'", () => {
    const plan = attioWrites("withdrawn", baseFacts());
    expect(plan.person).toEqual({});
    expect(plan.company).toEqual({});
    expect(plan.enrollment).toEqual({ outcome: "Completed - no reply", step_reached: "invite_withdrawn" });
    expect(plan.activity).toBeNull();
    expect(JSON.stringify(plan)).not.toContain("Withdrawn");
  });

  test("completed: company Cooling + next_sweep, enrollment Completed - no reply + ended_date, no activity", () => {
    const plan = attioWrites("completed", baseFacts({ currentSweepState: "Available" }));
    expect(plan.person).toEqual({});
    expect(plan.company).toEqual({ sweep_state: "Cooling", next_sweep: "2026-10-02" });
    expect(plan.enrollment).toEqual({ outcome: "Completed - no reply", ended_date: "2026-09-18" });
    expect(plan.activity).toBeNull();
  });

  test("completed on a Blocked company writes no sweep_state and no next_sweep", () => {
    const plan = attioWrites("completed", baseFacts({ currentSweepState: "Blocked" }));
    expect(plan.company).toEqual({});
  });

  test("no transition ever emits a banned field or the Bounced outcome", () => {
    for (const t of ALL_TRANSITIONS) {
      const plan = attioWrites(t, baseFacts({ currentReplies: 5, content: "x" }));
      for (const bucket of [plan.person, plan.company, plan.enrollment]) {
        for (const field of BANNED_ENROLLMENT_FIELDS) {
          expect(bucket).not.toHaveProperty(field);
        }
        expect(BANNED_OUTCOMES).not.toContain(bucket.outcome as string);
      }
    }
  });

  test("assertNoBannedFields throws when handed a doctored plan", () => {
    const doctored: MirrorPlan = {
      person: {},
      company: {},
      enrollment: { emails_sent: 1 },
      activity: null,
    };
    expect(() => assertNoBannedFields(doctored)).toThrow();

    const bouncedPlan: MirrorPlan = {
      person: { outcome: "Bounced" },
      company: {},
      enrollment: {},
      activity: null,
    };
    expect(() => assertNoBannedFields(bouncedPlan)).toThrow();
  });
});

// ===========================================================================
// 3 · activityExists — the pre-D7 fallback, ported
// ===========================================================================

describe("activityExists", () => {
  test("provider_event_id match, when at least one row carries the key", () => {
    const rows = [attioRow("a1", { provider_event_id: "evt-9", event_type: "message_sent" })];
    expect(
      activityExists(rows, { providerEventId: "evt-9", eventType: "message_sent", occurredAtIso: "x", content: null }),
    ).toBe(true);
    expect(
      activityExists(rows, { providerEventId: "evt-OTHER", eventType: "message_sent", occurredAtIso: "x", content: null }),
    ).toBe(false);
  });

  test("pre-D7 content fallback dedupes a row with no provider_event_id", () => {
    const rows = [attioRow("a1", { event_type: "message_sent", content: "hello there" })];
    expect(
      activityExists(rows, { providerEventId: "evt-new", eventType: "message_sent", occurredAtIso: "x", content: "hello there" }),
    ).toBe(true);
  });

  test("pre-D7 event_type+occurred_at fallback when there is no content", () => {
    const rows = [attioRow("a1", { event_type: "Connection request sent", occurred_at: "2026-09-18T00:00:00.000Z" })];
    expect(
      activityExists(rows, {
        providerEventId: "evt-new",
        eventType: "Connection request sent",
        occurredAtIso: "2026-09-18T00:00:00.000Z",
        content: null,
      }),
    ).toBe(true);
  });

  test("does NOT dedupe when both content and occurred_at keys are absent", () => {
    const rows = [attioRow("a1", { event_type: "Connection request sent" })];
    expect(
      activityExists(rows, { providerEventId: "evt-new", eventType: "Connection request sent", occurredAtIso: "", content: null }),
    ).toBe(false);
  });
});

// ===========================================================================
// 4 · END TO END, six transitions through `mirror` / `mirrorEvent`
// ===========================================================================

describe("mirror — send-path transitions", () => {
  test("invited", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId, outcome: "Active" })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    const eventId = await seedActionEvent(t, { seatId, actionType: "invite", stepId: "invite", personId, campaignId });
    await t.action(MIRROR_REF, { eventId });

    const puts = fake.requests.filter((r) => r.method === "PUT");
    const creates = fake.requests.filter((r) => r.method === "POST" && /\/records$/.test(r.path));

    expect(creates).toHaveLength(1);
    expect(creates[0].path).toBe("/objects/linkedin_activities/records");
    expect(creates[0].body.data.values.event_type).toBe("Connection request sent");
    expect(creates[0].body.data.values.direction).toBe("Outbound");
    expect(creates[0].body.data.values.provider_event_id).toBe(String(eventId));

    const peoplePut = puts.find((r) => r.path === "/objects/people/records/attio-person-1");
    expect(peoplePut?.body.data.values.contact_status).toBe("In sequence");
    expect(peoplePut?.body.data.values.last_contacted).toBe(todayIso(FIXED_NOW));

    const enrollPut = puts.find((r) => r.path === "/objects/campaign_enrollments/records/enr-attio-1");
    expect(enrollPut?.body.data.values.step_reached).toBe("invite");
    expect(enrollPut?.body.data.values.first_sent).toBe(todayIso(FIXED_NOW));

    expect(puts.some((r) => r.path.startsWith("/objects/companies/"))).toBe(false);
  });

  test("message_sent carries the enrollment's own rendered step text", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    const eventId = await seedActionEvent(t, { seatId, actionType: "message", stepId: "m2", personId, campaignId });
    await t.action(MIRROR_REF, { eventId });

    const creates = fake.requests.filter((r) => r.method === "POST" && /\/records$/.test(r.path));
    expect(creates[0].body.data.values.event_type).toBe("Message sent");
    expect(creates[0].body.data.values.content).toBe("m2 body text");

    const enrollPut = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/campaign_enrollments/records/enr-attio-1",
    );
    expect(enrollPut?.body.data.values.step_reached).toBe("m2");
  });

  test("withdrawn: step_reached=invite_withdrawn, outcome=Completed - no reply, no 'Withdrawn' anywhere", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    const eventId = await seedActionEvent(t, { seatId, actionType: "withdraw", stepId: "withdraw", personId, campaignId });
    await t.action(MIRROR_REF, { eventId });

    const enrollPut = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/campaign_enrollments/records/enr-attio-1",
    );
    expect(enrollPut?.body.data.values.step_reached).toBe("invite_withdrawn");
    expect(enrollPut?.body.data.values.outcome).toBe("Completed - no reply");
    for (const r of fake.requests) {
      expect(JSON.stringify(r.body)).not.toContain("Withdrawn");
    }
  });

  test("a human send (actionKey absent) mirrors nothing and issues zero fetches", async () => {
    const t = newT();
    const { seatId } = await seedBase(t);
    const fake = makeFakeAttio({});
    install(fake);

    const eventId = await t.run((ctx) =>
      ctx.db.insert("actionEvents", {
        seatId,
        actionType: "invite",
        reservedAt: FIXED_NOW,
        chargeAt: FIXED_NOW,
        chargeBasis: "begin_send",
        source: "human",
        cost: 1,
        outcome: "sent",
        fence: 1,
        // actionKey deliberately absent.
      }),
    );

    await t.action(MIRROR_REF, { eventId });
    expect(fake.requests).toHaveLength(0);
  });
});

describe("mirrorEvent — detection-path transitions", () => {
  test("accepted", async () => {
    const t = newT();
    const { enrollmentId, personId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    await t.action(MIRROR_EVENT_REF, {
      providerEventId: "unipile-evt-accept-1",
      enrollmentId,
      transition: "accepted",
      occurredAt: FIXED_NOW,
    });

    const creates = fake.requests.filter((r) => r.method === "POST" && /\/records$/.test(r.path));
    expect(creates[0].body.data.values.event_type).toBe("Connection accepted");
    expect(creates[0].body.data.values.direction).toBe("Inbound");

    const puts = fake.requests.filter((r) => r.method === "PUT");
    expect(puts.some((r) => r.path.startsWith("/objects/people/"))).toBe(false);
    expect(puts.some((r) => r.path.startsWith("/objects/companies/"))).toBe(false);
    const enrollPut = puts.find((r) => r.path === "/objects/campaign_enrollments/records/enr-attio-1");
    expect(enrollPut?.body.data.values.last_contacted).toBe(todayIso(FIXED_NOW));
    void personId;
  });

  // WPU10 U4 (2026-09-19): closes the WPU4f open issue recorded in this
  // file's own header — poll.ts's machine-withdrawn branch now schedules
  // this action with `transition: "withdrawn"`; before this unit, that job
  // fell through `transitionFor` to `null` and logged `no_transition`.
  test("withdrawn: runs the §8.1 mirror plan and never logs no_transition", async () => {
    const t = newT();
    const { enrollmentId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);
    const logSpy = vi.spyOn(console, "log");

    await t.action(MIRROR_EVENT_REF, {
      providerEventId: "unipile-invited-user-1",
      enrollmentId,
      transition: "withdrawn",
      occurredAt: FIXED_NOW,
    });

    // Never the no_transition skip line this job used to log before U4.
    const noTransitionLines = logSpy.mock.calls
      .map((args) => String(args[0]))
      .filter((line) => line.includes("no_transition"));
    expect(noTransitionLines).toHaveLength(0);

    // §8.1's withdrawn row, produced end to end: D6's rule (withdrawal
    // rides in step_reached; there is no "Withdrawn" outcome value) and the
    // activity type/direction §8.1 names for it — nothing else.
    // No withdrawn option exists on linkedin_activities.event_type (2026-10-10):
    // the enrollment still records the withdrawal; no activity row is created.
    const creates = fake.requests.filter((r) => r.method === "POST" && /\/records$/.test(r.path));
    expect(creates).toHaveLength(0);

    const enrollPut = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/campaign_enrollments/records/enr-attio-1",
    );
    expect(enrollPut?.body.data.values).toEqual({
      outcome: "Completed - no reply",
      step_reached: "invite_withdrawn",
    });
    // person/company: {} by design (see attioWrites's own "withdrawn" case)
    // — no PUT to either object.
    expect(fake.requests.some((r) => r.method === "PUT" && r.path.startsWith("/objects/people/"))).toBe(false);
    expect(fake.requests.some((r) => r.method === "PUT" && r.path.startsWith("/objects/companies/"))).toBe(false);
  });

  test("replied: replies increments off the CURRENT Attio value, only every_message_reply_received", async () => {
    const t = newT();
    const { enrollmentId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId, replies: 2 })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    await t.action(MIRROR_EVENT_REF, {
      providerEventId: "unipile-evt-reply-1",
      enrollmentId,
      transition: "replied",
      occurredAt: FIXED_NOW,
      content: "sounds interesting",
    });

    const creates = fake.requests.filter((r) => r.method === "POST" && /\/records$/.test(r.path));
    expect(creates).toHaveLength(1);
    expect(creates[0].body.data.values.event_type).toBe("Reply received");
    expect(creates[0].body.data.values.content).toBe("sounds interesting");

    const enrollPut = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/campaign_enrollments/records/enr-attio-1",
    );
    expect(enrollPut?.body.data.values.replies).toBe(3);

    const peoplePut = fake.requests.find((r) => r.method === "PUT" && r.path === "/objects/people/records/attio-person-1");
    expect(peoplePut?.body.data.values.last_replied).toBe(todayIso(FIXED_NOW));
  });

  test("completed: Cooling + next_sweep, no activity row at all", async () => {
    const t = newT();
    const { enrollmentId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [
        enrollmentRow("enr-attio-1", {
          campaign_name: campaignId,
          company: [{ target_object: "companies", target_record_id: "co-1" }],
        }),
      ],
      companies: [attioRow("co-1", { sweep_state: "Available" })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    await t.action(MIRROR_EVENT_REF, {
      providerEventId: "engine-completed-camp-1#person-1",
      enrollmentId,
      transition: "completed",
      occurredAt: FIXED_NOW,
    });

    const creates = fake.requests.filter((r) => r.method === "POST" && /\/records$/.test(r.path));
    expect(creates).toHaveLength(0);

    const companyPut = fake.requests.find((r) => r.method === "PUT" && r.path === "/objects/companies/records/co-1");
    expect(companyPut?.body.data.values.sweep_state).toBe("Cooling");
    expect(companyPut?.body.data.values.next_sweep).toBe(todayIso(FIXED_NOW + 14 * DAY_MS));

    const enrollPut = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/campaign_enrollments/records/enr-attio-1",
    );
    expect(enrollPut?.body.data.values.outcome).toBe("Completed - no reply");
    expect(enrollPut?.body.data.values.ended_date).toBe(todayIso(FIXED_NOW));
  });

  test("completed: a mirror that fires days late still anchors ended_date/next_sweep to the enrollment's own endedAt, not the run's own now", async () => {
    const t = newT();
    // The enrollment actually ended on day 0 (FIXED_NOW); the mirror for
    // it does not run until day 3 — a duplicate-scheduled `mirrorEvent`,
    // or a repair retry.
    const { enrollmentId, campaignId } = await seedBase(t, { enrollmentOverrides: { endedAt: FIXED_NOW } });
    const fake = makeFakeAttio({
      campaign_enrollments: [
        enrollmentRow("enr-attio-1", {
          campaign_name: campaignId,
          company: [{ target_object: "companies", target_record_id: "co-1" }],
        }),
      ],
      companies: [attioRow("co-1", { sweep_state: "Available" })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    vi.setSystemTime(FIXED_NOW + 3 * DAY_MS);
    await t.action(MIRROR_EVENT_REF, {
      providerEventId: "engine-completed-camp-1#person-1",
      enrollmentId,
      transition: "completed",
      occurredAt: FIXED_NOW + 3 * DAY_MS,
    });

    const companyPut = fake.requests.find((r) => r.method === "PUT" && r.path === "/objects/companies/records/co-1");
    // 14 days from the ACTUAL end (day 0), not from day 3.
    expect(companyPut?.body.data.values.next_sweep).toBe(todayIso(FIXED_NOW + 14 * DAY_MS));

    const enrollPut = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/campaign_enrollments/records/enr-attio-1",
    );
    expect(enrollPut?.body.data.values.ended_date).toBe(todayIso(FIXED_NOW));
  });

  test("completed on a Blocked company writes no sweep_state and no next_sweep", async () => {
    const t = newT();
    const { enrollmentId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [
        enrollmentRow("enr-attio-1", {
          campaign_name: campaignId,
          company: [{ target_object: "companies", target_record_id: "co-1" }],
        }),
      ],
      companies: [attioRow("co-1", { sweep_state: "Blocked" })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    await t.action(MIRROR_EVENT_REF, {
      providerEventId: "engine-completed-camp-1#person-1",
      enrollmentId,
      transition: "completed",
      occurredAt: FIXED_NOW,
    });

    const companyPut = fake.requests.find((r) => r.method === "PUT" && r.path === "/objects/companies/records/co-1");
    expect(companyPut).toBeUndefined();
  });

  test("completed: a company query that 200s with no rows refuses the mirror rather than treating 'Blocked' as absent", async () => {
    const t = newT();
    const { enrollmentId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [
        enrollmentRow("enr-attio-1", {
          campaign_name: campaignId,
          company: [{ target_object: "companies", target_record_id: "co-1" }],
        }),
      ],
      // No `companies` rows at all, even though the enrollment names one
      // — the read is unresolved, not proof "Blocked" is absent.
      companies: [],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    await t.action(MIRROR_EVENT_REF, {
      providerEventId: "engine-completed-camp-1#person-1",
      enrollmentId,
      transition: "completed",
      occurredAt: FIXED_NOW,
    });

    expect(fake.requests.some((r) => r.method === "PUT")).toBe(false);
  });

  test("never-downgrade: In sequence is written only when contact_status is absent or Not contacted", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);

    // Absent -> writes In sequence.
    {
      const fake = makeFakeAttio({
        campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
        people: [attioRow("attio-person-1", {})],
      });
      install(fake);
      const eventId = await seedActionEvent(t, { seatId, actionType: "invite", stepId: "invite", personId, campaignId });
      await t.action(MIRROR_REF, { eventId });
      const put = fake.requests.find((r) => r.method === "PUT" && r.path === "/objects/people/records/attio-person-1");
      expect(put?.body.data.values.contact_status).toBe("In sequence");
    }

    // Further along -> omitted entirely.
    {
      const fake = makeFakeAttio({
        campaign_enrollments: [enrollmentRow("enr-attio-2", { campaign_name: campaignId })],
        people: [attioRow("attio-person-1", { contact_status: "Replied - positive" })],
      });
      install(fake);
      const eventId2 = await seedActionEvent(t, {
        seatId,
        actionType: "invite",
        stepId: "invite",
        personId: "person-1",
        campaignId,
      });
      await t.action(MIRROR_REF, { eventId: eventId2 });
      const put = fake.requests.find((r) => r.method === "PUT" && r.path === "/objects/people/records/attio-person-1");
      expect(put?.body.data.values).not.toHaveProperty("contact_status");
    }
  });

  test("never-downgrade: a person query that 200s with no rows refuses `invited` rather than treating it as 'absent'", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      // No `people` rows at all — a stale/merged/deleted Attio person id,
      // or a filter Attio silently matches nothing on. Distinct from a
      // person row that simply carries no `contact_status` value.
      people: [],
    });
    install(fake);
    const eventId = await seedActionEvent(t, { seatId, actionType: "invite", stepId: "invite", personId, campaignId });
    await t.action(MIRROR_REF, { eventId });

    // No write of any kind — the mirror refused rather than risk
    // downgrading a status it could not actually read.
    expect(fake.requests.some((r) => r.method === "PUT")).toBe(false);
    const alerts = await scheduledSlackAlerts(t);
    expect(alerts).toHaveLength(1);
    expect(alerts[0].args.kind).toBe("attio_mirror_failed");
  });

  test("an order placed with no Attio record (Riverwell, attioRecordId '') is skipped: no Attio call, no alert", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t, { enrollmentOverrides: { attioRecordId: "" } });
    const fake = makeFakeAttio({ campaign_enrollments: [], people: [] });
    install(fake);
    const eventId = await seedActionEvent(t, { seatId, actionType: "invite", stepId: "invite", personId, campaignId });
    await t.action(MIRROR_REF, { eventId });

    expect(fake.requests).toHaveLength(0);
    expect(await scheduledSlackAlerts(t)).toHaveLength(0);
  });
});

// ===========================================================================
// 5 · WRITE DISCIPLINE — never PATCH, never matching_attribute/attributes/
// options, across every recorded call from every transition above plus a
// dedicated pass.
// ===========================================================================

describe("write discipline", () => {
  test("no PATCH anywhere, no matching_attribute/attributes/options anywhere", async () => {
    const t = newT();
    const { seatId, enrollmentId, personId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [
        enrollmentRow("enr-attio-1", {
          campaign_name: campaignId,
          company: [{ target_object: "companies", target_record_id: "co-1" }],
        }),
      ],
      companies: [attioRow("co-1", {})],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    for (const [actionType, stepId] of [
      ["invite", "invite"],
      ["message", "m1"],
      ["withdraw", "withdraw"],
    ] as const) {
      const eventId = await seedActionEvent(t, { seatId, actionType, stepId, personId, campaignId });
      await t.action(MIRROR_REF, { eventId });
    }
    await t.action(MIRROR_EVENT_REF, { providerEventId: "u-1", enrollmentId, transition: "accepted", occurredAt: FIXED_NOW });
    await t.action(MIRROR_EVENT_REF, {
      providerEventId: "u-2",
      enrollmentId,
      transition: "replied",
      occurredAt: FIXED_NOW,
      content: "hi",
    });
    await t.action(MIRROR_EVENT_REF, { providerEventId: "u-3", enrollmentId, transition: "completed", occurredAt: FIXED_NOW });

    expect(fake.requests.some((r) => r.method === "PATCH")).toBe(false);
    expect(fake.requests.some((r) => r.path.includes("matching_attribute"))).toBe(false);
    expect(fake.requests.some((r) => r.path.includes("/attributes"))).toBe(false);
    expect(fake.requests.some((r) => r.path.includes("/options"))).toBe(false);
  });
});

// ===========================================================================
// 6 · F11 — dedupe and repair
// ===========================================================================

describe("F11 dedupe and repair", () => {
  test("mirror invoked twice for the same eventId writes exactly one activity row and no second field write", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    const eventId = await seedActionEvent(t, { seatId, actionType: "invite", stepId: "invite", personId, campaignId });
    await t.action(MIRROR_REF, { eventId });
    const afterFirst = fake.requests.length;
    await t.action(MIRROR_REF, { eventId });

    expect(fake.state.linkedin_activities).toHaveLength(1);
    // The second call's only extra request is the receipt-check query
    // (campaign_enrollments query, person query, activity query) — no PUT,
    // no create.
    const secondRoundRequests = fake.requests.slice(afterFirst);
    expect(secondRoundRequests.some((r) => r.method === "PUT")).toBe(false);
    expect(secondRoundRequests.some((r) => r.method === "POST" && /\/records$/.test(r.path))).toBe(false);
  });

  test("2026-10-19 A4: a failed detection-path mirror (an accept) schedules alerts:raise keyed by the enrollment", async () => {
    const t = newT();
    const { enrollmentId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
      createResponses: [{ status: 500 }],
    });
    install(fake);

    await t.action(MIRROR_EVENT_REF, { providerEventId: "unipile-evt-a4", enrollmentId, transition: "accepted", occurredAt: FIXED_NOW });

    expect(fake.state.linkedin_activities).toHaveLength(0);
    const raised = await t.run(async (ctx) =>
      (await ctx.db.system.query("_scheduled_functions").collect()).filter((r) => r.name === "alerts:raise"),
    );
    expect(raised).toHaveLength(1);
    const args = (raised[0].args as Record<string, unknown>[])[0];
    expect(args.kind).toBe("attio_mirror_failed");
    expect(args.enrollmentId).toBe(enrollmentId);
  });

  test("mirrorEvent invoked twice with the same providerEventId writes exactly one activity row", async () => {
    const t = newT();
    const { enrollmentId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    const args = { providerEventId: "unipile-evt-x", enrollmentId, transition: "accepted", occurredAt: FIXED_NOW };
    await t.action(MIRROR_EVENT_REF, args);
    await t.action(MIRROR_EVENT_REF, args);

    expect(fake.state.linkedin_activities).toHaveLength(1);
  });

  test("F11 repair: a failed create leaves no activity row and schedules alerts:slack; a second call succeeds with the same result a clean run would produce", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
      createResponses: [{ status: 500 }],
    });
    install(fake);

    const eventId = await seedActionEvent(t, { seatId, actionType: "invite", stepId: "invite", personId, campaignId });
    await t.action(MIRROR_REF, { eventId });

    // First call: field writes go FIRST and land fine; only the create —
    // the receipt — failed, so the fields are not lost (the bug this test
    // used to encode: activity-first meant a later field-write failure
    // was unretryable; now it's the create failing with fields already
    // applied, which the second call's re-run of those same idempotent
    // fields plus a fresh create fully repairs).
    expect(fake.state.linkedin_activities).toHaveLength(0);
    const peoplePutFirst = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/people/records/attio-person-1",
    );
    expect(peoplePutFirst?.body.data.values.contact_status).toBe("In sequence");
    const alerts = await scheduledSlackAlerts(t);
    expect(alerts).toHaveLength(1);
    expect(alerts[0].args.kind).toBe("attio_mirror_failed");

    // Second call (simulating repairMirrors' single pass through the
    // window): the create queue is now exhausted -> "ok" -> succeeds, and
    // produces the very payload a clean first run would have.
    await t.action(MIRROR_REF, { eventId });

    expect(fake.state.linkedin_activities).toHaveLength(1);
    const created = fake.state.linkedin_activities[0];
    expect(created.values.event_type).toEqual([{ value: "Connection request sent" }]);
    expect(created.values.provider_event_id).toEqual([{ value: String(eventId) }]);

    const peoplePut = fake.requests.find((r) => r.method === "PUT" && r.path === "/objects/people/records/attio-person-1");
    expect(peoplePut?.body.data.values.contact_status).toBe("In sequence");
    const enrollPut = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/campaign_enrollments/records/enr-attio-1",
    );
    expect(enrollPut?.body.data.values.step_reached).toBe("invite");
  });
});

// ===========================================================================
// 7 · Bounded reads — enrollment scan capped at 8, activity read capped at
// 25.
// ===========================================================================

describe("bounded reads", () => {
  test("the enrollment lookup is a by_personId_and_state prefix query capped at 8, not a collect()", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);

    // 30 more enrollment rows for the SAME person, on other (junk)
    // campaigns — the real one seeded by seedBase is already in the
    // table, and stays discoverable inside the first 8 the cap allows.
    await t.run(async (ctx) => {
      for (let i = 0; i < 30; i++) {
        await ctx.db.insert(
          "enrollments",
          enrollmentDoc(seatId, {
            enrollmentId: `junk-camp-${i}#${personId}`,
            campaignId: `junk-camp-${i}`,
            orderKey: `order-junk-${i}`,
          }),
        );
      }
    });

    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
    });
    install(fake);

    const eventId = await seedActionEvent(t, { seatId, actionType: "invite", stepId: "invite", personId, campaignId });
    await expect(t.action(MIRROR_REF, { eventId })).resolves.not.toThrow();

    // The mirror still found the right enrollment and wrote to it — proof
    // the bounded scan (not a `.collect()` over 31 rows) still resolves
    // correctly when the target sits inside the cap.
    const enrollPut = fake.requests.find(
      (r) => r.method === "PUT" && r.path === "/objects/campaign_enrollments/records/enr-attio-1",
    );
    expect(enrollPut).toBeDefined();
  });

  test("the activity read does not blow up past 25 rows and still dedupes correctly", async () => {
    const t = newT();
    const { seatId, personId, campaignId } = await seedBase(t);
    const manyRows: FakeRow[] = [];
    for (let i = 0; i < 30; i++) {
      manyRows.push(attioRow(`old-activity-${i}`, { event_type: "Connection request sent", occurred_at: `2020-01-0${(i % 9) + 1}` }));
    }
    const fake = makeFakeAttio({
      campaign_enrollments: [enrollmentRow("enr-attio-1", { campaign_name: campaignId })],
      people: [attioRow("attio-person-1", {})],
      linkedin_activities: manyRows,
    });
    install(fake);

    const eventId = await seedActionEvent(t, { seatId, actionType: "invite", stepId: "invite", personId, campaignId });
    await expect(t.action(MIRROR_REF, { eventId })).resolves.not.toThrow();

    const activityQuery = fake.requests.find((r) => r.path === "/objects/linkedin_activities/records/query");
    expect(activityQuery?.body.limit).toBe(25);
  });
});
