import { describe, expect, test } from "vitest";
import {
  DEFAULT_CAMPAIGN_WINDOW,
  DEFAULT_ZONE,
  SEAT_SANITY,
  SPLIT_STATES,
  STATE_TO_IANA,
  TimezoneRefused,
  assertIanaZone,
  feasibility,
  instantFromLocal,
  intersectWindows,
  isOpenAt,
  localDateKey,
  normalizeState,
  offsetMinutes,
  usableHours,
  zoneForState,
} from "./timezones";

// Run from the repo root:
//   npx vitest run --config tools/linkedin/vitest.config.ts timezones

test("environment probe: edge-runtime resolves America/Adak (STOP if this fails)", () => {
  expect(() => new Intl.DateTimeFormat("en-US", { timeZone: "America/Adak" })).not.toThrow();
});

// ---------------------------------------------------------------------------
// A. STATE_TO_IANA / SPLIT_STATES / normalizeState / zoneForState
// ---------------------------------------------------------------------------

describe("split states resolve to their westernmost zone", () => {
  const EXPECTED: Readonly<Record<string, string>> = {
    AK: "America/Adak",
    AZ: "America/Phoenix",
    FL: "America/Chicago",
    ID: "America/Los_Angeles",
    IN: "America/Chicago",
    KS: "America/Denver",
    KY: "America/Chicago",
    MI: "America/Chicago",
    NE: "America/Denver",
    NV: "America/Los_Angeles",
    ND: "America/Denver",
    OR: "America/Los_Angeles",
    SD: "America/Denver",
    TN: "America/Chicago",
    TX: "America/Denver",
  };

  test("SPLIT_STATES has exactly the fifteen expected codes", () => {
    expect(new Set(SPLIT_STATES)).toEqual(new Set(Object.keys(EXPECTED)));
    expect(SPLIT_STATES.length).toBe(15);
  });

  for (const [code, zone] of Object.entries(EXPECTED)) {
    test(`${code} -> ${zone}`, () => {
      expect(STATE_TO_IANA[code]).toBe(zone);
      expect(zoneForState(code, "US").zone).toBe(zone);
      expect(zoneForState(code, "US").source).toBe("state");
    });
  }

  test("Arizona is America/Phoenix and never a fixed offset: -420 on both DST and standard dates", () => {
    const dstMs = Date.UTC(2026, 6, 15, 12, 0, 0); // 2026-07-15, US DST in effect
    const standardMs = Date.UTC(2027, 0, 14, 12, 0, 0); // 2027-01-14, US standard time
    expect(offsetMinutes(dstMs, "America/Phoenix")).toBe(-420);
    expect(offsetMinutes(standardMs, "America/Phoenix")).toBe(-420);
  });
});

describe("default zone and refusal", () => {
  test("blank state, US country -> default, source 'default'", () => {
    const r = zoneForState("", "US");
    expect(r).toEqual({ zone: DEFAULT_ZONE, source: "default" });
  });

  test("unknown state, US country -> default, source 'default'", () => {
    const r = zoneForState("ZZ", "US");
    expect(r).toEqual({ zone: DEFAULT_ZONE, source: "default" });
  });

  test("null/undefined state, US country -> default", () => {
    expect(zoneForState(null, "US").source).toBe("default");
    expect(zoneForState(undefined, "US").source).toBe("default");
  });

  test("a state with country 'CA' throws TimezoneRefused", () => {
    expect(() => zoneForState("CA", "CA")).toThrow(TimezoneRefused);
  });

  test("a blank country throws TimezoneRefused", () => {
    expect(() => zoneForState("CA", "")).toThrow(TimezoneRefused);
    expect(() => zoneForState("CA", null)).toThrow(TimezoneRefused);
  });

  test("normalizeState accepts full names, any case, with whitespace", () => {
    expect(normalizeState("  california ")).toBe("CA");
    expect(normalizeState("NEW YORK")).toBe("NY");
    expect(normalizeState("district of Columbia")).toBe("DC");
    expect(normalizeState("nope")).toBeNull();
    expect(normalizeState("")).toBeNull();
    expect(normalizeState(null)).toBeNull();
  });
});

describe("assertIanaZone", () => {
  test("'UTC+2' throws", () => {
    expect(() => assertIanaZone("UTC+2")).toThrow();
  });
  test("'Europe/Paris' does not throw", () => {
    expect(() => assertIanaZone("Europe/Paris")).not.toThrow();
  });
  test("'UTC', 'GMT', 'EST5EDT' all throw", () => {
    expect(() => assertIanaZone("UTC")).toThrow();
    expect(() => assertIanaZone("GMT")).toThrow();
    expect(() => assertIanaZone("EST5EDT")).toThrow();
  });
});

// ---------------------------------------------------------------------------
// B. The feasibility table, over the real target states (WPU9 will replace
// TARGET_STATES with the live target distribution; re-run this test whenever
// the target list changes).
// ---------------------------------------------------------------------------

const TARGET_STATES = [
  "NY", "IL", "CO", "CA", // the four continental cohorts
  "AZ", "HI", "AK", // the three special cases: no-DST, zero-hour, adjusted-zero
  "FL", "ID", "IN", "KS", "KY", "MI", "NE", "NV", "ND", "OR", "SD", "TN", "TX", // remaining split states (AZ, AK already above)
  "", // one blank state -> DEFAULT_ZONE
] as const;

const DST_DATE = "2026-07-15"; // Wednesday
const STANDARD_DATE = "2027-01-14"; // Thursday
// The PRD §7.5 table below was computed for the ORIGINAL 07:00-23:00 seat
// range; it stays asserted against that range (the arithmetic is still the
// arithmetic). The live 07:00-26:00 range (2026-10-19) has its own table
// right after it.
const LEGACY_SANITY = { startMinute: 420, endMinute: 1380 };
const DUBAI_ARGS = {
  seatZone: "Asia/Dubai",
  seatSanity: LEGACY_SANITY,
  seatActiveDays: [1, 2, 3, 4, 5],
  dstDate: DST_DATE,
  standardDate: STANDARD_DATE,
};

describe("the Dubai worked feasibility table (PRD §7.5), asserted exactly", () => {
  const report = feasibility({ states: TARGET_STATES, ...DUBAI_ARGS });
  const byState = new Map(report.rows.map((r) => [r.state, r]));

  test("Eastern (NY): 6h DST / 5h standard", () => {
    const row = byState.get("NY")!;
    expect(row.cohort).toBe("Eastern");
    expect(row.usableHoursDst).toBe(6);
    expect(row.usableHoursStandard).toBe(5);
  });

  test("Central (IL): 5h DST / 4h standard", () => {
    const row = byState.get("IL")!;
    expect(row.cohort).toBe("Central");
    expect(row.usableHoursDst).toBe(5);
    expect(row.usableHoursStandard).toBe(4);
  });

  test("Mountain (CO): 4h DST / 3h standard", () => {
    const row = byState.get("CO")!;
    expect(row.cohort).toBe("Mountain");
    expect(row.usableHoursDst).toBe(4);
    expect(row.usableHoursStandard).toBe(3);
  });

  test("Pacific (CA): 3h DST / 2h standard", () => {
    const row = byState.get("CA")!;
    expect(row.cohort).toBe("Pacific");
    expect(row.usableHoursDst).toBe(3);
    expect(row.usableHoursStandard).toBe(2);
  });

  test("Arizona (AZ): 3h / 3h, never a fixed offset", () => {
    const row = byState.get("AZ")!;
    expect(row.cohort).toBe("Arizona");
    expect(row.usableHoursDst).toBe(3);
    expect(row.usableHoursStandard).toBe(3);
  });

  test("Alaska (AK): 1h DST / 0h standard", () => {
    const row = byState.get("AK")!;
    expect(row.cohort).toBe("Alaska");
    expect(row.usableHoursDst).toBe(1);
    expect(row.usableHoursStandard).toBe(0);
  });

  test("Hawaii (HI): 0h / 0h", () => {
    const row = byState.get("HI")!;
    expect(row.cohort).toBe("Hawaii");
    expect(row.usableHoursDst).toBe(0);
    expect(row.usableHoursStandard).toBe(0);
  });

  test("the blank state resolves to the Pacific-zone default, flagged 'default'", () => {
    const row = byState.get("")!;
    expect(row.zone).toBe(DEFAULT_ZONE);
    expect(row.tzSource).toBe("default");
    expect(row.cohort).toBe("Pacific");
  });

  test("every split state (all 15) appears in rows with no throw", () => {
    for (const code of SPLIT_STATES) {
      expect(byState.has(code)).toBe(true);
    }
    expect(report.refused).toEqual([]);
  });
});

describe("the live 07:00-26:00 Dubai table (2026-10-19: until 02:00 Dubai, 22:00 UTC)", () => {
  const report = feasibility({ states: TARGET_STATES, ...DUBAI_ARGS, seatSanity: SEAT_SANITY });
  const byState = new Map(report.rows.map((r) => [r.state, r]));
  const cases: [string, number, number][] = [
    ["NY", 8, 8], // 13-21 / 14-22 UTC: the whole 8h recipient day
    ["IL", 8, 7],
    ["CO", 7, 6],
    ["CA", 6, 5],
    ["AZ", 6, 6],
    ["AK", 4, 3],
    ["HI", 3, 3],
  ];
  for (const [state, dst, standard] of cases) {
    test(`${state}: ${dst}h DST / ${standard}h standard`, () => {
      const row = byState.get(state)!;
      expect(row.usableHoursDst).toBe(dst);
      expect(row.usableHoursStandard).toBe(standard);
    });
  }
  test("no cohort is zero-hour any more", () => {
    expect(report.zeroHour).toEqual([]);
  });
});

describe("a zero-hour cohort is surfaced as a decision, never silently held", () => {
  const report = feasibility({ states: TARGET_STATES, ...DUBAI_ARGS });
  const zeroHourStates = new Set(report.zeroHour.map((r) => r.state));

  test("Hawaii appears in zeroHour with heldByDefault true", () => {
    expect(zeroHourStates.has("HI")).toBe(true);
    const row = report.zeroHour.find((r) => r.state === "HI")!;
    expect(row.heldByDefault).toBe(true);
  });

  test("Alaska appears in zeroHour (zero on the standard date) with heldByDefault true", () => {
    expect(zeroHourStates.has("AK")).toBe(true);
    const row = report.zeroHour.find((r) => r.state === "AK")!;
    expect(row.heldByDefault).toBe(true);
  });

  test("feasibility() neither throws nor drops zero-hour cohorts from rows", () => {
    const rowStates = new Set(report.rows.map((r) => r.state));
    expect(rowStates.has("HI")).toBe(true);
    expect(rowStates.has("AK")).toBe(true);
  });
});

describe("a campaign window override widens one cohort without touching others", () => {
  const baseline = feasibility({ states: ["NY", "IL", "CO", "CA"], ...DUBAI_ARGS });
  const overridden = feasibility({
    states: ["CA"],
    ...DUBAI_ARGS,
    campaignWindow: { startMinute: 480, endMinute: 960 }, // 08:00-16:00 recipient-local
  });

  test("Pacific widens by exactly one hour: 3->4 DST, 2->3 standard", () => {
    const row = overridden.rows.find((r) => r.state === "CA")!;
    expect(row.usableHoursDst).toBe(4);
    expect(row.usableHoursStandard).toBe(3);
  });

  test("Eastern, Central and Mountain rows at the blank default are untouched", () => {
    const ny = baseline.rows.find((r) => r.state === "NY")!;
    const il = baseline.rows.find((r) => r.state === "IL")!;
    const co = baseline.rows.find((r) => r.state === "CO")!;
    expect(ny.usableHoursDst).toBe(6);
    expect(ny.usableHoursStandard).toBe(5);
    expect(il.usableHoursDst).toBe(5);
    expect(il.usableHoursStandard).toBe(4);
    expect(co.usableHoursDst).toBe(4);
    expect(co.usableHoursStandard).toBe(3);
  });

  test("the seat's sanity range is 07:00 to 02:00 the next morning (2026-10-19)", () => {
    expect(SEAT_SANITY).toEqual({ startMinute: 420, endMinute: 1560 });
  });
});

// ---------------------------------------------------------------------------
// C. intersectWindows
// ---------------------------------------------------------------------------

describe("intersectWindows", () => {
  const base = {
    seatZone: "Asia/Dubai",
    seatLocalDate: DST_DATE,
    seatSanity: LEGACY_SANITY,
    seatActiveDays: [1, 2, 3, 4, 5],
    seatHolidays: [] as string[],
    campaignWindow: DEFAULT_CAMPAIGN_WINDOW,
  };

  test("empty for a seat holiday", () => {
    const result = intersectWindows({
      ...base,
      seatHolidays: [DST_DATE],
      recipientZone: "America/New_York",
    });
    expect(result).toEqual([]);
  });

  test("empty for a seat-local day not in activeDays", () => {
    const result = intersectWindows({
      ...base,
      seatActiveDays: [0, 6], // weekends only; DST_DATE is a Wednesday
      recipientZone: "America/New_York",
    });
    expect(result).toEqual([]);
  });

  test("empty for a Hawaii recipient on an ordinary Wednesday", () => {
    const result = intersectWindows({ ...base, recipientZone: "Pacific/Honolulu" });
    expect(result).toEqual([]);
  });

  test("exactly one interval for each of the four mainland cohorts", () => {
    for (const zone of ["America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"]) {
      const result = intersectWindows({ ...base, recipientZone: zone });
      expect(result.length).toBe(1);
      expect(usableHours(result)).toBeGreaterThan(0);
    }
  });

  test("returns a disjoint, openMs-sorted list", () => {
    const result = intersectWindows({ ...base, recipientZone: "America/New_York" });
    for (let i = 1; i < result.length; i++) {
      expect(result[i].openMs).toBeGreaterThanOrEqual(result[i - 1].closeMs);
    }
  });

  test("isOpenAt: an instant inside the single interval reads open; just before/after reads closed", () => {
    const result = intersectWindows({ ...base, recipientZone: "America/New_York" });
    expect(result.length).toBe(1);
    const { openMs, closeMs } = result[0];
    expect(isOpenAt(openMs, result)).toBe(true);
    expect(isOpenAt(closeMs - 1, result)).toBe(true);
    expect(isOpenAt(openMs - 1, result)).toBe(false);
    expect(isOpenAt(closeMs, result)).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// D. DST transitions: instantFromLocal and localDateKey
// ---------------------------------------------------------------------------

describe("spring forward: America/New_York, 2026-03-08 (02:00 -> 03:00)", () => {
  test("the 02:30 gap resolves to the first valid instant at or after it (03:00 EDT)", () => {
    const ms = instantFromLocal("2026-03-08", 2 * 60 + 30, "America/New_York");
    const expected = Date.UTC(2026, 2, 8, 7, 0, 0); // 03:00 EDT == 07:00 UTC
    expect(ms).toBe(expected);
  });

  test("localDateKey is stable across the transition", () => {
    const before = instantFromLocal("2026-03-08", 1 * 60, "America/New_York"); // 01:00 EST, unambiguous
    const after = instantFromLocal("2026-03-08", 4 * 60, "America/New_York"); // 04:00 EDT, unambiguous
    expect(localDateKey(before, "America/New_York")).toBe("2026-03-08");
    expect(localDateKey(after, "America/New_York")).toBe("2026-03-08");
  });
});

describe("fall back: America/New_York, 2026-11-01 (02:00 EDT -> 01:00 EST)", () => {
  test("the repeated 01:30 resolves to the earlier of the two instants (EDT)", () => {
    const ms = instantFromLocal("2026-11-01", 1 * 60 + 30, "America/New_York");
    const earlier = Date.UTC(2026, 10, 1, 5, 30, 0); // 01:30 EDT == 05:30 UTC
    const later = Date.UTC(2026, 10, 1, 6, 30, 0); // 01:30 EST == 06:30 UTC
    expect(ms).toBe(earlier);
    expect(ms).toBeLessThan(later);
  });

  test("localDateKey is stable across the transition", () => {
    const before = instantFromLocal("2026-11-01", 0 * 60, "America/New_York"); // 00:00 EDT
    const after = instantFromLocal("2026-11-01", 3 * 60, "America/New_York"); // 03:00 EST, unambiguous
    expect(localDateKey(before, "America/New_York")).toBe("2026-11-01");
    expect(localDateKey(after, "America/New_York")).toBe("2026-11-01");
  });
});
