// STUB — WPU5 owns this file.
//
// WPU5 replaces this with the real paging poll (PRD section 3.6, note 08):
// pages seat by seat, gates each poll type (invitations, messages, relations)
// on the governor's own cooldown, and on the same pass runs the reconciler
// (there is no separate reconciler cron — second pass G9). Shipped here as a
// no-op stub only so crons.ts and later packages typecheck.
//
// Default Convex runtime — do NOT add "use node". fetch and Web Crypto are
// already available in the default runtime, and this file will later hold
// the real poll, which must not fan out into more than a couple of the eight
// concurrent scheduled jobs (PRD section 3.6's concurrency budget).
import { v } from "convex/values";
import { internalAction } from "./_generated/server";

export const run = internalAction({
  args: { cursor: v.optional(v.string()) },
  returns: v.null(),
  handler: async () => {
    return null;
  },
});
