"""Riverwell outreach selftest: fake Smartlead and engine, no network.

  python3 -m tools.riverwell.test_outreach
"""
from __future__ import annotations

from tools.linkedin.engine_client import EngineRejected
from tools.riverwell import outreach as o


class FakeSmartlead:
    def __init__(self, holding=None, history=None):
        self.holding_map = holding or {}
        self.history = history or {}
        self.added, self.paused, self.posts = [], [], []

    def _resolve_lead_id(self, email):
        return f"lead-{email}" if email in self.history else None

    def _request(self, method, path, body=None):
        if method == "POST":
            self.posts.append((path, body))
            return {"ok": True}
        lead = path.split("/leads/")[1].split("/")[0].removeprefix("lead-")
        return {"history": self.history[lead]}

    def campaigns_holding(self, emails):
        return {e: set(self.holding_map[e]) for e in emails if e in self.holding_map}

    def add_lead(self, cid, lead):
        self.added.append((cid, lead))
        return True

    def pause_lead(self, cid, email):
        self.paused.append((cid, email))
        return True


class FakeEngine:
    def __init__(self, held=None, refuse=None):
        self.held = held or {}
        self.refuse = refuse
        self.orders, self.cancelled = [], []

    def holding(self, person_ids):
        return {p: self.held[p] for p in person_ids if p in self.held}

    def submit_order(self, order):
        if self.refuse:
            raise EngineRejected(self.refuse, code=self.refuse, status=409)
        self.orders.append(order)
        return {"state": "queued"}

    def cancel_order(self, **kw):
        self.cancelled.append(kw)
        return {}

    def get_order(self, key):
        return {"state": self.held.get(key)} if key in self.held else None


def row(**over):
    base = {"contact_id": "C001", "side": "buyer", "market": "US", "name": "Aanikh Kler",
            "company": "micro1", "email": "aanikh@micro1.ai",
            "linkedin_url": "https://www.linkedin.com/in/aanikh-kler/", "linkedin_seat": "luka-main",
            "subject_1": "data partners", "email_1": "Hi Aanikh,\n\nfirst email",
            "email_2": "second", "email_3": "third", "linkedin_note": "Hi Aanikh, quick one on data partners",
            "linkedin_message_1": "thanks for connecting", "linkedin_message_2": "last one", "approved": "yes"}
    base.update(over)
    return base


def run() -> int:
    failures: list[str] = []

    def check(label, cond):
        print(f"  {'PASS' if cond else 'FAIL'}  {label}")
        if not cond:
            failures.append(label)

    print("headers are matched case- and space-insensitively")
    check("'LinkedIn Message 1' -> linkedin_message_1", o.norm_key("LinkedIn Message 1") == "linkedin_message_1")
    check("'contact id' -> contact_id", o.norm_key(" contact id ") == "contact_id")

    print("an approved buyer row sends both channels, no Attio")
    sl, en = FakeSmartlead(), FakeEngine()
    res = o.send_rows([row()], sl, en, openhour=set(), now_ms=1)
    check("email added to riverwell/buyers", res[0]["email_result"] == "added"
          and sl.added[0][0] == o.SMARTLEAD["buyers"][0] and res[0]["email_campaign"] == "riverwell/buyers")
    check("all 4 email fields go as custom variables",
          set(sl.added[0][1]["custom_variables"]) == set(o.EMAIL_FIELDS) and sl.added[0][1]["first_name"] == "Aanikh")
    order = en.orders[0]
    check("LinkedIn order on Luka's seat, no Attio id, US timezone",
          order["campaignId"] == "li-riverwell-luka" and order["attioRecordId"] == ""
          and order["personId"] == "rw-C001" and order["recipientTimezone"] == "America/New_York")
    check("order key returned for stop", res[0]["linkedin_order_key"] == order["orderKey"] != "")
    check("public identifier keeps the URL's case", order["publicIdentifier"] == "aanikh-kler")
    sl, en = FakeSmartlead(), FakeEngine()
    o.send_rows([row(contact_id="C9", linkedin_url="https://linkedin.com/in/Aanikh-Kler")], sl, en,
                openhour={"aanikh-kler"}, now_ms=1)
    check("OpenHour match ignores case", not en.orders)

    print("unapproved rows are never sent")
    sl, en = FakeSmartlead(), FakeEngine()
    res = o.send_rows([row(approved="")], sl, en, openhour=set(), now_ms=1)
    check("no result, no lead, no order", res == [] and not sl.added and not en.orders)

    print("exclusions: Nairon campaigns, OpenHour list, repeats")
    sl, en = FakeSmartlead({"aanikh@micro1.ai": {"999"}}), FakeEngine()
    res = o.send_rows([row()], sl, en, openhour={"aanikh-kler"}, now_ms=1)
    check("email in a Nairon campaign is excluded", res[0]["email_result"] == "excluded:in_nairon_campaign" and not sl.added)
    check("LinkedIn on the OpenHour list is excluded", res[0]["linkedin_result"] == "excluded:openhour_list" and not en.orders)
    sl, en = FakeSmartlead({"aanikh@micro1.ai": {o.SMARTLEAD["buyers"][0]}}), FakeEngine({"rw-C001": {"queued"}})
    res = o.send_rows([row()], sl, en, openhour=set(), now_ms=1)
    check("already in riverwell/buyers: not added twice", res[0]["email_result"] == "already_enrolled" and not sl.added)
    check("already ordered: no second order", res[0]["linkedin_result"] == "already_ordered" and not en.orders)

    print("copy checks")
    sl, en = FakeSmartlead(), FakeEngine()
    res = o.send_rows([row(contact_id="C2", email_2="a — b", linkedin_note="x" * 281)], sl, en, openhour=set(), now_ms=1)
    check("em dash blocks the email", res[0]["email_result"] == "skipped:em_dash")
    check("a note over 280 characters blocks LinkedIn", res[0]["linkedin_result"] == "skipped:note_too_long")
    res = o.send_rows([row(contact_id="C3", email_1="Hi {{first_name}}", linkedin_seat="filip-main")],
                      sl, en, openhour=set(), now_ms=1)
    check("an unfilled variable blocks the email", res[0]["email_result"] == "skipped:unfilled_variable")
    check("an unknown seat blocks LinkedIn", res[0]["linkedin_result"] == "skipped:unknown_seat")
    check("nothing was sent for bad rows", not sl.added and not en.orders)

    print("a seller in the UAE goes to riverwell/sellers, Dubai time, Mahan's seat")
    sl, en = FakeSmartlead(), FakeEngine()
    res = o.send_rows([row(contact_id="S1", side="seller", market="UAE", linkedin_seat="mahan-main")],
                      sl, en, openhour=set(), now_ms=1)
    check("sellers campaign", sl.added[0][0] == o.SMARTLEAD["sellers"][0])
    check("Mahan's engine campaign, Asia/Dubai",
          en.orders[0]["campaignId"] == "li-riverwell-mahan" and en.orders[0]["recipientTimezone"] == "Asia/Dubai")

    print("an engine refusal is reported, not raised")
    sl, en = FakeSmartlead(), FakeEngine(refuse="order:seat_not_premium")
    res = o.send_rows([row()], sl, en, openhour=set(), now_ms=1)
    check("refused:<code>", res[0]["linkedin_result"] == "refused:order:seat_not_premium")

    print("stop: a reply on one channel stops the other")
    sl, en = FakeSmartlead(), FakeEngine()
    out = o.stop_contact(sl, en, side="buyers", email="A@x.com", order_key="k1", why="replied-email")
    check("email reply cancels LinkedIn only", out == {"email": "", "linkedin": "cancelled"}
          and en.cancelled[0]["code"] == "sequence:replied" and not sl.paused)
    sl, en = FakeSmartlead(), FakeEngine()
    out = o.stop_contact(sl, en, side="sellers", email="A@x.com", order_key="k1", why="replied-linkedin")
    check("LinkedIn reply pauses the email only", out == {"email": "paused", "linkedin": ""}
          and sl.paused == [(o.SMARTLEAD["sellers"][0], "a@x.com")] and not en.cancelled)
    sl, en = FakeSmartlead(), FakeEngine()
    out = o.stop_contact(sl, en, side="buyers", email="a@x.com", order_key="k1", why="manual")
    check("manual stops both", out == {"email": "paused", "linkedin": "cancelled"}
          and en.cancelled[0]["code"] == "sequence:order_cancelled")

    print("status: who replied where, and which stop to run")
    hist = {"a@x.com": [{"type": "SENT", "time": "2026-11-11T05:00:00Z"},
                        {"type": "REPLY", "time": "2026-11-11T09:00:00Z", "email_body": "<p>Sure, <b>Tuesday</b> works</p>"}],
            "b@x.com": [{"type": "SENT", "time": "2026-11-11T05:00:00Z"}]}
    sl, en = FakeSmartlead(history=hist), FakeEngine({"k-a": "invite_sent", "k-b": "replied", "k-c": "replied"})
    rows = [{"contact_id": "A", "email": "a@x.com", "email_campaign": "riverwell/buyers", "linkedin_order_key": "k-a"},
            {"contact_id": "B", "email": "b@x.com", "email_campaign": "riverwell/sellers", "linkedin_order_key": "k-b"},
            {"contact_id": "C", "linkedin_order_key": "k-c"},
            {"contact_id": "D", "email": "d@x.com"}]
    st = {r["contact_id"]: r for r in o.status_rows(rows, sl, en)}
    check("email reply with LinkedIn still running -> stop LinkedIn",
          st["A"]["email_replied"] == "yes" and st["A"]["next_step"] == "stop --why replied-email"
          and st["A"]["reply_preview"] == "Sure, Tuesday works" and st["A"]["emails_sent"] == "1")
    check("LinkedIn reply with email still running -> pause the email", st["B"]["next_step"] == "stop --why replied-linkedin")
    check("LinkedIn-only reply -> draft the answer", st["C"]["next_step"] == "draft the answer")
    check("a contact never sent is not listed", "D" not in st)

    print("find-emails picks rows with a name and a company domain, and no email yet")
    rows = [{"contact_id": "E1", "name": "Aanikh Kler", "website": "https://www.micro1.ai/", "email": ""},
            {"contact_id": "E2", "name": "Aanikh Kler", "domain": "micro1.ai", "email": "a@micro1.ai"},
            {"contact_id": "E3", "name": "Cher", "domain": "x.com"},
            {"contact_id": "E4", "first_name": "Luna", "last_name": "Aizarani", "domain": "mercor.com"},
            {"contact_id": "", "name": "No Id", "domain": "x.com"}]
    t = o.email_targets(rows)
    check("targets: E1 (website stripped to domain) and E4 only",
          [r["contact_id"] for r in t] == ["E1", "E4"] and t[0]["_domain"] == "micro1.ai" and t[1]["_last"] == "Aizarani")

    print("reply answers their latest email reply, in the same thread")
    sent1 = {"type": "SENT", "time": "2026-11-10T09:00:00Z", "stats_id": "s1", "message_id": "<m1>"}
    rep1 = {"type": "REPLY", "time": "2026-11-11T10:00:00Z", "stats_id": "s1", "message_id": "<r1>",
            "email_body": "<p>old</p>", "to": "luka@naironpartners.com"}
    rep2 = {"type": "REPLY", "time": "2026-11-12T10:00:00Z", "stats_id": "s1", "message_id": "<r2>",
            "email_body": "<p>Sure, Thursday?</p>", "to": "luka@naironpartners.com"}
    sl = FakeSmartlead(history={"a@x.com": [sent1, rep2, rep1], "b@x.com": [sent1],
                                "c@x.com": [sent1, rep1, {"type": "SENT", "time": None}]})
    text = "Hi Ana,\n\nThursday works.\nLuka"
    r = o.reply_contact(sl, side="buyers", email="A@x.com", text=text, apply=False)
    check("dry: would send, nothing posted, their latest reply named",
          r["result"] == "dry:would_send" and not sl.posts and r["their_reply_at"] == rep2["time"])
    r = o.reply_contact(sl, side="buyers", email="a@x.com", text=text, cc="mahan@x.com", apply=True)
    path, body = sl.posts[0]
    check("apply: posts reply-email-thread on the buyers campaign", r["result"] == "sent"
          and path == f"/campaigns/{o.SMARTLEAD['buyers'][0]}/reply-email-thread")
    check("threads on their LATEST reply (not the older one)", body["reply_message_id"] == "<r2>"
          and body["email_stats_id"] == "s1" and body["reply_email_body"] == "<p>Sure, Thursday?</p>")
    check("text goes as plain HTML paragraphs, no signature, cc kept",
          body["email_body"] == "<p>Hi Ana,</p><p>Thursday works.<br>Luka</p>" and body["add_signature"] is False
          and body["cc"] == "mahan@x.com")
    sl.posts.clear()
    check("no reply from them -> refused", o.reply_contact(sl, side="buyers", email="b@x.com", text=text,
                                                         apply=True)["result"] == "refused:no_reply_in_thread")
    check("our answer already queued -> refused, never twice", o.reply_contact(
        sl, side="buyers", email="c@x.com", text=text, apply=True)["result"] == "refused:already_answered")
    check("not in Smartlead -> refused", o.reply_contact(sl, side="buyers", email="z@x.com", text=text,
                                                       apply=True)["result"] == "refused:not_in_smartlead")
    check("em dash in the answer -> refused", o.reply_contact(sl, side="buyers", email="a@x.com", text="a — b",
                                                            apply=True)["result"] == "refused:em_dash")
    check("nothing posted for any refusal", not sl.posts)

    print("network: one lookup through the engine, waiting out a short too_soon once")
    class NetEngine:
        def __init__(self, answers):
            self.answers, self.calls = list(answers), []
        def network_lookup(self, seat, kind, target, by):
            self.calls.append((seat, kind, target, by))
            return self.answers.pop(0)
    ok = {"status": "ok", "seat": "luka-main", "kind": "person", "target": "ishwinder-bawa", "name": "Ishwinder Bawa",
          "distance": "SECOND_DEGREE", "sharedCount": 1,
          "people": [{"name": "Saeed Amidi", "headline": "Founder & CEO, Plug and Play", "publicIdentifier": "saeedamidi"}]}
    slept = []
    eng = NetEngine([{"status": "refused", "reason": "too_soon", "retryAfterSeconds": 40}, ok])
    got = o.network_lookup(eng, seat="luka-main", kind="person", target="x", sleep=slept.append)
    check("too_soon waited once, then answered", got is ok and slept == [41] and len(eng.calls) == 2)
    eng = NetEngine([{"status": "refused", "reason": "daily_cap", "retryAfterSeconds": 3600}])
    got = o.network_lookup(eng, seat="luka-main", kind="person", target="x", sleep=slept.append)
    check("any other refusal comes straight back", got["reason"] == "daily_cap" and len(eng.calls) == 1)
    rows = o.network_rows(ok)
    check("rows: degree in words, the mutual with a LinkedIn link",
          rows == [{"seat": "luka-main", "kind": "person", "target": "ishwinder-bawa", "target_name": "Ishwinder Bawa",
                    "degree": "2nd", "shared": 1, "person": "Saeed Amidi", "headline": "Founder & CEO, Plug and Play",
                    "linkedin_url": "https://www.linkedin.com/in/saeedamidi"}])
    check("no one found: one row saying so", o.network_rows({**ok, "people": []})[0]["person"] == "")

    print("engine campaign rows")
    r = o.campaign_row("luka-main", None)
    check("not live, note variant, no approval stamp", r["live"] is False and r["variant"] == "note" and "copyApprovedAt" not in r)

    print("\nall checks passed" if not failures else f"\n{len(failures)} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(run())
