"""
Our 2-minute reply check for Microsoft senders (Luka chose option (b),
2026-10-08). Smartlead looks for replies on Outlook mailboxes only every
30-60 minutes; the reply promise is 5. Every 2 minutes (EventBridge ->
the ingest Lambda, kind "inbox_check") this reads the Outlook sender
mailboxes of LIVE campaigns through InboxKit (`list_email_threads`, read
only), finds messages from leads of those campaigns that Smartlead has not
detected yet, and runs each one through the normal webhook path
(`events.handle`, source smartlead, the EMAIL_REPLY shape `dev_relay`
builds): Jev, Attio, the reply agent, exactly like a Smartlead webhook.

- Which mailboxes: Smartlead accounts of type OUTLOOK that send for an
  ACTIVE campaign (`INBOX_CHECK_MAILBOXES` / `INBOX_CHECK_CAMPAIGNS` pin
  them, dev). Mailbox -> InboxKit uid by address. Discovery is cached 30
  min, the uid map 6 h, each campaign's lead list 30 min.
- Which messages: received after the mailbox's cursor (first run: the last
  15 minutes), from a lead of a campaign the mailbox sends for. Matching:
  the exact address; no exact hit, the campaigns' lead lists are read again
  (once a run, past the cache: a lead added since it was built, 2026-10-08)
  and the exact address tried again; only then the same base address
  without its +tag, several of those told apart by subject.
- Skipped when the reply's subject is none of our SENT subjects to that
  lead, when Smartlead already has the reply (a REPLY within 3 minutes, or
  the same Message-ID), or when the lead has no SENT to answer.
- The agent answers through reply-email-thread with our SENT's stats_id
  only (no reply_message_id: verified live 2026-10-08, lands in the same
  thread). When Smartlead's own webhook delivers the same reply later,
  `events.handle` drops it (same Message-ID, or same lead + campaign within
  3 minutes from the other source): never answered twice.

    python3 -m tools.ingest.inbox_check --env dev [--apply]   # one run, through the ingest Lambda
    python3 -m tools.ingest.inbox_check --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

from .dev_relay import build_payload

LOOKBACK_MIN = 15
DISCOVERY_TTL_S = 1800
UID_TTL_S = 6 * 3600
LEADS_TTL_S = 1800
REFETCH_MIN_S = 300      # a miss re-reads a lead list at most every 5 min (warmup mail misses every run)
SMARTLEAD_WINDOW_S = 180
THREADS_PER_CHECK = 50
READ_WORKERS = 4          # InboxKit's MCP: 4 concurrent calls are safe (deliverability.py)
SOURCE = "inbox_check"


def _parse(value) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def base_address(email: str | None) -> str:
    local, _, domain = str(email or "").strip().lower().partition("@")
    return f"{local.split('+', 1)[0]}@{domain}" if domain else ""


def norm_mid(value) -> str:
    return str(value or "").strip().strip("<>").strip().lower()


# Re:/Fwd: (and AW:/SV:, Re[2]:) plus a leading tag a mail server adds,
# like "[EXTERNAL]", in any order.
_SUBJECT_PREFIX = re.compile(r"^\s*((re|fw|fwd|aw|sv)\s*(\[\d+\])?\s*:\s*|\[[^\]]*\]\s*)+",
                             re.IGNORECASE)


def norm_subject(value) -> str:
    """'RE: [EXTERNAL] Fwd:  Ms Check (ms2) ' -> 'ms check (ms2)'."""
    text = _SUBJECT_PREFIX.sub("", str(value or ""))
    return " ".join(text.split()).lower()


def _rows(data) -> list[dict]:
    rows = data if isinstance(data, list) else (data or {}).get("data") if isinstance(data, dict) else []
    return [r for r in rows or [] if isinstance(r, dict)]


class Check:
    """One run. `smartlead(path, **params)` (GET), `threads(uid) -> [message]`
    (InboxKit), `mailbox_uids() -> {email: uid}` (InboxKit), `store`
    (`get() -> dict`, `put(dict)`) and `handle(payload, event_id) -> dict`
    (events.handle) are the seams."""

    def __init__(self, *, smartlead, threads, mailbox_uids, store, handle, now,
                 mailboxes: list[str] | None = None, campaigns: list[str] | None = None,
                 log=print) -> None:
        self.smartlead, self.threads, self.mailbox_uids = smartlead, threads, mailbox_uids
        self.store, self.handle, self.now, self.log = store, handle, now, log
        self.pin_mailboxes = [m.strip().lower() for m in mailboxes or [] if m.strip()]
        self.pin_campaigns = [str(c).strip() for c in campaigns or [] if str(c).strip()]

    # discovery ------------------------------------------------------------

    def _fresh(self, block: dict | None, ttl: int) -> bool:
        at = _parse((block or {}).get("at"))
        return bool(at and (self.now() - at).total_seconds() < ttl)

    def discover(self, state: dict) -> dict[str, list[str]]:
        """{outlook mailbox: [live campaign ids it sends for]}."""
        cached = state.get("discovery")
        if self._fresh(cached, DISCOVERY_TTL_S):
            return cached["mailboxes"]
        names: dict[str, str] = {}
        if self.pin_campaigns:
            campaigns = self.pin_campaigns
            for cid in campaigns:
                row = self.smartlead(f"/campaigns/{cid}")
                names[cid] = (row or {}).get("name") if isinstance(row, dict) else None
        else:
            live = [c for c in _rows(self.smartlead("/campaigns/"))
                    if str(c.get("status") or "").upper() == "ACTIVE"]
            campaigns = [str(c["id"]) for c in live]
            names = {str(c["id"]): c.get("name") for c in live}
        outlook = set(self.pin_mailboxes)
        if not outlook:
            offset = 0
            while True:
                page = _rows(self.smartlead("/email-accounts/", offset=offset, limit=100))
                outlook |= {str(a.get("from_email") or "").lower() for a in page
                            if str(a.get("type") or "").upper() == "OUTLOOK"}
                if len(page) < 100:
                    break
                offset += 100
        mailboxes: dict[str, list[str]] = {}
        for cid in campaigns:
            for account in _rows(self.smartlead(f"/campaigns/{cid}/email-accounts")):
                email = str(account.get("from_email") or "").lower()
                if email in outlook:
                    mailboxes.setdefault(email, []).append(cid)
        state["discovery"] = {"at": _iso(self.now()), "mailboxes": mailboxes, "names": names}
        return mailboxes

    def uids(self, state: dict) -> dict[str, str]:
        cached = state.get("uids")
        if self._fresh(cached, UID_TTL_S):
            return cached["map"]
        found = {k.lower(): v for k, v in (self.mailbox_uids() or {}).items()}
        state["uids"] = {"at": _iso(self.now()), "map": found}
        return found

    def leads(self, state: dict, cid: str, *, fresh: bool = False) -> list[dict]:
        block = (state.setdefault("leads", {})).get(cid)
        if not fresh and self._fresh(block, LEADS_TTL_S):
            return block["leads"]
        rows, offset = [], 0
        while True:
            data = self.smartlead(f"/campaigns/{cid}/leads", offset=offset, limit=100)
            page = _rows(data)
            for row in page:
                lead = row.get("lead") or {}
                if lead.get("email"):
                    rows.append({"id": str(lead.get("id")), "email": str(lead["email"]).lower(),
                                 "first_name": lead.get("first_name"),
                                 "last_name": lead.get("last_name")})
            if len(page) < 100:
                break
            offset += 100
        state["leads"][cid] = {"at": _iso(self.now()), "leads": rows}
        self._read.add(cid)
        return rows

    # the check -------------------------------------------------------------

    def _candidates(self, state: dict, sender: str, campaigns: list[str]):
        exact, by_base = [], []
        for cid in campaigns:
            for lead in self.leads(state, cid):
                if lead["email"] == sender:
                    exact.append((cid, lead))
                elif base_address(lead["email"]) == base_address(sender):
                    by_base.append((cid, lead))
        return exact, by_base

    def match(self, state: dict, sender: str, campaigns: list[str]) -> list[tuple[str, dict]]:
        """Every (campaign, lead) the sender could be: the exact address
        first. No exact hit in the cached lists: those lists are read again
        (each at most once a run and once every 5 minutes, so warmup mail,
        which misses on every run, does not re-read every list every 2 minutes; a lead added since the cache was built, 2026-10-08), then
        exact again; only then the same base address without its +tag. The
        caller picks among several by subject."""
        exact, by_base = self._candidates(state, sender, campaigns)
        stale = [cid for cid in campaigns if cid not in self._read
                 and not self._fresh((state.get("leads") or {}).get(cid), REFETCH_MIN_S)]
        if not exact and stale:
            for cid in stale:
                self.leads(state, cid, fresh=True)
            exact, by_base = self._candidates(state, sender, campaigns)
        return exact or by_base

    def history(self, cid: str, lead_id: str) -> list[dict]:
        key = (cid, lead_id)
        if key not in self._histories:
            data = self.smartlead(f"/campaigns/{cid}/leads/{lead_id}/message-history")
            rows = data.get("history") if isinstance(data, dict) else data
            self._histories[key] = [h for h in rows or [] if isinstance(h, dict)]
        return self._histories[key]

    def in_thread(self, cid: str, lead: dict, subject) -> bool:
        """The reply's subject is the subject of one of our SENT emails to
        this lead (Re:/Fwd: prefixes, spacing and case ignored)."""
        sent = {norm_subject(h.get("subject")) for h in self.history(cid, lead["id"])
                if str(h.get("type") or "").upper() == "SENT"}
        sent.discard("")
        return norm_subject(subject) in sent

    def run(self, *, apply: bool) -> dict:
        self._read: set[str] = set()      # campaigns whose lead list was read this run
        self._histories: dict = {}
        state = self.store.get() or {}
        mailboxes = self.discover(state)
        uid_map = self.uids(state) if mailboxes else {}
        cursors = state.setdefault("cursors", {})
        out = {"ok": True, "action": "inbox_check", "apply": apply, "mailboxes": len(mailboxes),
               "messages": 0, "replies": []}
        # Read every mailbox first, 4 at a time (80 Outlook mailboxes one by
        # one would not fit a 2-minute cadence), then judge in order.
        from concurrent.futures import ThreadPoolExecutor
        wanted = [(m, uid_map.get(m)) for m in sorted(mailboxes)]

        def read(item):
            mailbox, uid = item
            if not uid:
                return mailbox, None, "skip: not in InboxKit"
            try:
                return mailbox, self.threads(uid), None
            except Exception as e:
                return mailbox, None, f"skip: InboxKit {type(e).__name__}"

        with ThreadPoolExecutor(max_workers=READ_WORKERS) as pool:
            reads = list(pool.map(read, wanted))
        for mailbox, messages, problem in reads:
            campaigns = mailboxes[mailbox]
            if problem:
                out["replies"].append({"mailbox": mailbox, "action": problem})
                continue
            since = _parse(cursors.get(mailbox)) or self.now() - timedelta(minutes=LOOKBACK_MIN)
            newest = since
            for message in sorted(messages, key=lambda m: str(m.get("receivedDateTime") or "")):
                received = _parse(message.get("receivedDateTime"))
                if received is None or received <= since:
                    continue
                newest = max(newest, received)
                out["messages"] += 1
                sender = str(((message.get("from") or {}).get("emailAddress") or {}).get("address")
                             or "").lower()
                if not sender or sender == mailbox:
                    continue
                found = self.match(state, sender, campaigns)
                if not found:
                    continue                      # warmup and other mail: not ours
                if len(found) > 1:
                    # One person, several leads (a +tag, or two campaigns on
                    # this mailbox): the one whose thread has this subject.
                    found = [c for c in found if self.in_thread(c[0], c[1], message.get("subject"))]
                    if len(found) != 1:
                        out["replies"].append({"mailbox": mailbox, "lead": sender, "action":
                                               "skip: ambiguous lead" if found else
                                               "skip: subject not in any lead's thread"})
                        continue
                cid, lead = found[0]
                name = ((state.get("discovery") or {}).get("names") or {}).get(cid)
                item = self.one(cid, lead, mailbox, message, apply=apply, campaign_name=name)
                out["replies"].append(item)
            if apply:
                cursors[mailbox] = _iso(newest)
        self.store.put(state)
        out["handed"] = sum(1 for r in out["replies"] if r.get("action") == "handed")
        self.log("inbox_check " + json.dumps({k: v for k, v in out.items() if k != "replies"}
                                              | {"replies": [{k: r.get(k) for k in
                                                              ("mailbox", "lead", "campaign", "action")}
                                                             for r in out["replies"]]}))
        return out

    def one(self, cid: str, lead: dict, mailbox: str, message: dict, *, apply: bool,
            campaign_name: str | None = None) -> dict:
        item = {"mailbox": mailbox, "lead": lead["email"], "campaign": cid}
        sent_at = _parse(message.get("sentDateTime")) or _parse(message.get("receivedDateTime"))
        mid = message.get("internetMessageId")
        history = self.history(cid, lead["id"])
        if not self.in_thread(cid, lead, message.get("subject")):
            item["action"] = "skip: subject not in this lead's thread"
            return item
        for h in history:
            if str(h.get("type") or "").upper() != "REPLY":
                continue
            moment = _parse(h.get("time"))
            if (mid and norm_mid(h.get("message_id")) == norm_mid(mid)) or (
                    moment and sent_at and abs((moment - sent_at).total_seconds()) <= SMARTLEAD_WINDOW_S):
                item["action"] = "skip: Smartlead has it"
                return item
        sent = [h for h in history if str(h.get("type") or "").upper() == "SENT" and h.get("time")]
        if not sent:
            item["action"] = "skip: no SENT to answer"
            return item
        last = max(sent, key=lambda h: str(h.get("time")))
        body = (message.get("body") or {}).get("content") or message.get("bodyPreview") or ""
        if (message.get("body") or {}).get("contentType") == "text":
            body = "".join(f"<div>{line}</div>" if line.strip() else "<br>"
                           for line in str(body).replace("\r", "").split("\n"))
        reply = {"type": "REPLY", "time": _iso(sent_at) if sent_at else None, "message_id": mid,
                 "stats_id": last.get("stats_id"), "email_body": body, "from": lead["email"],
                 "subject": message.get("subject"),
                 # Whoever they cc'd stays cc'd on our answer (2026-10-09).
                 "cc": [str(((r or {}).get("emailAddress") or {}).get("address") or "")
                        for r in message.get("ccRecipients") or [] if isinstance(r, dict)]}
        campaign = {"id": cid, "name": campaign_name, "status": "ACTIVE"}
        payload = build_payload(campaign, {"id": lead["id"], "email": lead["email"],
                                           "first_name": lead.get("first_name"),
                                           "last_name": lead.get("last_name")}, history, reply)
        payload["fast_reply_source"] = SOURCE
        payload["event_id"] = f"{SOURCE}:{norm_mid(mid) or lead['email'] + ':' + str(reply['time'])}"
        item.update(message_id=mid, stats_id=last.get("stats_id"), received=message.get("receivedDateTime"))
        if not apply:
            item["action"] = "would hand to ingest"
            return item
        result = self.handle(payload, payload["event_id"])
        item["action"] = "duplicate" if result.get("duplicate") else "handed"
        item["reply_handoff"] = result.get("reply_handoff")
        return item


# ──────────────────────────────────────────────────────────────── wiring

def inboxkit_seams(api_key: str, workspace: str):
    """(threads(uid), mailbox_uids()) on InboxKit: MCP `list_email_threads`
    (the only read that returns message bodies) and the REST mailbox list."""
    from .deliverability import InboxKitMCP
    from .inboxkit_export import InboxKitClient, iter_mailboxes, mailbox_email
    mcp = InboxKitMCP(api_key, workspace)
    mcp.allowed_tools = frozenset({"list_email_threads"})
    rest = InboxKitClient(api_key, workspace)

    def threads(uid: str) -> list[dict]:
        data = mcp.call("list_email_threads", {"mailbox_uid": uid, "limit": THREADS_PER_CHECK})
        if data is None:
            raise RuntimeError("list_email_threads failed")
        return [m for t in ((data.get("data") or {}).get("threads") or [])
                for m in t.get("messages") or [] if isinstance(m, dict)]

    def mailbox_uids() -> dict[str, str]:
        return {mailbox_email(m).lower(): m.get("uid") for m in iter_mailboxes(rest)
                if m.get("platform") == "MICROSOFT" and m.get("uid")}

    return threads, mailbox_uids


def _env_list(name: str) -> list[str]:
    return [p.strip() for p in os.environ.get(name, "").split(",") if p.strip()]


def run_from_env(*, apply: bool, store, handle, now=None) -> dict:
    """The ingest Lambda's entry: keys and pins from the environment."""
    from .smartlead import SmartleadProvider
    provider = SmartleadProvider(dry_run=True)
    threads, uids = inboxkit_seams(os.environ.get("INBOXKIT_API_KEY", ""),
                                   os.environ.get("INBOXKIT_WORKSPACE_ID")
                                   or "da5d0fb6-a59d-433a-915f-28a44e56f5b6")
    check = Check(smartlead=lambda path, **params: provider._request("GET", path, params=params or None),
                  threads=threads, mailbox_uids=uids, store=store, handle=handle,
                  now=now or (lambda: datetime.now(timezone.utc)),
                  mailboxes=_env_list("INBOX_CHECK_MAILBOXES"),
                  campaigns=_env_list("INBOX_CHECK_CAMPAIGNS"))
    return check.run(apply=apply)


# ──────────────────────────────────────────────────────────────── selftest

def selftest() -> list[str]:
    failures: list[str] = []

    def check(label: str, cond: bool) -> None:
        print(f"  {'PASS' if cond else 'FAIL'}  {label}")
        if not cond:
            failures.append(label)

    now = datetime(2026, 10, 8, 15, 50, tzinfo=timezone.utc)
    calls: list[tuple] = []
    ms1 = {"id": 4716809327, "email": "lukaeric+ms1@naironteam.com", "first_name": "Morgan",
           "last_name": "Ms"}
    ms2 = {"id": 4717052235, "email": "lukaeric+ms2@naironteam.com", "first_name": "Morgan",
           "last_name": "ms2"}
    campaign_leads = [ms1]
    history = {"4716809327": [{"type": "SENT", "time": "2026-10-08T15:46:08.000Z",
                               "stats_id": "aee450d5", "message_id": "<s1@naironscale.com>",
                               "email_body": "<p>ms check</p>", "subject": "ms check (ms1)"}],
               "4717052235": [{"type": "SENT", "time": "2026-10-08T16:02:33.000Z",
                               "stats_id": "77ee49ef", "message_id": "<s2@naironscale.com>",
                               "email_body": "<p>ms check</p>", "subject": "ms check (ms2)"}]}

    def smartlead(path, **params):
        calls.append((path, params))
        if path == "/campaigns/":
            return [{"id": 4105368, "status": "ACTIVE", "name": "dev-fastreply/sales/ms-check"},
                    {"id": 1, "status": "ARCHIVED"}]
        if path == "/email-accounts/":
            return [{"from_email": "luka.e@naironscale.com", "type": "OUTLOOK"},
                    {"from_email": "luka@getnairon.com", "type": "GMAIL"}]
        if path == "/campaigns/4105368/email-accounts":
            return [{"from_email": "luka.e@naironscale.com", "type": "OUTLOOK"}]
        if path == "/campaigns/4105368/leads":
            return {"data": [{"lead": dict(lead)} for lead in campaign_leads]}
        if path.endswith("/message-history"):
            return {"history": history.get(path.split("/")[4], [])}
        return {}

    def message(mid, frm, received, text="Sure, happy to chat about it.\r\n\r\nMorgan",
                subject="Re: ms check (ms1)"):
        return {"internetMessageId": mid, "receivedDateTime": received, "sentDateTime": received,
                "subject": subject, "from": {"emailAddress": {"address": frm}},
                "body": {"contentType": "text", "content": text}}

    inbox = [message("<CAF1@mail.gmail.com>", "lukaeric@naironteam.com", "2026-10-08T15:48:21Z"),
             message("<warm@x>", "alex@peoplepartners.shop", "2026-10-08T15:47:00Z", "warmup")]
    inbox[0]["ccRecipients"] = [{"emailAddress": {"address": "Pat@colleague.example"}}]

    class Store:
        def __init__(self):
            self.doc = None

        def get(self):
            return json.loads(json.dumps(self.doc)) if self.doc else None

        def put(self, doc):
            self.doc = json.loads(json.dumps(doc))

    handed: list[tuple] = []

    def handle(payload, event_id):
        handed.append((payload, event_id))
        return {"ok": True, "reply_handoff": True}

    store = Store()
    c = Check(smartlead=smartlead, threads=lambda uid: list(inbox),
              mailbox_uids=lambda: {"luka.e@naironscale.com": "6af7c826"}, store=store,
              handle=handle, now=lambda: now, log=lambda line: None)
    dry = c.run(apply=False)
    check("discovery: OUTLOOK accounts of ACTIVE campaigns only",
          (store.doc or {}).get("discovery", {}).get("mailboxes") == {"luka.e@naironscale.com": ["4105368"]})
    check("dry: the lead's reply found (base address, +tag tolerated), warmup mail ignored, "
          "nothing handed, no cursor moved",
          [r["action"] for r in dry["replies"]] == ["would hand to ingest"] and handed == []
          and not (store.doc or {}).get("cursors"))
    run = c.run(apply=True)
    payload, event_id = handed[0] if handed else ({}, "")
    check("apply: one EMAIL_REPLY handed to ingest, Smartlead's shape, source inbox_check",
          [r["action"] for r in run["replies"]] == ["handed"] and len(handed) == 1
          and payload.get("event_type") == "EMAIL_REPLY" and payload.get("fast_reply_source") == SOURCE
          and payload.get("sl_lead_email") == "lukaeric+ms1@naironteam.com"
          and payload.get("campaign_id") == "4105368" and payload.get("stats_id") == "aee450d5"
          and payload.get("campaign_name") == "dev-fastreply/sales/ms-check"
          and (payload.get("reply_message") or {}).get("message_id") == "<CAF1@mail.gmail.com>"
          and "happy to chat" in (payload.get("reply_message") or {}).get("text", "")
          and event_id == "inbox_check:caf1@mail.gmail.com")
    check("whoever they cc'd rides along as cc_emails (our answer keeps them cc'd, 2026-10-09)",
          payload.get("cc_emails") == ["Pat@colleague.example"])
    check("the cursor moves to the newest message; a second run hands nothing",
          (store.doc or {}).get("cursors", {}).get("luka.e@naironscale.com") == "2026-10-08T15:48:21.000Z"
          and c.run(apply=True)["replies"] == [] and len(handed) == 1)
    discovery_calls = len([p for p, _ in calls if p == "/campaigns/"])
    check("discovery and lead lists are cached between runs", discovery_calls == 1)
    # Smartlead already has the reply: skipped
    history["4716809327"].append({"type": "REPLY", "time": "2026-10-08T15:48:25.000Z",
                                  "message_id": "<other@x>", "stats_id": "aee450d5"})
    store2 = Store()
    c2 = Check(smartlead=smartlead, threads=lambda uid: list(inbox),
               mailbox_uids=lambda: {"luka.e@naironscale.com": "6af7c826"}, store=store2,
               handle=handle, now=lambda: now, log=lambda line: None)
    r2 = c2.run(apply=True)
    check("Smartlead already has a REPLY within 3 minutes: skipped, not handed",
          [r["action"] for r in r2["replies"]] == ["skip: Smartlead has it"] and len(handed) == 1)
    check("helpers: base address, Message-ID and subject normalising",
          base_address("LukaEric+ms1@NaironTeam.com") == "lukaeric@naironteam.com"
          and norm_mid(" <AbC@x> ") == "abc@x"
          and norm_subject("RE: [EXTERNAL] Fwd:  Ms  Check (ms2) ") == "ms check (ms2)"
          and norm_subject("Re[2]: AW: ms check (ms1)") == "ms check (ms1)")

    def fresh_check(store, clock, mailbox_inbox):
        return Check(smartlead=smartlead, threads=lambda uid: list(mailbox_inbox),
                     mailbox_uids=lambda: {"luka.e@naironscale.com": "6af7c826"}, store=store,
                     handle=handle, now=lambda: clock[0], log=lambda line: None)

    def lead_reads():
        return len([p for p, _ in calls if p == "/campaigns/4105368/leads"])

    # (a) The 2026-10-08 incident: a dry run at 15:57:56 caches a lead list
    # holding only ms1; ms2 is added at 16:02, sent at 16:02:33 and replies
    # from the base address at 16:03:17. The 16:03:28 run must read the list
    # again and hand the reply as ms2, not fall back to ms1.
    history["4716809327"].pop()                    # ms1: no Smartlead REPLY
    campaign_leads[:] = [ms1]
    clock = [datetime(2026, 10, 8, 15, 57, 56, tzinfo=timezone.utc)]
    box = [message("<CAF1@mail.gmail.com>", "lukaeric@naironteam.com", "2026-10-08T15:48:21Z")]
    store3, before = Store(), len(handed)
    c3 = fresh_check(store3, clock, box)
    c3.run(apply=False)
    cached = [l["email"] for l in store3.doc["leads"]["4105368"]["leads"]]
    campaign_leads.append(ms2)
    clock[0] = datetime(2026, 10, 8, 16, 3, 28, tzinfo=timezone.utc)
    box[:] = [message("<CAFYkC=c=ijOL5whkA8MjEsd84DqgfUzY47-juY5mE8A0qL1Mtw@mail.gmail.com>",
                      "lukaeric@naironteam.com", "2026-10-08T16:03:17Z",
                      "Sure, I'd be up for a quick chat.", subject="Re: ms check (ms2)")]
    reads = lead_reads()
    r3 = c3.run(apply=True)
    payload = handed[-1][0] if len(handed) > before else {}
    check("(a) incident: stale cache (ms1 only), ms2 replies from the base address -> the list is "
          "read again once and the reply is handed as ms2, on ms2's SENT",
          cached == ["lukaeric+ms1@naironteam.com"] and lead_reads() == reads + 1
          and [(r.get("lead"), r["action"]) for r in r3["replies"]]
          == [("lukaeric+ms2@naironteam.com", "handed")] and len(handed) == before + 1
          and payload.get("sl_lead_email") == "lukaeric+ms2@naironteam.com"
          and payload.get("stats_id") == "77ee49ef")

    # (b) Subject mismatch: the sender's only candidate is a lead whose
    # thread has another subject (exact address, and base address after the
    # one read of the list this run): skipped, never handed.
    campaign_leads[:] = [ms1]
    clock[0] = datetime(2026, 10, 8, 16, 10, tzinfo=timezone.utc)
    box[:] = [message("<b1@x>", "lukaeric@naironteam.com", "2026-10-08T16:05:00Z",
                      subject="Re: ms check (ms7)"),
              message("<b2@x>", "lukaeric+ms1@naironteam.com", "2026-10-08T16:06:00Z",
                      subject="Re: something else entirely")]
    store4, before, reads = Store(), len(handed), lead_reads()
    r4 = fresh_check(store4, clock, box).run(apply=True)
    check("(b) subject not in the lead's thread: skipped, not handed; the list read once this run",
          [r["action"] for r in r4["replies"]] == ["skip: subject not in this lead's thread"] * 2
          and len(handed) == before and lead_reads() == reads + 1)

    # (c) Two base candidates (ms1 and ms2 both listed): each reply goes to
    # the lead whose SENT subject it carries; one matching neither is skipped.
    campaign_leads[:] = [ms1, ms2]
    box[:] = [message("<c1@x>", "lukaeric@naironteam.com", "2026-10-08T16:07:00Z",
                      subject="RE:  MS Check (ms1)"),
              message("<c2@x>", "lukaeric@naironteam.com", "2026-10-08T16:08:00Z",
                      subject="Re: [EXTERNAL] ms check (ms2)"),
              message("<c3@x>", "lukaeric@naironteam.com", "2026-10-08T16:09:00Z",
                      subject="Re: ms check (ms9)")]
    store5, before = Store(), len(handed)
    r5 = fresh_check(store5, clock, box).run(apply=True)
    check("(c) two base candidates told apart by subject; a subject in neither thread is skipped",
          [(r.get("lead"), r["action"]) for r in r5["replies"]]
          == [("lukaeric+ms1@naironteam.com", "handed"), ("lukaeric+ms2@naironteam.com", "handed"),
              ("lukaeric@naironteam.com", "skip: subject not in any lead's thread")]
          and [p.get("stats_id") for p, _ in handed[before:]] == ["aee450d5", "77ee49ef"])
    print(f"\n{len(failures)} failing check(s)" if failures else "\nall inbox_check checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--env", choices=("dev", "prod"))
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return 0 if not selftest() else 1
    if not args.env:
        parser.print_help()
        return 1
    import subprocess
    import tempfile
    function = "gtm-ingest" if args.env == "prod" else "gtm-ingest-dev"
    with tempfile.TemporaryDirectory() as tmp:
        src, out = os.path.join(tmp, "in.json"), os.path.join(tmp, "out.json")
        with open(src, "w") as f:
            json.dump({"kind": "inbox_check", "apply": bool(args.apply)}, f)
        subprocess.run(["aws", "lambda", "invoke", "--function-name", function,
                        "--cli-binary-format", "raw-in-base64-out", "--payload", f"file://{src}", out],
                       check=True, stdout=subprocess.DEVNULL)
        with open(out) as f:
            result = json.load(f)
    for r in (result or {}).get("replies") or []:
        print(f"{r.get('mailbox')}: {r.get('lead') or ''} {r.get('campaign') or ''} -> {r.get('action')}")
    print(f"{function}: {result.get('mailboxes')} mailbox(es), {result.get('messages')} new message(s), "
          f"{result.get('handed', 0)} handed" + ("" if args.apply else " (dry run)"))
    return 0 if (result or {}).get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
