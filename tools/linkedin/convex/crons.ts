// crons.ts: four recurring jobs, all UTC. crons.interval and crons.cron
// only — the fixed-hour convenience variants are forbidden (Convex
// guidelines). Seat-local windows, DST, holidays and jitter live in the day plan
// (governor.ts / pacing.ts), never here. The 30-minute cadence here is the
// cadence of the JOB; each poll type inside poll.run is gated by the
// governor's own cooldown, and the same pass is the only thing that runs
// the reconciler (note 02 §(c.3), second pass G9) — there is no separate
// reconciler cron.
//
// Budget under the 8-job concurrency ceiling on this deployment class
// (note 08 §2.3): four crons here plus poll's own at-most-two scheduled
// continuations stays comfortably inside eight, because a cron never fans
// out — each fires one action or one mutation, never a batch of jobs per
// seat (§3.6).
//
// REVIEW FIX (2026-09-19, WPU11 confirmed finding, high severity): a fifth
// entry — a 10-minute interval job forwarding to the standing-alert sweep
// action — was added here on the strength of decisions.md 2026-09-19 04:22, whose
// stated premise was "the standing-alert sweep has no caller." That premise
// was already false: `alerts.ts`'s own header (REVIEW FIX 2026-09-19, OPEN
// ISSUE 2's own resolution, WPU10) documents that `runStandingAlertsSweep`
// was deliberately exported as a plain async function specifically so
// `poll.ts`'s already-cron-scheduled "poll unipile" pass (every 30
// minutes, this file's second entry) could call it DIRECTLY, inline —
// zero extra scheduled-job cost, the same pattern `poll.ts` already uses
// for `reconcile.ts`'s `reconcilePass`. That inline call was never removed,
// so the fifth cron here did not wire up an unwired sweep — it wired a
// SECOND path to an already-firing one. With no dedupe or cooldown in
// `runStandingAlertsSweep` (it reads no prior alert row and applies no
// per-rowId cooldown — every standing condition is, by definition,
// standing, so it re-fires every single pass), a 10-minute cron on top of
// the existing 30-minute inline call meant one disconnected seat or one
// needs_human row produced Slack lines at both cadences at once, blowing
// past the accepted MVP alerting bound (decisions.md 2026-09-18 19:53: "at
// most two Slack lines per event").
//
// FIX: the fifth cron and its clock-reading wrapper action are removed.
// Standing alerts keep firing exactly as WPU10 shipped them — inline, once
// per "poll unipile" pass, no scheduled-job cost of their own. `poll.ts`
// and `alerts.ts` are outside this unit's allowed-file list, so the inline
// call itself was left untouched; removing the duplicate caller here is
// the fix available inside this file's scope.
//
// OPEN ISSUE (for Luka / whoever owns decisions.md and the PRD): both
// decisions.md 2026-09-19 04:22 and the PRD's §3.6 "five crons" patch
// (tools/linkedin/runs/2026-09-19-wpu11-prd-11.2-patch.md) were written on
// the false premise above and should be corrected back to "four crons, the
// standing-alert sweep stays inline in poll.ts." Neither file is in this
// unit's allowed-file list, so neither was edited directly — flagged here,
// not silently fixed elsewhere.
import { cronJobs } from "convex/server";
import { internal } from "./_generated/api";

const crons = cronJobs();

crons.interval("draw day plans", { minutes: 30 }, internal.plan.drawAllSeats, {});
// 2026-10-19 A3: `{}` left reconcile's Attio mirror repair switched off
// (scheduleMirrors defaults to false), so a failed accept/reply mirror was
// never retried. The poll's own pass now schedules the repair.
crons.interval("poll unipile", { minutes: 30 }, internal.poll.run, { scheduleMirrors: true });
crons.cron("sweep expired", "17 3 * * *", internal.sweep.run, {});
crons.cron("daily report", "5 4 * * *", internal.report.daily, {});

export default crons;
