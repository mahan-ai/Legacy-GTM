// U2 (WPU4, round two F1): proves suppression.ts's inline freshness refresh
// — the helper `send.run` will call between the jitter and `beginSend` —
// against the unit spec's nine acceptance items. Ground truth: PRD §3.4
// step 3, §3.6, §6.2; research note 03 §(c); research note 08 §1, §2, §9;
// review round two finding F1; `control.ts` (readSuppressionVerdict,
// recordSuppression — imported and reused, never re-derived).
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import { internal } from "./_generated/api";
import type { Id } from "./_generated/dataModel";
import { readSuppressionVerdict } from "./control";
import { refreshSuppressionIfStale, verdictFromAttioRecord, ATTIO_BASE } from "./suppression";

const modules = import.meta.glob("./**/*.*s");

// Frozen for the whole file: Date.now() inside refreshSuppressionIfStale
// (the observedAt taken immediately before the fetch) reads exactly this,
// with no race against real wall-clock drift between seeding and asserting.
const FIXED_NOW = 1_760_000_000_000;
const MIN = 60_000;
const SECRET_KEY = "attio-secret-do-not-log-me";

function newT() {
  return convexTest(schema, modules);
}
type T = ReturnType<typeof newT>;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(FIXED_NOW);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

function suppressionDoc(overrides: Record<string, unknown> = {}) {
  return {
    personId: "person-1",
    state: "unknown",
    reasons: [] as string[],
    observedAt: FIXED_NOW,
    source: "engine_refresh",
    localHold: false,
    updatedAt: FIXED_NOW,
    ...overrides,
  } as any;
}

async function seedSuppression(t: T, overrides: Record<string, unknown> = {}): Promise<Id<"suppressions">> {
  return await t.run((ctx) => ctx.db.insert("suppressions", suppressionDoc(overrides)));
}

async function getSuppression(t: T, personId: string) {
  return await t.run((ctx) =>
    ctx.db
      .query("suppressions")
      .withIndex("by_personId", (q) => q.eq("personId", personId))
      .unique(),
  );
}

// Raw Attio record JSON, shaped exactly like `tools/ingest/attio.py`'s
// Attio.value(): `record.data.values[slug][0].value`, falling back to
// `.option.title`. A single-record GET's real body is `{data: {...}}`.
function attioRecordJson(opts: { doNotContact?: boolean; contactStatus?: string } = {}) {
  const values: Record<string, unknown> = {};
  if (opts.doNotContact !== undefined) {
    values.do_not_contact = [{ value: opts.doNotContact }];
  }
  if (opts.contactStatus !== undefined) {
    values.contact_status = [{ option: { title: opts.contactStatus } }];
  }
  return { data: { id: { record_id: "rec-1" }, values } };
}

function clearResponseFetch(): ReturnType<typeof vi.fn> {
  return vi.fn(async () => new Response(JSON.stringify(attioRecordJson({ doNotContact: false })), { status: 200 }));
}

function neverCalledFetch(): ReturnType<typeof vi.fn> {
  return vi.fn(async () => {
    throw new Error("fetch must not be called — the stored verdict was already an explicit fresh clear");
  });
}

function httpErrorFetch(status: number): ReturnType<typeof vi.fn> {
  return vi.fn(async () => new Response("boom", { status }));
}

function timeoutFetch(): ReturnType<typeof vi.fn> {
  return vi.fn(async () => {
    const err = new Error("The operation timed out.");
    err.name = "TimeoutError";
    throw err;
  });
}

async function refresh(
  t: T,
  args: { personId: string; attioRecordId?: string; nowMs?: number; apiKey?: string },
) {
  return await t.action((ctx) =>
    refreshSuppressionIfStale(ctx, {
      personId: args.personId,
      attioRecordId: args.attioRecordId ?? "rec-1",
      nowMs: args.nowMs ?? FIXED_NOW,
      apiKey: args.apiKey ?? SECRET_KEY,
    }),
  );
}

// ---------------------------------------------------------------------------
// 1. A due send after an otherwise quiet hour: one fetch, a fresh write,
//    the send proceeds.
// ---------------------------------------------------------------------------

test("a clear stored 20 minutes ago is stale: exactly one fetch, a fresh clear write, the send proceeds", async () => {
  const t = newT();
  await seedSuppression(t, { state: "clear", observedAt: FIXED_NOW - 20 * MIN });
  const fetchMock = clearResponseFetch();
  vi.stubGlobal("fetch", fetchMock);

  const result = await refresh(t, { personId: "person-1" });

  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(result).toEqual({ refreshed: true, state: "clear", observedAt: FIXED_NOW });

  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "person-1", FIXED_NOW));
  expect(verdict.hold).toBeNull();
  expect(verdict.state).toBe("clear");
  expect(verdict.observedAt).toBe(FIXED_NOW);
});

// ---------------------------------------------------------------------------
// 2. A clear stored 5 minutes ago is fresh: zero fetches.
// ---------------------------------------------------------------------------

test("a clear stored 5 minutes ago is fresh: zero fetches, fresh_clear", async () => {
  const t = newT();
  await seedSuppression(t, { state: "clear", observedAt: FIXED_NOW - 5 * MIN });
  const fetchMock = neverCalledFetch();
  vi.stubGlobal("fetch", fetchMock);

  const result = await refresh(t, { personId: "person-1" });

  expect(fetchMock).not.toHaveBeenCalled();
  expect(result.refreshed).toBe(false);
  expect((result as { reason: string }).reason).toBe("fresh_clear");
});

// ---------------------------------------------------------------------------
// 3. A person with no suppressions row at all is held, not sent to.
// ---------------------------------------------------------------------------

test("no row at all, and a failing Attio read: unknown with lastRefreshError, held on suppression_stale", async () => {
  const t = newT();
  const fetchMock = httpErrorFetch(503);
  vi.stubGlobal("fetch", fetchMock);

  const result = await refresh(t, { personId: "nobody-checked-yet" });

  expect(result).toEqual({ refreshed: false, reason: "attio_error", error: "http_503" });

  const row = await getSuppression(t, "nobody-checked-yet");
  expect(row?.state).toBe("unknown");
  expect(row?.lastRefreshError).toBe("http_503");

  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "nobody-checked-yet", FIXED_NOW));
  expect(verdict.hold).toBe("sequence:suppression_stale");
});

// ---------------------------------------------------------------------------
// 4. An Attio failure during the refresh (500, and separately a timeout)
//    writes lastRefreshError AND NOTHING ELSE.
// ---------------------------------------------------------------------------

test("a 500 during refresh writes lastRefreshError only: the stored verdict is untouched", async () => {
  const t = newT();
  await seedSuppression(t, {
    state: "suppressed",
    reasons: ["do_not_contact"],
    observedAt: FIXED_NOW - 20 * MIN,
  });
  vi.stubGlobal("fetch", httpErrorFetch(500));

  const result = await refresh(t, { personId: "person-1" });

  expect(result).toEqual({ refreshed: false, reason: "attio_error", error: "http_500" });

  const row = await getSuppression(t, "person-1");
  expect(row?.state).toBe("suppressed");
  expect(row?.reasons).toEqual(["do_not_contact"]);
  expect(row?.lastRefreshError).toBe("http_500");
});

test("a timeout during refresh writes lastRefreshError only: the stored verdict is untouched", async () => {
  const t = newT();
  await seedSuppression(t, {
    state: "suppressed",
    reasons: ["do_not_contact"],
    observedAt: FIXED_NOW - 20 * MIN,
  });
  vi.stubGlobal("fetch", timeoutFetch());

  const result = await refresh(t, { personId: "person-1" });

  expect(result).toEqual({ refreshed: false, reason: "attio_error", error: "timeout" });

  const row = await getSuppression(t, "person-1");
  expect(row?.state).toBe("suppressed");
  expect(row?.reasons).toEqual(["do_not_contact"]);
  expect(row?.lastRefreshError).toBe("timeout");
});

// ---------------------------------------------------------------------------
// 5. An out-of-order write is rejected.
// ---------------------------------------------------------------------------

test("recordSuppression rejects an observedAt older than the stored one", async () => {
  const t = newT();
  await seedSuppression(t, { state: "clear", observedAt: FIXED_NOW });

  const result = await t.mutation(internal.control.recordSuppression, {
    personId: "person-1",
    state: "clear",
    reasons: [],
    observedAt: FIXED_NOW - 1_000,
    source: "engine_refresh",
  });

  expect(result).toEqual({ applied: false, rejected: "stale_observation" });
});

// ---------------------------------------------------------------------------
// 6. emailWindowOpenUntil survives a successful refresh.
// ---------------------------------------------------------------------------

test("an open email-channel window survives a refresh, and the verdict still holds on it", async () => {
  const t = newT();
  const windowOpenUntil = FIXED_NOW + 10 * 24 * 60 * 60 * 1000;
  await seedSuppression(t, {
    state: "clear",
    observedAt: FIXED_NOW - MIN, // otherwise fresh, but the open window overrides
    emailWindowOpenUntil: windowOpenUntil,
  });
  const fetchMock = clearResponseFetch();
  vi.stubGlobal("fetch", fetchMock);

  const result = await refresh(t, { personId: "person-1" });

  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(result).toEqual({ refreshed: true, state: "clear", observedAt: FIXED_NOW });

  const row = await getSuppression(t, "person-1");
  expect(row?.emailWindowOpenUntil).toBe(windowOpenUntil);

  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "person-1", FIXED_NOW));
  expect(verdict.hold).toBe("sequence:channel_window_open");
});

// ---------------------------------------------------------------------------
// 7 & 8. localHold survives a clear refresh, and the helper DOES fetch for a
//    hard-suppressed, locally-held person — it never skips the network call
//    just because the row is already unsendable — but the result still
//    holds.
// ---------------------------------------------------------------------------

test("a local hold survives a clear refresh: the helper still fetches, the write still holds", async () => {
  const t = newT();
  await seedSuppression(t, {
    state: "suppressed",
    reasons: ["do_not_contact"],
    observedAt: FIXED_NOW - 20 * MIN,
    localHold: true,
    localHoldReason: "do_not_contact",
  });
  const fetchMock = clearResponseFetch();
  vi.stubGlobal("fetch", fetchMock);

  const result = await refresh(t, { personId: "person-1" });

  // It DOES fetch: the stored state is not an explicit fresh clear.
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(result).toEqual({ refreshed: true, state: "clear", observedAt: FIXED_NOW });

  const row = await getSuppression(t, "person-1");
  expect(row?.localHold).toBe(true);
  expect(row?.localHoldReason).toBe("do_not_contact");
  // The verdict itself is now "clear" underneath, but the sticky localHold
  // still holds the row — only a named human's releaseSuppression clears it.
  expect(row?.state).toBe("clear");

  const verdict = await t.run((ctx) => readSuppressionVerdict(ctx, "person-1", FIXED_NOW));
  expect(verdict.hold).toBe("sequence:do_not_contact");
  expect(verdict.localHold).toBe(true);
});

// ---------------------------------------------------------------------------
// 9. Never log the API key.
// ---------------------------------------------------------------------------

test("never logs the API key, on success or on failure", async () => {
  const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
  const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
  const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});

  const t1 = newT();
  vi.stubGlobal("fetch", clearResponseFetch());
  await refresh(t1, { personId: "person-1", apiKey: SECRET_KEY });

  const t2 = newT();
  vi.stubGlobal("fetch", httpErrorFetch(502));
  await refresh(t2, { personId: "person-2", apiKey: SECRET_KEY });

  const everyLoggedArg = [...logSpy.mock.calls, ...errorSpy.mock.calls, ...warnSpy.mock.calls]
    .flat()
    .map((a) => (typeof a === "string" ? a : JSON.stringify(a)))
    .join("\n");
  expect(everyLoggedArg).not.toContain(SECRET_KEY);
});

// ---------------------------------------------------------------------------
// verdictFromAttioRecord — pure mapping, direct unit tests.
// ---------------------------------------------------------------------------

describe("verdictFromAttioRecord", () => {
  test("do_not_contact true beats everything else", () => {
    expect(
      verdictFromAttioRecord(attioRecordJson({ doNotContact: true, contactStatus: "Unsubscribed" })),
    ).toEqual({ state: "suppressed", reasons: ["do_not_contact"] });
  });

  test("contact_status Unsubscribed suppresses when do_not_contact is absent", () => {
    expect(verdictFromAttioRecord(attioRecordJson({ contactStatus: "Unsubscribed" }))).toEqual({
      state: "suppressed",
      reasons: ["unsubscribed"],
    });
  });

  test("anything else is clear", () => {
    expect(verdictFromAttioRecord(attioRecordJson({ doNotContact: false, contactStatus: "In sequence" }))).toEqual({
      state: "clear",
      reasons: [],
    });
  });

  test("a record with no values at all reads as clear, never throws", () => {
    expect(verdictFromAttioRecord({ data: { id: {}, values: {} } })).toEqual({ state: "clear", reasons: [] });
  });

  test("a malformed / unexpected body reads as clear, never throws", () => {
    expect(verdictFromAttioRecord(null)).toEqual({ state: "clear", reasons: [] });
    expect(verdictFromAttioRecord(undefined)).toEqual({ state: "clear", reasons: [] });
    expect(verdictFromAttioRecord("not json")).toEqual({ state: "clear", reasons: [] });
    expect(verdictFromAttioRecord({})).toEqual({ state: "clear", reasons: [] });
  });
});

// ---------------------------------------------------------------------------
// The one Attio call is shaped exactly per spec: one record, GET, no paging.
// ---------------------------------------------------------------------------

test("fetches exactly one record by id, GET, with the bearer key and Accept header", async () => {
  const t = newT();
  await seedSuppression(t, { state: "clear", observedAt: FIXED_NOW - 20 * MIN });
  const fetchMock = clearResponseFetch();
  vi.stubGlobal("fetch", fetchMock);

  await refresh(t, { personId: "person-1", attioRecordId: "rec-with spaces", apiKey: SECRET_KEY });

  expect(fetchMock).toHaveBeenCalledTimes(1);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe(`${ATTIO_BASE}/objects/people/records/${encodeURIComponent("rec-with spaces")}`);
  expect(init.method).toBe("GET");
  const headers = init.headers as Record<string, string>;
  expect(headers.Authorization).toBe(`Bearer ${SECRET_KEY}`);
  expect(headers.Accept).toBe("application/json");
});
