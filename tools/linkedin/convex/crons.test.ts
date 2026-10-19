/// <reference types="vite/client" />
// crons.test.ts — U3's own suite for crons.ts: the four-cron structure.
// Ground truth: PRD §3.6, review F1/F14 (unrelated to this file, named in
// the unit's own ground truth list), `_generated/ai/guidelines.md`.
//
// REVIEW FIX (2026-09-19, WPU11 confirmed finding, high severity): this
// file used to also cover a fifth `sweep standing alerts` cron and its
// `sweepStandingAlertsNow` wrapper. Both were removed from crons.ts — the
// wrapper duplicated `poll.ts`'s own already-existing inline call to
// `alerts.runStandingAlertsSweep` every 30 minutes (alerts.ts's WPU10
// header explains why that inline call exists), so the fifth cron fired
// the same standing-conditions sweep a second time with no dedupe, on top
// of an already-cron-scheduled path. See crons.ts's own header for the
// full account. The structural and functional tests that pinned the
// fifth registration and the wrapper's wiring are removed here along with
// the code they tested; what remains proves the four-cron structure that
// is actually shipped.
//
// House style: convexTest + import.meta.glob + `?raw` source inspection,
// matching ops.test.ts's own structural-test style for the "no substring
// 'ops'" guard (test mirrors ops.test.ts's own structural test so the two
// files' guards cannot drift apart).
import { describe, expect, test } from "vitest";
import CRONS_SOURCE from "./crons.ts?raw";

// This file's remaining tests are purely structural (source-string) checks
// and never spin up a convexTest instance — the functional suite that did
// (proving the removed `sweepStandingAlertsNow` wrapper's wiring) went with
// the code it tested. See the file header above.

// ===========================================================================
// Structural.
// ===========================================================================

describe("structural", () => {
  test("exactly four cron registrations, with the exact four names in order", () => {
    const matches = [...CRONS_SOURCE.matchAll(/crons\.(interval|cron)\(\s*"([^"]+)"/g)];
    const names = matches.map((m) => m[2]);
    expect(names).toEqual(["draw day plans", "poll unipile", "sweep expired", "daily report"]);
  });

  test("2026-10-19 A3: the poll cron turns the reconciler's Attio mirror repair on", () => {
    expect(CRONS_SOURCE).toContain('internal.poll.run, { scheduleMirrors: true }');
  });

  test("no crons.hourly, crons.daily, crons.weekly or crons.monthly", () => {
    expect(CRONS_SOURCE).not.toContain("crons.hourly");
    expect(CRONS_SOURCE).not.toContain("crons.daily");
    expect(CRONS_SOURCE).not.toContain("crons.weekly");
    expect(CRONS_SOURCE).not.toContain("crons.monthly");
  });

  test("the source does not contain the substring 'ops' (mirrors ops.test.ts's own guard)", () => {
    expect(CRONS_SOURCE).not.toContain("ops");
  });

  test("no standing-alert sweep is wired here — it stays poll.ts's own inline call (WPU10)", () => {
    expect(CRONS_SOURCE).not.toContain("sweepStandingAlertsNow");
    expect(CRONS_SOURCE).not.toContain("sweep standing alerts");
    expect(CRONS_SOURCE).not.toContain("sweepStandingAlerts");
  });
});

// ===========================================================================
// tsc: `npx tsc --noEmit -p tools/linkedin/convex/tsconfig.json` covers this
// file separately (see the unit's acceptance commands); nothing to assert
// here beyond the fact that everything above compiled to run at all.
// ===========================================================================
