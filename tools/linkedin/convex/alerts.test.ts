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
import { internal } from "./_generated/api";
import { env } from "./_generated/server";
import { SENDING_SWEEP_AGE_MS } from "./sequence";
import {
  ALERT_KINDS,
  ALERT_RUN_KIND,
  ALERT_SEVERITY,
  MID_AFTERNOON_HOUR,
  SLACK_POST_MESSAGE_URL,
  alertRunId,
  postSlack,
  readAttioPersonFacts,
  renderAlert,
  renderProspectAlert,
  slackErrorCode,
  standingAlerts,
  type AlertFacts,
  type AlertKind,
  type ProspectAlertFacts,
  type StandingFacts,
} from "./alerts";
import { PROXY_MISMATCH_PAUSE } from "./seats";
import { ACCEPT_RATE_REVIEW_AFTER_INVITES, ACCEPT_RATE_REVIEW_FROM } from "./governor";

const modules = import.meta.glob("./**/*.ts");

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

const DAY_MS = 86_400_000;
const FIXED_NOW = 1_760_000_000_000; // 2025-10-09T13:46:40.000Z, arbitrary but fixed

// WPU16: the Nairon Slack app's bot token and the alerts channel. Fixture
// values only; the token must never surface anywhere but the Authorization
// header of the one fetch.
const TEST_BOT_TOKEN = "xoxb-test-000000000000-fixturetokennevershown";
const TEST_CHANNEL = "C0TESTALERTS";
const TEST_SLACK = { token: TEST_BOT_TOKEN, channel: TEST_CHANNEL };

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
  Object.assign(env, { SLACK_BOT_TOKEN: TEST_BOT_TOKEN, SLACK_ALERTS_CHANNEL: TEST_CHANNEL });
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
// A stub fetchImpl that records every call, never touches the network, and
// answers with a real `Response` so postSlack reads a real body and real
// headers, exactly as it would from slack.com.
// ---------------------------------------------------------------------------

type StubReply = { status: number; body?: unknown; rawBody?: string; headers?: Record<string, string> } | Error;

// chat.postMessage's own shapes: 200 + ok:true delivered; 200 + ok:false
// with an error string; 429 with Retry-After.
const SLACK_OK: StubReply = { status: 200, body: { ok: true, channel: TEST_CHANNEL, ts: "1760000000.000100" } };
const slackError = (error: string): StubReply => ({ status: 200, body: { ok: false, error } });
const SLACK_429: StubReply = { status: 429, body: { ok: false, error: "ratelimited" }, headers: { "Retry-After": "30" } };
const SLACK_500_HTML: StubReply = { status: 500, rawBody: "<html>upstream error</html>", headers: { "content-type": "text/html" } };

function fetchStub(responses: StubReply[]): {
  calls: Array<{ url: string; init: RequestInit | undefined }>;
  fn: typeof fetch;
} {
  const calls: Array<{ url: string; init: RequestInit | undefined }> = [];
  let i = 0;
  const fn = (async (url: string, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    const r = responses[Math.min(i, responses.length - 1)];
    i += 1;
    if (r instanceof Error) throw r;
    return new Response(r.rawBody ?? JSON.stringify(r.body ?? {}), {
      status: r.status,
      headers: { "content-type": "application/json", ...(r.headers ?? {}) },
    });
  }) as unknown as typeof fetch;
  return { calls, fn };
}

function headerOf(init: RequestInit | undefined, name: string): string | undefined {
  const headers = (init?.headers ?? {}) as Record<string, string>;
  const key = Object.keys(headers).find((k) => k.toLowerCase() === name.toLowerCase());
  return key === undefined ? undefined : headers[key];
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

    const { fn } = fetchStub([SLACK_OK]);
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
    const text = renderAlert("accept_rate_collapse", { seatName: "mahan-throwaway", pct: 18, n: 6, time: "t", acceptRateEnforced: true });
    expect(text.startsWith(":chart_with_downwards_trend:")).toBe(true);
    expect(text).toContain("rolling 30-day accept rate is `18`% over `6` invitations, under the 20% floor");
    expect(text).toContain("halved to `6`/day until it recovers (§2.3)");
    expect(text).toContain("under 15% the seat halts automatically");
  });

  test("2026-10-19 S3: accept_rate_collapse while ACCEPT_RATE_ENFORCED is off says flag only, never a halved cap or a halt", () => {
    const text = renderAlert("accept_rate_collapse", { seatName: "luka-main", pct: 9, n: 31, time: "t" });
    expect(text).toContain("accept rate is `9`% over `31` invitations, under the 20% floor");
    expect(text).toContain("Flag only");
    expect(text).not.toContain("halved to");
    expect(text).not.toContain("halts automatically");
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
    const text = renderAlert("accept_rate_collapse", { seatName: seat.seatId, pct, n: seat.acceptDenominator30d, time: "t", acceptRateEnforced: true });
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
// 4. postSlack — chat.postMessage through the Nairon Slack app (WPU16).
//    One attempt, no retry, no throw; delivery is the BODY's `ok`.
// ===========================================================================

describe("postSlack", () => {
  test("POSTs {channel, text} to chat.postMessage with the bot token as a Bearer header", async () => {
    const { calls, fn } = fetchStub([SLACK_OK]);
    const result = await postSlack(TEST_SLACK, "hello world", fn);
    expect(result).toEqual({ ok: true, status: 200, error: null, retryAfterSec: null });
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe(SLACK_POST_MESSAGE_URL);
    expect(SLACK_POST_MESSAGE_URL).toBe("https://slack.com/api/chat.postMessage");
    expect(calls[0].init?.method).toBe("POST");
    expect(headerOf(calls[0].init, "Authorization")).toBe(`Bearer ${TEST_BOT_TOKEN}`);
    expect(headerOf(calls[0].init, "Content-Type")).toContain("application/json");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ channel: TEST_CHANNEL, text: "hello world", unfurl_links: false, unfurl_media: false });
    // The token rides in the header only, never in the body.
    expect(String(calls[0].init?.body)).not.toContain(TEST_BOT_TOKEN);
  });

  test("HTTP 200 with ok:false is NOT delivered, and carries Slack's error string", async () => {
    for (const code of ["not_in_channel", "channel_not_found", "invalid_auth", "ratelimited"]) {
      const { calls, fn } = fetchStub([slackError(code)]);
      const result = await postSlack(TEST_SLACK, "hello", fn);
      expect(result).toEqual({ ok: false, status: 200, error: code, retryAfterSec: null });
      expect(calls).toHaveLength(1);
    }
  });

  test("a 429 is undelivered with its Retry-After, exactly one call, no retry", async () => {
    const { calls, fn } = fetchStub([SLACK_429, SLACK_OK]);
    const result = await postSlack(TEST_SLACK, "hello", fn);
    expect(result).toEqual({ ok: false, status: 429, error: "ratelimited", retryAfterSec: 30 });
    expect(calls).toHaveLength(1);
  });

  test("a 500 with an HTML body is undelivered (unreadable_body), exactly one call", async () => {
    const { calls, fn } = fetchStub([SLACK_500_HTML]);
    const result = await postSlack(TEST_SLACK, "hello", fn);
    expect(calls).toHaveLength(1);
    expect(result).toEqual({ ok: false, status: 500, error: "unreadable_body", retryAfterSec: null });
  });

  test("HTTP 200 whose body is not Slack's shape is undelivered — the placeholder-URL defect (27 false 'delivered')", async () => {
    for (const reply of [
      { status: 200, rawBody: "ok" }, // what an incoming-webhook-shaped endpoint answers
      { status: 200, rawBody: "<html>hello</html>" },
      { status: 200, body: { status: "fine" } }, // JSON, but no boolean `ok`
      { status: 200, body: { ok: "true" } }, // a string is not Slack's boolean
    ] as StubReply[]) {
      const { fn } = fetchStub([reply]);
      const result = await postSlack(TEST_SLACK, "hello", fn);
      expect(result.ok).toBe(false);
      expect(result.error).toBe("unreadable_body");
    }
  });

  test("exactly one fetch call on a thrown network error, never throws", async () => {
    const { calls, fn } = fetchStub([new Error("ECONNRESET")]);
    await expect(postSlack(TEST_SLACK, "hello", fn)).resolves.toEqual({
      ok: false,
      status: null,
      error: "network_error",
      retryAfterSec: null,
    });
    expect(calls).toHaveLength(1);
  });

  test("a missing token or channel makes no call at all and answers not_configured", async () => {
    for (const config of [
      { token: "", channel: TEST_CHANNEL },
      { token: TEST_BOT_TOKEN, channel: "" },
    ]) {
      const { calls, fn } = fetchStub([SLACK_OK]);
      const result = await postSlack(config, "hello", fn);
      expect(calls).toHaveLength(0);
      expect(result).toEqual({ ok: false, status: null, error: "not_configured", retryAfterSec: null });
    }
  });

  test("a delivered post is one call; postSlack never calls fetch a second time itself", async () => {
    const { calls, fn } = fetchStub([SLACK_OK, SLACK_500_HTML]);
    const result = await postSlack(TEST_SLACK, "hello", fn);
    expect(result.ok).toBe(true);
    expect(calls).toHaveLength(1);
  });

  test("the token never reaches console or the returned value, on any outcome", async () => {
    const spies = [
      vi.spyOn(console, "log").mockImplementation(() => {}),
      vi.spyOn(console, "error").mockImplementation(() => {}),
      vi.spyOn(console, "warn").mockImplementation(() => {}),
    ];
    for (const reply of [SLACK_OK, slackError("invalid_auth"), SLACK_429, SLACK_500_HTML, new Error("boom")]) {
      const { fn } = fetchStub([reply]);
      const result = await postSlack(TEST_SLACK, "hello", fn);
      expect(JSON.stringify(result)).not.toContain(TEST_BOT_TOKEN);
    }
    for (const spy of spies) {
      for (const call of spy.mock.calls) {
        for (const arg of call) expect(String(arg)).not.toContain(TEST_BOT_TOKEN);
      }
      spy.mockRestore();
    }
  });

  test("slackErrorCode keeps Slack's snake_case codes and cuts anything else down", () => {
    expect(slackErrorCode("not_in_channel")).toBe("not_in_channel");
    expect(slackErrorCode("bad: <x> https://evil")).toBe("badxhttpsevil");
    expect(slackErrorCode("a".repeat(200))).toHaveLength(64);
    expect(slackErrorCode(undefined)).toBe("slack_error_unspecified");
    expect(slackErrorCode(42)).toBe("slack_error_unspecified");
  });

  test("alertRunId: delivered is unchanged; undelivered appends the error with no colon", () => {
    expect(alertRunId("penalty", "row-1", 5, { delivered: true })).toBe("alert:penalty:row-1:5");
    expect(alertRunId("penalty", "row-1", 5, { delivered: false, error: "not_in_channel" })).toBe(
      "alert:penalty:row-1:5#not_in_channel",
    );
    expect(alertRunId("penalty", "row-1", 5, { delivered: false, error: "ratelimited", retryAfterSec: 30 })).toBe(
      "alert:penalty:row-1:5#ratelimited;retry_after=30s",
    );
    const id = alertRunId("day_cap_early", "seat-1:2026-09-19", 5, { delivered: false, error: "a:b:c" });
    expect(id.split(":").slice(2, -1).join(":")).toBe("seat-1:2026-09-19");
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
    const { fn } = fetchStub([SLACK_OK]);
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
    const { fn } = fetchStub([SLACK_500_HTML]);
    vi.stubGlobal("fetch", fn);

    await expect(t.action(SLACK_REF, { eventId, kind: "indeterminate" })).resolves.toBeNull();

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].applied).toBe(false);
    expect(runs[0].kind).toBe(ALERT_RUN_KIND);
    expect(runs[0].stages).toEqual([]);
    expect(runs[0].runId).toBe(`alert:indeterminate:${eventId}:${FIXED_NOW}#unreadable_body`);
  });

  // WPU16, the 2026-09-24 finding: Slack answers HTTP 200 with ok:false on
  // not_in_channel/channel_not_found/invalid_auth. That is NOT delivered.
  test("HTTP 200 with ok:false (not_in_channel) is recorded UNDELIVERED, with Slack's error string", async () => {
    const t = newT();
    const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));
    const { fn, calls } = fetchStub([slackError("not_in_channel")]);
    vi.stubGlobal("fetch", fn);

    await expect(t.action(SLACK_REF, { eventId, kind: "penalty" })).resolves.toBeNull();

    expect(calls).toHaveLength(1);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].applied).toBe(false);
    expect(runs[0].runId).toBe(`alert:penalty:${eventId}:${FIXED_NOW}#not_in_channel`);
    expect(runs[0].seatId).toEqual(seatId);
  });

  test("raise(): HTTP 200 ok:false invalid_auth is undelivered too", async () => {
    const t = newT();
    const { fn } = fetchStub([slackError("invalid_auth")]);
    vi.stubGlobal("fetch", fn);

    await t.action(RAISE_REF, { kind: "ledger_unbalanced", at: FIXED_NOW });

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].applied).toBe(false);
    expect(runs[0].runId.endsWith("#invalid_auth")).toBe(true);
  });

  test("a 429 is recorded undelivered with its Retry-After, one fetch, never retried", async () => {
    const t = newT();
    const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));
    const { fn, calls } = fetchStub([SLACK_429, SLACK_OK]);
    vi.stubGlobal("fetch", fn);

    await t.action(SLACK_REF, { eventId, kind: "penalty" });

    expect(calls).toHaveLength(1);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].applied).toBe(false);
    expect(runs[0].runId).toBe(`alert:penalty:${eventId}:${FIXED_NOW}#ratelimited;retry_after=30s`);
  });

  test("SLACK_ALERT_KINDS mutes every other kind: no fetch, recorded as handled with a muted note", async () => {
    Object.assign(env, { SLACK_ALERT_KINDS: "prospect_replied,prospect_accepted" });
    try {
      const t = newT();
      const { fn, calls } = fetchStub([SLACK_OK]);
      vi.stubGlobal("fetch", fn);

      await t.action(RAISE_REF, { kind: "day_cap_early", at: FIXED_NOW, detail: "capHitAt=x" });

      expect(calls).toHaveLength(0);
      const runs = await t.run((ctx) => ctx.db.query("runs").collect());
      expect(runs).toHaveLength(1);
      expect(runs[0].applied).toBe(true);
    } finally {
      Object.assign(env, { SLACK_ALERT_KINDS: "" });
    }
  });

  test("SLACK_ALERT_KINDS lets a listed kind through to Slack", async () => {
    Object.assign(env, { SLACK_ALERT_KINDS: "ledger_unbalanced" });
    try {
      const t = newT();
      const { fn, calls } = fetchStub([SLACK_OK]);
      vi.stubGlobal("fetch", fn);

      await t.action(RAISE_REF, { kind: "ledger_unbalanced", at: FIXED_NOW });

      expect(calls).toHaveLength(1);
    } finally {
      Object.assign(env, { SLACK_ALERT_KINDS: "" });
    }
  });

  test("no bot token set: no fetch, recorded undelivered not_configured", async () => {
    Object.assign(env, { SLACK_BOT_TOKEN: "" });
    const t = newT();
    const { fn, calls } = fetchStub([SLACK_OK]);
    vi.stubGlobal("fetch", fn);

    await t.action(RAISE_REF, { kind: "ledger_unbalanced", at: FIXED_NOW });

    expect(calls).toHaveLength(0);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].applied).toBe(false);
    expect(runs[0].runId.endsWith("#not_configured")).toBe(true);
  });

  test("the real report:daily names an undelivered alert with the right kind and rowId despite the error suffix", async () => {
    const t = newT();
    const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
    const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));
    const { fn } = fetchStub([slackError("not_in_channel"), SLACK_OK]);
    vi.stubGlobal("fetch", fn);

    await t.action(SLACK_REF, { eventId, kind: "penalty" });
    await t.action(SLACK_REF, { eventId, kind: "indeterminate" });

    const date = new Date(FIXED_NOW).toISOString().slice(0, 10);
    const result = await t.mutation(internal.report.daily, { date });
    const alerts = result.report.alerts as {
      raised: { kind: string; rowId: string; delivered: boolean }[];
      undelivered: { kind: string; rowId: string; delivered: boolean }[];
    };
    expect(alerts.raised).toHaveLength(2);
    expect(alerts.undelivered).toEqual([
      expect.objectContaining({ kind: "penalty", rowId: String(eventId), delivered: false }),
    ]);
    expect(alerts.raised).toContainEqual(
      expect.objectContaining({ kind: "indeterminate", rowId: String(eventId), delivered: true }),
    );
  });

  test("a missing actionEvent still records an attempt rather than throwing", async () => {
    const t = newT();
    const fakeEventId = "actionEvents-nonexistent" as unknown as Id<"actionEvents">;
    const { fn } = fetchStub([SLACK_OK]);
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
    const { fn } = fetchStub([SLACK_OK]);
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
    const { fn } = fetchStub([SLACK_OK]);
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
// 7. SLACK_BOT_TOKEN never appears in any inserted document, any thrown
//    message, or any console argument (WPU16; was SLACK_WEBHOOK_URL).
// ===========================================================================

describe("SLACK_BOT_TOKEN never leaks", () => {
  const SLACK_REF = makeFunctionReference<"action", { eventId: Id<"actionEvents">; kind: string }, null>(
    "alerts:slack",
  );

  test("across delivered, ok:false, 429, 500 and thrown-network calls", async () => {
    const token = "xoxb-999999999999-verysecrettokenvalue";
    Object.assign(env, { SLACK_BOT_TOKEN: token });
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});

    for (const reply of [SLACK_OK, slackError("invalid_auth"), SLACK_429, SLACK_500_HTML, new Error("boom")]) {
      const t = newT();
      const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc()));
      const eventId = await t.run((ctx) => ctx.db.insert("actionEvents", actionEventDoc(seatId)));
      const { fn, calls } = fetchStub([reply]);
      vi.stubGlobal("fetch", fn);

      await t.action(SLACK_REF, { eventId, kind: "penalty" });

      // The one place the token belongs: the Authorization header.
      expect(headerOf(calls[0].init, "Authorization")).toBe(`Bearer ${token}`);
      const runs = await t.run((ctx) => ctx.db.query("runs").collect());
      expect(runs).toHaveLength(1);
      for (const r of runs) {
        expect(JSON.stringify(r)).not.toContain(token);
      }
    }

    for (const call of [...logSpy.mock.calls, ...errSpy.mock.calls, ...warnSpy.mock.calls]) {
      for (const arg of call) {
        expect(String(arg)).not.toContain(token);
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
  test("ALERT_KINDS is sorted and has exactly the twenty-three named kinds (15 + the 2026-10-08 three + the 2026-10-19 five)", () => {
    const expected = [
      "accept_rate_collapse",
      "attio_mirror_failed",
      "checkpoint_or_rate_signal",
      "day_cap_early",
      "indeterminate",
      "ledger_unbalanced",
      "penalty",
      "pending_invites_high",
      "poll_failing",
      "prospect_accepted",
      "prospect_replied",
      "ramp_step_passed",
      "row_needs_human",
      "row_stuck_sending",
      "run_raised",
      "seat_blocked_uncertain",
      "seat_disconnected",
      "seat_dormant",
      "seat_errored",
      "seat_halt_unattended",
      "seat_locked",
      "seat_proxy_mismatch",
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

  test("a needs_human row already alerted in the last day stays quiet (2026-10-23)", () => {
    const out = standingAlerts(
      baseFacts({
        needsHumanRows: [
          { id: "outbox-1", table: "outbox" },
          { id: "enr-1", table: "enrollments" },
        ],
        recentAlertKeys: ["row_needs_human:outbox-1"],
      }),
    );
    expect(out).toEqual([{ kind: "row_needs_human", rowId: "enr-1", detail: "table=enrollments" }]);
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

  test("2026-10-19 A2: seat alerts that only showed in control:status now raise sweep conditions", () => {
    const seat = seatDoc({
      governState: "active",
      acceptRate30d: 0.09,
      acceptDenominator30d: 31,
      pendingInvites: 260,
    }) as any;
    const kinds = standingAlerts(baseFacts({ seats: [seat] })).map((a) => a.kind);
    expect(kinds).toContain("accept_rate_collapse");
    expect(kinds).toContain("pending_invites_high");
  });

  test("2026-10-19 A1/A2: a once-a-day kind already delivered for that row in the last 24h is not raised again", () => {
    const seat = seatDoc({ governState: "active", acceptRate30d: 0.09, acceptDenominator30d: 31 }) as any;
    const pollFailures = [{ seatId: "seat-1", type: "poll_invites", lastAt: FIXED_NOW }];
    const fresh = standingAlerts(baseFacts({ seats: [seat], pollFailures }));
    expect(fresh.map((a) => a.kind).sort()).toEqual(["accept_rate_collapse", "poll_failing"]);
    expect(fresh.find((a) => a.kind === "poll_failing")?.rowId).toBe("seat-1:poll_invites");
    const gated = standingAlerts(
      baseFacts({ seats: [seat], pollFailures, recentAlertKeys: ["accept_rate_collapse:seat-1", "poll_failing:seat-1:poll_invites"] }),
    );
    expect(gated).toEqual([]);
  });

  test("2026-10-19 (b): accept_rate_collapse is held until the seat has sent 300 engine invites since 10-19", () => {
    const seat = seatDoc({ governState: "active", acceptRate30d: 0.09, acceptDenominator30d: 31, pendingInvites: 260 }) as any;
    const kinds = (n: number, seatId = "seat-1") =>
      standingAlerts(baseFacts({ seats: [seat], acceptReviewInvites: [{ seatId, invites: n }] })).map((a) => a.kind);
    expect(ACCEPT_RATE_REVIEW_AFTER_INVITES).toBe(300);
    expect(ACCEPT_RATE_REVIEW_FROM).toBe(Date.UTC(2026, 9, 19));
    expect(kinds(0)).not.toContain("accept_rate_collapse");
    expect(kinds(299)).not.toContain("accept_rate_collapse");
    expect(kinds(299)).toContain("pending_invites_high"); // only the accept alert is held
    expect(kinds(300)).toContain("accept_rate_collapse");
    expect(kinds(0, "other-seat")).toContain("accept_rate_collapse"); // another seat's count never holds this one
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
    const { fn, calls } = fetchStub([SLACK_OK]);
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

  // The 2026-09-24 finding, reproduced at the sweep: 27 seat_disconnected
  // alerts were recorded delivered against a URL that never reached Slack.
  test("a disconnected seat whose post answers 200 ok:false (channel_not_found) is recorded undelivered", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("seats", seatDoc({ unipileStatus: "disconnected" })));
    const { fn, calls } = fetchStub([slackError("channel_not_found")]);
    vi.stubGlobal("fetch", fn);

    await t.action(SWEEP_REF, { now: FIXED_NOW });

    expect(calls).toHaveLength(1);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].applied).toBe(false);
    expect(runs[0].runId).toBe(`alert:seat_disconnected:seat-1:${FIXED_NOW}#channel_not_found`);
  });

  test("a 429 mid-sweep: the rest of the sweep is not posted, every condition is recorded undelivered with the Retry-After", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("seats", seatDoc({ seatId: "seat-a", unipileStatus: "disconnected" })));
    await t.run((ctx) => ctx.db.insert("seats", seatDoc({ seatId: "seat-b", unipileStatus: "disconnected" })));
    await t.run((ctx) => ctx.db.insert("seats", seatDoc({ seatId: "seat-c", unipileStatus: "disconnected" })));
    const { fn, calls } = fetchStub([SLACK_OK, SLACK_429, SLACK_OK]);
    vi.stubGlobal("fetch", fn);

    await t.action(SWEEP_REF, { now: FIXED_NOW });

    expect(calls).toHaveLength(2); // delivered, then 429; the third is never attempted
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(3);
    const byId = runs.map((r) => ({ runId: r.runId, applied: r.applied }));
    expect(byId).toContainEqual({ runId: `alert:seat_disconnected:seat-a:${FIXED_NOW}`, applied: true });
    expect(byId).toContainEqual({
      runId: `alert:seat_disconnected:seat-b:${FIXED_NOW}#ratelimited;retry_after=30s`,
      applied: false,
    });
    expect(byId).toContainEqual({
      runId: `alert:seat_disconnected:seat-c:${FIXED_NOW}#ratelimited;retry_after=30s`,
      applied: false,
    });
  });

  test("2026-10-19 A1: three failed invite polls in a row on one seat post one poll_failing alert, and the next sweep within 24h posts nothing", async () => {
    const t = newT();
    const seatId = await t.run((ctx) => ctx.db.insert("seats", seatDoc({ seatId: "luka-main", label: "luka-main" })));
    for (let i = 1; i <= 3; i++) {
      await t.run((ctx) =>
        ctx.db.insert("actionEvents", {
          seatId,
          actionType: "poll_invites",
          reservedAt: FIXED_NOW - i * 3_600_000,
          chargeAt: FIXED_NOW - i * 3_600_000,
          chargeBasis: "reserved",
          source: "machine",
          cost: 1,
          outcome: "failed",
          fence: 0,
          errorType: "ArgumentValidationError: items[226].invitedUserId null",
        } as any),
      );
    }
    const { fn, calls } = fetchStub([SLACK_OK, SLACK_OK]);
    vi.stubGlobal("fetch", fn);

    await t.action(SWEEP_REF, { now: FIXED_NOW });
    expect(calls).toHaveLength(1);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs.map((r) => r.runId)).toEqual([`alert:poll_failing:luka-main:poll_invites:${FIXED_NOW}`]);
    expect(JSON.parse(String(calls[0].init?.body)).text).toContain("poll_invites");

    await t.action(SWEEP_REF, { now: FIXED_NOW + 30 * 60_000 });
    expect(calls).toHaveLength(1); // gated for 24h
  });

  test("2026-10-19 (b): loadStandingFacts counts only engine invites sent since 10-19, and the sweep holds the accept alert", async () => {
    const t = newT();
    const now = Date.UTC(2026, 9, 21, 12);
    const seatId = await t.run((ctx) =>
      ctx.db.insert("seats", seatDoc({ seatId: "luka-main", label: "luka-main", acceptRate30d: 0.09, acceptDenominator30d: 31, healthCheckedAt: now })),
    );
    const ev = (chargeAt: number, source: string, outcome: string) =>
      t.run((ctx) =>
        ctx.db.insert("actionEvents", {
          seatId, actionType: "invite", reservedAt: chargeAt, chargeAt, chargeBasis: "begin_send",
          source, cost: 1, outcome, fence: 0,
        } as any),
      );
    await ev(Date.UTC(2026, 9, 19, 14), "machine", "sent");
    await ev(Date.UTC(2026, 9, 20, 14), "machine", "sent");
    await ev(Date.UTC(2026, 9, 20, 15), "human", "sent");
    await ev(Date.UTC(2026, 9, 20, 16), "machine", "dry_run");
    await ev(Date.UTC(2026, 9, 18, 14), "machine", "sent"); // before the epoch
    const facts = await t.query(makeFunctionReference<"query">("alerts:loadStandingFacts"), { now });
    expect(facts.acceptReviewInvites).toEqual([{ seatId: "luka-main", invites: 2 }]);
    // Without the hold this seat WOULD raise the accept alert (the test is not vacuous).
    expect(standingAlerts({ ...facts, now, acceptReviewInvites: undefined }).map((a) => a.kind)).toContain("accept_rate_collapse");

    const { fn, calls } = fetchStub([SLACK_OK, SLACK_OK, SLACK_OK]);
    vi.stubGlobal("fetch", fn);
    await t.action(SWEEP_REF, { now });
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs.map((r) => r.runId).filter((id) => id.includes("accept_rate_collapse"))).toEqual([]);
    expect(calls.every((c) => !String(c.init?.body).includes("accept"))).toBe(true);
  });

  test("a healthy fleet with no standing conditions posts nothing and records nothing", async () => {
    const t = newT();
    await t.run((ctx) => ctx.db.insert("seats", seatDoc({ unipileStatus: "running" })));
    const { fn, calls } = fetchStub([SLACK_OK]);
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
    const { fn, calls } = fetchStub([SLACK_OK]);
    vi.stubGlobal("fetch", fn);

    await t.action(SWEEP_REF, { now: FIXED_NOW });

    expect(calls).toHaveLength(1);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].runId.startsWith("alert:row_stuck_sending:")).toBe(true);
  });

  test("2026-10-08: a seat held off its own proxy country posts one seat_proxy_mismatch alert naming both countries and paging its owner", async () => {
    const t = newT();
    await t.run((ctx) =>
      ctx.db.insert(
        "seats",
        seatDoc({
          seatId: "mahan-main",
          label: "mahan-main",
          owner: "mahan",
          governState: "paused",
          pauseReason: PROXY_MISMATCH_PAUSE,
          proxyCountry: "de",
          expectedProxyCountry: "fr",
        }),
      ),
    );
    const { fn, calls } = fetchStub([SLACK_OK]);
    vi.stubGlobal("fetch", fn);

    await t.action(SWEEP_REF, { now: FIXED_NOW });

    expect(calls).toHaveLength(1);
    const text = JSON.parse(String(calls[0].init?.body)).text as string;
    expect(text).toContain("`mahan-main`'s Unipile proxy reads `DE`, not this seat's expected `FR`");
    expect(text).toContain("until a health read shows `FR` again");
    expect(text).toContain("<@Mahan>:");
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].runId.startsWith("alert:seat_proxy_mismatch:mahan-main:")).toBe(true);
  });
});

// ===========================================================================
// 2026-10-08 — the prospect pings: a LinkedIn reply or an accepted invite,
// mirroring the email positive-reply alert. renderProspectAlert is pure;
// prospectEvent reads the engine's facts, best-effort Attio (person, company)
// and posts once with Block Kit, recorded like every alert.
// ===========================================================================

const PROSPECT_REF = makeFunctionReference<
  "action",
  { enrollmentId: Id<"enrollments">; event: "replied" | "accepted"; occurredAt: number; messageId?: string; acceptSource?: string },
  null
>("alerts:prospectEvent");

const OCCURRED_AT = Date.UTC(2026, 9, 6, 23, 7, 0); // Tue Oct 6 2026, 7:07 PM EDT

function prospectFacts(overrides: Partial<ProspectAlertFacts> = {}): ProspectAlertFacts {
  return {
    event: "replied",
    personName: "Dana Whitfield",
    jobTitle: "VP Leasing",
    companyName: "Harbor Point Residential",
    publicIdentifier: "dana-whitfield-12ab",
    campaignName: "li/podcast/L4",
    seatKey: "mahan-main",
    owner: "Mahan",
    replyText: "Sounds good, see https://cal.com/dana. <!channel>",
    occurredAt: OCCURRED_AT,
    acceptSource: null,
    ...overrides,
  };
}

describe("renderProspectAlert — the LinkedIn twin of the email positive-reply alert", () => {
  test("a reply: plain fallback text and the header/fields/words/footer blocks, links replaced, mrkdwn escaped", () => {
    const { text, blocks } = renderProspectAlert(prospectFacts());
    expect(text).toBe(
      'Dana Whitfield replied on LinkedIn to li/podcast/L4 (seat mahan-main). Answer in LinkedIn as Mahan. They wrote: "Sounds good, see [link] <!channel>"',
    );
    const b = blocks as any[];
    expect(b.map((x) => x.type)).toEqual(["header", "section", "divider", "section", "context"]);
    expect(b[0].text.text).toBe("🚨 LinkedIn reply"); // the email alert's siren (Luka, 2026-10-08)
    expect(b[1].fields.map((f: { text: string }) => f.text)).toEqual([
      "*Person*\nDana Whitfield, VP Leasing",
      "*Company*\nHarbor Point Residential",
      "*Campaign*\nli/podcast/L4",
      "*Seat*\nMahan · mahan-main",
      "*Received (US Eastern)*\nTue, Oct 6, 2026, 7:07 PM EDT",
    ]);
    expect(b[3].text.text).toBe("*Dana:* Sounds good, see [link] &lt;!channel&gt;");
    expect(b[4].elements[0].text).toBe(
      "Answer in LinkedIn as Mahan, same conversation · The sequence stopped for this person · LinkedIn: dana-whitfield-12ab",
    );
    expect(JSON.stringify(blocks)).not.toContain("https://");
  });

  test("an accept says no action is needed; an already-connected accept says so", () => {
    const accepted = renderProspectAlert(prospectFacts({ event: "accepted", replyText: null, acceptSource: "relations_poll" }));
    expect(accepted.text).toBe(
      "Dana Whitfield accepted Mahan's LinkedIn invite (li/podcast/L4, seat mahan-main). Message 1 goes out on the sequence's schedule.",
    );
    expect((accepted.blocks as any[])[0].text.text).toBe("LinkedIn invite accepted");
    expect((accepted.blocks as any[])[4].elements[0].text).toBe("No action needed · LinkedIn: dana-whitfield-12ab");

    const already = renderProspectAlert(prospectFacts({ event: "accepted", replyText: null, acceptSource: "already_connected" }));
    expect((already.blocks as any[])[0].text.text).toBe("LinkedIn: already connected");
    expect(already.text).toContain("is already connected to Mahan on LinkedIn");
  });

  test("with no Attio name it falls back to the LinkedIn handle and 'not on file'", () => {
    const { text, blocks } = renderProspectAlert(prospectFacts({ personName: null, jobTitle: null, companyName: null, replyText: null }));
    expect(text).toBe("dana-whitfield-12ab replied on LinkedIn to li/podcast/L4 (seat mahan-main). Answer in LinkedIn as Mahan.");
    const fields = (blocks as any[])[1].fields.map((f: { text: string }) => f.text);
    expect(fields[0]).toBe("*Person*\ndana-whitfield-12ab");
    expect(fields[1]).toBe("*Company*\nnot on file");
    expect((blocks as any[])[3].text.text).toBe("_No reply text came with the message._");
  });
});

describe("prospectEvent — engine facts + best-effort Attio, one Slack post with blocks, one recorded run", () => {
  beforeEach(() => {
    Object.assign(env, { ATTIO_API_KEY: "test-attio-key" });
  });
  afterEach(() => {
    Object.assign(env, { ATTIO_API_KEY: "" });
  });

  async function seedProspect(t: T) {
    const seatId = await t.run((ctx) =>
      ctx.db.insert("seats", seatDoc({ seatId: "mahan-main", label: "mahan-main", owner: "mahan" })),
    );
    await t.run((ctx) =>
      ctx.db.insert("campaigns", {
        campaignId: "li-podcast-l4",
        name: "li/podcast/L4",
        channel: "linkedin",
        seatId,
        live: true,
        status: "active",
        sendWindow: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
        steps: [{ stepId: "invite", delayAfterDays: 0 }],
        variant: "no-note",
        noteRequiresHook: false,
        updatedAt: FIXED_NOW,
        updatedBy: "test",
      } as any),
    );
    const enrollmentId = await t.run((ctx) =>
      ctx.db.insert("enrollments", {
        enrollmentId: "li-podcast-l4#person-dana",
        orderKey: "order-dana",
        seatId,
        campaignId: "li-podcast-l4",
        personId: "person-dana",
        attioRecordId: "attio-dana",
        state: "replied",
        stateSince: FIXED_NOW,
        updatedAt: FIXED_NOW,
        publicIdentifier: "dana-whitfield-12ab",
        profileUrl: "https://www.linkedin.com/in/dana-whitfield-12ab/",
        steps: [],
        noteRequiresHook: false,
        variantIndex: 0,
        orderImmutableHash: "hash-dana",
        orderAcceptedAt: FIXED_NOW,
        recipientTimezone: "America/New_York",
        recipientTzSource: "state",
        campaignWindowAtOrder: { startLocal: "09:00", endLocal: "17:00", days: [1, 2, 3, 4, 5], source: "default" },
        attempts: {},
        verifyAttempts: 0,
      } as any),
    );
    await t.run((ctx) =>
      ctx.db.insert("messages", {
        seatId,
        chatId: "chat-dana",
        messageId: "msg-dana-1",
        enrollmentId,
        isSender: false,
        messageType: "MESSAGE",
        text: "Happy to chat next week.",
        sentAt: OCCURRED_AT,
        source: "inbound",
        expiresAt: OCCURRED_AT + 365 * DAY_MS,
      } as any),
    );
    return { seatId, enrollmentId };
  }

  function routedFetch(attioPerson: StubReply, attioCompany: StubReply, slack: StubReply) {
    const calls: Array<{ url: string; init: RequestInit | undefined }> = [];
    const respond = (r: StubReply) => {
      if (r instanceof Error) throw r;
      return new Response(r.rawBody ?? JSON.stringify(r.body ?? {}), {
        status: r.status,
        headers: { "content-type": "application/json", ...(r.headers ?? {}) },
      });
    };
    const fn = (async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      if (String(url).includes("/objects/people/records/")) return respond(attioPerson);
      if (String(url).includes("/objects/companies/records/")) return respond(attioCompany);
      return respond(slack);
    }) as unknown as typeof fetch;
    return { calls, fn };
  }

  const ATTIO_PERSON: StubReply = {
    status: 200,
    body: {
      data: {
        id: { record_id: "attio-dana" },
        values: {
          name: [{ full_name: "Dana Whitfield", first_name: "Dana", last_name: "Whitfield" }],
          job_title: [{ value: "VP Leasing" }],
          company: [{ target_object: "companies", target_record_id: "company-harbor" }],
        },
      },
    },
  };
  const ATTIO_COMPANY: StubReply = { status: 200, body: { data: { values: { name: [{ value: "Harbor Point Residential" }] } } } };

  test("a reply posts the Block Kit ping with the person, company and the reply's own words, and records it delivered", async () => {
    const t = newT();
    const { seatId, enrollmentId } = await seedProspect(t);
    const { fn, calls } = routedFetch(ATTIO_PERSON, ATTIO_COMPANY, SLACK_OK);
    vi.stubGlobal("fetch", fn);

    await t.action(PROSPECT_REF, { enrollmentId, event: "replied", occurredAt: OCCURRED_AT, messageId: "msg-dana-1" });

    expect(calls.map((c) => c.url)).toEqual([
      "https://api.attio.com/v2/objects/people/records/attio-dana",
      "https://api.attio.com/v2/objects/companies/records/company-harbor",
      SLACK_POST_MESSAGE_URL,
    ]);
    expect(headerOf(calls[0].init, "Authorization")).toBe("Bearer test-attio-key");
    expect(calls[0].init?.method).toBe("GET");
    expect(headerOf(calls[2].init, "Authorization")).toBe(`Bearer ${TEST_BOT_TOKEN}`);
    const body = JSON.parse(String(calls[2].init?.body));
    expect(body.channel).toBe(TEST_CHANNEL);
    expect(body.text).toBe(
      'Dana Whitfield replied on LinkedIn to li/podcast/L4 (seat mahan-main). Answer in LinkedIn as Mahan. They wrote: "Happy to chat next week."',
    );
    expect(body.blocks[0].text.text).toBe("🚨 LinkedIn reply");
    expect(body.blocks[1].fields[1].text).toBe("*Company*\nHarbor Point Residential");
    expect(body.blocks[3].text.text).toBe("*Dana:* Happy to chat next week.");

    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].kind).toBe(ALERT_RUN_KIND);
    expect(runs[0].applied).toBe(true);
    expect(runs[0].seatId).toEqual(seatId);
    expect(runs[0].runId).toBe(`alert:prospect_replied:${enrollmentId}:${FIXED_NOW}`);
  });

  test("Attio unreachable: the ping still goes out, named by the LinkedIn handle", async () => {
    const t = newT();
    const { enrollmentId } = await seedProspect(t);
    const { fn, calls } = routedFetch(new Error("network down"), ATTIO_COMPANY, SLACK_OK);
    vi.stubGlobal("fetch", fn);

    await t.action(PROSPECT_REF, { enrollmentId, event: "accepted", occurredAt: OCCURRED_AT, acceptSource: "relations_poll" });

    expect(calls).toHaveLength(2); // person read failed, no company read, one Slack post
    const body = JSON.parse(String(calls[1].init?.body));
    expect(body.text).toBe(
      "dana-whitfield-12ab accepted Mahan's LinkedIn invite (li/podcast/L4, seat mahan-main). Message 1 goes out on the sequence's schedule.",
    );
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs[0].runId).toBe(`alert:prospect_accepted:${enrollmentId}:${FIXED_NOW}`);
  });

  test("no ATTIO_API_KEY: no Attio call at all, only the Slack post", async () => {
    Object.assign(env, { ATTIO_API_KEY: "" });
    const t = newT();
    const { enrollmentId } = await seedProspect(t);
    const { fn, calls } = routedFetch(ATTIO_PERSON, ATTIO_COMPANY, SLACK_OK);
    vi.stubGlobal("fetch", fn);

    await t.action(PROSPECT_REF, { enrollmentId, event: "replied", occurredAt: OCCURRED_AT, messageId: "msg-dana-1" });

    expect(calls.map((c) => c.url)).toEqual([SLACK_POST_MESSAGE_URL]);
  });

  test("a vanished enrollment is recorded undelivered and nothing is fetched", async () => {
    const t = newT();
    const { enrollmentId } = await seedProspect(t);
    await t.run((ctx) => ctx.db.delete("enrollments", enrollmentId));
    const { fn, calls } = routedFetch(ATTIO_PERSON, ATTIO_COMPANY, SLACK_OK);
    vi.stubGlobal("fetch", fn);

    await t.action(PROSPECT_REF, { enrollmentId, event: "replied", occurredAt: OCCURRED_AT });

    expect(calls).toHaveLength(0);
    const runs = await t.run((ctx) => ctx.db.query("runs").collect());
    expect(runs).toHaveLength(1);
    expect(runs[0].applied).toBe(false);
    expect(runs[0].runId).toBe(`alert:prospect_replied:${enrollmentId}:${FIXED_NOW}#enrollment_not_found`);
  });
});

describe("readAttioPersonFacts — best effort, never throws", () => {
  test("a 404 on the person leaves every field null", async () => {
    const { fn } = fetchStub([{ status: 404, body: {} }]);
    expect(await readAttioPersonFacts("key", "rec-1", fn)).toEqual({ personName: null, jobTitle: null, companyName: null });
  });
  test("an empty key or record id makes no call", async () => {
    const { fn, calls } = fetchStub([SLACK_OK]);
    expect(await readAttioPersonFacts("", "rec-1", fn)).toEqual({ personName: null, jobTitle: null, companyName: null });
    expect(await readAttioPersonFacts("key", "", fn)).toEqual({ personName: null, jobTitle: null, companyName: null });
    expect(calls).toHaveLength(0);
  });
});

describe("postSlack with blocks", () => {
  test("blocks ride in the body only when given; the plain call stays {channel, text}", async () => {
    const { fn, calls } = fetchStub([SLACK_OK, SLACK_OK]);
    await postSlack(TEST_SLACK, "plain", fn);
    await postSlack(TEST_SLACK, "fallback", fn, [{ type: "divider" }]);
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ channel: TEST_CHANNEL, text: "plain", unfurl_links: false, unfurl_media: false });
    expect(JSON.parse(String(calls[1].init?.body))).toEqual({ channel: TEST_CHANNEL, text: "fallback", unfurl_links: false, unfurl_media: false, blocks: [{ type: "divider" }] });
  });
});

// ===========================================================================
// tsc: `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json` covers this
// file separately (see the unit's acceptance commands); nothing to assert
// here beyond the fact that everything above compiled to run at all.
// ===========================================================================
