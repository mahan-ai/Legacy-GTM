// PRD section 3.6: exactly four crons, UTC only. crons.interval and crons.cron
// only — crons.hourly/daily/weekly are forbidden (Convex guidelines). Seat-local
// windows, DST, holidays and jitter live in the day plan (governor.ts /
// pacing.ts), never here. The 30-minute cadence here is the cadence of the JOB;
// each poll type inside poll.run is gated by the governor's own cooldown, and
// the same pass is the only thing that runs the reconciler (note 02 §(c.3),
// second pass G9) — there is no separate reconciler cron.
import { cronJobs } from "convex/server";
import { internal } from "./_generated/api";

const crons = cronJobs();

crons.interval("draw day plans", { minutes: 30 }, internal.plan.drawAllSeats, {});
crons.interval("poll unipile", { minutes: 30 }, internal.poll.run, {});
crons.cron("sweep expired", "17 3 * * *", internal.sweep.run, {});
crons.cron("daily report", "5 4 * * *", internal.report.daily, {});

export default crons;
