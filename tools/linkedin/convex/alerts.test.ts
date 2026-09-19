/// <reference types="vite/client" />
// alerts.test.ts — WPU10 unit U2's own suite.
// Ground truth: PRD §3.8, §9.4, §4.7; research note 08 §7.3/§7.5;
// tools/CLAUDE.md's ledger law. See alerts.ts's own file header for the
// design calls this suite proves.
//
// NO NETWORK anywhere: every postSlack call in this file passes an
// explicit stub `fetchImpl`; nothing here touches `globalThis.fetch`.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { env } from "./_generated/server";
import { SENDING_SWEEP_AGE_MS } from "./sequence";
import {
  ALERT_KINDS,
  ALERT_RUN_KIND,
  ALERT_SEVERITY,
  MID_AFTERNOON_HOUR,
  postSlack,
  renderAlert,
  standingAlerts,
  type AlertFacts,
  type AlertKind,
  type StandingFacts,
} from "./alerts";

const modules = import.meta.glob("./**/*.ts");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY_MS = 86_400_000;
const FIXED_NOW = 1_760_000_000_000; // 2025-10-09T13:46:40.000Z, arbitrary but fixed

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
  Object.assign(env, { SLACK_WEBHOOK_URL: "https://hooks.slack.com/services/T00/B00/testtoken" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

function seatDoc(overrides: Record<string, unknown> = {}) {
  return {
    seatId: "seat-1",
    unipileAccountId: "acc-1",
    owner: "mahan",
    label: "Mahan's throwaway",
    unipileStatus: "running",
    isLocked: false,
    governState: "active",
    rampStage: 1,
    rampStageStartedOn: "2026-09-17",
    timezone: "America/New_York",
    activeDays: [0, 1, 2, 3, 4, 5, 6],
    caps: {
      invite: { dayMax: 16, hardStopDay: 20, weekMax: 80, hardStopWeek: 90, randomisationFloorPct: 80 },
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
    updatedAt: Date.now(),
    ...overrides,
  } as any;
}

function actionEventDoc(seatId: unknown, overrides: Record<string, unknown> = {}) {
  const now = Date.now();
  return {
    seatId,
    actionType: "invite",
    reservedAt: now,
    chargeAt: now,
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

// ---------------------------------------------------------------------------
// A stub fetchImpl that records every call, never touches the network.
// ---------------------------------------------------------------------------

function fetchStub(
  responses: Array<{ ok: boolean; status: number } | Error>,
): { calls: Array<{ url: string; init: RequestInit | undefined }>; fn: typeof fetch } {
  const calls: Array<{ url: string; init: RequestInit | undefined }> = [];
  let i = 0;
  const fn = (async (url: string, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    const r = responses[Math.min(i, responses.length - 1)];
    i += 1;
    if (r instanceof Error) throw r;
    return { ok: r.ok, status: r.status } as Response;
  }) as unknown as typeof fetch;
  return { calls, fn };
}

// ===========================================================================
// 1. `slack`'s args shape is byte-identical to what send.ts and attio.ts
//    already declare (comment-backed literal + a real call through it).
// ===========================================================================

describe("slack entry point — frozen shape", () => {
  // Copied VERBATIM from send.ts line 100 and attio.ts's own declaration
  // (~line 175-179). If alerts.ts's real `slack` action ever stops
  // accepting exactly this shape, this reference's call below fails at
  // runtime (Convex validates the actual args, not this TS annotation),
  // which is the point: send.ts and attio.ts hard-code this literal today
  // and cannot be changed by this package.
  const SEND_TS_SLACK_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents">; kind: string }, null>(
    "alerts:slack",
  );

  test("send.ts's/attio.ts's literal SLACK_ALERT reference calls the real action", async () => {
    const t = newT();
    const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));

    const { fn } = fetchStub([{ ok: true, status: 200 }]);
    vi.stubGlobal("fetch", fn);

    // penalty and indeterminate are send.ts's own two live kinds;
    // attio_mirror_failed is attio.ts's. All three are ALERT_KINDS members
    // (unit instruction B) so none of this throws.
    await t.action(SEND_TS_SLACK_REF, { eventId, kind: "penalty" });
    await t.action(SEND_TS_SLACK_REF, { eventId, kind: "indeterminate" });
    await t.action(SEND_TS_SLACK_REF, { eventId, kind: "attio_mirror_failed" });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(3);
    expect(runs.every((r) => r.kind === ALERT_RUN_KIND)).toBe(true);
  });
});

// ===========================================================================
// 2. renderAlert — the five §9.4 texts, verbatim, placeholders filled.
// ===========================================================================

describe("renderAlert — the five PRD §9.4 texts", () => {
  test("checkpoint_or_rate_signal", () => {
    const text = renderAlert("checkpoint_or_rate_signal", {
      seatName: "mahan-throwaway",
      checkpointType: "OTP",
      code: "429",
      time: "2026-09-19T10:00:00.000Z",
    });
    expect(text.startsWith(":rotating_light:")).toBe(true);
    expect(text).toContain("seat `mahan-throwaway` hit a checkpoint (`OTP`) / rate signal (`429`)");
    expect(text).toContain("at `2026-09-19T10:00:00.000Z`");
    expect(text).toContain("<@Luka> / <@Mahan>");
    expect(text).toContain("Do not reconnect the seat in Unipile until this thread is closed.");
  });

  test("seat_disconnected uses the shared 'account disconnected or errored' text", () => {
    const text = renderAlert("seat_disconnected", {
      seatName: "mahan-throwaway",
      time: "2026-09-19T10:00:00.000Z",
      owner: "Mahan",
    });
    expect(text.startsWith(":warning:")).toBe(true);
    expect(text).toContain("status flipped to `disconnected`");
    expect(text).toContain("<@Mahan>: check the LinkedIn app for a banner");
  });

  test("seat_errored uses the same text with status defaulted to errored", () => {
    const text = renderAlert("seat_errored", { seatName: "mahan-throwaway", time: "t" });
    expect(text.startsWith(":warning:")).toBe(true);
    expect(text).toContain("status flipped to `errored`");
    expect(text).toContain("<@Luka>:"); // default owner
  });

  test("seat_disconnected honours an explicit status override (degraded)", () => {
    const text = renderAlert("seat_disconnected", { seatName: "s", time: "t", status: "degraded" });
    expect(text).toContain("status flipped to `degraded`");
  });

  test("accept_rate_collapse", () => {
    const text = renderAlert("accept_rate_collapse", { seatName: "mahan-throwaway", pct: 18, n: 6, time: "t" });
    expect(text.startsWith(":chart_with_downwards_trend:")).toBe(true);
    expect(text).toContain("rolling 30-day accept rate is `18`% over `6` invitations, under the 20% floor");
    expect(text).toContain("halved to `6`/day until it recovers (§2.3)");
    expect(text).toContain("under 15% the seat halts automatically");
  });

  test("two_seat_incident", () => {
    const text = renderAlert("two_seat_incident", {
      signal: "halt:checkpoint",
      seatA: "seat-a",
      seatB: "seat-b",
    });
    expect(text.startsWith(":sos:")).toBe(true);
    expect(text).toContain("the same signal (`halt:checkpoint`) fired on two seats within 24h: `seat-a`, `seat-b`");
    expect(text).toContain("<@Luka>: this needs a human call before anything resumes.");
  });

  test("ramp_step_passed", () => {
    const text = renderAlert("ramp_step_passed", { seatName: "mahan-throwaway", step: "2", n: 8, pct: 30, nextN: 12 });
    expect(text.startsWith(":white_check_mark:")).toBe(true);
    expect(text).toContain("cleared ramp step `2` (`8`/day, accept rate `30`%, zero checkpoints in 7 days)");
    expect(text).toContain("Cap raised to `12`/day starting tomorrow.");
  });

  // WPU10 fixture pack: the §9.4 texts driven by a seat row's own field
  // values, using the unit spec's exact fixture numbers (IN_APP_VALIDATION,
  // 0.14/37) rather than the arbitrary placeholders above.
  test("checkpoint_or_rate_signal from a seat row's checkpointType IN_APP_VALIDATION", () => {
    const seat = seatDoc({ checkpointType: "IN_APP_VALIDATION" }) as any;
    const text = renderAlert("checkpoint_or_rate_signal", {
      seatName: seat.seatId,
      checkpointType: seat.checkpointType,
      time: "2026-09-19T10:00:00.000Z",
    });
    expect(text.startsWith(":rotating_light:")).toBe(true);
    expect(text).toContain("checkpoint (`IN_APP_VALIDATION`)");
  });

  test("accept_rate_collapse from a seat row's acceptRate30d 0.14 over acceptDenominator30d 37", () => {
    const seat = seatDoc({ acceptRate30d: 0.14, acceptDenominator30d: 37, governState: "active" }) as any;
    const pct = Math.round(seat.acceptRate30d * 100);
    const text = renderAlert("accept_rate_collapse", { seatName: seat.seatId, pct, n: seat.acceptDenominator30d, time: "t" });
    expect(text.startsWith(":chart_with_downwards_trend:")).toBe(true);
    expect(text).toContain("rolling 30-day accept rate is `14`% over `37` invitations, under the 20% floor");
    expect(text).toContain("under 15% the seat halts automatically");
  });

  test("an unknown kind renders a generic line instead of throwing", () => {
    expect(() => renderAlert("something_nobody_registered", { rowId: "row-1" })).not.toThrow();
    const text = renderAlert("something_nobody_registered", { rowId: "row-1" });
    expect(text).toContain("something_nobody_registered");
    expect(text).toContain("row-1");
  });

  test("every ALERT_KINDS member renders without throwing", () => {
    for (const kind of ALERT_KINDS) {
      expect(() => renderAlert(kind, { rowId: "r", seatName: "s", time: "t" })).not.toThrow();
    }
  });
});

// ===========================================================================
// 3. renderAlert NEVER interpolates a URL, a hosted-auth link, a webhook
//    URL or an API key.
// ===========================================================================

describe("renderAlert never leaks facts.detail", () => {
  const dangerous: AlertFacts = {
    rowId: "row-1",
    seatName: "mahan-throwaway",
    time: "t",
    detail:
      "reconnect via https://hooks.slack.com/services/SECRET/TOKEN or hosted auth " +
      "https://api.unipile.com/hosted/link?token=fakekey_ABCDEF1234567890",
  };

  test("across every ALERT_KINDS member and the generic fallback", () => {
    for (const kind of [...ALERT_KINDS, "totally_unknown_kind"]) {
      const text = renderAlert(kind, dangerous);
      expect(text).not.toContain("https://");
      expect(text).not.toContain("hooks.slack.com");
      expect(text).not.toContain("fakekey_ABCDEF1234567890");
    }
  });
});

// ===========================================================================
// 4. postSlack — one attempt, no retry, no throw.
// ===========================================================================

describe("postSlack", () => {
  test("exactly one fetch call on a 500, returns {ok:false}", async () => {
    const { calls, fn } = fetchStub([{ ok: false, status: 500 }]);
    const result = await postSlack("https://hooks.slack.com/services/x", "hello", fn);
    expect(calls).toHaveLength(1);
    expect(result).toEqual({ ok: false, status: 500 });
  });

  test("exactly one fetch call on a thrown network error, never throws", async () => {
    const { calls, fn } = fetchStub([new Error("ECONNRESET")]);
    await expect(postSlack("https://hooks.slack.com/services/x", "hello", fn)).resolves.toEqual({
      ok: false,
      status: null,
    });
    expect(calls).toHaveLength(1);
  });

  test("a 200 returns {ok:true}, one call, no retry attempted even if it later fails", async () => {
    const { calls, fn } = fetchStub([{ ok: true, status: 200 }, { ok: false, status: 500 }]);
    const result = await postSlack("https://hooks.slack.com/services/x", "hello", fn);
    expect(result).toEqual({ ok: true, status: 200 });
    expect(calls).toHaveLength(1); // postSlack never calls fetch a second time itself
  });

  test("POSTs {\"text\": text} as JSON and never logs the url", async () => {
    const { calls, fn } = fetchStub([{ ok: true, status: 200 }]);
    const spy = vi.spyOn(console, "log").mockImplementation(() => {});
    const spyErr = vi.spyOn(console, "error").mockImplementation(() => {});
    const url = "https://hooks.slack.com/services/SUPER/SECRET/TOKEN";
    await postSlack(url, "hello world", fn);
    expect(calls[0].url).toBe(url);
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ text: "hello world" });
    for (const call of [...spy.mock.calls, ...spyErr.mock.calls]) {
      for (const arg of call) {
        expect(String(arg)).not.toContain(url);
      }
    }
    spy.mockRestore();
    spyErr.mockRestore();
  });
});

// ===========================================================================
// 5/6. Delivered vs. undelivered — the durable runs-document outcome.
// ===========================================================================

describe("the durable outcome record (recordAlert, via slack/raise)", () => {
  const SLACK_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents">; kind: string }, null>(
    "alerts:slack",
  );
  const RAISE_REF = makeFunctionReference<
    "action",
    { kind: string; at: number; detail?: string },
    null
  >("alerts:raise");

  test("a delivered alert writes a runs doc with kind:'alert', applied:true, stages:[]", async () => {
    const t = newT();
    const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));
    const { fn } = fetchStub([{ ok: true, status: 200 }]);
    vi.stubGlobal("fetch", fn);

    await t.action(SLACK_REF, { eventId, kind: "penalty" });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].kind).toBe(ALERT_RUN_KIND);
    expect(runs[0].applied).toBe(true);
    expect(runs[0].stages).toEqual([]);
    expect(runs[0].balanced).toBe(true);
    expect(runs[0].seatId).toEqual(seatId);
  });

  test("an undelivered alert (Slack 500) writes applied:false, never throws", async () => {
    const t = newT();
    const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));
    const { fn } = fetchStub([{ ok: false, status: 500 }]);
    vi.stubGlobal("fetch", fn);

    await expect(t.action(SLACK_REF, { eventId, kind: "indeterminate" })).resolves.toBeNull();

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].applied).toBe(false);
    expect(runs[0].kind).toBe(ALERT_RUN_KIND);
    expect(runs[0].stages).toEqual([]);
  });

  test("a missing actionEvent still records an attempt rather than throwing", async () => {
    const t = newT();
    const fakeEventId = "actionEvents-nonexistent" as unknown as Id<"actionEvents">;
    const { fn } = fetchStub([{ ok: true, status: 200 }]);
    vi.stubGlobal("fetch", fn);
    // Convex refuses a made-up id string outright in convex-test, so this
    // exercises loadEventFacts's null branch via a real, then-deleted id.
    const t2 = newT();
    const seatId = await t2.run((ctx) => ctx.db.insert("seats", seatDoc()));
    const eventId = await t2.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));
    await t2.run((ctx) => ctx.db.delete("actionEvents", eventId));
    void t;
    void fakeEventId;

    await t2.action(SLACK_REF, { eventId, kind: "attio_mirror_failed" });
    const runs = await t2.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].seatId).toBeUndefined();
  });

  test("raise() with report.ts's own call shape ({kind, at, detail}) records an alert run", async () => {
    const t = newT();
    const { fn } = fetchStub([{ ok: true, status: 200 }]);
    vi.stubGlobal("fetch", fn);

    await t.action(RAISE_REF, { kind: "ledger_unbalanced", at: FIXED_NOW, detail: "select arrived 5 != passed 3 + stopped 1" });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].kind).toBe(ALERT_RUN_KIND);
    expect(runs[0].applied).toBe(true);
    expect(runs[0].startedAt).toBe(FIXED_NOW);
    // detail is accepted but never persisted (unit instruction E, open issue 4).
    expect(JSON.stringify(runs[0])).not.toContain("select arrived 5");
  });

  // WPU10 fixture pack: a detail carrying live-looking secrets (a Slack
  // webhook URL and an API-key-shaped string) must not survive into the
  // rendered text, the inserted runs document, or any console argument.
  test("a detail carrying a fake webhook URL and a fake API key never survives into text, the runs document, or console", async () => {
    const t = newT();
    const { fn } = fetchStub([{ ok: true, status: 200 }]);
    vi.stubGlobal("fetch", fn);
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});

    const SLACK_URL = "https://hooks.slack.com/services/FAKE/TOKEN";
    const API_KEY = "sk-live-FAKE";
    await t.action(RAISE_REF, {
      kind: "ledger_unbalanced",
      at: FIXED_NOW,
      detail: `reconnect via ${SLACK_URL}, key ${API_KEY}`,
    });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(JSON.stringify(runs[0])).not.toContain(SLACK_URL);
    expect(JSON.stringify(runs[0])).not.toContain(API_KEY);

    // renderAlert itself never interpolates a `detail` field at all — the
    // same closed-vocabulary guarantee the earlier "never leaks facts.detail"
    // suite proves, restated here with this fixture's exact strings.
    for (const kind of ALERT_KINDS) {
      const text = renderAlert(kind, { rowId: "row-1", seatName: "s", time: "t", detail: `${SLACK_URL} ${API_KEY}` });
      expect(text).not.toContain(SLACK_URL);
      expect(text).not.toContain(API_KEY);
    }

    for (const call of [...logSpy.mock.calls, ...errSpy.mock.calls, ...warnSpy.mock.calls]) {
      for (const arg of call) {
        expect(String(arg)).not.toContain(SLACK_URL);
        expect(String(arg)).not.toContain(API_KEY);
      }
    }
    logSpy.mockRestore();
    errSpy.mockRestore();
    warnSpy.mockRestore();
  });
});

// ===========================================================================
// 7. SLACK_WEBHOOK_URL never appears in any inserted document, any thrown
//    message, or any console argument.
// ===========================================================================

describe("SLACK_WEBHOOK_URL never leaks", () => {
  const SLACK_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents">; kind: string }, null>(
    "alerts:slack",
  );

  test("across a delivered call, an undelivered call, and a thrown-network call", async () => {
    const url = "https://hooks.slack.com/services/T00/B00/verysecrettoken";
    Object.assign(env, { SLACK_WEBHOOK_URL: url });
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});

    for (const responses of [[{ ok: true, status: 200 }], [{ ok: false, status: 500 }], [new Error("boom")]] as const) {
      const t = newT();
      const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
      const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));
      const { fn } = fetchStub([...responses]);
      vi.stubGlobal("fetch", fn);

      await t.action(SLACK_REF, { eventId, kind: "penalty" });

      const runs = await t.run((ctx) => ctx.db.query("runs").collect());
      for (const r of runs) {
        expect(JSON.stringify(r)).not.toContain(url);
      }
    }

    for (const call of [...logSpy.mock.calls, ...errSpy.mock.calls, ...warnSpy.mock.calls]) {
      for (const arg of call) {
        expect(String(arg)).not.toContain(url);
      }
    }
    logSpy.mockRestore();
    errSpy.mockRestore();
    warnSpy.mockRestore();
  });
});

// ===========================================================================
// Module vocabulary shape checks.
// ===========================================================================

describe("ALERT_KINDS / ALERT_SEVERITY", () => {
  test("ALERT_KINDS is sorted and has exactly the fifteen named kinds", () => {
    const expected = [
      "accept_rate_collapse",
      "attio_mirror_failed",
      "checkpoint_or_rate_signal",
      "day_cap_early",
      "indeterminate",
      "ledger_unbalanced",
      "penalty",
      "ramp_step_passed",
      "row_needs_human",
      "row_stuck_sending",
      "run_raised",
      "seat_blocked_uncertain",
      "seat_disconnected",
      "seat_errored",
      "two_seat_incident",
    ];
    expect([...ALERT_KINDS]).toEqual(expected);
    expect([...ALERT_KINDS]).toEqual([...ALERT_KINDS].slice().sort());
  });

  test("send.ts's and attio.ts's live literals are members", () => {
    expect(ALERT_KINDS).toContain("penalty");
    expect(ALERT_KINDS).toContain("indeterminate");
    expect(ALERT_KINDS).toContain("attio_mirror_failed");
  });

  test("ALERT_SEVERITY covers every AlertKind with a valid severity", () => {
    const valid = new Set(["page", "notify", "escalate"]);
    for (const kind of ALERT_KINDS) {
      expect(valid.has(ALERT_SEVERITY[kind as AlertKind])).toBe(true);
    }
    expect(Object.keys(ALERT_SEVERITY).sort()).toEqual([...ALERT_KINDS].sort());
  });
});

// ===========================================================================
// standingAlerts — PURE, unit-tested directly.
// ===========================================================================

describe("standingAlerts", () => {
  function baseFacts(overrides: Partial<StandingFacts> = {}): StandingFacts {
    return {
      now: FIXED_NOW,
      seats: [],
      dayCapHits: [],
      stuckSendingOutbox: [],
      needsHumanRows: [],
      ...overrides,
    };
  }

  test("a disconnected seat raises seat_disconnected", () => {
    const seat = seatDoc({ unipileStatus: "disconnected" }) as any;
    seat._id = "seat-doc-1";
    const out = standingAlerts(baseFacts({ seats: [seat] }));
    expect(out.some((a) => a.kind === "seat_disconnected" && a.rowId === "seat-1")).toBe(true);
  });

  test("an errored seat raises seat_errored", () => {
    const seat = seatDoc({ unipileStatus: "errored" }) as any;
    const out = standingAlerts(baseFacts({ seats: [seat] }));
    expect(out.some((a) => a.kind === "seat_errored" && a.rowId === "seat-1")).toBe(true);
  });

  test("a running, healthy seat raises nothing", () => {
    const seat = seatDoc({ unipileStatus: "running" }) as any;
    const out = standingAlerts(baseFacts({ seats: [seat] }));
    expect(out).toEqual([]);
  });

  test("activeAttemptState 'uncertain' raises seat_blocked_uncertain", () => {
    const seat = seatDoc({ unipileStatus: "running", activeAttemptState: "uncertain", activeAttemptId: "att-9" }) as any;
    const out = standingAlerts(baseFacts({ seats: [seat] }));
    expect(out).toEqual([{ kind: "seat_blocked_uncertain", rowId: "seat-1", detail: "activeAttemptId=att-9" }]);
  });

  test("a stuck-sending outbox row past SENDING_SWEEP_AGE_MS raises row_stuck_sending", () => {
    const out = standingAlerts(
      baseFacts({
        stuckSendingOutbox: [{ id: "outbox-1", sendingAt: FIXED_NOW - SENDING_SWEEP_AGE_MS - 1 }],
      }),
    );
    expect(out).toEqual([
      { kind: "row_stuck_sending", rowId: "outbox-1", detail: expect.stringContaining("sendingAt=") },
    ]);
  });

  test("a sending row NOT yet past SENDING_SWEEP_AGE_MS raises nothing (defense in depth)", () => {
    const out = standingAlerts(
      baseFacts({ stuckSendingOutbox: [{ id: "outbox-1", sendingAt: FIXED_NOW - 1000 }] }),
    );
    expect(out).toEqual([]);
  });

  test("any needs_human row raises row_needs_human, outbox and enrollments alike", () => {
    const out = standingAlerts(
      baseFacts({
        needsHumanRows: [
          { id: "outbox-1", table: "outbox" },
          { id: "enr-1", table: "enrollments" },
        ],
      }),
    );
    expect(out).toEqual([
      { kind: "row_needs_human", rowId: "outbox-1", detail: "table=outbox" },
      { kind: "row_needs_human", rowId: "enr-1", detail: "table=enrollments" },
    ]);
  });

  test("MID_AFTERNOON_HOUR is 15, and a day cap hit before it raises day_cap_early", () => {
    expect(MID_AFTERNOON_HOUR).toBe(15);
    // 2026-09-19T13:00:00 in America/New_York (UTC-4 in September) is
    // 17:00Z, well before mid-afternoon local time.
    const capHitAt = Date.parse("2026-09-19T17:00:00.000Z");
    const out = standingAlerts(
      baseFacts({ dayCapHits: [{ seatId: "seat-1", timezone: "America/New_York", capHitAt }] }),
    );
    expect(out).toHaveLength(1);
    expect(out[0].kind).toBe("day_cap_early");
    expect(out[0].rowId).toBe("seat-1:2026-09-19");
  });

  test("a day cap hit AFTER mid-afternoon local time raises nothing", () => {
    // 2026-09-19T21:00:00Z is 17:00 local in America/New_York — after 15:00.
    const capHitAt = Date.parse("2026-09-19T21:00:00.000Z");
    const out = standingAlerts(
      baseFacts({ dayCapHits: [{ seatId: "seat-1", timezone: "America/New_York", capHitAt }] }),
    );
    expect(out).toEqual([]);
  });
});

// ===========================================================================
// sweepStandingAlerts / runStandingAlertsSweep — the wiring itself (review
// fix: this was previously reachable by NOTHING — no cron, no scheduler
// call, no test — so `standingAlerts`'s five conditions above never fired
// in the running system despite being fully covered as a pure function).
// ===========================================================================
describe("sweepStandingAlerts — the end-to-end wiring loadStandingFacts -> standingAlerts -> Slack -> recordAlert", () => {
  const SWEEP_REF = makeFunctionReference<"action", { now: number }, null>("alerts:sweepStandingAlerts");

  test("a disconnected seat produces one delivered seat_disconnected alert run", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("seats", seatDoc({ unipileStatus: "disconnected" })));
    const { fn, calls } = fetchStub([{ ok: true, status: 200 }]);
    vi.stubGlobal("fetch", fn);

    await t.action(SWEEP_REF, { now: FIXED_NOW });

    expect(calls).toHaveLength(1);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].kind).toBe(ALERT_RUN_KIND);
    expect(runs[0].applied).toBe(true);
    expect(runs[0].stages).toEqual([]);
    expect(runs[0].runId.startsWith("alert:seat_disconnected:seat-1:")).toBe(true);
  });

  test("a healthy fleet with no standing conditions posts nothing and records nothing", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("seats", seatDoc({ unipileStatus: "running" })));
    const { fn, calls } = fetchStub([{ ok: true, status: 200 }]);
    vi.stubGlobal("fetch", fn);

    await t.action(SWEEP_REF, { now: FIXED_NOW });

    expect(calls).toHaveLength(0);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(0);
  });

  test("a seat stuck sending past SENDING_SWEEP_AGE_MS raises row_stuck_sending through the real query", async () => {
    const t = newT();
    const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    await t.run((ctx) =>
      ctx.db.insert("outbox", {
        actionKey: "camp-1#person-1#invite",
        seatId,
        actionType: "invite",
        stepId: "invite",
        state: "sending",
        attemptId: "attempt-1",
        fence: 0,
        claimedAt: FIXED_NOW - SENDING_SWEEP_AGE_MS - 1,
        sendingAt: FIXED_NOW - SENDING_SWEEP_AGE_MS - 1,
        retriesUsed: 0,
        noRetry: false,
        attemptHistory: [],
        bodyHash: "hash-invite",
      } as any),
    );
    const { fn, calls } = fetchStub([{ ok: true, status: 200 }]);
    vi.stubGlobal("fetch", fn);

    await t.action(SWEEP_REF, { now: FIXED_NOW });

    expect(calls).toHaveLength(1);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].runId.startsWith("alert:row_stuck_sending:")).toBe(true);
  });
});

// ===========================================================================
// tsc: `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json` covers this
// file separately (see the unit's acceptance commands); nothing to assert
// here beyond the fact that everything above compiled to run at all.
// ===========================================================================
