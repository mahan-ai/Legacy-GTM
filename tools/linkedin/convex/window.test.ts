// 2026-10-19 (b): the seat's own hours run 07:00 to 02:00 the next morning,
// seat-local (Luka: "keep dubai but expand the window, later in dubai
// time"). A Dubai seat now reaches 22:00 UTC; the 00:00-02:00 tail belongs
// to the seat day before it, and sends still only land on recipient weekdays.
//   npx vitest run --config tools/linkedin/vitest.config.ts window
import { describe, expect, test } from "vitest";
import { decide } from "./governor";
import type { GovernorInput } from "./governor";
import { drawDayPlan, makeRng, nextOpenAfter, type SeatDescriptor } from "./pacing";
import { dueAt, sendableNow } from "./sequence";
import { standingAlerts } from "./alerts";
import {
  DEFAULT_CAMPAIGN_WINDOW,
  SEAT_SANITY,
  assertSanityRange,
  instantFromLocal,
  intersectWindows,
  nextSeatDayStart,
  seatDayKey,
} from "./timezones";

const H = 3_600_000;
const utc = (d: number, h: number, m = 0) => Date.UTC(2026, 9, d, h, m); // October 2026
// Mon 19 .. Fri 23 Oct 2026 (US still on daylight time); Sat 24, Sun 25.
const WEEKDAYS = [19, 20, 21, 22, 23];
const US = ["America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"] as const;
const CLOSE_UTC: Record<(typeof US)[number], number> = {
  "America/New_York": 21, // 17:00 EDT, inside the seat range
  "America/Chicago": 22,
  "America/Denver": 22, // 17:00 MDT is 23:00 UTC: the seat's 02:00 Dubai caps it
  "America/Los_Angeles": 22,
};
const OPEN_UTC: Record<(typeof US)[number], number> = {
  "America/New_York": 13,
  "America/Chicago": 14,
  "America/Denver": 15,
  "America/Los_Angeles": 16,
};
const dateKey = (d: number) => `2026-10-${String(d).padStart(2, "0")}`;

function dubaiSeat(overrides: Partial<SeatDescriptor> = {}): SeatDescriptor {
  return {
    seatId: "seat-dubai",
    timezone: "Asia/Dubai",
    state: "active",
    rampStage: 4,
    caps: {
      invite: { dayMax: 16, weekMax: 80, hardStopDay: 20, hardStopWeek: 90 },
      message: { dayMax: 25, hardStopDay: 30 },
      profile_view: { dayMax: 30, hardStopDay: 50 },
    },
    totalDayMax: 100,
    totalHardStopDay: 150,
    humanReserve: 8,
    activeDays: [1, 2, 3, 4, 5],
    holidays: [],
    sanity: SEAT_SANITY,
    ...overrides,
  };
}

describe("the seat day (07:00-26:00 seat-local)", () => {
  test("00:00-01:59 Dubai belongs to the day before; 02:00 starts the next", () => {
    expect(seatDayKey(utc(23, 20, 30), "Asia/Dubai")).toBe("2026-10-23"); // Sat 00:30 Dubai -> Friday
    expect(seatDayKey(utc(23, 21, 59), "Asia/Dubai")).toBe("2026-10-23"); // Sat 01:59
    expect(seatDayKey(utc(23, 22, 0), "Asia/Dubai")).toBe("2026-10-24"); // Sat 02:00
    expect(seatDayKey(utc(23, 3, 0), "Asia/Dubai")).toBe("2026-10-23"); // Fri 07:00
    expect(nextSeatDayStart(utc(23, 20, 30), "Asia/Dubai")).toBe(utc(23, 22, 0));
  });
  test("a range ending by 24:00 keeps the calendar date", () => {
    expect(seatDayKey(utc(23, 20, 30), "Asia/Dubai", { startMinute: 420, endMinute: 1380 })).toBe("2026-10-24");
  });
  test("instantFromLocal resolves a minute past 24:00 on the next date", () => {
    expect(instantFromLocal("2026-10-23", 1560, "Asia/Dubai")).toBe(utc(23, 22, 0));
    expect(instantFromLocal("2026-10-31", 1500, "America/New_York")).toBe(instantFromLocal("2026-11-01", 60, "America/New_York"));
  });
  test("a range that overlaps the next seat day is refused", () => {
    expect(() => assertSanityRange({ startMinute: 120, endMinute: 1600 })).toThrow(/sanity/);
    expect(() => assertSanityRange({ startMinute: 420, endMinute: 400 })).toThrow(/sanity/);
    expect(() => assertSanityRange(SEAT_SANITY)).not.toThrow();
  });
});

describe("a Dubai seat's window reaches 22:00 UTC on every US weekday", () => {
  for (const zone of US) {
    test(`${zone}: Mon-Fri open ${OPEN_UTC[zone]}:00, close ${CLOSE_UTC[zone]}:00 UTC; plans draw past the old 19:00 cap`, () => {
      for (const d of WEEKDAYS) {
        const ivs = intersectWindows({
          seatZone: "Asia/Dubai",
          seatLocalDate: dateKey(d),
          seatSanity: SEAT_SANITY,
          seatActiveDays: [1, 2, 3, 4, 5],
          seatHolidays: [],
          recipientZone: zone,
          campaignWindow: DEFAULT_CAMPAIGN_WINDOW,
        });
        expect(ivs).toEqual([{ openMs: utc(d, OPEN_UTC[zone]), closeMs: utc(d, CLOSE_UTC[zone]) }]);

        let latest = 0;
        for (let i = 0; i < 5; i++) {
          const plan = drawDayPlan({
            seat: dubaiSeat(),
            localDate: dateKey(d),
            planRecipientZone: zone,
            planCampaignWindow: DEFAULT_CAMPAIGN_WINDOW,
            seed: `w-${zone}-${d}-${i}`,
            drawnAt: utc(d, 0),
          });
          expect(plan.slots.length).toBeGreaterThan(0);
          for (const s of plan.slots) {
            expect(s.atMs).toBeGreaterThanOrEqual(utc(d, OPEN_UTC[zone]));
            expect(s.atMs).toBeLessThanOrEqual(utc(d, CLOSE_UTC[zone]));
            latest = Math.max(latest, s.atMs);
          }
        }
        expect(latest).toBeGreaterThan(utc(d, 19)); // the old 23:00 Dubai close
        if (CLOSE_UTC[zone] === 22) {
          // Friday included: slots land in the 00:00-02:00 Dubai tail of the seat day.
          expect(latest).toBeGreaterThan(utc(d, 20));
        }
      }
    });
  }

  test("nothing on recipient Saturday or Sunday, even with every seat day active", () => {
    for (const d of [24, 25]) {
      for (const zone of US) {
        for (const activeDays of [[1, 2, 3, 4, 5], [0, 1, 2, 3, 4, 5, 6]]) {
          const ivs = intersectWindows({
            seatZone: "Asia/Dubai",
            seatLocalDate: dateKey(d),
            seatSanity: SEAT_SANITY,
            seatActiveDays: activeDays,
            seatHolidays: [],
            recipientZone: zone,
            campaignWindow: DEFAULT_CAMPAIGN_WINDOW,
          });
          expect(ivs).toEqual([]);
          const plan = drawDayPlan({
            seat: dubaiSeat({ activeDays }),
            localDate: dateKey(d),
            planRecipientZone: zone,
            planCampaignWindow: DEFAULT_CAMPAIGN_WINDOW,
            seed: `weekend-${d}`,
            drawnAt: utc(d, 0),
          });
          expect(plan.slots).toEqual([]);
        }
      }
    }
  });
});

describe("the governor, sequencing and alerts read the tail as Friday's", () => {
  const LA = { zone: "America/Los_Angeles", tzSource: "state" as const, campaignWindow: DEFAULT_CAMPAIGN_WINDOW };

  function input(now: number, planDay: number): GovernorInput {
    const seat = dubaiSeat();
    const base = drawDayPlan({
      seat,
      localDate: dateKey(planDay),
      planRecipientZone: LA.zone,
      planCampaignWindow: DEFAULT_CAMPAIGN_WINDOW,
      seed: "gov",
      drawnAt: utc(planDay, 0),
    });
    return {
      mode: "peek",
      seat,
      actionType: "invite",
      now,
      control: { globalPaused: false, seatPaused: false, dryRun: false },
      cost: 1,
      ourActionId: "a-1",
      plan: { ...base, drawnCap: 1, slots: [{ index: 0, atMs: now - 60_000, state: "open", consumedByEventId: null }] },
      windows: { rows: [], atCap: false, asOf: now },
      totals: { rows: [], atCap: false, asOf: now },
      recipient: LA,
      health: { pendingInvites: 0, invitations: [], checkpointCooldownUntil: null, pollCooldownUntil: null },
      seatAttemptInFlight: false,
    };
  }

  test("Friday 21:30 UTC (Saturday 01:30 Dubai) is open for an LA recipient", () => {
    const d = decide(input(utc(23, 21, 30), 23));
    expect(d.reason).toBeNull();
    expect(d.verdict).toBe("allow");
  });

  test("Saturday 21:30 UTC is a US Saturday: deferred to Monday's LA open", () => {
    const d = decide(input(utc(24, 21, 30), 24));
    expect(d.verdict).toBe("defer");
    expect(d.nextEligibleAt).toBe(utc(26, 16));
  });

  test("nextOpenAfter from Friday's 22:00 UTC close walks to Monday 16:00 UTC", () => {
    expect(nextOpenAfter({ seat: dubaiSeat(), recipientZone: LA.zone, campaignWindow: DEFAULT_CAMPAIGN_WINDOW, at: utc(23, 22, 0) })).toBe(utc(26, 16));
  });

  test("sendableNow: Friday tail open, Saturday tail closed", () => {
    const args = { seat: dubaiSeat(), recipientZone: LA.zone, campaignWindow: DEFAULT_CAMPAIGN_WINDOW };
    expect(sendableNow({ ...args, atMs: utc(23, 21, 30) }).open).toBe(true);
    expect(sendableNow({ ...args, atMs: utc(24, 21, 30) }).open).toBe(false);
  });

  test("a business-day wait anchored in the tail counts from Friday, time of day kept", () => {
    // Friday 20:30 UTC = Saturday 00:30 Dubai; one business day later is
    // Monday's seat day at 24:30, i.e. Monday 20:30 UTC (13:30 PDT).
    const r = dueAt({
      anchorUtcMs: utc(23, 20, 30),
      businessDays: 1,
      seat: dubaiSeat(),
      recipientZone: LA.zone,
      campaignWindow: DEFAULT_CAMPAIGN_WINDOW,
      rng: makeRng("due"),
    });
    expect(r.at).toBe(utc(26, 20, 30));
  });

  test("a day cap hit in the tail is never 'early'", () => {
    const out = standingAlerts({
      now: utc(23, 21, 0),
      seats: [],
      dayCapHits: [{ seatId: "s", timezone: "Asia/Dubai", capHitAt: utc(23, 20, 30) }],
      stuckSendingOutbox: [],
      needsHumanRows: [],
    });
    expect(out.filter((c) => c.kind === "day_cap_early")).toEqual([]);
  });
});
