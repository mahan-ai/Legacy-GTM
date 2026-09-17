// STUB — WPU4 owns this file.
//
// WPU4 replaces this with the real day-plan draw (PRD section 2.3 / 10.2
// WPU1's governor.decide, note 08 §9.2): for each seat, compute its local
// date from its IANA zone and insert-if-absent a dayPlans row with its
// slots. Shipped here as a no-op stub only so crons.ts and later packages
// typecheck against the final signatures and return shapes — implementing
// the real logic in this unit would take a file WPU4 owns.
import { v } from "convex/values";
import { internalMutation } from "./_generated/server";

// The cron and control.resume both call this. It is what makes a resumed
// seat re-draw today's plan rather than inherit one drawn for a day it did
// not work (PRD section 3.9).
export const drawAllSeats = internalMutation({
  args: {},
  returns: v.null(),
  handler: async () => {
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
  handler: async () => {
    return null;
  },
});
