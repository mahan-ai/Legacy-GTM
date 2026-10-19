/**
 * The state-to-IANA timezone lookup, mirrored from `tools/linkedin/timezones.py`
 * (the source of truth — `tools/CLAUDE.md`: Python first, TypeScript mirrors),
 * plus every piece of window math the governor and pacing modules need to
 * answer "may this seat write to this recipient right now?" (PRD §2.3, §7.5).
 *
 * Imports NOTHING — not `_generated`, not `ctx`, no `Date.now()`, no `env`.
 * Every instant this module reasons about arrives as an argument in
 * milliseconds; that is what lets a simulated week be a loop instead of a
 * timer (governor.ts / pacing.ts follow the same rule).
 *
 * **Prior art.** The pacing design here was read against two MIT-licensed
 * open-source LinkedIn automation projects: openclaw-unipile and YALC.
 * Four things from YALC were read and deliberately NOT ported:
 *   - its UTC-only `isToday` check (wrong the moment a seat isn't in UTC);
 *   - its fail-open blocklist (a failed read must never be treated as "clear");
 *   - its constant pace delay (no randomisation, an obvious automation signal);
 *   - its catch-block revert-on-timeout (a timed-out write may still have
 *     landed; reverting state on a timeout double-books the action).
 */

// ---------------------------------------------------------------------------
// A. The mirror of tools/linkedin/timezones.py
// ---------------------------------------------------------------------------

export const DEFAULT_ZONE = "America/Los_Angeles";

// Mirror block — one entry per line, `  XX: "Zone",`, parsed by
// `tools/linkedin/test_timezones.py` against STATE_TO_IANA in timezones.py.
// Do not add trailing comments on these lines; the mirror-test regex expects
// nothing after the optional trailing comma.
export const STATE_TO_IANA: Readonly<Record<string, string>> = {
  AL: "America/Chicago",
  AK: "America/Adak",
  AZ: "America/Phoenix",
  AR: "America/Chicago",
  CA: "America/Los_Angeles",
  CO: "America/Denver",
  CT: "America/New_York",
  DE: "America/New_York",
  DC: "America/New_York",
  FL: "America/Chicago",
  GA: "America/New_York",
  HI: "Pacific/Honolulu",
  ID: "America/Los_Angeles",
  IL: "America/Chicago",
  IN: "America/Chicago",
  IA: "America/Chicago",
  KS: "America/Denver",
  KY: "America/Chicago",
  LA: "America/Chicago",
  ME: "America/New_York",
  MD: "America/New_York",
  MA: "America/New_York",
  MI: "America/Chicago",
  MN: "America/Chicago",
  MS: "America/Chicago",
  MO: "America/Chicago",
  MT: "America/Denver",
  NE: "America/Denver",
  NV: "America/Los_Angeles",
  NH: "America/New_York",
  NJ: "America/New_York",
  NM: "America/Denver",
  NY: "America/New_York",
  NC: "America/New_York",
  ND: "America/Denver",
  OH: "America/New_York",
  OK: "America/Chicago",
  OR: "America/Los_Angeles",
  PA: "America/New_York",
  RI: "America/New_York",
  SC: "America/New_York",
  SD: "America/Denver",
  TN: "America/Chicago",
  TX: "America/Denver",
  UT: "America/Denver",
  VT: "America/New_York",
  VA: "America/New_York",
  WA: "America/Los_Angeles",
  WV: "America/New_York",
  WI: "America/Chicago",
  WY: "America/Denver",
};

// The fifteen states that span two real zones, each pinned to its
// westernmost — see timezones.py's module docstring for why.
export const SPLIT_STATES: readonly string[] = [
  "AK", "AZ", "FL", "ID", "IN", "KS", "KY", "MI", "NE", "NV",
  "ND", "OR", "SD", "TN", "TX",
];

const NAME_TO_CODE: Readonly<Record<string, string>> = {
  "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
  "california": "CA", "colorado": "CO", "connecticut": "CT",
  "delaware": "DE", "district of columbia": "DC", "florida": "FL",
  "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
  "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY",
  "louisiana": "LA", "maine": "ME", "maryland": "MD",
  "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
  "mississippi": "MS", "missouri": "MO", "montana": "MT",
  "nebraska": "NE", "nevada": "NV", "new hampshire": "NH",
  "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
  "north carolina": "NC", "north dakota": "ND", "ohio": "OH",
  "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
  "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
  "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
  "virginia": "VA", "washington": "WA", "west virginia": "WV",
  "wisconsin": "WI", "wyoming": "WY",
};

const VALID_US_COUNTRIES: ReadonlySet<string> = new Set([
  "US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA",
]);

export class TimezoneRefused extends Error {}

/** Accepts a two-letter USPS code or a full state name, any case, with
 * surrounding whitespace. Returns the uppercase code, or null for blank or
 * unrecognised input. Never throws. */
export function normalizeState(raw: string | null | undefined): string | null {
  if (raw == null) return null;
  const trimmed = raw.trim();
  if (trimmed === "") return null;
  const upper = trimmed.toUpperCase();
  if (upper.length === 2 && Object.prototype.hasOwnProperty.call(STATE_TO_IANA, upper)) {
    return upper;
  }
  const byName = NAME_TO_CODE[trimmed.toLowerCase()];
  return byName ?? null;
}

/** Returns { zone, source } with source 'state' or 'default'. Throws
 * TimezoneRefused for a country that is not US/USA/'United States'/'United
 * States of America' (case-insensitive, whitespace-stripped) or blank/null
 * — see timezones.py's module docstring for why this is a pre-flight
 * refusal rather than a silent default. A missing or unmappable state with
 * a US country returns { zone: DEFAULT_ZONE, source: 'default' }. */
export function zoneForState(
  state: string | null | undefined,
  country: string | null | undefined = "US",
): { zone: string; source: "state" | "default" } {
  const normalizedCountry = (country ?? "").trim().toUpperCase();
  if (!VALID_US_COUNTRIES.has(normalizedCountry)) {
    throw new TimezoneRefused(`unsupported or missing country: ${JSON.stringify(country ?? "")}`);
  }
  const code = normalizeState(state);
  if (code === null) {
    return { zone: DEFAULT_ZONE, source: "default" };
  }
  return { zone: STATE_TO_IANA[code], source: "state" };
}

// ---------------------------------------------------------------------------
// B. Shared window types and constants — declared here because this is the
// lowest module. pacing.ts re-exports these; governor.ts imports them from
// pacing.ts.
// ---------------------------------------------------------------------------

/** Recipient-local minutes-of-day window. days: 0=Sun..6=Sat. */
export type CampaignWindow = {
  startMinute: number;
  endMinute: number;
  days: readonly number[];
};

export type SanityRange = { startMinute: number; endMinute: number };

export type Interval = { openMs: number; closeMs: number };

// Blank means 09:00-17:00 Mon-Fri (decisions.md 2026-09-17 19:40).
export const DEFAULT_CAMPAIGN_WINDOW: CampaignWindow = {
  startMinute: 540,
  endMinute: 1020,
  days: [1, 2, 3, 4, 5],
};

// 07:00 seat-local to 02:00 the next seat-local morning (Luka 2026-10-19:
// "keep dubai but expand the window, later in dubai time"). Was 07:00-23:00
// (decisions.md 2026-09-17 19:40; PRD §2.3, §7.5), which capped a Dubai seat
// at 19:00 UTC. 1560 = 26:00: an endMinute past 1440 runs past seat-local
// midnight and still belongs to the SAME seat day (one plan, one weekday
// check, one holiday check) — 00:00-02:00 Dubai on a Saturday is Friday's
// seat day, Friday's US afternoon. `seatDayKey` below is the one place that
// maps an instant to its seat day.
export const SEAT_SANITY: SanityRange = { startMinute: 420, endMinute: 1560 };

/** A sanity range is a start in [0, 1440) and an end after it, at most one
 * day later, and never running into the NEXT seat day's start (end - 1440 <=
 * start), so two seat days can never overlap. */
export function assertSanityRange(r: SanityRange): void {
  const ok =
    Number.isInteger(r.startMinute) && Number.isInteger(r.endMinute) &&
    r.startMinute >= 0 && r.startMinute < 1440 &&
    r.endMinute > r.startMinute && r.endMinute - 1440 <= r.startMinute;
  if (!ok) throw new RangeError(`bad seat sanity range: ${JSON.stringify(r)}`);
}

/** Seat-local minute of day at which one seat day hands over to the next:
 * midnight for a range ending by 24:00, else the range's end on the next
 * calendar day (02:00 for 07:00-26:00). */
export function seatDayRolloverMinute(sanity: SanityRange): number {
  return Math.max(0, sanity.endMinute - 1440);
}

export function applyWindowDefaults(
  w: Partial<CampaignWindow> | null | undefined,
): CampaignWindow {
  if (!w) return DEFAULT_CAMPAIGN_WINDOW;
  return {
    startMinute: w.startMinute ?? DEFAULT_CAMPAIGN_WINDOW.startMinute,
    endMinute: w.endMinute ?? DEFAULT_CAMPAIGN_WINDOW.endMinute,
    days: w.days ?? DEFAULT_CAMPAIGN_WINDOW.days,
  };
}

// ---------------------------------------------------------------------------
// C. Clock helpers — all Intl-based, no fixed offsets anywhere.
// ---------------------------------------------------------------------------

const WEEKDAY_INDEX: Readonly<Record<string, number>> = {
  Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6,
};

function pad2(n: number): string {
  return n < 10 ? `0${n}` : `${n}`;
}

function pad4(n: number): string {
  return n.toString().padStart(4, "0");
}

/** Throws unless `zone` contains "/" AND Intl.DateTimeFormat accepts it.
 * "UTC+2" throws (no "/"); "Europe/Paris" does not; bare "UTC", "GMT",
 * "EST5EDT" also throw (none contain "/"). */
export function assertIanaZone(zone: string): void {
  if (typeof zone !== "string" || !zone.includes("/")) {
    throw new RangeError(`not an IANA zone name: ${zone}`);
  }
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: zone });
  } catch {
    throw new RangeError(`not an IANA zone name: ${zone}`);
  }
}

export type ZonedFields = {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
  second: number;
  weekday: number; // 0=Sun
};

const FIELDS_FORMATTER_CACHE = new Map<string, Intl.DateTimeFormat>();

function fieldsFormatter(zone: string): Intl.DateTimeFormat {
  let fmt = FIELDS_FORMATTER_CACHE.get(zone);
  if (!fmt) {
    fmt = new Intl.DateTimeFormat("en-US", {
      timeZone: zone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
      weekday: "short",
    });
    FIELDS_FORMATTER_CACHE.set(zone, fmt);
  }
  return fmt;
}

export function zonedFields(atMs: number, zone: string): ZonedFields {
  const parts = fieldsFormatter(zone).formatToParts(new Date(atMs));
  const map: Record<string, string> = {};
  for (const p of parts) map[p.type] = p.value;
  return {
    year: Number(map.year),
    month: Number(map.month),
    day: Number(map.day),
    hour: Number(map.hour),
    minute: Number(map.minute),
    second: Number(map.second),
    weekday: WEEKDAY_INDEX[map.weekday],
  };
}

export function localDateKey(atMs: number, zone: string): string {
  const f = zonedFields(atMs, zone);
  return `${pad4(f.year)}-${pad2(f.month)}-${pad2(f.day)}`;
}

/** The zone's UTC offset (minutes, east-positive) at that instant, computed
 * by comparing the zone's local wall-clock fields (read via Intl, treated
 * numerically as if they were UTC) against the real UTC instant — never a
 * fixed lookup table. */
export function offsetMinutes(atMs: number, zone: string): number {
  const f = zonedFields(atMs, zone);
  const asIfUtc = Date.UTC(f.year, f.month - 1, f.day, f.hour, f.minute, f.second);
  return Math.round((asIfUtc - atMs) / 60000);
}

function dateKeyParts(dateKey: string): [number, number, number] {
  const [y, m, d] = dateKey.split("-").map(Number);
  return [y, m, d];
}

/**
 * Resolves a wall-clock time in `zone` to an epoch ms by the standard
 * two-pass offset fixpoint: sample the offset at the naive (fields-as-UTC)
 * instant, re-derive a candidate instant, then sample the offset again at
 * that candidate.
 *
 * - If both passes agree, the wall time is unambiguous — done.
 * - If they disagree and BOTH candidates round-trip back to the requested
 *   wall time, this is a fall-back OVERLAP: return the earlier (first) of
 *   the two instants.
 * - If they disagree and NEITHER round-trips, this is a spring-forward GAP
 *   (the wall time never occurred): binary-search the exact transition
 *   instant between the two candidates and return it — the first valid
 *   instant at or after the requested wall time.
 */
export function instantFromLocal(dateKey: string, minuteOfDay: number, zone: string): number {
  assertIanaZone(zone);
  // A minute past 24:00 (a seat sanity end like 26:00) is that wall time on
  // the next calendar date, resolved there so the DST round-trip checks
  // below compare against the real date.
  if (minuteOfDay >= 1440 || minuteOfDay < 0) {
    const days = Math.floor(minuteOfDay / 1440);
    return instantFromLocal(addDaysToDateKey(dateKey, days), minuteOfDay - days * 1440, zone);
  }
  const [y, mo, d] = dateKeyParts(dateKey);
  const hour = Math.floor(minuteOfDay / 60);
  const minute = minuteOfDay % 60;
  const naiveUtcMs = Date.UTC(y, mo - 1, d, hour, minute, 0);

  const offsetA = offsetMinutes(naiveUtcMs, zone);
  const guessA = naiveUtcMs - offsetA * 60000;
  const offsetB = offsetMinutes(guessA, zone);
  const guessB = naiveUtcMs - offsetB * 60000;

  if (offsetA === offsetB) {
    // Stable region: both passes agree, so guessB is the unambiguous instant.
    return guessB;
  }

  const matchesRequested = (ms: number): boolean => {
    const f = zonedFields(ms, zone);
    return (
      f.year === y &&
      f.month === mo &&
      f.day === d &&
      f.hour * 60 + f.minute === minuteOfDay
    );
  };

  const roundTripsA = matchesRequested(guessA);
  const roundTripsB = matchesRequested(guessB);

  if (roundTripsA && roundTripsB) {
    // Fall-back overlap: both candidates are genuinely valid. Earlier wins.
    return Math.min(guessA, guessB);
  }
  if (roundTripsB) return guessB;
  if (roundTripsA) return guessA;

  // Spring-forward gap: binary-search the transition instant between the
  // two candidates, to the nearest second, and return it.
  let lowMs = Math.min(guessA, guessB);
  let highMs = Math.max(guessA, guessB);
  const targetOffset = offsetMinutes(highMs, zone);
  while (highMs - lowMs > 1000) {
    const mid = lowMs + Math.floor((highMs - lowMs) / 2);
    if (offsetMinutes(mid, zone) === targetOffset) {
      highMs = mid;
    } else {
      lowMs = mid;
    }
  }
  return highMs;
}

export function addDaysToDateKey(dateKey: string, days: number): string {
  const [y, m, d] = dateKeyParts(dateKey);
  const utcMs = Date.UTC(y, m - 1, d) + days * 86400000;
  const dt = new Date(utcMs);
  return `${pad4(dt.getUTCFullYear())}-${pad2(dt.getUTCMonth() + 1)}-${pad2(dt.getUTCDate())}`;
}

/** The seat day an instant belongs to: its seat-local date, or the day
 * before when the local time is before the rollover (00:00-02:00 under
 * 07:00-26:00). Every "today's plan / today's window" lookup keys off this,
 * never off a bare `localDateKey(now, seat.timezone)`. With a range ending by
 * 24:00 it equals `localDateKey`. */
export function seatDayKey(atMs: number, zone: string, sanity: SanityRange = SEAT_SANITY): string {
  const key = localDateKey(atMs, zone);
  const rollover = seatDayRolloverMinute(sanity);
  if (rollover === 0) return key;
  const f = zonedFields(atMs, zone);
  return f.hour * 60 + f.minute < rollover ? addDaysToDateKey(key, -1) : key;
}

/** The first instant of the seat day after the one `atMs` belongs to. */
export function nextSeatDayStart(atMs: number, zone: string, sanity: SanityRange = SEAT_SANITY): number {
  return instantFromLocal(addDaysToDateKey(seatDayKey(atMs, zone, sanity), 1), seatDayRolloverMinute(sanity), zone);
}

export function weekdayOfDateKey(dateKey: string, zone: string): number {
  // Resolve at local noon to stay well clear of any DST transition that
  // might touch midnight in this zone.
  const atMs = instantFromLocal(dateKey, 12 * 60, zone);
  return zonedFields(atMs, zone).weekday;
}

// ---------------------------------------------------------------------------
// D. The intersection — the heart of this unit.
// ---------------------------------------------------------------------------

export function intersectWindows(input: {
  seatZone: string;
  seatLocalDate: string;
  seatSanity: SanityRange;
  seatActiveDays: readonly number[];
  seatHolidays: readonly string[];
  recipientZone: string;
  campaignWindow: CampaignWindow;
}): Interval[] {
  const {
    seatZone, seatLocalDate, seatSanity, seatActiveDays, seatHolidays,
    recipientZone, campaignWindow,
  } = input;

  assertIanaZone(seatZone);
  assertIanaZone(recipientZone);

  assertSanityRange(seatSanity);
  if (seatHolidays.includes(seatLocalDate)) return [];

  const seatWeekday = weekdayOfDateKey(seatLocalDate, seatZone);
  if (!seatActiveDays.includes(seatWeekday)) return [];

  const seatOpenMs = instantFromLocal(seatLocalDate, seatSanity.startMinute, seatZone);
  const seatCloseMs = instantFromLocal(seatLocalDate, seatSanity.endMinute, seatZone);

  // The three-date sweep is what makes a recipient window that crosses the
  // seat's midnight work (Eastern 09:00-17:00 is 17:00-01:00 in Dubai). The
  // seat range itself may also run past midnight (07:00-26:00): recipient
  // date D+1 then still only matters where it overlaps that range. Each
  // recipient date is checked against ITS OWN weekday, so a Saturday-morning
  // Dubai minute only ever serves a US Friday.
  const candidateDates = [
    addDaysToDateKey(seatLocalDate, -1),
    seatLocalDate,
    addDaysToDateKey(seatLocalDate, 1),
  ];

  const pieces: Interval[] = [];
  for (const rd of candidateDates) {
    const rWeekday = weekdayOfDateKey(rd, recipientZone);
    if (!campaignWindow.days.includes(rWeekday)) continue;

    const rOpenMs = instantFromLocal(rd, campaignWindow.startMinute, recipientZone);
    const rCloseMs = instantFromLocal(rd, campaignWindow.endMinute, recipientZone);

    const openMs = Math.max(rOpenMs, seatOpenMs);
    const closeMs = Math.min(rCloseMs, seatCloseMs);
    // NEVER widen either side to avoid an empty result: an empty piece here
    // is simply dropped, not stretched (F5).
    if (openMs < closeMs) {
      pieces.push({ openMs, closeMs });
    }
  }

  pieces.sort((a, b) => a.openMs - b.openMs);

  const merged: Interval[] = [];
  for (const piece of pieces) {
    const last = merged[merged.length - 1];
    if (last && piece.openMs <= last.closeMs) {
      last.closeMs = Math.max(last.closeMs, piece.closeMs);
    } else {
      merged.push({ ...piece });
    }
  }
  return merged;
}

export function usableHours(intervals: readonly Interval[]): number {
  return intervals.reduce((sum, i) => sum + (i.closeMs - i.openMs) / 3600000, 0);
}

export function isOpenAt(atMs: number, intervals: readonly Interval[]): boolean {
  return intervals.some((i) => atMs >= i.openMs && atMs < i.closeMs);
}

// ---------------------------------------------------------------------------
// E. The feasibility check — a pure function over the same lookup (PRD §7.5).
// ---------------------------------------------------------------------------

export type Cohort =
  | "Eastern"
  | "Central"
  | "Mountain"
  | "Pacific"
  | "Arizona"
  | "Alaska"
  | "Hawaii"
  | "Other";

const ZONE_TO_COHORT: Readonly<Record<string, Cohort>> = {
  "America/New_York": "Eastern",
  "America/Chicago": "Central",
  "America/Denver": "Mountain",
  "America/Los_Angeles": "Pacific",
  "America/Phoenix": "Arizona",
  "America/Adak": "Alaska",
  "Pacific/Honolulu": "Hawaii",
};

function cohortForZone(zone: string): Cohort {
  return ZONE_TO_COHORT[zone] ?? "Other";
}

export type FeasibilityRow = {
  state: string;
  zone: string;
  tzSource: "state" | "default";
  cohort: Cohort;
  usableHoursDst: number;
  usableHoursStandard: number;
  heldByDefault: boolean;
};

export type FeasibilityReport = {
  rows: FeasibilityRow[];
  zeroHour: FeasibilityRow[];
  refused: { state: string; reason: string }[];
};

function usableHoursOn(
  dateKey: string,
  zone: string,
  seatZone: string,
  seatSanity: SanityRange,
  seatActiveDays: readonly number[],
  seatHolidays: readonly string[],
  campaignWindow: CampaignWindow,
): number {
  const intervals = intersectWindows({
    seatZone,
    seatLocalDate: dateKey,
    seatSanity,
    seatActiveDays,
    seatHolidays,
    recipientZone: zone,
    campaignWindow,
  });
  return usableHours(intervals);
}

export function feasibility(input: {
  states: readonly string[];
  country?: string | null;
  seatZone: string;
  seatSanity?: SanityRange;
  seatActiveDays: readonly number[];
  seatHolidays?: readonly string[];
  campaignWindow?: Partial<CampaignWindow> | null;
  dstDate: string;
  standardDate: string;
}): FeasibilityReport {
  const seatSanity = input.seatSanity ?? SEAT_SANITY;
  const seatHolidays = input.seatHolidays ?? [];
  const campaignWindow = applyWindowDefaults(input.campaignWindow);
  const country = input.country ?? "US";

  const rows: FeasibilityRow[] = [];
  const zeroHour: FeasibilityRow[] = [];
  const refused: { state: string; reason: string }[] = [];

  for (const rawState of input.states) {
    let zone: string;
    let source: "state" | "default";
    try {
      const resolved = zoneForState(rawState, country);
      zone = resolved.zone;
      source = resolved.source;
    } catch (e) {
      refused.push({ state: rawState, reason: e instanceof Error ? e.message : String(e) });
      continue;
    }

    const usableHoursDst = usableHoursOn(
      input.dstDate, zone, input.seatZone, seatSanity, input.seatActiveDays,
      seatHolidays, campaignWindow,
    );
    const usableHoursStandard = usableHoursOn(
      input.standardDate, zone, input.seatZone, seatSanity, input.seatActiveDays,
      seatHolidays, campaignWindow,
    );

    const row: FeasibilityRow = {
      state: rawState,
      zone,
      tzSource: source,
      cohort: cohortForZone(zone),
      usableHoursDst,
      usableHoursStandard,
      heldByDefault: usableHoursDst === 0 || usableHoursStandard === 0,
    };
    rows.push(row);
    if (row.heldByDefault) zeroHour.push(row);
  }

  return { rows, zeroHour, refused };
}
