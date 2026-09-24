"""Tests for WPU13's simulated gap (`gapseed.py`) and the local target
helpers (`localtarget.py`). Offline: no backend is started, no network.
Run: `python3 -m tools.linkedin.deploy.test_gapseed`.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.linkedin.deploy import evidence, gapseed, localtarget, quarantine  # noqa: E402

COHORT_PATH = os.path.join(REPO_ROOT, "tools", "linkedin", "deploy", "fixtures", "restore",
                           "gap_cohort.json")

# A real document id from the 2026-09-24 dev snapshot's `control` table
# (table number 10003). Ids are opaque, not secret.
REAL_CONTROL_ID = "jd75s16gp0zg82n86xq9vvjj198eqzdv"

TABLES = {"actionEvents": 10001, "campaigns": 10002, "control": 10003, "dayPlans": 10004,
          "enrollments": 10006, "outbox": 10010, "seats": 10012, "slots": 10013}

SNAPSHOT_MS = 1_790_260_849_514
LIVE_PAUSED_MS = SNAPSHOT_MS + 3_600_000
RESTORE_MS = LIVE_PAUSED_MS + 20_000


def _snapshot_zip(path: str) -> dict:
    seat_id = gapseed.mint_id(TABLES["seats"])
    seat = {"_id": seat_id, "seatId": "probe", "timezone": "Asia/Dubai",
            "governState": "provisioning", "paused": False, "isLocked": False}
    campaign = {"_id": gapseed.mint_id(TABLES["campaigns"]), "campaignId": "li-test", "seatId": seat_id,
                "sendWindow": {"days": [1, 2, 3, 4, 5], "startLocal": "09:00", "endLocal": "17:00"},
                "steps": [{"stepId": s, "delayAfterDays": 0} for s in ("invite", "m1", "m2", "m3")]}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("_tables/documents.jsonl",
                   "".join(json.dumps({"name": n, "id": i}) + "\n" for n, i in TABLES.items()))
        z.writestr("seats/documents.jsonl", json.dumps(seat) + "\n")
        z.writestr("campaigns/documents.jsonl", json.dumps(campaign) + "\n")
        for t in ("enrollments", "outbox", "dayPlans", "slots"):
            z.writestr(f"{t}/documents.jsonl", "")
    return seat


class ConvexIds(unittest.TestCase):
    def test_real_id_decodes_and_re_encodes(self):
        self.assertEqual(gapseed.id_table_number(REAL_CONTROL_ID), 10003)
        raw = gapseed._b32decode(REAL_CONTROL_ID)
        self.assertEqual(gapseed.mint_id(10003, raw[2:18]), REAL_CONTROL_ID)

    def test_minted_ids_are_well_formed_and_distinct(self):
        ids = {gapseed.mint_id(10006) for _ in range(50)}
        self.assertEqual(len(ids), 50)
        for i in ids:
            self.assertEqual(len(i), 32)
            self.assertEqual(gapseed.id_table_number(i), 10006)

    def test_corrupted_id_is_rejected(self):
        broken = REAL_CONTROL_ID[:-1] + ("a" if REAL_CONTROL_ID[-1] != "a" else "b")
        self.assertIsNone(gapseed.id_table_number(broken))
        with self.assertRaises(gapseed.GapSeedError):
            gapseed.mint_id(5)


class SeededSnapshot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wpu13-gapseed-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.src = os.path.join(self.tmp, "snap.zip")
        self.seat = _snapshot_zip(self.src)
        self.dst = os.path.join(self.tmp, "seeded.zip")
        self.anchors = {"snapshot": SNAPSHOT_MS, "livePaused": LIVE_PAUSED_MS, "restore": RESTORE_MS}
        self.gap = gapseed.write_seeded_snapshot(self.src, self.dst, gapseed.load_cohort(COHORT_PATH),
                                                 anchors=self.anchors)
        self.tables = quarantine.read_snapshot_tables(
            self.dst, ("enrollments", "outbox", "seats", "dayPlans", "slots"))

    def test_rows_carry_real_ids_and_the_seat_is_patched(self):
        self.assertEqual(len(self.tables["enrollments"]), 6)
        for row in self.tables["enrollments"]:
            self.assertEqual(gapseed.id_table_number(row["_id"]), TABLES["enrollments"])
            self.assertEqual(row["seatId"], self.seat["_id"])
        self.assertEqual(self.tables["seats"][0]["governState"], "ramping")
        slot, plan = self.tables["slots"][0], self.tables["dayPlans"][0]
        self.assertEqual(slot["planId"], plan["_id"])
        self.assertEqual(slot["state"], "open")
        self.assertEqual(self.gap.open_slot_ids, [slot["_id"]])

    def test_quarantine_sees_the_cohort_as_designed(self):
        quarantined, exempt = quarantine.select_quarantine(
            self.tables["enrollments"], self.tables["outbox"], restore_at_ms=RESTORE_MS)
        by_person = {r.person_id[-2:]: r for r in quarantined}
        self.assertEqual(by_person["r1"].basis, "due_in_gap")
        self.assertFalse(by_person["r1"].has_surviving_outbox_row)
        self.assertEqual(by_person["r2"].basis, "in_flight_at_snapshot")
        self.assertTrue(by_person["r2"].has_surviving_outbox_row)
        self.assertEqual(by_person["r3"].basis, "due_in_gap")
        self.assertEqual(by_person["r4"].basis, "due_in_gap")
        self.assertEqual(sorted(code for _, code in exempt),
                         ["quarantine:not_due_before_restore", "quarantine:terminal_state"])

        def classify(row, activities=()):
            return evidence.classify_step(
                row, row.next_step_id, window_start_ms=SNAPSHOT_MS, live_paused_at_ms=LIVE_PAUSED_MS,
                daily_ledgers=[], attio_activities=list(activities),
                step_text=next(s["text"] for s in self.tables["enrollments"]
                               if s["enrollmentId"] == row.enrollment_key
                               for s in s["steps"] if s["stepId"] == row.next_step_id))

        self.assertEqual(classify(by_person["r2"]).outcome, "hold")
        self.assertEqual(classify(by_person["r4"]).outcome, "absent")
        self.assertEqual(classify(by_person["r3"], self.gap.attio_activities).outcome, "delivered")
        self.assertEqual(classify(by_person["r1"]).outcome, "hold")  # only FakeUnipile knows R1

    def test_fixture_evidence_is_resolved_against_the_anchors(self):
        self.assertEqual(self.gap.deliveries, [{
            "enrollmentKey": "li-test#wpu13-rehearsal-person-r1", "stepId": "invite",
            "externalId": "fake-invitation-r1", "observedAtMs": SNAPSHOT_MS + 90_000}])
        self.assertEqual(len(self.gap.attio_activities), 1)
        r4 = next(r for r in self.tables["enrollments"] if r["personId"].endswith("r4"))
        self.assertEqual(r4["nextDueAt"], (LIVE_PAUSED_MS + RESTORE_MS) // 2)

    def test_refuses_to_write_inside_git_or_over_a_file(self):
        with self.assertRaises(gapseed.GapSeedError):
            gapseed.write_seeded_snapshot(self.src, self.dst, {}, anchors=self.anchors)
        inside = os.path.join(REPO_ROOT, "tools", "linkedin", "deploy", "never-written.zip")
        with self.assertRaises(gapseed.GapSeedError):
            gapseed.write_seeded_snapshot(self.src, inside, {}, anchors=self.anchors)
        self.assertFalse(os.path.exists(inside))


class LocalTargetHelpers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wpu13-localtarget-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_env_file_is_self_hosted_and_private(self):
        path = os.path.join(self.tmp, "target.env")
        localtarget.write_env_file(path, "http://127.0.0.1:4000", "name|key")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path) as f:
            text = f.read()
        self.assertIn("CONVEX_SELF_HOSTED_URL=http://127.0.0.1:4000", text)
        self.assertNotIn("CONVEX_DEPLOYMENT", text)

    def test_ambient_selectors_are_scrubbed(self):
        env = localtarget.scrubbed_env(
            {"CONVEX_DEPLOYMENT": "dev:fine-ladybug-452", "CONVEX_DEPLOY_KEY": "x", "PATH": "/bin"},
            {"CONVEX_SELF_HOSTED_URL": "http://127.0.0.1:4000"})
        self.assertEqual(env, {"PATH": "/bin", "CONVEX_SELF_HOSTED_URL": "http://127.0.0.1:4000"})

    def test_function_log_is_read_oldest_first(self):
        log = os.path.join(self.tmp, "functions.log")
        with open(log, "w") as f:
            f.write(json.dumps({"topic": "audit_log", "timestamp": 1}) + "\n")
            f.write(json.dumps({"topic": "function_execution", "timestamp": 30,
                                "function": {"path": "poll:run", "type": "action"}, "status": "success"}) + "\n")
            f.write(json.dumps({"topic": "function_execution", "timestamp": 20,
                                "function": {"path": "plan:drawAllSeats", "type": "mutation"},
                                "status": "success"}) + "\n")
            f.write("not json\n")
        self.assertEqual([e["path"] for e in localtarget.read_function_executions(log)],
                         ["plan:drawAllSeats", "poll:run"])
        self.assertEqual(localtarget.read_function_executions(os.path.join(self.tmp, "missing")), [])

    def test_binary_override_must_be_executable(self):
        with self.assertRaises(localtarget.LocalTargetError):
            localtarget.find_backend_binary({localtarget.BINARY_ENV: os.path.join(self.tmp, "nope")})


if __name__ == "__main__":
    unittest.main()
