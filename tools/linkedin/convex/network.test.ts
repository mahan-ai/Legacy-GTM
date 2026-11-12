/// <reference types="vite/client" />
// The warm-path lookup (network.ts) through the facade's POST /network/lookup:
// the gate, the budget, the cache, the LinkedIn reads and the backoff.
import { convexTest } from "convex-test";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import schema from "./schema";
import type { Id } from "./_generated/dataModel";
import { ENGINE_KEY_HEADER } from "./http";
import { FakeUnipile } from "./fakeUnipile";
import { NETWORK_DAY_MAX, normalizeTarget, pagesFor } from "./network";

const modules = import.meta.glob("./**/*.*s");
type T = ReturnType<typeof convexTest>;

// 2026-09-17 12:00 UTC = 08:00 in New York, the first allowed seat-local hour.
const FIXED_NOW = Date.UTC(2026, 8, 17, 12, 0, 0);
const ENGINE_KEY = "test-engine-facade-key-0123456789";

beforeEach(() => {
  // Only Date is faked: the page gap's setTimeout must still run.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(FIXED_NOW);
  vi.stubEnv("ENGINE_FACADE_KEY", ENGINE_KEY);
  vi.stubEnv("UNIPILE_DSN", "api.unipile.test");
  vi.stubEnv("UNIPILE_API_KEY", "test-unipile-key");
  vi.stubEnv("NETWORK_PAGE_GAP_MS", "0");
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function seatDoc(overrides: Record<string, unknown> = {}) {
  return {
    seatId: "luka-main",
    unipileAccountId: "acc-luka",
    owner: "luka",
    label: "Luka",
    unipileStatus: "running",
    isLocked: false,
    governState: "active",
    rampStage: 1,
    rampStageStartedOn: "2026-09-17",
    timezone: "America/New_York",
    activeDays: [0, 1, 2, 3, 4, 5, 6],
    caps: {},
    humanReserve: 8,
    proxyCountry: "gb",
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

async function seed(t: T, opts: { seat?: Record<string, unknown>; control?: Record<string, unknown> } = {}) {
  await t.run((ctx) =>
    ctx.db.insert("control", { scope: "global", paused: false, dryRun: false, maxActionsPerTick: 1, updatedAt: FIXED_NOW, ...opts.control } as any),
  );
  return t.run((ctx) => ctx.db.insert("seats", seatDoc(opts.seat)));
}

const PROFILE = {
  object: "UserProfile",
  provider: "LINKEDIN",
  provider_id: "ACoAAAMYZQ0BOovsHMRBABD64mPhO1ZG5wvmdJY",
  public_identifier: "ishwinder-bawa-37948415",
  member_urn: "51930381",
  first_name: "Ishwinder",
  last_name: "Bawa",
  headline: "Head- GenAI Data Partnerships- EMEA- Google DeepMind",
  network_distance: "SECOND_DEGREE",
  shared_connections_count: 1,
  is_relationship: false,
  is_self: false,
};

const SAEED = {
  type: "PEOPLE",
  id: "ACoAAsaeed",
  name: "Saeed Amidi",
  headline: "Founder & CEO, Plug and Play",
  public_identifier: "saeedamidi",
  network_distance: "DISTANCE_1",
};

function page(items: unknown[], cursor: string | null = null) {
  return { object: "LinkedinSearch", items, cursor, paging: { start: 0, page_count: items.length, total_count: null } };
}

function fake(extra: Record<string, unknown> = {}) {
  return new FakeUnipile({
    "profile.json": { status: 200, headers: {}, body: PROFILE, _source: "synthetic" },
    "profile_no_shared.json": { status: 200, headers: {}, body: { ...PROFILE, shared_connections_count: 0 }, _source: "synthetic" },
    "search_one.json": { status: 200, headers: {}, body: page([SAEED]), _source: "synthetic" },
    "search_p1.json": { status: 200, headers: {}, body: page([SAEED], "cursor-2"), _source: "synthetic" },
    "search_p2.json": { status: 200, headers: {}, body: page([{ ...SAEED, name: "Second Person", public_identifier: "second" }]), _source: "synthetic" },
    "too_many.json": { status: 429, headers: {}, body: { status: 429, type: "errors/too_many_requests", title: "Too many requests" }, _source: "synthetic" },
    ...extra,
  } as any);
}

async function lookup(t: T, body: Record<string, unknown>, key = ENGINE_KEY): Promise<Response> {
  return t.fetch("/network/lookup", {
    method: "POST",
    headers: { [ENGINE_KEY_HEADER]: key, "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

const ASK = { seat: "luka-main", kind: "person", target: "https://www.linkedin.com/in/ishwinder-bawa-37948415/", by: "grok-luka" };

describe("pure helpers", () => {
  test("normalizeTarget: a profile URL becomes its slug, case kept; a company name is trimmed", () => {
    expect(normalizeTarget("person", "https://www.linkedin.com/in/ishwinder-bawa-37948415/")).toBe("ishwinder-bawa-37948415");
    expect(normalizeTarget("person", "linkedin.com/in/ACoAAAMYZQ0B?trk=x")).toBe("ACoAAAMYZQ0B");
    expect(normalizeTarget("person", " saeedamidi ")).toBe("saeedamidi");
    expect(normalizeTarget("company", "  Google   DeepMind ")).toBe("Google DeepMind");
  });

  test("pagesFor: no shared connections reads no page; unknown reads the max", () => {
    expect(pagesFor(0)).toBe(0);
    expect(pagesFor(1)).toBe(1);
    expect(pagesFor(25)).toBe(3);
    expect(pagesFor(400)).toBe(3);
    expect(pagesFor(null)).toBe(3);
  });
});

describe("POST /network/lookup", () => {
  test("person: degree, shared count and the mutual connection; one profile read (no notify), one search", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    const f = fake().on("GET", "/users/ishwinder-bawa-37948415", "profile.json").on("POST", "/linkedin/search", "search_one.json");
    vi.stubGlobal("fetch", f.fetch);

    const res = await lookup(t, ASK);
    expect(res.status).toBe(200);
    const a = await res.json();
    expect(a).toMatchObject({
      status: "ok",
      seat: "luka-main",
      target: "ishwinder-bawa-37948415",
      name: "Ishwinder Bawa",
      distance: "SECOND_DEGREE",
      sharedCount: 1,
      leftToday: NETWORK_DAY_MAX - 1,
      people: [{ name: "Saeed Amidi", publicIdentifier: "saeedamidi", distance: "DISTANCE_1" }],
    });
    expect(f.calls).toHaveLength(2);
    expect(f.calls[0].url).toContain("notify=false");
    expect(f.calls[1].url).toContain("account_id=acc-luka");
    expect(f.calls[1].body).toMatchObject({
      api: "classic",
      category: "people",
      network_distance: [1],
      connections_of: [PROFILE.provider_id],
    });
  });

  test("a repeat within 7 days is answered from the cache: no LinkedIn call, no budget used", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    const f = fake().on("GET", "/users/", "profile.json").on("POST", "/linkedin/search", "search_one.json");
    vi.stubGlobal("fetch", f.fetch);
    await lookup(t, ASK);
    vi.setSystemTime(FIXED_NOW + 10_000); // inside the 60 s gap: a cache hit is never "too soon"
    const a = await (await lookup(t, { ...ASK, target: "ishwinder-bawa-37948415" })).json();
    expect(a.status).toBe("cached");
    expect(a.people[0].name).toBe("Saeed Amidi");
    expect(a.leftToday).toBe(NETWORK_DAY_MAX - 1);
    expect(f.calls).toHaveLength(2);
  });

  test("no shared connections: the profile read only, no search", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    const f = fake().on("GET", "/users/", "profile_no_shared.json");
    vi.stubGlobal("fetch", f.fetch);
    const a = await (await lookup(t, ASK)).json();
    expect(a).toMatchObject({ status: "ok", sharedCount: 0, people: [] });
    expect(f.calls).toHaveLength(1);
  });

  test("company: first-degree connections at the company, paged until the cursor runs out", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    const f = fake().enqueue("search_p1.json").enqueue("search_p2.json");
    vi.stubGlobal("fetch", f.fetch);
    const a = await (await lookup(t, { seat: "luka-main", kind: "company", target: "Mercor", by: "grok-luka" })).json();
    expect(a.status).toBe("ok");
    expect(a.people.map((p: { name: string }) => p.name)).toEqual(["Saeed Amidi", "Second Person"]);
    expect(f.calls).toHaveLength(2);
    expect(f.calls[0].body).toMatchObject({ network_distance: [1], advanced_keywords: { company: "Mercor" } });
    expect(f.calls[1].url).toContain("cursor=cursor-2");
  });

  test("a second lookup inside 60 s is refused too_soon, with when to retry", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    const f = fake().on("GET", "/users/", "profile_no_shared.json");
    vi.stubGlobal("fetch", f.fetch);
    await lookup(t, ASK);
    vi.setSystemTime(FIXED_NOW + 20_000);
    const a = await (await lookup(t, { ...ASK, target: "someone-else" })).json();
    expect(a).toMatchObject({ status: "refused", reason: "too_soon", retryAfterSeconds: 40 });
    expect(f.calls).toHaveLength(1);
  });

  test(`the ${NETWORK_DAY_MAX}-a-day cap per seat, rolling 24h`, async () => {
    const t = convexTest(schema, modules);
    const seat = await seed(t);
    await t.run(async (ctx) => {
      for (let i = 0; i < NETWORK_DAY_MAX; i++) {
        await ctx.db.insert("networkLookups", {
          seat: seat as Id<"seats">,
          kind: "person",
          target: `p-${i}`,
          requestedAt: FIXED_NOW - 23 * 3_600_000 + i * 60_000,
          by: "grok-luka",
          status: "ok",
        });
      }
    });
    const f = fake();
    vi.stubGlobal("fetch", f.fetch);
    const a = await (await lookup(t, ASK)).json();
    expect(a).toMatchObject({ status: "refused", reason: "daily_cap", leftToday: 0 });
    expect(a.retryAfterSeconds).toBe(3600);
    expect(f.calls).toHaveLength(0);
  });

  test("refused, with no LinkedIn call, while the engine or the seat may not act", async () => {
    const cases: Array<[string, { seat?: Record<string, unknown>; control?: Record<string, unknown> }]> = [
      ["engine_paused", { control: { paused: true } }],
      ["engine_dry_run", { control: { dryRun: true } }],
      ["seat_paused", { seat: { paused: true } }],
      ["seat_halted", { seat: { governState: "halted" } }],
      ["seat_locked", { seat: { isLocked: true } }],
      ["seat_disconnected", { seat: { unipileStatus: "disconnected" } }],
      ["outside_hours", { seat: { timezone: "Asia/Tokyo" } }], // 21:00 in Tokyo
    ];
    for (const [reason, opts] of cases) {
      const t = convexTest(schema, modules);
      await seed(t, opts);
      const f = fake();
      vi.stubGlobal("fetch", f.fetch);
      const a = await (await lookup(t, ASK)).json();
      expect({ reason, got: a.reason, status: a.status, calls: f.calls.length }).toEqual({ reason, got: reason, status: "refused", calls: 0 });
    }
  });

  test("an unknown seat is refused", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    const a = await (await lookup(t, { ...ASK, seat: "nobody" })).json();
    expect(a).toMatchObject({ status: "refused", reason: "unknown_seat" });
  });

  test("a 429 fails the lookup and stops the seat's lookups for 24h", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    const f = fake().on("GET", "/users/", "too_many.json");
    vi.stubGlobal("fetch", f.fetch);
    const a = await (await lookup(t, ASK)).json();
    expect(a.status).toBe("failed");
    expect(a.reason).toMatch(/^linkedin_backoff/);
    vi.setSystemTime(FIXED_NOW + 2 * 3_600_000);
    const b = await (await lookup(t, { ...ASK, target: "someone-else" })).json();
    expect(b).toMatchObject({ status: "refused", reason: "linkedin_backoff", retryAfterSeconds: 22 * 3600 });
    expect(f.calls).toHaveLength(1);
  });

  test("the facade key is required; a malformed body is a 400", async () => {
    const t = convexTest(schema, modules);
    await seed(t);
    expect((await lookup(t, ASK, "wrong-key")).status).toBe(401);
    expect((await lookup(t, { seat: "luka-main", kind: "friend", target: "x", by: "y" })).status).toBe(400);
    expect((await lookup(t, { seat: "luka-main", kind: "person", target: "x" })).status).toBe(400);
  });
});
