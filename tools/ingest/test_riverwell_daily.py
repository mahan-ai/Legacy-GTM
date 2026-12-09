"""Tests for the Riverwell daily GTM report (no network).

    python3 -m tools.ingest.test_riverwell_daily
"""
from __future__ import annotations

import sys
import urllib.parse
from datetime import date, datetime, timedelta, timezone

from tools.ingest import riverwell_daily as R

UTC = timezone.utc
DAY = date(2026, 12, 4)                      # a Friday, US Central = UTC-6


def ts(d: date, hour: int) -> str:
    """Chicago `hour` on `d` (winter), as Smartlead writes it."""
    return (datetime(d.year, d.month, d.day, hour, tzinfo=UTC) + timedelta(hours=6)).strftime(
        "%Y-%m-%dT%H:%M:%S.000Z")


def row(lead: str, step: int, d: date, hour: int = 10, **kw) -> dict:
    return {"lead_email": lead, "sequence_number": step, "sent_time": ts(d, hour), **kw}


def settings() -> dict:
    return R.parse_settings([])


def plain(line: str) -> str:
    """'- *Label:* text 🟢' -> 'Label: text 🟢'."""
    return line[2:].replace("*", "", 2) if line.startswith("- *") else line


def has(text: str, circle: str, start: str) -> bool:
    """A dash item that reads `start`... and ends with the `circle`."""
    return any(l.startswith("- ") and plain(l).startswith(start) and l.endswith(" " + circle)
               for l in text.splitlines())


# ── time ─────────────────────────────────────────────────────────────────────
def test_chicago_offset_winter_summer_and_the_switch():
    assert R.chicago_offset(datetime(2026, 12, 5, 12, tzinfo=UTC)) == timedelta(hours=-6)
    assert R.chicago_offset(datetime(2026, 7, 1, 12, tzinfo=UTC)) == timedelta(hours=-5)
    # 2026: DST from Sun 8 Mar 08:00 UTC to Sun 1 Nov 07:00 UTC
    assert R.chicago_offset(datetime(2026, 3, 8, 7, 59, tzinfo=UTC)) == timedelta(hours=-6)
    assert R.chicago_offset(datetime(2026, 3, 8, 8, 0, tzinfo=UTC)) == timedelta(hours=-5)
    assert R.chicago_offset(datetime(2026, 11, 1, 7, 0, tzinfo=UTC)) == timedelta(hours=-6)


def test_default_day_is_the_latest_closed_window():
    # 00:30 UTC Sun 6 Dec = 18:30 Sat in Chicago: Saturday's window has closed
    assert R.default_day(datetime(2026, 12, 6, 0, 30, tzinfo=UTC)) == date(2026, 12, 5)
    # 20:00 UTC Sat = 14:00 Chicago: Saturday still sending, so Friday
    assert R.default_day(datetime(2026, 12, 5, 20, 0, tzinfo=UTC)) == date(2026, 12, 4)
    # summer: 00:30 UTC = 19:30 Chicago, still the day before
    assert R.default_day(datetime(2026, 7, 2, 0, 30, tzinfo=UTC)) == date(2026, 7, 1)


def test_day_window_is_chicago_midnight_to_midnight():
    start, end = R.day_window(DAY)
    assert start == datetime(2026, 12, 4, 6, tzinfo=UTC) and end == datetime(2026, 12, 5, 6, tzinfo=UTC)
    start, end = R.day_window(date(2026, 7, 1))
    assert start == datetime(2026, 7, 1, 5, tzinfo=UTC)


# ── follow-ups ───────────────────────────────────────────────────────────────
DELAYS = {1: 0, 2: 3}


def test_followups_waiting_counts_only_due_unsent_live_leads():
    d3 = DAY - timedelta(days=3)
    recent = [
        row("due@a.com", 1, d3),                                   # due today, not sent -> waiting
        row("sent@a.com", 1, d3), row("sent@a.com", 2, DAY),       # follow-up went out
        row("replied@a.com", 1, d3),                               # replied -> stops
        row("bounced@a.com", 1, d3, is_bounced=True),              # bounced -> stops
        row("unsub@a.com", 1, d3, is_unsubscribed=True),           # unsubscribed -> stops
        row("notdue@a.com", 1, DAY - timedelta(days=2)),           # due tomorrow
        row("old@a.com", 1, DAY - timedelta(days=11)),             # stuck since day 11
    ]
    w = R.followups_waiting(recent, {"replied@a.com"}, DELAYS, DAY)
    got = {x["lead"]: x["day_since_first"] for x in w}
    assert got == {"due@a.com": 3, "old@a.com": 11}, got


def test_followups_waiting_three_step_sequence_uses_each_steps_delay():
    delays = {1: 0, 2: 3, 3: 5}
    recent = [row("b@a.com", 1, DAY - timedelta(days=8)), row("b@a.com", 2, DAY - timedelta(days=5))]
    w = R.followups_waiting(recent, set(), delays, DAY)
    assert [(x["next_step"], x["day_since_first"]) for x in w] == [(3, 8)]
    recent = [row("c@a.com", 1, DAY - timedelta(days=4)), row("c@a.com", 2, DAY - timedelta(days=1))]
    assert R.followups_waiting(recent, set(), delays, DAY) == []


# ── Smartlead reads ──────────────────────────────────────────────────────────
class FakeSmartlead:
    """A Getter: answers by path, records every URL."""

    def __init__(self, stats_rows, replied_rows=(), accounts=None, queued=900, created=(40, 0), paused=()):
        self.stats_rows, self.replied_rows = list(stats_rows), list(replied_rows)
        self.accounts = accounts if accounts is not None else [
            {"id": 1, "type": "SMTP", "is_smtp_success": True, "is_imap_success": True, "message_per_day": 25,
             "from_email": "a@x.com", "password": "SECRET"},
            {"id": 2, "type": "OUTLOOK", "is_smtp_success": False, "is_imap_success": True, "message_per_day": 10,
             "from_email": "down@x.com", "password": "SECRET"}]
        self.queued, self.created, self.urls, self.paused = queued, created, [], list(paused)

    def __call__(self, url, headers):
        self.urls.append(url)
        u = urllib.parse.urlparse(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        path = u.path.split("/api/v1")[-1]
        if path.endswith("/statistics"):
            rows = self.replied_rows if q.get("email_status") == "replied" else self.stats_rows
            off = int(q.get("offset") or 0)
            return {"total_stats": str(len(rows)), "data": rows[off:off + 1000]}
        if path.endswith("/analytics"):
            return {"campaign_lead_stats": {"notStarted": self.queued}}
        if path.endswith("/email-accounts"):
            return self.accounts
        if path.endswith("/sequences"):
            return [{"seq_number": 1, "seq_delay_details": {"delay_in_days": 0}},
                    {"seq_number": 2, "seq_delay_details": {"delay_in_days": 3}}]
        if path.endswith("/leads") and "status" in q:
            assert q["status"] == "PAUSED" and int(q["limit"]) <= 100
            off = int(q.get("offset") or 0)
            return {"total_leads": str(len(self.paused)),
                    "data": [{"status": "PAUSED", "lead": {"email": e}} for e in self.paused[off:off + 100]]}
        if path.endswith("/leads"):
            t = R.parse_ts(q["created_at_gt"])
            return {"total_leads": str(self.created[0] if t == R.day_window(DAY)[0] else self.created[1])}
        raise AssertionError(f"unexpected path {path}")


def test_campaign_day_trims_smartleads_loose_end_and_counts():
    rows = [row(f"p{i}@a.com", 1, DAY, 9) for i in range(5)] + [
        row("f@a.com", 1, DAY - timedelta(days=3)), row("f@a.com", 2, DAY, 11, is_bounced=True),
        row("next@a.com", 1, DAY + timedelta(days=1), 9)]          # next day: the API returns it, we drop it
    replied = [{"lead_email": "r@a.com", "reply_time": ts(DAY, 12), "lead_category": "Interested"},
               {"lead_email": "s@a.com", "reply_time": ts(DAY, 13), "lead_category": None},
               {"lead_email": "t@a.com", "reply_time": ts(DAY - timedelta(days=2), 13), "lead_category": None},
               {"lead_email": "o@a.com", "reply_time": ts(DAY, 14), "lead_category": "Out Of Office"}]
    fake = FakeSmartlead(rows, replied)
    c = R.campaign_day(R.Smartlead("KEY123", fake), "1", DAY)
    assert (c["sent"], c["first"], c["followups"], c["bounced"]) == (6, 5, 1, 1), c
    assert (c["replies"], c["positive"], c["uncategorised"], c["auto_replies"]) == (2, 1, 1, 1)
    assert (c["connected"], c["mailboxes"], c["capacity"], c["down"]) == (1, 2, 25, ["down@x.com"])
    assert c["kinds"] == {"Google": 1, "Microsoft": 1}
    assert (c["queued"], c["loaded"]) == (900, 40)
    assert "SECRET" not in repr(c)


def test_paused_leads_never_wait_and_microsoft_followups_are_parked():
    cutoff = datetime.combine(DAY - timedelta(days=10), datetime.min.time(), UTC)
    paused = [f"paused{i}@a.com" for i in range(150)]          # two pages of paused leads
    rows = [row("paused7@a.com", 1, DAY - timedelta(days=3)),    # due, but paused: not waiting
            row("due@a.com", 1, DAY - timedelta(days=3)),        # due today: waiting
            row("ms@a.com", 1, DAY - timedelta(days=11)),        # first email before the cutoff: parked
            row("late@a.com", 1, DAY - timedelta(days=9))]       # after the cutoff and late: still 🔴 material
    fake = FakeSmartlead(rows, paused=paused)
    c = R.campaign_day(R.Smartlead("KEY123", fake), "1", DAY, parked_before=cutoff)
    assert {w["lead"]: w["day_since_first"] for w in c["waiting"]} == {"due@a.com": 3, "late@a.com": 9}, c["waiting"]
    assert [w["lead"] for w in c["parked"]] == ["ms@a.com"]
    assert sum(1 for u in fake.urls if "status=PAUSED" in u) == 2
    c = R.campaign_day(R.Smartlead("KEY123", FakeSmartlead(rows)), "1", DAY)   # no cutoff: nothing parked
    assert c["parked"] == [] and len(c["waiting"]) == 4


def test_parked_ones_stay_in_sight_past_three_weeks():
    old = datetime.combine(DAY - timedelta(days=30), datetime.min.time(), UTC)
    fake = FakeSmartlead([])
    R.campaign_day(R.Smartlead("KEY123", fake), "1", DAY, parked_before=old)
    start = urllib.parse.quote(R.iso(old - timedelta(days=1)), safe="")
    assert any(f"sent_time_start_date={start}" in u for u in fake.urls), fake.urls


class TwoCampaigns:
    """Answers for campaign 1 (main) and campaign 2 (second contacts)."""

    def __init__(self, main: FakeSmartlead, second: FakeSmartlead):
        self.by_cid = {"1": main, "2": second}

    def __call__(self, url, headers):
        cid = urllib.parse.urlparse(url).path.split("/campaigns/")[1].split("/")[0]
        return self.by_cid[cid](url, headers)


def test_seller_day_adds_the_second_campaign_and_counts_shared_mailboxes_once():
    main = FakeSmartlead([row(f"m{i}@a.com", 1, DAY) for i in range(4)] + [
        row("f@a.com", 1, DAY - timedelta(days=3)), row("f@a.com", 2, DAY)], queued=1322, created=(10, 0))
    second = FakeSmartlead([row("s1@a.com", 1, DAY), row("s2@a.com", 1, DAY, is_bounced=True)],
                           queued=320, created=(5, 0))
    s = {**settings(), "seller_campaign_id": "1", "seller_second_campaign_id": "2"}
    c = R.seller_day(R.Smartlead("KEY123", TwoCampaigns(main, second)), s, DAY)
    assert (c["sent"], c["first"], c["followups"], c["bounced"]) == (7, 4, 1, 1), c
    assert (c["second_first"], c["second_queued"], c["second_loaded"]) == (2, 320, 5)
    assert (c["queued"], c["loaded"]) == (1322, 10)
    assert (c["mailboxes"], c["connected"], c["capacity"]) == (2, 1, 25)     # same two mailboxes, once
    assert "SECRET" not in repr(c)
    s["seller_second_campaign_id"] = "none"
    c = R.seller_day(R.Smartlead("KEY123", TwoCampaigns(main, second)), s, DAY)
    assert c["sent"] == 5 and "second_first" not in c


def test_a_failed_read_never_carries_the_key():
    def broken(url, headers):
        raise R.SourceError("HTTP 401")
    try:
        R.Smartlead("KEY123", broken).analytics("1")
    except R.SourceError as e:
        assert "KEY123" not in str(e) and "api_key" not in str(e) and "analytics" in str(e)
    else:
        raise AssertionError("no error")


# ── LinkedIn ─────────────────────────────────────────────────────────────────
def test_linkedin_day_sums_the_seats():
    body = {"report": {"seats": [
        {"label": "mahan-main", "invitationsSent": 12, "enrollments": {"sent": 3, "late": 0},
         "health": {"unipileStatus": "running", "paused": False, "governState": "active"}},
        {"label": "luka-main", "invitationsSent": 0, "enrollments": {"sent": 0, "late": 2},
         "health": {"unipileStatus": "running", "paused": True, "governState": "active"}}]}}
    li = R.linkedin_day("https://engine", "K", DAY, lambda url, h: body)
    assert (li["invitations"], li["messages"], li["late"], li["running"], li["seats"]) == (12, 3, 2, 1, 2)
    assert li["not_running"] == ["luka-main"]


# ── the message ──────────────────────────────────────────────────────────────
def campaign(**kw) -> dict:
    base = {"sent": 475, "first": 290, "followups": 185, "bounced": 2, "waiting": [], "replies": 3,
            "positive": 1, "uncategorised": 0, "mailboxes": 23, "connected": 23, "kinds": {"Google": 23},
            "down": [], "capacity": 475, "queued": 1200, "loaded": 700}
    return {**base, **kw}


def test_a_good_day_needs_nothing():
    buyers = campaign(sent=20, first=15, followups=5, bounced=1, queued=40, loaded=15, mailboxes=44, connected=44)
    li = {"seats": 3, "running": 3, "invitations": 40, "messages": 8, "late": 0, "not_running": []}
    text = R.build_message(DAY, campaign(), buyers, li, settings(), "defaults")
    assert "bounces 5.0%" in text      # over 2%, but a single bounce is not flagged
    assert has(text, "🟢", "Sending: 475 of 475 (100%)")
    assert has(text, "🟢", "Follow-ups: every due one sent")
    assert has(text, "🟢", "Leads: 1,200 queued = 4.1 days")
    assert has(text, "🟢", "New buyers: 15 of 15 emailed")
    assert has(text, "🟢", "LinkedIn: 40 connection requests")
    assert "*NEEDS ATTENTION*\n\n- Nothing. 🟢" in text
    assert "🔴" not in text and "🟡" not in text


def test_a_bad_day_lists_every_problem_with_its_owner():
    waiting = [{"lead": "x", "next_step": 2, "due": DAY, "day_since_first": 3},
               {"lead": "y", "next_step": 2, "due": DAY, "day_since_first": 11}]
    sellers = campaign(sent=300, waiting=waiting, queued=500, down=["m@x.com"], connected=22)
    buyers = campaign(sent=0, first=0, followups=0, queued=0, loaded=0)
    text = R.build_message(DAY, sellers, buyers, R.SourceError("LinkedIn engine: HTTP 500"), settings(), "d")
    assert has(text, "🔴", "Sending: 300 of 475 (63%)")
    assert has(text, "🔴", "Follow-ups: 2 due but not sent: 1 within day 7, 1 past it (oldest day 11)")
    assert has(text, "🟡", "Leads: 500 queued = 1.7 days")
    assert has(text, "🔴", "Mailboxes: 22 of 23 connected (23 Google)") and "down: m@x.com" in text
    assert has(text, "🔴", "New buyers: 0 of 15 emailed, 0 queued")
    assert has(text, "🔴", "LinkedIn: could not be read")
    attention = text.split("*NEEDS ATTENTION*")[1]
    items = attention.strip().split("\n\n")[0].splitlines()
    assert items and all(i.startswith("- ") for i in items), items
    for owner_line in ("(Claude Code)", "(Grok Bot)"):
        assert owner_line in attention
    assert attention.count("\n") >= 6


def test_a_rollover_inside_the_limit_is_a_warning_not_a_todo():
    waiting = [{"lead": "x", "next_step": 2, "due": DAY, "day_since_first": 3}]
    text = R.build_message(DAY, campaign(waiting=waiting), campaign(first=15), None, settings(), "d")
    assert has(text, "🟡", "Follow-ups: 1 follow-up rolled to tomorrow, oldest day 3 (limit day 7)")
    assert has(text, "🟡", "LinkedIn: not connected")


def test_two_or_more_bounces_over_the_limit_warn():
    text = R.build_message(DAY, campaign(bounced=12), campaign(first=15), None, settings(), "d")
    assert has(text, "🟡", "Mailboxes: 23 of 23 connected (23 Google), bounces 2.5%")
    assert "Seller bounces at 2.5%, over 2% (Claude Code)" in text


def test_circles_sit_at_the_end_of_each_line():
    text = R.build_message(DAY, campaign(), campaign(first=15), None, settings(), "d")
    for heading in ("*SELLERS*", "*BUYERS*", "*NEEDS ATTENTION*"):
        assert f"{heading}\n\n- " in text, heading          # a blank line under each heading
    assert not any(l[:1] in R.CIRCLES for l in text.splitlines()), text
    assert "- *Sending:* 475 of 475 (100%), 290 first emails, 185 follow-ups 🟢" in text
    attention = text.split("*NEEDS ATTENTION*")[1].strip().splitlines()
    assert attention[0] == "- Nothing. 🟢"


def test_replies_are_real_and_auto_replies_are_named_apart():
    text = R.build_message(DAY, campaign(replies=1, positive=1, uncategorised=0, auto_replies=3),
                           campaign(first=15, replies=0, positive=0, auto_replies=1), None, settings(), "d")
    assert "- *Replies:* 1 real (1 interested); 3 out-of-office auto-replies not counted 🟢" in text
    assert "- *Replies:* 0 real; 1 out-of-office auto-reply not counted 🟢" in text
    text = R.build_message(DAY, campaign(replies=2, positive=0, uncategorised=1), campaign(first=15),
                           None, settings(), "d")
    assert "- *Replies:* 2 real (1 not categorised yet) 🟢" in text and "out-of-office" not in text
    text = R.build_message(DAY, campaign(replies=3, positive=1, uncategorised=2, auto_replies=1),
                           campaign(first=15), None, settings(), "d")
    assert "- *Replies:* 3 real (1 interested, 2 not categorised yet); 1 out-of-office auto-reply not counted 🟢" in text


def test_parked_followups_are_shown_apart_and_not_a_todo():
    parked = [{"lead": f"p{i}", "next_step": 2, "due": DAY, "day_since_first": 11} for i in range(276)]
    rolled = [{"lead": "x", "next_step": 2, "due": DAY, "day_since_first": 3}]
    text = R.build_message(DAY, campaign(waiting=rolled, parked=parked), campaign(first=15), None, settings(), "d")
    assert has(text, "🟡", "Follow-ups: 1 follow-up rolled to tomorrow, oldest day 3")
    assert has(text, "🟡", "Parked: 276 follow-ups wait for the Microsoft mailboxes (off since 25 Nov), "
                          "and go out when those are back on")
    assert "Parked" not in text.split("*NEEDS ATTENTION*")[1] and "🔴" not in text
    text = R.build_message(DAY, campaign(), campaign(first=15), None, settings(), "d")
    assert "Parked" not in text


def test_second_contacts_show_on_the_sending_and_leads_lines():
    c = campaign(second_first=20, second_queued=320, second_loaded=0)
    text = R.build_message(DAY, c, campaign(first=15), None, settings(), "d")
    assert "- *Sending:* 475 of 475 (100%), 290 first emails, 185 follow-ups, 20 second contacts 🟢" in text
    assert has(text, "🟢", "Leads: 1,200 queued = 4.1 days at ~290 a day, 700 loaded today; "
                          "second contacts: 320 queued, 0 loaded today")


def test_smartlead_down_still_posts_a_report():
    err = R.SourceError("Smartlead /campaigns/1/analytics: unreachable (URLError)")
    text = R.build_message(DAY, err, err, None, settings(), "d")
    down = [l for l in text.splitlines() if l.startswith("- *Smartlead could not be read:*") and l.endswith(" 🔴")]
    assert len(down) == 2 and "NEEDS ATTENTION" in text


# ── settings and posting ─────────────────────────────────────────────────────
def test_settings_tab_overrides_known_keys_only():
    s = R.parse_settings([["setting", "value"], ["buyer_min_new_per_day", "25"], ["nonsense", "1"],
                          ["owner_seller_leads", "Mahan"], ["seller_capacity", ""]])
    assert s["buyer_min_new_per_day"] == "25" and s["owner_seller_leads"] == "Mahan"
    assert "nonsense" not in s and s["seller_capacity"] == "auto"
    text = R.build_message(DAY, campaign(queued=100), campaign(first=20), None, s, "tab")
    assert "20 of 25 emailed" in text and "(Mahan)" in text


def test_a_fixed_capacity_in_the_sheet_wins():
    s = R.parse_settings([["seller_capacity", "700"]])
    text = R.build_message(DAY, campaign(), campaign(first=15), None, s, "tab")
    assert has(text, "🔴", "Sending: 475 of 700 (68%)")


def test_apply_without_a_channel_refuses():
    R.load_settings = lambda get=None: (R.parse_settings([]), "defaults")
    R.collect = lambda day, settings, env, get=None: (campaign(), campaign(first=15), None)
    r = R.run(DAY, apply=True, env={"RIVERWELL_SLACK_BOT_TOKEN": "xoxb-1"})
    assert r["ok"] is False and r["posted"] is False and "REPORT_CHANNEL" in r["error"]
    r = R.run(DAY, apply=False, env={})
    assert r["ok"] and not r["posted"] and r["numbers"]["sellers"]["sent"] == 475
    R.collect = lambda day, settings, env, get=None: (campaign(parked=[{"lead": "p"}] * 3), campaign(first=15), None)
    n = R.run(DAY, apply=False, env={})["numbers"]["sellers"]
    assert n["followups_parked"] == 3 and "parked" not in n and n["followups_waiting"] == 0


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
    print(f"all {len(TESTS)} riverwell_daily tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
