// The warm-path lookup (Luka 2026-11-12: "can you see how we can allow
// grokbot to use our linkedin engine safely to find warm connections"),
// reached only through the facade's POST /network/lookup.
//
// Two questions, both read-only on LinkedIn:
//   person:  how far is the seat from this profile, and which of the seat's
//            connections are also connected to them (one profile read, then
//            up to MUTUAL_PAGES_MAX classic search pages; none when LinkedIn
//            says there are no shared connections);
//   company: which of the seat's connections work at this company (up to
//            MUTUAL_PAGES_MAX search pages).
//
// Its own budget, never the invite path's: lookups are counted here, not as
// `profile_view` actionEvents, so they cannot eat the 30 profile reads a day
// the invites need (governor.ts). Per seat: NETWORK_DAY_MAX real lookups per
// rolling 24h (Luka: "30 per seat"), at least NETWORK_GAP_MS apart, seat-local
// NETWORK_HOURS only. Refused while the engine is paused or dry, or the seat is
// paused, halted, locked or not running (stricter than the polls, which read
// through a pause). A 429 or a checkpoint on a lookup stops that seat's lookups
// for NETWORK_BACKOFF_MS. A repeat of a lookup within NETWORK_CACHE_MS is
// answered from this table with no LinkedIn call and costs nothing.

import { v } from "convex/values";
import { makeFunctionReference } from "convex/server";
import { internalMutation, env } from "./_generated/server";
import type { ActionCtx } from "./_generated/server";
import type { Doc, Id } from "./_generated/dataModel";
import { readControl } from "./control";
import { zonedFields } from "./timezones";
import { getProfile, loadConfigFromEnv, searchPeople } from "./unipile";
import type { SearchPerson, UnipileFail, UnipileConfig } from "./unipile";

const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;

export const NETWORK_DAY_MAX = 30;
export const NETWORK_GAP_MS = 60 * 1000;
export const NETWORK_CACHE_MS = 7 * DAY;
export const NETWORK_BACKOFF_MS = DAY;
export const NETWORK_HOURS = { start: 8, end: 21 } as const; // seat-local, end exclusive
export const MUTUAL_PAGES_MAX = 3;
const PAGE_SIZE = 10;

export type LookupKind = "person" | "company";

export type Person = { name: string; headline: string; publicIdentifier: string; distance: string };

export type LookupAnswer = {
  status: "ok" | "cached" | "refused" | "failed";
  reason?: string;
  retryAfterSeconds?: number;
  leftToday?: number;
  seat: string;
  kind: LookupKind;
  target: string;
  askedAt?: number;
  name?: string;
  headline?: string;
  distance?: string;
  sharedCount?: number;
  people: Person[];
};

/** A profile URL or a bare slug, to the slug LinkedIn and Unipile key on.
 * Case is kept: a member id slug (`ACoAA...`) is case-sensitive. */
export function normalizeTarget(kind: LookupKind, raw: string): string {
  const s = raw.trim();
  if (kind === "company") return s.replace(/\s+/g, " ");
  const m = s.match(/linkedin\.com\/in\/([^/?#]+)/i);
  return decodeURIComponent((m ? m[1] : s).replace(/\/+$/, ""));
}

/** Search pages to read for `shared` mutual connections (null = unknown). */
export function pagesFor(shared: number | null): number {
  if (shared === null) return MUTUAL_PAGES_MAX;
  return Math.max(0, Math.min(MUTUAL_PAGES_MAX, Math.ceil(shared / PAGE_SIZE)));
}

/** A failure that should stop this seat's lookups for a day: LinkedIn
 * throttling (429) or a checkpoint (classified `halt_seat`). */
export function isBackoff(fail: UnipileFail): boolean {
  const e = fail.error;
  return e.disposition === "halt_seat" || e.httpStatus === 429 || e.code === "rate_limit_provider";
}

export function toPerson(item: SearchPerson): Person {
  const fromUrl = (item.profile_url ?? "").match(/linkedin\.com\/in\/([^/?#]+)/i)?.[1] ?? "";
  return {
    name: String(item.name ?? "").trim(),
    headline: String(item.headline ?? "").trim(),
    publicIdentifier: String(item.public_identifier ?? fromUrl),
    distance: String(item.network_distance ?? ""),
  };
}

type Reserve =
  | { refused: string; retryAfterSeconds?: number; leftToday?: number }
  | { cached: Doc<"networkLookups">; leftToday: number }
  | { lookupId: Id<"networkLookups">; accountId: string; leftToday: number };

/** The gate and the budget, in one transaction: refuse, answer from the
 * cache, or record a `reserved` row that counts against today's lookups. */
export const reserve = internalMutation({
  args: {
    seatId: v.string(),
    kind: v.union(v.literal("person"), v.literal("company")),
    target: v.string(),
    by: v.string(),
    now: v.number(),
  },
  handler: async (ctx, args): Promise<Reserve> => {
    const seat = await ctx.db
      .query("seats")
      .withIndex("by_seatId", (q) => q.eq("seatId", args.seatId))
      .unique();
    if (!seat) return { refused: "unknown_seat" };

    const control = await readControl(ctx, seat._id);
    if (control.globalPaused) return { refused: "engine_paused" };
    if (control.dryRun) return { refused: "engine_dry_run" };
    if (control.seatPaused || seat.paused) return { refused: "seat_paused" };
    if (seat.governState !== "active" && seat.governState !== "ramping") return { refused: `seat_${seat.governState}` };
    if (seat.isLocked) return { refused: "seat_locked" };
    if (seat.unipileStatus !== "running") return { refused: `seat_${seat.unipileStatus}` };

    const hour = zonedFields(args.now, seat.timezone).hour;
    if (hour < NETWORK_HOURS.start || hour >= NETWORK_HOURS.end) return { refused: "outside_hours" };

    const recent = await ctx.db
      .query("networkLookups")
      .withIndex("by_seat_and_requestedAt", (q) => q.eq("seat", seat._id).gte("requestedAt", args.now - DAY))
      .order("desc")
      .take(NETWORK_DAY_MAX + 1);
    const leftToday = Math.max(0, NETWORK_DAY_MAX - recent.length);

    const last = await ctx.db
      .query("networkLookups")
      .withIndex("by_seat_and_kind_and_target", (q) =>
        q.eq("seat", seat._id).eq("kind", args.kind).eq("target", args.target),
      )
      .order("desc")
      .first();
    if (last && last.status === "ok" && args.now - last.requestedAt < NETWORK_CACHE_MS) {
      return { cached: last, leftToday };
    }

    const backoff = recent.find((r) => r.backoff);
    if (backoff) {
      return {
        refused: "linkedin_backoff",
        retryAfterSeconds: Math.ceil((backoff.requestedAt + NETWORK_BACKOFF_MS - args.now) / 1000),
        leftToday,
      };
    }
    if (recent.length >= NETWORK_DAY_MAX) {
      const oldest = recent[NETWORK_DAY_MAX - 1];
      return { refused: "daily_cap", retryAfterSeconds: Math.ceil((oldest.requestedAt + DAY - args.now) / 1000), leftToday: 0 };
    }
    if (recent.length > 0 && args.now - recent[0].requestedAt < NETWORK_GAP_MS) {
      return {
        refused: "too_soon",
        retryAfterSeconds: Math.ceil((recent[0].requestedAt + NETWORK_GAP_MS - args.now) / 1000),
        leftToday,
      };
    }

    const lookupId = await ctx.db.insert("networkLookups", {
      seat: seat._id,
      kind: args.kind,
      target: args.target,
      requestedAt: args.now,
      by: args.by,
      status: "reserved",
    });
    return { lookupId, accountId: seat.unipileAccountId, leftToday: leftToday - 1 };
  },
});

const personValidator = v.object({
  name: v.string(),
  headline: v.string(),
  publicIdentifier: v.string(),
  distance: v.string(),
});

export const finish = internalMutation({
  args: {
    lookupId: v.id("networkLookups"),
    status: v.union(v.literal("ok"), v.literal("failed")),
    name: v.optional(v.string()),
    headline: v.optional(v.string()),
    distance: v.optional(v.string()),
    sharedCount: v.optional(v.number()),
    people: v.optional(v.array(personValidator)),
    error: v.optional(v.string()),
    backoff: v.optional(v.boolean()),
  },
  handler: async (ctx, args) => {
    const { lookupId, ...fields } = args;
    await ctx.db.patch("networkLookups", lookupId, fields);
    return null;
  },
});

const RESERVE_REF = makeFunctionReference<
  "mutation",
  { seatId: string; kind: LookupKind; target: string; by: string; now: number },
  Reserve
>("network:reserve");
const FINISH_REF = makeFunctionReference<
  "mutation",
  {
    lookupId: Id<"networkLookups">;
    status: "ok" | "failed";
    name?: string;
    headline?: string;
    distance?: string;
    sharedCount?: number;
    people?: Person[];
    error?: string;
    backoff?: boolean;
  },
  null
>("network:finish");

/** Milliseconds between search pages (a human clicking "next"). The
 * deployment can tune it with the undeclared optional NETWORK_PAGE_GAP_MS. */
function pageGapMs(): number {
  const vars: Readonly<Record<string, string | undefined>> = env;
  const n = Number(vars.NETWORK_PAGE_GAP_MS ?? "");
  return Number.isFinite(n) && n >= 0 && (vars.NETWORK_PAGE_GAP_MS ?? "") !== "" ? n : 3000;
}

async function searchAll(
  cfg: UnipileConfig,
  body: Record<string, unknown>,
  pages: number,
): Promise<{ ok: true; people: Person[] } | { ok: false; fail: UnipileFail }> {
  const people: Person[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < pages; page++) {
    if (page > 0) await new Promise((resolve) => setTimeout(resolve, pageGapMs()));
    const res = await searchPeople(cfg, { body, cursor });
    if (!res.ok) return { ok: false, fail: res };
    people.push(...res.data.items.map(toPerson).filter((p) => p.name));
    if (!res.data.cursor) break;
    cursor = res.data.cursor;
  }
  return { ok: true, people };
}

function fromRow(row: Doc<"networkLookups">): Partial<LookupAnswer> {
  return {
    askedAt: row.requestedAt,
    name: row.name,
    headline: row.headline,
    distance: row.distance,
    sharedCount: row.sharedCount,
    people: row.people ?? [],
  };
}

/** The whole lookup: gate, LinkedIn reads, record. Never throws on a LinkedIn
 * failure; the answer says what happened. */
export async function runLookup(
  ctx: ActionCtx,
  args: { seatId: string; kind: LookupKind; target: string; by: string; now: number },
): Promise<LookupAnswer> {
  const target = normalizeTarget(args.kind, args.target);
  const base = { seat: args.seatId, kind: args.kind, target, people: [] as Person[] };
  const r = await ctx.runMutation(RESERVE_REF, { ...args, target });
  if ("refused" in r) {
    return { ...base, status: "refused", reason: r.refused, retryAfterSeconds: r.retryAfterSeconds, leftToday: r.leftToday };
  }
  if ("cached" in r) {
    return { ...base, ...fromRow(r.cached), status: "cached", leftToday: r.leftToday, people: r.cached.people ?? [] };
  }

  const cfg = loadConfigFromEnv(r.accountId);
  const fail = async (f: UnipileFail): Promise<LookupAnswer> => {
    const backoff = isBackoff(f);
    const error = `${f.error.code}${f.error.httpStatus ? ` (${f.error.httpStatus})` : ""}`;
    await ctx.runMutation(FINISH_REF, { lookupId: r.lookupId, status: "failed", error, backoff });
    return { ...base, status: "failed", reason: backoff ? `linkedin_backoff: ${error}` : error, leftToday: r.leftToday };
  };

  if (args.kind === "person") {
    const prof = await getProfile(cfg, { identifier: target, notify: false });
    if (!prof.ok) return fail(prof);
    const p = prof.data;
    const shared = typeof p.shared_connections_count === "number" ? p.shared_connections_count : null;
    const found = await searchAll(cfg, { network_distance: [1], connections_of: [p.provider_id] }, pagesFor(shared));
    if (!found.ok) return fail(found.fail);
    const answer = {
      name: `${p.first_name ?? ""} ${p.last_name ?? ""}`.trim(),
      headline: String(p.headline ?? ""),
      distance: String(p.network_distance ?? ""),
      ...(shared !== null ? { sharedCount: shared } : {}),
      people: found.people,
    };
    await ctx.runMutation(FINISH_REF, { lookupId: r.lookupId, status: "ok", ...answer });
    return { ...base, ...answer, status: "ok", askedAt: args.now, leftToday: r.leftToday };
  }

  const found = await searchAll(cfg, { network_distance: [1], advanced_keywords: { company: target } }, MUTUAL_PAGES_MAX);
  if (!found.ok) return fail(found.fail);
  await ctx.runMutation(FINISH_REF, { lookupId: r.lookupId, status: "ok", people: found.people });
  return { ...base, status: "ok", askedAt: args.now, leftToday: r.leftToday, people: found.people };
}
