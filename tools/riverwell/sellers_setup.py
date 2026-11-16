"""Riverwell seller campaigns on Smartlead: the setup and its read-back (Luka 2026-11-13).

Pauses Nairon's six active campaigns, gives the seller campaigns their pool
(whole Google domains, 20 emails a day per mailbox) and gives the three seller
campaigns one shape: opener on day 0, follow-up on day 3, every day, in the
recipient's hours. The setup itself never starts a campaign; `start` is its
own command, and a real seller campaign starts only with `--go-by` (who
approved the sample: Mahan's go).

  python3 -m tools.riverwell.sellers_setup            # dry: every change it would make
  python3 -m tools.riverwell.sellers_setup --apply    # makes them, each one read back
  python3 -m tools.riverwell.sellers_setup readback   # the live state, read-only
  python3 -m tools.riverwell.sellers_setup start --campaign riverwell/dev-sellers [--apply]
  python3 -m tools.riverwell.sellers_setup start --campaign riverwell/sellers --go-by NAME [--apply]
  python3 -m tools.riverwell.sellers_setup --selftest

Safe to run twice: each step reads the live value first and writes only a
difference. The provider's `_request` has no dry-run guard, so every write
below sits behind this module's own `apply` check.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

RUNS = Path(__file__).resolve().parent / "runs"

# Nairon's six ACTIVE campaigns on 2026-11-13 (content, podcast, mentorship lanes).
NAIRON_ACTIVE = {
    "4091660": "content/Leasing/L1/Agent/11-250/advice",
    "4091656": "content/Leasing/L2/Manager/11-250/advice",
    "4091652": "podcast/Leasing/L3/Head/11-250/guest-invite",
    "4091649": "content/Leasing/L4/C-suite/11-250/advice",
    "4091647": "mentorship/Leasing/L4/C-suite/11-250/advice",
    "4091646": "podcast/Leasing/L4/C-suite/11-250/guest-invite",
}

# The pool: whole Google domains. The first two were already on riverwell/sellers;
# the eight after them moved from Nairon on 2026-11-13 (reputation 99-100%).
# Left out on purpose: getnairon.com (pulled for spam), naironpartners.com
# (riverwell/buyers), naironteam.com (3 mailboxes, not a whole domain) and
# every Microsoft domain (they ramp slowly).
SELLER_DOMAINS = ("nairongroup.com", "naironglobal.com")
MOVED_DOMAINS = ("naironapp.com", "naironbase.com", "naironco.com", "naironhub.com",
                 "naironinc.com", "naironnetwork.com", "naironstudio.com", "naironsystems.com")
# On InboxKit's high-bounce list (over its 7% line) on 2026-11-13.
HELD_BACK = {"luka@naironnetwork.com": "InboxKit bounce rate 7.7%",
             "luka.eric@naironstudio.com": "InboxKit bounce rate 7.1%"}
MIN_REPUTATION = 90
# Since 2026-11-16 every mailbox serves Riverwell, buyers and sellers alike (Luka: "ALL emails will be used
# for riverwell. no more nairon pm outreach", "100% capacity for riverwell", "all mailboxes can be for
# sellers and buyers"). getnairon.com stays out: pulled for spam in October.
POOL_EXCLUDED_DOMAINS = ("getnairon.com",
                         # Cancelled at InboxKit 2026-11-16 (deliverability report: 7 on the Spamhaus DBL, 7 Microsoft
                         # domains with only weak mailboxes left): never back in the pool.
                         'naironapp.com', 'naironco.com', 'naironconnect.com', 'naironedge.com', 'naironflow.com', 'naironglobal.com', 'naironhub.com', 'naironinc.com', 'naironnetwork.com', 'naironpoint.com', 'naironscale.com', 'naironsquad.com', 'naironstudio.com', 'naironwave.com')
# Single mailboxes cancelled 2026-11-16 (Microsoft, spam saves over 4% or reputation under 93%), and the four
# Microsoft admin mailboxes kept only so their domain's good mailboxes survive (cancelling an admin deletes the
# domain): none of them sends.
NOT_SENDING = {'l.eric@nairondesk.com', 'l.eric@naironops.com', 'l.eric@naironpath.com', 'l.eric@naironteams.com', 'luka.e@nairondesk.com', 'luka.e@naironhouse.com', 'luka.eric@naironbridge.com', 'luka.eric@naironcrew.com', 'luka.eric@naironhouse.com', 'luka.eric@naironhq.com', 'luka.eric@naironops.com', 'luka.eric@naironpath.com', 'luka.eric@naironworks.com', 'lukaeric@naironbridge.com', 'lukaeric@naironcrew.com', 'lukaeric@nairondesk.com', 'lukaeric@naironhouse.com', 'lukaeric@naironops.com', 'lukaeric@naironpath.com', 'lukaeric@naironworks.com', 'luka@naironbridge.com', 'luka@nairondesk.com', 'luka@naironhq.com', 'luka@naironpath.com'}
# Tier 3 (2026-11-16 report, Luka: "#3 at light volume"): 5 a day.
LIGHT_VOLUME = {'l.eric@naironhouse.com', 'l.eric@naironpartners.com', 'l.eric@naironworks.com', 'luka.e@naironbridge.com', 'luka.e@naironcrew.com', 'luka.e@naironops.com', 'luka.e@naironpartners.com', 'luka.e@naironworks.com', 'luka.eric@naironpartners.com', 'luka.eric@naironteams.com', 'luka@naironcrew.com', 'luka@naironpartners.com', 'luka@naironteams.com', 'luka@naironworks.com', 'lukaeric@naironpartners.com', 'lukaeric@naironteams.com'}
LIGHT_DAILY_LIMIT = 5
# Per mailbox type (Luka: "MS 15, Google 25"). Microsoft steps up from 5: 10 now, 15 once three days of
# sending at 10 show no bounce trouble (set OUTLOOK_DAILY_LIMIT to 15 and re-run --apply).
GOOGLE_DAILY_LIMIT = 25
OUTLOOK_DAILY_LIMIT = 10
BUYERS_CAMPAIGN = ("4439088", "riverwell/buyers")


def daily_limit(raw: dict) -> int:
    if str(raw.get("from_email") or "").lower() in LIGHT_VOLUME:
        return LIGHT_DAILY_LIMIT
    return OUTLOOK_DAILY_LIMIT if str(raw.get("type") or "").upper() == "OUTLOOK" else GOOGLE_DAILY_LIMIT
DEV_SENDERS = ("luka@naironsystems.com", "luka@naironbase.com")   # naironapp.com cancelled 2026-11-16

EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]            # Smartlead: 0 = Sunday
EMAIL_GAP_MIN = 12
DAILY_TARGET = 300                           # new sellers a day until Luka changes it
CAMPAIGNS = (
    {"name": "riverwell/sellers", "timezone": "America/Chicago", "start": "08:00", "end": "18:00",
     "senders": "pool", "max_new": DAILY_TARGET},
    {"name": "riverwell/sellers-me", "timezone": "Asia/Dubai", "start": "09:00", "end": "18:00",
     "senders": "pool", "max_new": DAILY_TARGET},
    {"name": "riverwell/dev-sellers", "timezone": "America/Chicago", "start": "08:00", "end": "18:00",
     "senders": "dev", "max_new": 50},
)
# Our after-semantics: wait 3 days after the opener, nothing after the follow-up.
STEP_DELAYS_AFTER = [3, 0]
STEP_COPY = [("{{subject_1}}", "{{email_1}}"), ("", "{{email_2}}")]
# HTML, not plain text: the Riverwell signature is a table with images.
# Follow-ups get half of a day's sends so a day-3 follow-up is not pushed back
# by 300 new openers. Out-of-office replies restart the lead, as on Nairon's.
SETTINGS = {
    "send_as_plain_text": False,
    "track_settings": ["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"],
    "stop_lead_settings": "REPLY_TO_AN_EMAIL",
    "enable_ai_esp_matching": True,
    "follow_up_percentage": 50,
    "out_of_office_detection_settings": {"ignoreOOOasReply": False, "autoCategorizeOOO": False,
                                         "autoReactivateOOO": True},
    "ai_categorisation_options": [6],
}


# ─────────────────────────────────────────────────────────────── pure parts

def reputation(raw: dict) -> int:
    value = (raw.get("warmup_details") or {}).get("warmup_reputation")
    try:
        return int(str(value).rstrip("%"))
    except (TypeError, ValueError):
        return -1


def pick_pool(accounts: dict[str, dict]) -> tuple[list[str], dict[str, str]]:
    """(the pool, why each mailbox on a pool domain was left out). `accounts`
    is email -> the raw Smartlead mailbox."""
    pool, left_out = [], {}
    for email in sorted(accounts):
        raw = accounts[email]
        if email.split("@")[-1] in POOL_EXCLUDED_DOMAINS or email in NOT_SENDING:
            continue
        if email in HELD_BACK:
            left_out[email] = HELD_BACK[email]
        elif reputation(raw) < MIN_REPUTATION:
            left_out[email] = f"warm-up reputation {reputation(raw)}% is under {MIN_REPUTATION}%"
        elif not (raw.get("is_smtp_success") and raw.get("is_imap_success")):
            left_out[email] = "mailbox connection is failing"
        else:
            pool.append(email)
    return pool, left_out


def schedule_for(spec: dict) -> dict:
    return {"timezone": spec["timezone"], "days_of_the_week": EVERY_DAY,
            "start_hour": spec["start"], "end_hour": spec["end"],
            "min_time_btw_emails": EMAIL_GAP_MIN, "max_new_leads_per_day": spec["max_new"]}


def sequence_state(raw_sequences: list[dict]) -> list[tuple[int, str, str]]:
    """[(delay before the step in days, subject, body)] in step order: the
    shape Smartlead stores (its delays count the wait BEFORE a step)."""
    ordered = sorted(raw_sequences or [], key=lambda s: int(s.get("seq_number") or 0))
    return [(int((s.get("seq_delay_details") or {}).get("delay_in_days") or 0),
             s.get("subject") or "", s.get("email_body") or "") for s in ordered]


def wanted_sequence() -> list[tuple[int, str, str]]:
    from tools.ingest.smartlead import to_smartlead_delays
    before = to_smartlead_delays(STEP_DELAYS_AFTER)
    return [(before[i], subject, body) for i, (subject, body) in enumerate(STEP_COPY)]


def schedule_state(camp: dict) -> dict:
    cron = camp.get("scheduler_cron_value") or {}
    return {"timezone": cron.get("tz"), "days_of_the_week": sorted(cron.get("days") or []),
            "start_hour": cron.get("startHour"), "end_hour": cron.get("endHour"),
            "min_time_btw_emails": camp.get("min_time_btwn_emails"),
            "max_new_leads_per_day": camp.get("max_leads_per_day")}


def settings_diff(camp: dict) -> dict:
    from tools.ingest.smartlead import _write_verified
    return {k: v for k, v in SETTINGS.items() if not _write_verified(v, camp.get(k))}


# ─────────────────────────────────────────────────────────────── the work

class Setup:
    def __init__(self, sl, apply: bool) -> None:
        self.sl, self.apply = sl, apply
        self.actions: list[dict] = []

    def note(self, what: str, **detail) -> None:
        self.actions.append({"what": what, "applied": self.apply, **detail})
        print(("did: " if self.apply else "would: ") + what)

    def raw_accounts(self) -> dict[str, dict]:
        self.sl._accounts_cache.clear()
        return {email: a.raw for email, a in self.sl.accounts(warmup_stats=False).items()}

    def pause_nairon(self) -> None:
        for cid, name in NAIRON_ACTIVE.items():
            camp = self.sl._request("GET", f"/campaigns/{cid}") or {}
            if camp.get("name") != name:
                raise SystemExit(f"REFUSED: campaign {cid} is named {camp.get('name')!r}, expected {name!r}")
            status = str(camp.get("status") or "").upper()
            if status == "PAUSED":
                continue
            if status != "ACTIVE":
                raise SystemExit(f"REFUSED: {name} is {status}, expected ACTIVE or PAUSED")
            self.note(f"pause {name} ({cid})")
            if self.apply:
                self.sl._set_status(cid, "PAUSED")
                after = str((self.sl._request("GET", f"/campaigns/{cid}") or {}).get("status") or "").upper()
                if after != "PAUSED":
                    raise SystemExit(f"FAILED: {name} reads back {after} after the pause")

    def set_limits(self, pool: list[str], accounts: dict[str, dict]) -> None:
        for email in pool:
            now, want = accounts[email].get("message_per_day"), daily_limit(accounts[email])
            if now == want:
                continue
            self.note(f"daily limit {email}: {now} -> {want}")
            if self.apply:
                self.sl.set_daily_limit(email, want)

    def attach_buyers(self, pool: list[str]) -> None:
        """riverwell/buyers is ACTIVE and keeps its own copy, sequence and
        schedule: the pool is only added to its senders (adding a sender
        never pauses a Smartlead campaign)."""
        cid, name = BUYERS_CAMPAIGN
        camp = self.sl._request("GET", f"/campaigns/{cid}") or {}
        if camp.get("name") != name:
            raise SystemExit(f"REFUSED: campaign {cid} is named {camp.get('name')!r}, expected {name!r}")
        attached = {str(a.get("from_email") or "").lower()
                    for a in self.sl._request("GET", f"/campaigns/{cid}/email-accounts") or []}
        missing = [e for e in pool if e not in attached]
        if missing:
            self.note(f"{name} ({cid}): attach {len(missing)} mailboxes ({len(attached)} already on it)")
            if self.apply:
                self.sl.assign_accounts(cid, missing)
                after = str((self.sl._request("GET", f"/campaigns/{cid}") or {}).get("status") or "").upper()
                if after != str(camp.get("status") or "").upper():
                    raise SystemExit(f"FAILED: {name} went {camp.get('status')} -> {after} after the attach")

    def find(self, name: str) -> str | None:
        self.sl.invalidate()
        hits = [c for c in self.sl.campaigns() if c.name == name and c.status != "stopped"]
        if len(hits) > 1:
            raise SystemExit(f"REFUSED: {len(hits)} campaigns are named {name}")
        return hits[0].id if hits else None

    def ensure_campaign(self, spec: dict, senders: list[str]) -> None:
        from tools.ingest.provider import Step, Variant
        name = spec["name"]
        steps = [Step(delay_after_days=d, variants=(Variant(s, b),))
                 for d, (s, b) in zip(STEP_DELAYS_AFTER, STEP_COPY)]
        cid = self.find(name)
        if cid is None:
            self.note(f"create {name} as a draft: {spec['timezone']} {spec['start']}-{spec['end']} every day, "
                      f"2 steps, {len(senders)} mailboxes")
            if self.apply:
                made = self.sl.create_campaign(name, {"steps": steps, "settings": SETTINGS,
                                                      "schedule": schedule_for(spec), "senders": senders})
                print(f"  created {name} = {made.id}")
            return
        camp = self.sl._request("GET", f"/campaigns/{cid}") or {}
        status = str(camp.get("status") or "").upper()
        if status == "ACTIVE":
            raise SystemExit(f"REFUSED: {name} ({cid}) is ACTIVE; this setup only edits a campaign that is not sending")
        patch = settings_diff(camp)
        have, want = schedule_state(camp), schedule_for(spec)
        if have != want:
            patch.update(want)
        if patch:
            self.note(f"{name} ({cid}): set {', '.join(sorted(patch))}", patch=patch)
            if self.apply:
                result = self.sl.update_campaign(cid, patch)
                if result.get("unverified"):
                    raise SystemExit(f"FAILED: {name} did not take {result['unverified']}")
        sequences = self.sl._request("GET", f"/campaigns/{cid}/sequences") or []
        if sequence_state(sequences) != wanted_sequence():
            leads = sum(self.sl.lead_status_counts(cid).values())
            if leads:
                raise SystemExit(f"REFUSED: {name} holds {leads} leads; its sequence is not replaced under them")
            self.note(f"{name} ({cid}): sequence {len(sequences)} steps -> 2 (opener day 0, follow-up day 3)")
            if self.apply:
                self.sl.set_sequence(cid, steps)
                after = sequence_state(self.sl._request("GET", f"/campaigns/{cid}/sequences") or [])
                if after != wanted_sequence():
                    raise SystemExit(f"FAILED: {name} sequence reads back {after}")
        attached = {str(a.get("from_email") or "").lower()
                    for a in self.sl._request("GET", f"/campaigns/{cid}/email-accounts") or []}
        missing = [e for e in senders if e not in attached]
        if missing:
            self.note(f"{name} ({cid}): attach {len(missing)} mailboxes ({len(attached)} already on it)")
            if self.apply:
                self.sl.assign_accounts(cid, missing)

    def run(self) -> None:
        accounts = self.raw_accounts()
        pool, left_out = pick_pool(accounts)
        missing_dev = [e for e in DEV_SENDERS if e not in pool]
        if missing_dev:
            raise SystemExit(f"REFUSED: dev senders not in the pool: {missing_dev}")
        print(f"pool: {len(pool)} mailboxes on {len({e.split('@')[1] for e in pool})} domains; "
              f"left out: {left_out or 'none'}")
        self.pause_nairon()
        self.set_limits(pool, accounts)
        for spec in CAMPAIGNS:
            self.ensure_campaign(spec, pool if spec["senders"] == "pool" else list(DEV_SENDERS))
        self.attach_buyers(pool)


def start_refusal(name: str, status: str, leads: int, go_by: str) -> str | None:
    """Why a campaign may not be started, or None. Pure."""
    if name not in {c["name"] for c in CAMPAIGNS}:
        return f"{name} is not a seller campaign"
    if name != "riverwell/dev-sellers" and not go_by.strip():
        return f"{name} emails real sellers: it starts only with --go-by NAME (who approved the sample)"
    if status == "ACTIVE":
        return f"{name} is already ACTIVE"
    if status not in ("DRAFTED", "PAUSED"):
        return f"{name} is {status}"
    if not leads:
        return f"{name} holds no leads: add the checked batch first"
    return None


def start(sl, name: str, go_by: str, apply: bool) -> int:
    sl.invalidate()
    hits = [c for c in sl.campaigns() if c.name == name and c.status != "stopped"]
    if len(hits) != 1:
        sys.exit(f"REFUSED: {len(hits)} campaigns are named {name}")
    cid = hits[0].id
    status = str((sl._request("GET", f"/campaigns/{cid}") or {}).get("status") or "").upper()
    leads = sum(sl.lead_status_counts(cid).values())
    why = start_refusal(name, status, leads, go_by)
    if why:
        sys.exit(f"REFUSED: {why}")
    print(f"{name} ({cid}): {status}, {leads} leads -> {'starting' if apply else 'would start'}"
          + (f" (go by {go_by})" if go_by else ""))
    if apply:
        sl._set_status(cid, "START")
        after = str((sl._request("GET", f"/campaigns/{cid}") or {}).get("status") or "").upper()
        print(f"{name} now reads {after}")
        write_report("start", {"campaign": name, "id": cid, "leads": leads, "go_by": go_by, "status_after": after})
        return 0 if after == "ACTIVE" else 1
    print("DRY RUN: nothing was started. Re-run with --apply.")
    return 0


def readback(sl) -> dict:
    """The live state, read-only: what item 1's check reads."""
    sl.invalidate()
    sl._accounts_cache.clear()
    accounts = {email: a.raw for email, a in sl.accounts(warmup_stats=False).items()}
    out: dict = {"nairon": [], "campaigns": []}
    for cid, name in NAIRON_ACTIVE.items():
        camp = sl._request("GET", f"/campaigns/{cid}") or {}
        out["nairon"].append({"id": cid, "name": camp.get("name"), "status": camp.get("status")})
    others = [c for c in sl.campaigns() if c.status == "active"]
    out["active_now"] = sorted(c.name or "" for c in others)
    by_name = {c.name: c.id for c in sl.campaigns() if c.status != "stopped"}
    for spec in CAMPAIGNS:
        cid = by_name.get(spec["name"])
        if not cid:
            out["campaigns"].append({"name": spec["name"], "missing": True})
            continue
        camp = sl._request("GET", f"/campaigns/{cid}") or {}
        senders = sorted(str(a.get("from_email") or "").lower()
                         for a in sl._request("GET", f"/campaigns/{cid}/email-accounts") or [])
        limits = sorted({accounts.get(e, {}).get("message_per_day") for e in senders}, key=str)
        out["campaigns"].append({
            "id": cid, "name": camp.get("name"), "status": camp.get("status"),
            "schedule": schedule_state(camp),
            "sequence": sequence_state(sl._request("GET", f"/campaigns/{cid}/sequences") or []),
            "plain_text": camp.get("send_as_plain_text"),
            "follow_up_percentage": camp.get("follow_up_percentage"),
            "mailboxes": len(senders),
            "domains": sorted({e.split("@")[1] for e in senders}),
            "daily_limits": limits,
            "min_reputation": min((reputation(accounts.get(e, {})) for e in senders), default=None),
            "leads": sl.lead_status_counts(cid),
            "matches_setup": (schedule_state(camp) == schedule_for(spec) and not settings_diff(camp)
                              and sequence_state(sl._request("GET", f"/campaigns/{cid}/sequences") or [])
                              == wanted_sequence()),
        })
    return out


def print_readback(state: dict) -> None:
    print("Nairon campaigns:")
    for row in state["nairon"]:
        print(f"  {row['id']}  {row['status']:8}  {row['name']}")
    print(f"ACTIVE campaigns on the account now: {state['active_now']}")
    for c in state["campaigns"]:
        if c.get("missing"):
            print(f"{c['name']}: MISSING")
            continue
        s = c["schedule"]
        print(f"{c['name']} ({c['id']}): status {c['status']} · leads {c['leads'] or 0}")
        print(f"  schedule: {s['timezone']} {s['start_hour']}-{s['end_hour']} days {s['days_of_the_week']} · "
              f"gap {s['min_time_btw_emails']} min · max new leads/day {s['max_new_leads_per_day']}")
        print("  sequence: " + " | ".join(f"day +{d}: subject {sub!r} body {body!r}" for d, sub, body in c["sequence"]))
        print(f"  mailboxes: {c['mailboxes']} on {len(c['domains'])} domains {c['domains']}")
        print(f"  per-mailbox daily limit: {c['daily_limits']} · lowest warm-up reputation {c['min_reputation']}% · "
              f"plain text {c['plain_text']} · follow-up share {c['follow_up_percentage']}%")
        print(f"  matches the setup: {c['matches_setup']}")


def write_report(label: str, body: dict) -> Path:
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{dt.datetime.now().strftime('%Y-%m-%d-%H%M%S')}-sellers-setup-{label}.json"
    out.write_text(json.dumps({"label": f"sellers-setup-{label}", **body}, indent=1, default=str), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tools.riverwell.sellers_setup")
    p.add_argument("cmd", nargs="?", choices=["readback", "start"])
    p.add_argument("--campaign")
    p.add_argument("--go-by", default="")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args(argv)
    if a.selftest:
        from tools.riverwell.test_sellers_setup import run
        return run()
    from tools.ingest import provider
    sl = provider.get(dry_run=not a.apply, name="smartlead")
    if a.cmd == "readback":
        state = readback(sl)
        print_readback(state)
        print(f"report: {write_report('readback', state)}")
        return 0
    if a.cmd == "start":
        if not a.campaign:
            sys.exit("start needs --campaign NAME")
        return start(sl, a.campaign, a.go_by, a.apply)
    setup = Setup(sl, a.apply)
    setup.run()
    print(f"{len(setup.actions)} change(s) {'made' if a.apply else 'planned'}")
    print(f"report: {write_report('apply' if a.apply else 'dry', {'actions': setup.actions})}")
    if not a.apply:
        print("DRY RUN: nothing was changed. Re-run with --apply.")
    return 0


if __name__ == "__main__":
    from tools import observe
    sys.exit(observe.run(main, tool="riverwell.sellers_setup"))
