"""Tests for the Riverwell send check (no network).

    python3 -m tools.ingest.test_riverwell_send_check
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone

from tools.ingest import riverwell_daily as D
from tools.ingest import riverwell_send_check as C

UTC = timezone.utc
DAY = date(2026, 12, 7)                      # Monday, the US day about to send


def ts(d: date, hour: int = 10) -> str:
    """Chicago `hour` on `d` (winter), as Smartlead writes it."""
    return (datetime(d.year, d.month, d.day, hour, tzinfo=UTC) + timedelta(hours=6)).strftime(
        "%Y-%m-%dT%H:%M:%S.000Z")


def sent(lead: str, step: int, days_ago: int, **kw) -> dict:
    return {"lead_email": lead, "sequence_number": step, "sent_time": ts(DAY - timedelta(days=days_ago)), **kw}


def lead(i: int, email: str, status: str = "PAUSED", company: str = "") -> dict:
    return {"id": i, "email": email, "status": status, "company": company}


def settings(**kw) -> dict:
    return {**D.parse_settings([]), **kw}


# ── caps ─────────────────────────────────────────────────────────────────────
def test_caps_follow_the_40_40_20_rule():
    c = C.caps(475, 111, 1300, settings())
    assert (c["main_cap"], c["second_cap"]) == (190, 174), c          # Monday 7 Dec, set by hand on 6 Dec
    c = C.caps(800, 320, 5000, settings())
    assert (c["main_cap"], c["second_cap"]) == (320, 160)
    assert C.caps(475, 400, 1300, settings())["second_cap"] == 0      # follow-ups first, seconds get nothing


def test_mains_never_above_the_max_share():
    c = C.caps(475, 0, 9999, settings(main_share_pct="70"))
    assert c["main_cap"] == 237 and c["main_cap"] <= 475 * 0.5


def test_a_short_main_queue_leaves_its_room_to_second_contacts():
    c = C.caps(475, 111, 50, settings())
    assert (c["main_cap"], c["second_cap"]) == (190, 314)


# ── second contacts ──────────────────────────────────────────────────────────
def plan(main_rows, leads, second_rows=(), replied=(), paused_in_main=frozenset(), names=None):
    companies = C.company_state(list(main_rows), list(second_rows), list(replied), set(paused_in_main), names)
    emailed = {r["lead_email"] for r in second_rows}
    return {d["id"]: (d["reason"], d["action"]) for d in C.plan_seconds(leads, emailed, companies, DAY, settings())}


def test_a_second_contact_goes_four_days_after_the_mains_follow_up():
    main = [sent("m@ready.com", 1, 7), sent("m@ready.com", 2, 4),       # follow-up 4 days ago: go
            sent("m@soon.com", 1, 6), sent("m@soon.com", 2, 3),         # 3 days ago: wait
            sent("m@nofu.com", 1, 2)]                                   # follow-up not sent yet: wait
    got = plan(main, [lead(1, "s@ready.com"), lead(2, "s@soon.com", "STARTED"), lead(3, "s@nofu.com")])
    assert got == {1: ("ok", "resume"), 2: ("main_email_too_recent", "pause"),
                   3: ("main_follow_up_not_sent", "none")}, got


def test_any_real_reply_or_unsubscribe_stops_the_company_but_out_of_office_does_not():
    main = [sent(f"m@{d}.com", 1, 9) for d in ("rep", "ooo", "uns", "sec")] + \
           [sent(f"m@{d}.com", 2, 6) for d in ("rep", "ooo", "sec")] + [sent("m@uns.com", 2, 6, is_unsubscribed=True)]
    replied = [{"lead_email": "m@rep.com", "lead_category": "Not Interested"},
               {"lead_email": "m@ooo.com", "lead_category": "Out Of Office"},
               {"lead_email": "x@sec.com", "lead_category": None}]           # a second contact replied, uncategorised
    leads = [lead(1, "s@rep.com", "STARTED"), lead(2, "s@ooo.com"), lead(3, "s@uns.com"), lead(4, "t@sec.com")]
    got = plan(main, leads, replied=replied)
    assert got == {1: ("company_replied", "pause"), 2: ("ok", "resume"),
                   3: ("company_unsubscribed", "none"), 4: ("company_replied", "none")}, got


def test_the_company_name_links_a_different_domain():
    main = [sent("m@ageiss-inc.com", 1, 8), sent("m@ageiss-inc.com", 2, 5)]
    names = {"m@ageiss-inc.com": "AGEISS Inc.", "s@ageiss.com": "Ageiss Inc"}
    got = plan(main, [lead(1, "s@ageiss.com", company="Ageiss Inc")], names=names)
    assert got == {1: ("ok", "resume")}, got
    got = plan(main, [lead(1, "s@ageiss.com", company="Someone Else")], names=names)
    assert got == {1: ("no_main_emailed", "none")}, got


def test_one_extra_contact_per_company_and_seven_days_between_them():
    main = [sent("m@two.com", 1, 10), sent("m@two.com", 2, 7), sent("m@gap.com", 1, 12), sent("m@gap.com", 2, 9),
            sent("old2nd@gap.com", 1, 3)]                                # a second contact emailed in main 3 days ago
    leads = [lead(5, "b@two.com"), lead(4, "a@two.com", "STARTED"), lead(6, "third@gap.com", "STARTED")]
    got = plan(main, leads, paused_in_main={"old2nd@gap.com"})
    assert got == {4: ("ok", "none"), 5: ("one_per_company", "none"),
                   6: ("colleague_emailed_recently", "pause")}, got


def test_a_bounced_main_counts_as_finished_and_emailed_leads_are_left_alone():
    main = [sent("m@bnc.com", 1, 5, is_bounced=True)]
    second = [sent("done@bnc.com", 1, 1)]
    got = plan(main, [lead(1, "s@bnc.com"), lead(2, "done@bnc.com", "COMPLETED")], second_rows=second)
    assert got == {1: ("colleague_emailed_recently", "none")}, got      # the other extra went yesterday
    got = plan(main, [lead(1, "s@bnc.com")])
    assert got == {1: ("ok", "resume")}, got


def test_free_mail_addresses_are_each_their_own_company():
    main = [sent("joe@gmail.com", 1, 9), sent("joe@gmail.com", 2, 6)]
    got = plan(main, [lead(1, "ann@gmail.com")])
    assert got == {1: ("no_main_emailed", "none")}, got


# ── writes ───────────────────────────────────────────────────────────────────
class Writer:
    def __init__(self):
        self.calls = []

    def update_campaign(self, cid, patch):
        self.calls.append(("cap", cid, patch["max_new_leads_per_day"]))
        return {"unverified": []}

    def _request(self, method, path, body=None, params=None):
        self.calls.append((method, path))


def a_plan(now_main=190, now_second=174) -> dict:
    return {"main_campaign": "1", "second_campaign": "2",
            "caps": {"main_cap": 190, "second_cap": 150, "now": {"main": now_main, "second": now_second}},
            "seconds": [{"id": 7, "action": "resume"}, {"id": 8, "action": "pause"}, {"id": 9, "action": "none"}]}


def test_apply_sets_only_changed_caps_then_pauses_and_resumes():
    w = Writer()
    done = C.apply_plan(a_plan(), w)
    assert w.calls == [("cap", "2", 150), ("POST", "/campaigns/2/leads/7/resume"),
                       ("POST", "/campaigns/2/leads/8/pause")], w.calls
    assert (done["paused"], done["resumed"], done["failed"]) == (1, 1, [])
    w = Writer()
    C.apply_plan(a_plan(), w, set_caps=False)
    assert all(c[0] != "cap" for c in w.calls)


def test_a_failed_lead_write_is_reported_and_the_rest_still_run():
    class Flaky(Writer):
        def _request(self, method, path, body=None, params=None):
            if path.endswith("/7/resume"):
                raise RuntimeError("smartlead 500")
            super()._request(method, path)
    w = Flaky()
    done = C.apply_plan(a_plan(now_second=150), w)
    assert done["failed"] == [{"id": 7, "action": "resume", "error": "RuntimeError"}]
    assert ("POST", "/campaigns/2/leads/8/pause") in w.calls and done["paused"] == 1


def test_summary_counts_the_reasons():
    p = {"day": "2026-12-07", "caps": {"capacity": 475, "main_cap": 190, "main_share_pct": 40.0, "main_queued": 1300,
                                       "followups_due": 111, "second_cap": 174, "now": {"main": 190, "second": 174}},
         "seconds": [{"want": "active", "reason": "ok", "action": "none"},
                     {"want": "paused", "reason": "main_follow_up_not_sent", "action": "pause"}],
         "mailboxes_down": 0}
    text = C.summary_text(p, None)
    assert "follow-ups due 111, second contacts 174" in text and "1 main follow up not sent" in text
    assert "DRY RUN" in text


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]


def main() -> int:
    failures = []
    for fn in TESTS:
        try:
            fn()
        except Exception as e:   # noqa: BLE001 — report every failure, keep going
            failures.append(f"{fn.__name__}: {type(e).__name__}: {e}")
    if failures:
        print(f"{len(failures)} FAILED")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"all {len(TESTS)} riverwell_send_check tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
