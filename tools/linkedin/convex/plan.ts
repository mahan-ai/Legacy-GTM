// plan.ts (WPU4 unit U3) — the day-plan draw, one runAt per slot, and the
// re-draw revision. Replaces WPU2's no-op stub. Ground truth: PRD §3.4's
// "Draw the day plan" row (line 1175), §3.6's cron table (line 1269), §5.4;
// note 08 §9.2 (the worked drawDay/drawAllSeats sketch this file follows,
// reconciled below against the landed schema/pacing contracts, which differ
// from that sketch in real ways — see the notes at each divergence);
// _generated/ai/guidelines.md.
//
// WHAT THIS FILE OWNS: `drawDay` (insert-if-absent per seat-local date),
// `drawAllSeats` (the 30-minute safety cron target, plus the stale-slot
// sweep PRD §3.6 gives that same cron row), and `redrawDay` (cancel the
// current revision's open slots, supersede it, draw revision+1). It NEVER
// sends and NEVER decides pacing — `pacing.drawDayPlan` (governor/pacing's
// own file) is the only thing that picks slot times; this file only feeds
// it seat/campaign/recipient inputs read from the database and persists
// what comes back.
//
// THE DAY PLAN IS A PACING SKELETON, NOT THE PER-ROW AUTHORITY. It answers
// exactly one question: "when may this seat write at all today". Every
// recipient-specific window decision — is THIS row's own recipient
// currently inside its campaign window, intersected with the seat's sanity
// range — is made at the tick, against that row's own `recipientTimezone`
// (review F5), never against the plan's reference window. A slot that
// fires when no row happens to be sendable simply expires and is reported
// as held; it is never treated as a plan failure.
//
// INSERT-IF-ABSENT, NOT COMPARE-AND-SET (PRD §3.4 line 1175, note 08 §1
// closing note, §5.4, §9.2). `drawDayForSeat` below queries the
// `by_seat_and_localDate_and_revision` index for `(seatId, localDate)`
// ordered by revision descending and returns the top row. If that row
// exists and is not superseded, the plan is already there and the function
// returns `null` — no version field, no conditional write. True
// serializability over what is, from the query's point of view, an empty
// index range is what makes two concurrent draws for the same seat-day
// resolve to exactly one inserted plan; WPU11's own dev-deployment
// concurrency check is the proof for the sibling seat-lane claim, and note
// 08 §1's closing note names the day-plan draw as the other place this
// exact guarantee is relied on. Do not "fix" a perceived race here with a
// version check or a second read — there is no race to fix.
//
// WHY THE WORKED SKETCH IN NOTE 08 §9.2 IS NOT WHAT THIS FILE DOES,
// FIELD BY FIELD. That sketch pre-dates the landed `pacing.ts` (WPU1-U3)
// and `schema.ts` (WPU2) contracts and was written against an assumed
// shape; this file is reconciled against what actually landed:
//   - `dayPlans` is queried by `by_seat_and_localDate_and_revision`, not a
//     `by_seat_date` index that does not exist, and a re-draw is a NEW
//     document at `revision + 1`, never `ctx.db.patch` onto the old one
//     (schema.ts's own comment: "a re-draw supersedes, never edits").
//   - The drawn cap, the jittered window and the slot list are never
//     computed inline in this file with `Math.random()` — they come back,
//     fully formed and seeded, from `pacing.drawDayPlan`, which this file
//     calls exactly once per draw and never second-guesses.
//   - `dayPlans.windowOpen`/`windowClose` are the schema's own stringified
//     UTC instants (`v.string()`), not the two loose fields the sketch
//     used, and `windowBasis`/`randomSeed` are landed fields the sketch
//     never had at all.
//   - `crons.ts` already runs `poll unipile` every 30 minutes (not the
//     sketch's 4 hours) and `sweep expired`/`daily report` as
//     `crons.cron` strings (not `crons.daily`) — this file does not touch
//     `crons.ts` (out of scope) but callers should read the real file, not
//     the sketch, for the cron cadence.
//
// FORWARD REFERENCE — `tick.ts` (WPU4 sibling unit, may not exist yet in
// `_generated/api.d.ts` while this unit is written in parallel with it).
// `TICK_RUN_SLOT` below is a `makeFunctionReference` by name string,
// exactly the pattern `events.ts`'s `PROCESS_REF`, `http.ts`'s
// `RECEIVE_REF` and the WPU11a dev-tooling module's own self-references
// already use for the identical reason: the wire name `tick:runSlot` is
// fixed by the package spec regardless of which unit's file lands first,
// so this typechecks today and needs no edit once `_generated/`
// regenerates.
//
// `sequence.ts` OWNS `seatDescriptorFromDoc` (this unit's own spec calls
// for `sequence.seatDescriptorFromDoc(seatDoc)`, and that sibling WPU4 unit
// file now exists in this working tree) — this file imports it directly
// rather than mapping `Doc<"seats"> -> SeatDescriptor` a second time.
// `sequence.ts`'s own version is also where `TOTAL_DAY_MAX`/
// `TOTAL_HARD_STOP_DAY` (PRD §2.3's "total actions per day, all types: 100,
// hard stop 150" row — not a field on the `seats` table, so it lives as a
// constant on whichever file owns the adapter) are defined; this file
// imports those too rather than re-declaring them.

import { v } from "convex/values";
import { internalMutation } from "./_generated/server";
import type { MutationCtx } from "./_generated/server";
import { makeFunctionReference } from "convex/server";
import type { Id, Doc } from "./_generated/dataModel";
import { drawDayPlan, DAY_MS, DEFAULT_CAMPAIGN_WINDOW } from "./pacing";
import type { CampaignWindow } from "./pacing";
import { DEFAULT_ZONE, localDateKey } from "./timezones";
import { TERMINAL_ENROLLMENT_OUTCOMES } from "./seats";
import { seatDescriptorFromDoc } from "./sequence";

// ---------------------------------------------------------------------------
// Constants this unit owns.
// ---------------------------------------------------------------------------

// Mirrors control.ts's own SEAT_SCAN_CAP (100) and comment style: a
// bounded page over the seats table, small enough (two to five documents
// today per schema.ts's own header) to stay far under any transaction
// limit while leaving headroom to grow.
export const SEAT_SCAN_CAP = 100;

// The campaigns table has only by_campaignId (schema.ts) — no by_seatId
// index exists to scan this seat's live campaigns directly. A bounded
// .take() over the whole table is the documented exception (this unit's
// own spec): campaigns is a config table (the Campaigns tab mirror,
// "about 35 rows" per that spec), not a table that grows with traffic, so
// scanning all of it and filtering in JS costs one bounded read rather
// than an unbounded scan.
export const CAMPAIGN_SCAN_CAP = 200;

// How many of a seat's own non-terminal enrollments (by_seat_and_nextDueAt)
// to sample when computing the modal recipient timezone for the day's
// reference window. Bounded, never .collect() — a seat's queue can run
// into the thousands over the life of a campaign.
export const ENROLLMENT_ZONE_SAMPLE = 500;

// An open slot whose intended time is more than this far in the past is
// stale: its window has closed one way or another (seat paused mid-day,
// the deployment was down, a bug), and re-running it now would write
// outside whatever business-hours reasoning justified the slot in the
// first place. Expired with govern:outside_business_hours, never sent.
export const SLOT_STALE_MS = 15 * 60 * 1000;

// A day plan's own slot list is bounded by its drawnCap (at most the
// seat's invite dayMax, PRD §2.3's numbers table maxes out at 16), so any
// bound well above that is generous headroom, never a real ceiling in
// practice — mirrors the same "bounded, not unbounded" posture as every
// other read in this file.
const PLAN_SLOT_SCAN_CAP = 200;

// Replaced by `internal.tick.runSlot` the moment `_generated/` regenerates
// against the landed WPU4 sibling file; the wire name is fixed by the
// package spec today. Return type `null`, matching every other
// fire-and-forget scheduled-mutation reference in this codebase — this
// file only schedules the call and patches the returned job id back onto
// the slot; it never reads what runSlot returns.
const TICK_RUN_SLOT = makeFunctionReference<"mutation", { slotId: Id<"slots"> }, null>("tick:runSlot");

// ---------------------------------------------------------------------------
// Small parsing/aggregation helpers, local to this file.
// ---------------------------------------------------------------------------

/** "HH:MM" (campaigns.sendWindow's own stored shape) to minutes-of-day. */
function parseHHMM(hhmm: string): number {
  const match = /^(\d{2}):(\d{2})$/.exec(hhmm);
  if (!match) {
    throw new Error(`parseHHMM: expected "HH:MM", got ${JSON.stringify(hhmm)}`);
  }
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours > 23 || minutes > 59) {
    throw new Error(`parseHHMM: out of range, got ${JSON.stringify(hhmm)}`);
  }
  return hours * 60 + minutes;
}

/**
 * The widest window across this seat's LIVE campaigns: the min startMinute,
 * the max endMinute, the union of every campaign's days. `basis` is the
 * campaign-side half of `dayPlans.windowBasis` — the literal campaignId
 * when exactly one live campaign contributed, `union:N` for more than one,
 * `default` for none.
 */
function widestLiveCampaignWindow(
  campaignDocs: readonly Doc<"campaigns">[],
  seatId: Id<"seats">,
): { window: CampaignWindow; basis: string } {
  const live = campaignDocs.filter((c) => c.live === true && c.seatId === seatId);
  if (live.length === 0) {
    return { window: DEFAULT_CAMPAIGN_WINDOW, basis: "default" };
  }
  let startMinute = Infinity;
  let endMinute = -Infinity;
  const days = new Set<number>();
  for (const c of live) {
    const start = parseHHMM(c.sendWindow.startLocal);
    const end = parseHHMM(c.sendWindow.endLocal);
    if (start < startMinute) startMinute = start;
    if (end > endMinute) endMinute = end;
    for (const d of c.sendWindow.days) days.add(d);
  }
  const window: CampaignWindow = { startMinute, endMinute, days: Array.from(days).sort((a, b) => a - b) };
  const basis = live.length === 1 ? live[0].campaignId : `union:${live.length}`;
  return { window, basis };
}

/**
 * The modal recipientTimezone across a sample of rows, or `null` when the
 * sample is empty. Ties break on the lexicographically smallest zone name
 * — the spec names no tie-break rule, and a replay must still be
 * deterministic, so this is picked once and fixed rather than left to
 * object/Map iteration order.
 */
function modalRecipientZone(rows: readonly { recipientTimezone: string }[]): string | null {
  if (rows.length === 0) return null;
  const counts = new Map<string, number>();
  for (const r of rows) counts.set(r.recipientTimezone, (counts.get(r.recipientTimezone) ?? 0) + 1);
  let best: string | null = null;
  let bestCount = -1;
  for (const zone of Array.from(counts.keys()).sort()) {
    const count = counts.get(zone) ?? 0;
    if (count > bestCount) {
      best = zone;
      bestCount = count;
    }
  }
  return best;
}

/**
 * Cancels a slot's scheduled job only if it is still pending. Mirrors
 * control.ts's own `cancelOpenSlotsForSeat` defensive read-before-cancel
 * (note 08 §2.6: "Cancelling a completed function throws") — a job that
 * already ran (or was already canceled) must never make this mutation
 * throw and roll back everything else it did.
 */
async function cancelScheduledIfPending(
  ctx: MutationCtx,
  jobId: Id<"_scheduled_functions"> | undefined,
): Promise<void> {
  if (jobId === undefined) return;
  const job = await ctx.db.system.get("_scheduled_functions", jobId);
  if (job && job.state.kind === "pending") {
    await ctx.scheduler.cancel(jobId);
  }
}

// ---------------------------------------------------------------------------
// drawDayForSeat — the shared core every exported verb below funnels
// through. Takes an already-loaded seat DOCUMENT (drawAllSeats has one
// from its own scan; drawDay/redrawDay load it themselves) so drawAllSeats
// never has to `ctx.runMutation` into this same file for each seat
// (guidelines.md: pull shared logic into a plain helper instead).
// ---------------------------------------------------------------------------

async function drawDayForSeat(
  ctx: MutationCtx,
  seatDoc: Doc<"seats">,
  localDate: string,
  now: number,
): Promise<Id<"dayPlans"> | null> {
  // (2) INSERT-IF-ABSENT — see the file header for why this needs no
  // compare-and-set. `latest` also tells a re-draw what revision to use
  // next: absent means this is the first draw of the day (revision 0);
  // present-and-superseded means a caller (redrawDay) already retired the
  // current revision and this draw is the replacement.
  const latest = await ctx.db
    .query("dayPlans")
    .withIndex("by_seat_and_localDate_and_revision", (q) =>
      q.eq("seatId", seatDoc._id).eq("localDate", localDate),
    )
    .order("desc")
    .first();

  if (latest && !latest.superseded) {
    return null; // already drawn for this seat-local day; nothing to do
  }
  const revision = latest ? latest.revision + 1 : 0;

  // (3) Eligibility. A seat mid-connect, halted, retired, operator-paused
  // or Unipile-locked draws no plan at all — there is nothing for it to
  // write today regardless of what the campaign/recipient inputs below
  // would say.
  if (
    seatDoc.governState === "provisioning" ||
    seatDoc.governState === "halted" ||
    seatDoc.governState === "retired" ||
    seatDoc.paused === true ||
    seatDoc.isLocked === true
  ) {
    return null;
  }

  const seat = seatDescriptorFromDoc(seatDoc);

  // (4) Draw inputs.
  const campaignDocs = await ctx.db.query("campaigns").take(CAMPAIGN_SCAN_CAP);
  const { window: planCampaignWindow, basis: campaignBasis } = widestLiveCampaignWindow(
    campaignDocs,
    seatDoc._id,
  );

  const enrollmentDocs = await ctx.db
    .query("enrollments")
    .withIndex("by_seat_and_nextDueAt", (q) => q.eq("seatId", seatDoc._id))
    .take(ENROLLMENT_ZONE_SAMPLE);
  const nonTerminal = enrollmentDocs.filter(
    (e) => !(TERMINAL_ENROLLMENT_OUTCOMES as readonly string[]).includes(e.state),
  );
  const planRecipientZone = modalRecipientZone(nonTerminal) ?? DEFAULT_ZONE;

  // This field exists so an incident can tell which window produced the
  // day, without re-deriving it from the campaigns/enrollments tables as
  // they stood at draw time (which may since have changed).
  const windowBasis = `${campaignBasis}@${planRecipientZone}`;

  // THE DAY PLAN IS A PACING SKELETON — "when may this seat write at all
  // today". It is NEVER the per-row authority. Every recipient-specific
  // window decision is made at the tick against THAT ROW'S OWN recipient
  // timezone (review F5), so a slot that fires when no row is sendable
  // simply expires and is reported as held.

  const seed = `${seatDoc.seatId}|${localDate}|${seatDoc.rampStage}|${revision}`;
  const plan = drawDayPlan({
    seat,
    localDate,
    planRecipientZone,
    planCampaignWindow,
    seed,
    drawnAt: now,
  });

  // (6) An empty plan.windows is a real answer, not a bug: still insert
  // the plan row, with windowOpen === windowClose (the draw instant
  // itself — there is no window to report a real open/close for), and
  // zero slots, so the day is recorded as "no window" rather than silently
  // missing.
  const windowOpenMs = plan.windows.length > 0 ? plan.windows[0].openMs : now;
  const windowCloseMs = plan.windows.length > 0 ? plan.windows[plan.windows.length - 1].closeMs : now;

  const planId = await ctx.db.insert("dayPlans", {
    seatId: seatDoc._id,
    localDate,
    revision,
    drawnCap: plan.drawnCap,
    windowOpen: new Date(windowOpenMs).toISOString(),
    windowClose: new Date(windowCloseMs).toISOString(),
    windowBasis,
    randomSeed: seed,
    drawnAt: now,
    superseded: false,
    expiresAt: now + 90 * DAY_MS,
  });

  // (7) One slots row per drawn slot, each also a scheduled job whose id
  // is patched back onto the slot so a pause or a re-draw can cancel it
  // (control.ts's cancelOpenSlotsBatch already reads slots.jobId for
  // exactly this).
  for (const slot of plan.slots) {
    const slotId = await ctx.db.insert("slots", {
      planId,
      seatId: seatDoc._id,
      index: slot.index,
      at: slot.atMs,
      state: "open",
      expiresAt: slot.atMs + 90 * DAY_MS,
    });
    const jobId = await ctx.scheduler.runAt(slot.atMs, TICK_RUN_SLOT, { slotId });
    await ctx.db.patch("slots", slotId, { jobId });
  }

  return planId;
}

/**
 * PRD §3.6's cron row: for every open slot on this seat whose intended
 * time is more than SLOT_STALE_MS in the past, cancel its job (if still
 * pending) and expire it with govern:outside_business_hours. Bounded read,
 * same posture as every other query in this file.
 */
async function expireStaleSlotsForSeat(ctx: MutationCtx, seatId: Id<"seats">, now: number): Promise<void> {
  const staleSlots = await ctx.db
    .query("slots")
    .withIndex("by_seat_and_state_and_at", (q) =>
      q.eq("seatId", seatId).eq("state", "open").lt("at", now - SLOT_STALE_MS),
    )
    .take(200);
  for (const slot of staleSlots) {
    await cancelScheduledIfPending(ctx, slot.jobId);
    await ctx.db.patch("slots", slot._id, {
      state: "expired",
      expiredReason: "govern:outside_business_hours",
      jobId: undefined,
    });
  }
}

// ---------------------------------------------------------------------------
// Exported Convex verbs. Signatures are a landed contract (crons.ts and
// control.ts already call drawAllSeats/drawDay) — kept byte-for-byte.
// ---------------------------------------------------------------------------

// The cron and control.resume both call this. It is what makes a resumed
// seat re-draw today's plan rather than inherit one drawn for a day it did
// not work (PRD §3.9).
export const drawAllSeats = internalMutation({
  args: {},
  returns: v.null(),
  handler: async (ctx) => {
    const now = Date.now();
    const seatDocs = await ctx.db.query("seats").take(SEAT_SCAN_CAP);
    for (const seatDoc of seatDocs) {
      const localDate = localDateKey(now, seatDoc.timezone);
      try {
        // One badly-configured seat must never block the safety-net draw
        // for every other seat in the same 30-minute pass (PRD line 1269's
        // "guarantees a plan exists within 30 minutes" is a per-seat
        // promise, not an all-or-nothing one) — a thrown exception from a
        // single iteration would otherwise roll back this whole mutation,
        // discarding plans already drawn for seats processed earlier in
        // the same loop. The next 30-minute pass retries; a persistently
        // broken seat's caps are a data problem for reporting to surface,
        // not this cron's job to paper over.
        await drawDayForSeat(ctx, seatDoc, localDate, now);
      } catch {
        // swallowed by design — see comment above.
      }
      try {
        await expireStaleSlotsForSeat(ctx, seatDoc._id, now);
      } catch {
        // same reasoning as the draw above.
      }
    }
    return null;
  },
});

// Insert-if-absent for one seat's local day. The union return type (a
// dayPlans id, or null when a plan already existed / nothing was drawn) is
// the real WPU4 contract — declared here so nothing downstream has to
// change when the stub is filled in.
export const drawDay = internalMutation({
  args: { seatId: v.id("seats"), localDate: v.string() },
  returns: v.union(v.id("dayPlans"), v.null()),
  handler: async (ctx, args) => {
    const now = Date.now();
    const seatDoc = await ctx.db.get("seats", args.seatId);
    if (!seatDoc) return null;
    return await drawDayForSeat(ctx, seatDoc, args.localDate, now);
  },
});

/**
 * Cancels every OPEN slot of the current (non-superseded) revision for
 * this seat-local day, marks that plan superseded, then draws a fresh
 * revision through the exact same `drawDayForSeat` path drawDay/
 * drawAllSeats use — never a hand-rolled second draw path. A CONSUMED slot
 * is never cancelled and never expired: the state check below is what
 * enforces that, not the bounded read that finds it.
 */
export const redrawDay = internalMutation({
  args: { seatId: v.id("seats"), localDate: v.string(), reason: v.string() },
  returns: v.union(v.id("dayPlans"), v.null()),
  handler: async (ctx, args) => {
    const now = Date.now();

    const current = await ctx.db
      .query("dayPlans")
      .withIndex("by_seat_and_localDate_and_revision", (q) =>
        q.eq("seatId", args.seatId).eq("localDate", args.localDate),
      )
      .order("desc")
      .first();

    if (current && !current.superseded) {
      const slotsForPlan = await ctx.db
        .query("slots")
        .withIndex("by_plan_and_index", (q) => q.eq("planId", current._id))
        .take(PLAN_SLOT_SCAN_CAP);
      for (const slot of slotsForPlan) {
        if (slot.state !== "open") continue; // never touch consumed/expired
        await cancelScheduledIfPending(ctx, slot.jobId);
        await ctx.db.patch("slots", slot._id, {
          state: "expired",
          expiredReason: args.reason,
          jobId: undefined,
        });
      }
      // Superseded, never edited otherwise — the old plan's own
      // drawnCap/windows/seed stay exactly as drawn, for the incident
      // record drawDayForSeat's own header note describes.
      await ctx.db.patch("dayPlans", current._id, { superseded: true });
    }

    const seatDoc = await ctx.db.get("seats", args.seatId);
    if (!seatDoc) return null;
    // drawDayForSeat re-reads dayPlans itself; inside this same
    // transaction it sees the patch above (superseded: true) and computes
    // revision = current.revision + 1, never revision 0 again.
    return await drawDayForSeat(ctx, seatDoc, args.localDate, now);
  },
});
