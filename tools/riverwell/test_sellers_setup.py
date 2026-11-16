"""Tests for tools/riverwell/sellers_setup.py. No network: pure parts only.

  python3 -m tools.riverwell.test_sellers_setup
"""
from __future__ import annotations

import sys

from tools.riverwell import sellers_setup as s


def _check(name: str, ok: bool, failures: list[str]) -> None:
    print(("  ok   " if ok else "  FAIL ") + name)
    if not ok:
        failures.append(name)


def _mailbox(rep: str = "100%", ok: bool = True, per_day: int = 10, kind: str = "SMTP") -> dict:
    return {"warmup_details": {"warmup_reputation": rep}, "is_smtp_success": ok, "is_imap_success": ok,
            "message_per_day": per_day, "type": kind}


def run() -> int:
    failures: list[str] = []
    print("sellers_setup: the pool")
    accounts = {
        "luka@naironsystems.com": _mailbox(),
        "luka@nairongroup.com": _mailbox("99%"),
        "luka@naironbase.com": _mailbox("89%"),            # under the reputation line
        "luka.e@naironbase.com": _mailbox(ok=False),       # connection failing
        "luka@getnairon.com": _mailbox(),                  # pulled for spam: never in the pool
        "luka@naironapp.com": _mailbox(),                  # cancelled 2026-11-16 (Spamhaus DBL)
        "luka@naironflow.com": _mailbox(kind="OUTLOOK"),   # cancelled 2026-11-16 (weak Microsoft domain)
        "luka.eric@naironcrew.com": _mailbox(kind="OUTLOOK"),   # single Microsoft mailbox cancelled
        "luka@naironhq.com": _mailbox(kind="OUTLOOK"),     # admin kept so its domain survives: never sends
        "luka@naironpartners.com": _mailbox(),             # buyers' domain: in the pool since 2026-11-16
        "luka@naironteam.com": _mailbox(),
        "l.eric@naironhq.com": _mailbox("95%", kind="OUTLOOK"),   # Microsoft: in the pool since 2026-11-16
    }
    pool, left_out = s.pick_pool(accounts)
    _check("every mailbox that passes the rules, none cancelled or kept only as a domain admin (2026-11-16)",
           pool == ["l.eric@naironhq.com", "luka@nairongroup.com", "luka@naironpartners.com",
                    "luka@naironsystems.com", "luka@naironteam.com"], failures)
    _check("each left-out mailbox carries its reason",
           set(left_out) == {"luka@naironbase.com", "luka.e@naironbase.com"}
           and "89%" in left_out["luka@naironbase.com"] and "connection" in left_out["luka.e@naironbase.com"], failures)
    _check("getnairon.com and the cancelled mailboxes never enter the pool",
           not any(e in pool + list(left_out) for e in ("luka@getnairon.com", "luka@naironapp.com",
                                                         "luka@naironflow.com", "luka.eric@naironcrew.com",
                                                         "luka@naironhq.com")), failures)
    _check("14 domains cancelled whole, 20 single mailboxes plus 4 quiet admins never send",
           len(s.POOL_EXCLUDED_DOMAINS) == 15 and len(s.NOT_SENDING) == 24
           and all(e.split("@")[1] not in s.POOL_EXCLUDED_DOMAINS for e in s.NOT_SENDING), failures)
    _check("tier 3 sends light: 5 a day, Google or Microsoft",
           s.daily_limit({"from_email": "luka@naironpartners.com", "type": "SMTP"}) == 5
           and s.daily_limit({"from_email": "luka@naironcrew.com", "type": "OUTLOOK"}) == 5
           and not (s.LIGHT_VOLUME & s.NOT_SENDING), failures)
    _check("daily limit by type: Google 25, Microsoft 10 (15 after three clean days)",
           s.daily_limit(_mailbox()) == 25 and s.daily_limit(_mailbox(kind="OUTLOOK")) == 10, failures)
    _check("eight moved domains plus the two already on sellers",
           len(s.MOVED_DOMAINS) == 8 and len(set(s.MOVED_DOMAINS + s.SELLER_DOMAINS)) == 10, failures)
    _check("a missing reputation reads as failing, never as healthy", s.reputation({}) == -1, failures)

    print("sellers_setup: the campaign shape")
    want = s.wanted_sequence()
    _check("two steps: opener on day 0, follow-up 3 days later, threaded (blank subject)",
           want == [(0, "{{subject_1}}", "{{email_1}}"), (3, "", "{{email_2}}")], failures)
    raw = [{"seq_number": 2, "seq_delay_details": {"delay_in_days": 3}, "subject": "", "email_body": "{{email_2}}"},
           {"seq_number": 1, "seq_delay_details": {"delay_in_days": 0}, "subject": "{{subject_1}}",
            "email_body": "{{email_1}}"}]
    _check("sequence_state sorts by step and matches the wanted shape", s.sequence_state(raw) == want, failures)
    _check("the old 3-step sequence does not match",
           s.sequence_state(raw + [{"seq_number": 3, "seq_delay_details": {"delay_in_days": 5},
                                    "subject": "", "email_body": "{{email_3}}"}]) != want, failures)
    spec = {c["name"]: c for c in s.CAMPAIGNS}
    us, me, dev = (s.schedule_for(spec[n]) for n in
                   ("riverwell/sellers", "riverwell/sellers-me", "riverwell/dev-sellers"))
    _check("sellers: America/Chicago 08:00-18:00, every day",
           (us["timezone"], us["start_hour"], us["end_hour"], us["days_of_the_week"])
           == ("America/Chicago", "08:00", "18:00", [0, 1, 2, 3, 4, 5, 6]), failures)
    _check("sellers-me: Asia/Dubai 09:00-18:00, every day",
           (me["timezone"], me["start_hour"], me["end_hour"], me["days_of_the_week"])
           == ("Asia/Dubai", "09:00", "18:00", [0, 1, 2, 3, 4, 5, 6]), failures)
    _check("dev-sellers mirrors sellers' schedule on two pool mailboxes",
           dev["timezone"] == us["timezone"] and dev["start_hour"] == us["start_hour"]
           and len(s.DEV_SENDERS) == 2 and all(e.split("@")[1] in s.MOVED_DOMAINS for e in s.DEV_SENDERS), failures)
    live = {"scheduler_cron_value": {"tz": "America/Chicago", "days": [6, 0, 1, 2, 3, 4, 5], "startHour": "08:00",
                                     "endHour": "18:00"}, "min_time_btwn_emails": 12, "max_leads_per_day": 300}
    _check("schedule_state reads Smartlead's own field names into the write shape", s.schedule_state(live) == us,
           failures)
    camp = {"send_as_plain_text": False, "track_settings": ["DONT_LINK_CLICK", "DONT_EMAIL_OPEN"],
            "stop_lead_settings": "REPLY_TO_AN_EMAIL", "enable_ai_esp_matching": True, "follow_up_percentage": 50,
            "out_of_office_detection_settings": {"ignoreOOOasReply": False, "autoCategorizeOOO": False,
                                                 "autoReactivateOOO": True, "reactivateOOOwithDelay": None},
            "ai_categorisation_options": [{"id": 6, "label": "Out Of Office"}]}
    _check("settings already right: nothing to write", s.settings_diff(camp) == {}, failures)
    _check("plain text on: the diff names it (the signature needs HTML)",
           s.settings_diff({**camp, "send_as_plain_text": True}) == {"send_as_plain_text": False}, failures)
    _check("six Nairon campaigns, none of them Riverwell's",
           len(s.NAIRON_ACTIVE) == 6 and not any(n.startswith("riverwell/") for n in s.NAIRON_ACTIVE.values()),
           failures)

    print("sellers_setup: starting a campaign")
    _check("the dev campaign starts with leads and no go",
           s.start_refusal("riverwell/dev-sellers", "DRAFTED", 10, "") is None, failures)
    _check("a real seller campaign never starts without --go-by",
           "go-by" in (s.start_refusal("riverwell/sellers", "DRAFTED", 300, "") or "")
           and "go-by" in (s.start_refusal("riverwell/sellers-me", "DRAFTED", 300, " ") or ""), failures)
    _check("with Mahan's go and leads it may start", s.start_refusal("riverwell/sellers", "DRAFTED", 300, "mahan") is None,
           failures)
    _check("an empty campaign never starts", "no leads" in (s.start_refusal("riverwell/dev-sellers", "DRAFTED", 0, "") or ""),
           failures)
    _check("buyers, Nairon's and any other campaign are refused",
           all(s.start_refusal(n, "DRAFTED", 5, "luka") for n in
               ("riverwell/buyers", "content/Leasing/L4/C-suite/11-250/advice", "")), failures)
    _check("an active or stopped campaign is refused",
           s.start_refusal("riverwell/dev-sellers", "ACTIVE", 5, "") and s.start_refusal("riverwell/dev-sellers", "STOPPED", 5, ""),
           failures)

    print(f"\n{'FAILED: ' + str(len(failures)) if failures else 'all sellers_setup checks passed'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(run())
