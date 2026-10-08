"""
Dev relay for fast reply (2026-10-08). DEV TOOLING ONLY.

Smartlead delivers every campaign's events to the user-level prod webhook
(855794) and never to a campaign-level one while a user-level one exists
(verified with GET /campaigns/{id}/webhooks/summary, 2026-10-08). Prod
correctly stops the dev test leads as `events:unknown_person`. So dev gets
its replies from this relay instead: every `--interval` seconds it reads
the message history of every lead in the dev campaigns and POSTs each new
REPLY to the dev ingress as an EMAIL_REPLY in the shape Smartlead's own
webhook uses (the real prod key set: app_url, campaign_*, event_*,
from_email, leadCorrespondence, message_id, reply_message, reply_body,
sent_message, sl_email_lead_id, stats_id, time_replied, to_email, ...).

- Never double-processed: `event_id` (sent as X-Request-Id) is derived from
  campaign:lead:message_id, so the ingest's seen-store drops a re-relay, and
  the reply agent skips any message id it already processed for that lead.
- Relayed message ids live in a local JSON file (`--state`, default
  `./.dev_relay_state.json`, gitignored); a reply is marked only after the
  dev ingress answered 2xx, so a failed POST is retried next loop.
- Only replies newer than start - `--lookback-minutes` (default 30) go out,
  so old test replies are not replayed unless asked.
- Gentle on the shared Smartlead key (2026-10-08, after 429s at 15 s): every
  `--interval` (default 45 s); a lead's message history is read only when it
  can hold something new (first sight, a status change, or not a COMPLETED
  lead whose last message is older than the lookback); a 429 skips the rest
  of the pass and backs off (Retry-After when sent, else 30 s, 60 s, 120 s).
- One printed line per relay: lead id, campaign, HTTP status, and the ids
  the ingress returned. Never a reply body, never a key or the secret.

    set -a && . ./.env && set +a
    python3 -m tools.ingest.dev_relay                      # until Ctrl-C
    python3 -m tools.ingest.dev_relay --once --lookback-minutes 20
    python3 -m tools.ingest.dev_relay --selftest           # fakes, no network

Needs SMARTLEAD_API_KEY and WEBHOOK_SECRET_DEV in the environment.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

from .reply_agent import _default_opener, _parse_time, html_to_text

DEV_CAMPAIGNS = ("4102456", "4102459", "4102460")
DEV_INGRESS = "https://gtm-ingest-dev.vercel.app/api/webhook"
SMARTLEAD_BASE = "https://server.smartlead.ai/api/v1"
APP_URL = "https://app.smartlead.ai/app/master-inbox"
USER_AGENT = "gtm-hub-dev-relay/1.0"
PAGE = 100
BACKOFFS = (30, 60, 120)
DEFAULT_INTERVAL_S = 45
CAMPAIGN_TTL_S = 600


class RateLimited(RuntimeError):
    def __init__(self, retry_after: float | None) -> None:
        super().__init__("smartlead 429")
        self.retry_after = retry_after


def _opener_with_headers(sink: dict):
    """The default opener, also keeping a 429's Retry-After."""
    def opener(request, timeout):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.getcode(), response.read()
        except urllib.error.HTTPError as exc:
            sink["retry_after"] = exc.headers.get("Retry-After") if exc.headers else None
            return exc.code, exc.read()
    return opener
# event_id is a uuid5 of campaign:lead:message_id, so relaying the same
# reply twice (a restarted relay, a lost state file, another script) carries
# the same X-Request-Id and the ingest's seen-store drops it; the reply
# agent also skips any message id its thread state already processed.
EVENT_NAMESPACE = uuid.UUID("6f1c2b0e-1d7a-4c51-9a55-0f6b3f2a8e10")


class Relay:
    def __init__(self, *, api_key: str, secret: str, campaigns, state_path: str,
                 since: datetime, ingress: str = DEV_INGRESS, opener=None, log=print) -> None:
        self.api_key, self.secret = api_key, secret
        self.campaigns = [str(c) for c in campaigns]
        self.state_path = state_path
        self.since = since
        self.ingress = ingress
        self._headers: dict = {}
        self.opener = opener or _opener_with_headers(self._headers)
        self.log = log
        self.relayed: set[str] = set(self._load_state())
        self.seen: dict[str, dict] = {}          # lead key -> {status, last}
        self.campaign_cache: dict[str, tuple[float, dict]] = {}
        self.backoff_index = 0
        self.sleep_until = 0.0

    # state ---------------------------------------------------------------

    def _load_state(self) -> list[str]:
        try:
            with open(self.state_path) as f:
                return list(json.load(f).get("relayed") or [])
        except (OSError, ValueError):
            return []

    def _save_state(self) -> None:
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"relayed": sorted(self.relayed)}, f, indent=1)
        os.replace(tmp, self.state_path)

    # smartlead -------------------------------------------------------------

    def _get(self, path: str, **params):
        query = urllib.parse.urlencode({**params, "api_key": self.api_key})
        request = urllib.request.Request(f"{SMARTLEAD_BASE}{path}?{query}",
                                          headers={"User-Agent": USER_AGENT})
        self._headers.pop("retry_after", None)
        status, raw = self.opener(request, 30)
        if status == 429:
            try:
                retry = float(self._headers.get("retry_after") or "")
            except ValueError:
                retry = None
            raise RateLimited(retry)
        if not 200 <= status < 300:
            raise RuntimeError(f"smartlead GET {path} -> {status}")
        return json.loads(raw or b"{}")

    def _campaign(self, cid: str) -> dict:
        cached = self.campaign_cache.get(cid)
        if cached and time.monotonic() - cached[0] < CAMPAIGN_TTL_S:
            return cached[1]
        campaign = self._get(f"/campaigns/{cid}")
        self.campaign_cache[cid] = (time.monotonic(), campaign)
        return campaign

    def worth_reading(self, cid: str, row: dict) -> bool:
        """First sight, a status change, or a lead that is not a quiet
        COMPLETED one (last message older than the lookback)."""
        key = f"{cid}:{(row.get('lead') or {}).get('id')}"
        status = str(row.get("status") or "")
        before = self.seen.get(key)
        if before is None or before.get("status") != status:
            return True
        if status.upper() != "COMPLETED":
            return True
        last = _parse_time(before.get("last"))
        return last is not None and last >= self.since

    def leads(self, cid: str) -> list[dict]:
        out, offset = [], 0
        while True:
            page = self._get(f"/campaigns/{cid}/leads", offset=offset, limit=PAGE)
            rows = page.get("data") if isinstance(page, dict) else page
            rows = [r for r in rows or [] if isinstance(r, dict)]
            out += rows
            total = page.get("total_leads") if isinstance(page, dict) else None
            offset += PAGE
            if len(rows) < PAGE or (isinstance(total, int) and offset >= total):
                return out

    # one pass -------------------------------------------------------------

    def run_once(self) -> list[dict]:
        sent = []
        try:
            for cid in self.campaigns:
                try:
                    campaign = self._campaign(cid)
                    rows = self.leads(cid)
                except RateLimited:
                    raise
                except Exception as e:
                    self.log(f"campaign {cid}: read failed ({e})")
                    continue
                for row in rows:
                    lead = row.get("lead") or {}
                    if not lead.get("id") or not self.worth_reading(cid, row):
                        continue
                    try:
                        history = self._get(f"/campaigns/{cid}/leads/{lead['id']}/message-history")
                    except RateLimited:
                        raise
                    except Exception as e:
                        self.log(f"lead {lead['id']} campaign {cid}: history failed ({e})")
                        continue
                    items = history.get("history") if isinstance(history, dict) else history
                    times = [str(i.get("time")) for i in items or [] if isinstance(i, dict) and i.get("time")]
                    self.seen[f"{cid}:{lead['id']}"] = {"status": str(row.get("status") or ""),
                                                        "last": max(times) if times else None}
                    for payload in self.new_replies(campaign, lead, history):
                        sent.append(self.post(payload))
        except RateLimited as e:
            wait = e.retry_after or BACKOFFS[min(self.backoff_index, len(BACKOFFS) - 1)]
            self.backoff_index += 1
            self.sleep_until = time.monotonic() + wait
            self.log(f"smartlead 429: rest of this pass skipped, backing off {int(wait)} s")
            return sent
        self.backoff_index = 0
        return sent

    def new_replies(self, campaign: dict, lead: dict, history) -> list[dict]:
        items = history.get("history") if isinstance(history, dict) else history
        items = [i for i in items or [] if isinstance(i, dict)]
        out = []
        for reply in items:
            if str(reply.get("type") or "").upper() != "REPLY":
                continue
            moment = _parse_time(reply.get("time"))
            key = f"{campaign.get('id')}:{lead.get('id')}:{reply.get('message_id')}"
            if key in self.relayed or moment is None or moment < self.since:
                continue
            out.append({"_key": key, **build_payload(campaign, lead, history, reply)})
        return out

    def post(self, payload: dict) -> dict:
        key = payload.pop("_key")
        url = f"{self.ingress}?{urllib.parse.urlencode({'source': 'smartlead', 'k': self.secret})}"
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode(), method="POST",
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                     "X-Request-Id": payload["event_id"]})
        try:
            status, raw = self.opener(request, 60)
        except Exception as e:
            status, raw = 0, json.dumps({"error": type(e).__name__}).encode()
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        body = body if isinstance(body, dict) else {}
        if 200 <= status < 300:
            self.relayed.add(key)
            self._save_state()
        line = {"lead": payload["sl_email_lead_id"], "campaign": payload["campaign_id"],
                "http": status, "person": body.get("person"),
                "reply_handoff": body.get("reply_handoff"), "duplicate": body.get("duplicate")}
        self.log("relayed " + json.dumps(line))
        return line


def _answered(history_items: list[dict], reply: dict) -> dict:
    """The SENT this REPLY answers: same stats_id, latest one not after the
    reply; else the latest SENT before it."""
    moment = _parse_time(reply.get("time"))
    sents = [i for i in history_items if str(i.get("type") or "").upper() == "SENT"
             and _parse_time(i.get("time")) and (moment is None or _parse_time(i["time"]) <= moment)]
    same = [i for i in sents if i.get("stats_id") == reply.get("stats_id")]
    pool = same or sents
    return max(pool, key=lambda i: _parse_time(i["time"])) if pool else {}


def build_payload(campaign: dict, lead: dict, history, reply: dict) -> dict:
    """Smartlead's EMAIL_REPLY webhook shape, from a message-history REPLY."""
    items = history.get("history") if isinstance(history, dict) else history
    items = [i for i in items or [] if isinstance(i, dict)]
    sent = _answered(items, reply)
    email = str(lead.get("email") or "").strip()
    name = " ".join(p for p in (lead.get("first_name"), lead.get("last_name")) if p).strip()
    html = reply.get("email_body") or ""
    text = html_to_text(html, cut_quotes=False)
    sender = sent.get("from") or (history.get("from") if isinstance(history, dict) else None)
    seq = sent.get("email_seq_number")
    return {
        "event_type": "EMAIL_REPLY",
        "event_id": str(uuid.uuid5(EVENT_NAMESPACE, f"{campaign.get('id')}:{lead.get('id')}:"
                                                     f"{reply.get('message_id')}")),
        "event_timestamp": reply.get("time"),
        "time_replied": reply.get("time"),
        "sl_email_lead_id": lead.get("id"),
        "sl_lead_email": email,
        "to_email": email,
        "to_name": name,
        "from_email": sender,
        "cc_emails": reply.get("cc") or [],
        "subject": reply.get("subject") or sent.get("subject"),
        "campaign_id": campaign.get("id"),
        "campaign_name": campaign.get("name"),
        "campaign_status": campaign.get("status"),
        "stats_id": reply.get("stats_id"),
        "message_id": reply.get("message_id"),
        "reply_message": {"message_id": reply.get("message_id"), "html": html, "text": text,
                          "time": reply.get("time")},
        "reply_body": html,
        "preview_text": text[:200],
        "sent_message": {"message_id": sent.get("message_id"), "html": sent.get("email_body"),
                         "text": html_to_text(sent.get("email_body"), cut_quotes=False)
                         if sent else None, "time": sent.get("time")},
        "sequence_number": int(seq) if str(seq or "").isdigit() else seq,
        "leadCorrespondence": {"targetLeadEmail": email, "replyReceivedFrom": reply.get("from"),
                               "repliedCompanyDomain": email.rpartition("@")[2] or None},
        "app_url": APP_URL,
        "client_id": None,
        "description": f"{name or email} replied to {campaign.get('name')} (dev relay)",
        "metadata": {},
    }


# ──────────────────────────────────────────────────────────────── selftest

def selftest() -> list[str]:
    import contextlib
    import io
    import tempfile

    from . import dev_fixtures
    from . import events as events_mod

    failures: list[str] = []

    def check(label: str, cond: bool) -> None:
        print(f"  {'PASS' if cond else 'FAIL'}  {label}")
        if not cond:
            failures.append(label)

    secret, key = "relay-SECRET-xyz", "sl-KEY-abc"
    reply_html = "<p>Send the video please.</p><p>Sam</p>"
    campaign = {"id": 4102459, "name": "dev-fastreply/sales/slow-listing", "status": "ACTIVE"}
    lead = {"id": 4713668946, "email": "luka.eric+t3@naironapp.com", "first_name": "Sam",
            "last_name": "Sales"}
    history = {"from": "luka.e@getnairon.com", "to": "luka.eric+t3@naironapp.com", "history": [
        {"type": "REPLY", "time": "2026-10-08T08:04:08.000Z", "stats_id": "st-9",
         "message_id": "<r9@mail.gmail.com>", "from": "luka.eric@naironapp.com",
         "subject": "Re: Peachtree", "email_body": reply_html, "cc": []},
        {"type": "SENT", "time": "2026-10-08T07:34:38.022Z", "stats_id": "st-9",
         "message_id": "<st-9@getnairon.com>", "from": "luka.e@getnairon.com",
         "subject": "Peachtree", "email_body": "<p>Hi Sam</p>", "email_seq_number": "1"},
        {"type": "REPLY", "time": "2026-10-07T08:00:00.000Z", "stats_id": "st-9",
         "message_id": "<old@mail.gmail.com>", "email_body": "<p>old</p>"},
    ]}
    posts: list[dict] = []
    status_for_post = [200]

    def opener(request, timeout):
        url = request.full_url
        if url.startswith(DEV_INGRESS):
            posts.append({"url": url, "body": json.loads(request.data),
                          "headers": dict(request.header_items())})
            return status_for_post[0], b'{"ok": true, "person": "dev-person-1", "reply_handoff": true}'
        path = urllib.parse.urlparse(url).path.replace("/api/v1", "")
        if path.endswith("/message-history"):
            return 200, json.dumps(history).encode()
        if path.endswith("/leads"):
            return 200, json.dumps({"total_leads": 1, "offset": 0, "limit": 100,
                                    "data": [{"lead": lead, "status": "COMPLETED"}]}).encode()
        return 200, json.dumps(campaign).encode()

    lines: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        state = os.path.join(tmp, "state.json")
        since = datetime(2026, 10, 8, 7, 50, tzinfo=timezone.utc)
        relay = Relay(api_key=key, secret=secret, campaigns=["4102459"], state_path=state,
                      since=since, opener=opener, log=lines.append)
        status_for_post[0] = 500
        first = relay.run_once()
        status_for_post[0] = 200
        second = relay.run_once()
        third = relay.run_once()
        persisted = json.load(open(state))
        reloaded = Relay(api_key=key, secret=secret, campaigns=["4102459"], state_path=state,
                         since=since, opener=opener, log=lines.append).run_once()

    body = posts[-1]["body"] if posts else {}
    print("relay")
    check("a failed POST is not marked and is retried next pass",
          [l["http"] for l in first] == [500] and [l["http"] for l in second] == [200])
    check("relayed once: third pass and a restarted relay post nothing", third == [] and reloaded == [])
    check("state file holds the relayed key", persisted["relayed"] == ["4102459:4713668946:<r9@mail.gmail.com>"])
    check("the old reply (before start - lookback) is never relayed",
          all(p["body"]["message_id"] != "<old@mail.gmail.com>" for p in posts))
    check("X-Request-Id = event_id, deterministic per reply (same on every retry)",
          posts and posts[-1]["headers"].get("X-request-id") == body.get("event_id")
          and len({p["body"]["event_id"] for p in posts}) == 1
          and body.get("event_id") == build_payload(campaign, lead, history,
                                                    history["history"][0])["event_id"])
    print("gentle on the shared key")
    calls429: list[str] = []
    state429 = {"n": 0}

    def opener429(request, timeout):
        url = request.full_url
        calls429.append(url)
        if "/message-history" in url:
            state429["n"] += 1
            return 429, b"{}"
        return opener(request, timeout)

    with tempfile.TemporaryDirectory() as tmp:
        lines429: list[str] = []
        rl = Relay(api_key=key, secret=secret, campaigns=["4102459", "4102460"],
                   state_path=os.path.join(tmp, "s.json"), since=since, opener=opener429,
                   log=lines429.append)
        rl.run_once()
        first_wait = rl.sleep_until - time.monotonic()
        rl.run_once()
        second_wait = rl.sleep_until - time.monotonic()
    check("a 429 skips the rest of the pass (one history call, second campaign never read)",
          state429["n"] == 2 and not any("4102460" in u for u in calls429), )
    check("backoff 30 s then 60 s, logged without the key",
          25 < first_wait <= 30 and 55 < second_wait <= 60
          and any("backing off 30 s" in l for l in lines429) and key not in "".join(lines429))
    quiet_calls: list[str] = []

    def opener_quiet(request, timeout):
        quiet_calls.append(request.full_url)
        if "/message-history" in request.full_url:
            return 200, json.dumps({"history": [{"type": "SENT", "time": "2026-10-07T08:00:00.000Z"}]}).encode()
        if request.full_url.split("?")[0].endswith("/leads"):
            return 200, json.dumps({"total_leads": 1, "data": [{"lead": lead, "status": "COMPLETED"}]}).encode()
        return opener(request, timeout)

    with tempfile.TemporaryDirectory() as tmp:
        rq = Relay(api_key=key, secret=secret, campaigns=["4102459"],
                   state_path=os.path.join(tmp, "s.json"), since=since, opener=opener_quiet,
                   log=lambda _l: None)
        rq.run_once()
        reads_1 = sum("/message-history" in u for u in quiet_calls)
        rq.run_once()
        reads_2 = sum("/message-history" in u for u in quiet_calls) - reads_1
        campaign_reads = sum(u.split("?")[0].endswith("/campaigns/4102459") for u in quiet_calls)
    check("a quiet COMPLETED lead is read once, then skipped; the campaign is cached",
          reads_1 == 1 and reads_2 == 0 and campaign_reads == 1)
    check("default interval 45 s", DEFAULT_INTERVAL_S == 45)
    print("payload shape")
    check("EMAIL_REPLY with the lead's Smartlead email (plus address) as to_email/sl_lead_email",
          body.get("event_type") == "EMAIL_REPLY" and body.get("to_email") == lead["email"]
          and body.get("sl_lead_email") == lead["email"] and body.get("to_name") == "Sam Sales")
    check("reply_message + reply_body + stats_id + times from the REPLY",
          body.get("reply_message", {}).get("message_id") == "<r9@mail.gmail.com>"
          and body.get("reply_body") == reply_html and body.get("stats_id") == "st-9"
          and body.get("time_replied") == body.get("event_timestamp") == "2026-10-08T08:04:08.000Z")
    check("sent_message is the SENT it answers; from_email is our sender; sequence 1",
          body.get("sent_message", {}).get("message_id") == "<st-9@getnairon.com>"
          and body.get("from_email") == "luka.e@getnairon.com" and body.get("sequence_number") == 1)
    check("campaign id/name/status, app_url, client_id null, metadata {}",
          body.get("campaign_id") == 4102459 and body.get("campaign_status") == "ACTIVE"
          and body.get("app_url") == APP_URL and body.get("client_id") is None
          and body.get("metadata") == {})
    printed = "\n".join(lines)
    check("printed lines carry no secret, key or reply body",
          secret not in printed and key not in printed and "Send the video" not in printed)

    print("the ingest side parses this shape")
    handed: list[dict] = []
    prior = events_mod.REPLY_HANDOFF, events_mod.REPLY_CLASSIFIER
    events_mod.REPLY_HANDOFF = lambda ev: handed.append(ev) is None
    events_mod.REPLY_CLASSIFIER = None
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            result = events_mod.handle("smartlead", body, dev_fixtures.DevFixtureAttio(),
                                       event_id=body.get("event_id"))
    finally:
        events_mod.REPLY_HANDOFF, events_mod.REPLY_CLASSIFIER = prior
    ev = handed[0] if handed else {}
    check("resolved to the Sam fixture via the plus address, handed off",
          result.get("person") == "dev-person-1" and result.get("reply_handoff") is True)
    check("hand-off: exact plus address, lead id, stats id, reply message id, campaign name",
          ev.get("lead_email") == lead["email"] and ev.get("smartlead", {}).get("lead_id") == "4713668946"
          and ev.get("smartlead", {}).get("stats_id") == "st-9"
          and ev.get("smartlead", {}).get("message_id") == "<r9@mail.gmail.com>"
          and ev.get("campaign_name") == "dev-fastreply/sales/slow-listing")
    check("hand-off: reply text, time, positive (no classifier -> fail open)",
          "Send the video please." in ev.get("reply_text", "")
          and ev.get("reply_time") == "2026-10-08T08:04:08.000Z" and ev.get("is_positive") is True)
    print(f"\n{len(failures)} failing check(s)" if failures else "\nall dev_relay checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--campaigns", nargs="+", default=list(DEV_CAMPAIGNS))
    parser.add_argument("--state", default="./.dev_relay_state.json")
    parser.add_argument("--once", action="store_true", help="one pass, then exit")
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_S)
    parser.add_argument("--lookback-minutes", type=float, default=30)
    parser.add_argument("--ingress", default=DEV_INGRESS)
    parser.add_argument("--selftest", action="store_true", help="fakes only, no network")
    args = parser.parse_args(argv)
    if args.selftest:
        return 0 if not selftest() else 1
    api_key, secret = os.environ.get("SMARTLEAD_API_KEY"), os.environ.get("WEBHOOK_SECRET_DEV")
    if not api_key or not secret:
        print("SMARTLEAD_API_KEY and WEBHOOK_SECRET_DEV must be in the environment "
              "(set -a && . ./.env && set +a)", file=sys.stderr)
        return 1
    if "gtm-ingest-dev" not in args.ingress:
        print("refusing: the relay only ever posts to the dev ingress", file=sys.stderr)
        return 1
    since = datetime.now(timezone.utc) - timedelta(minutes=args.lookback_minutes)
    relay = Relay(api_key=api_key, secret=secret, campaigns=args.campaigns,
                  state_path=args.state, since=since, ingress=args.ingress,
                  log=lambda line: print(line, flush=True))
    print(f"dev relay: campaigns {' '.join(relay.campaigns)} · replies after "
          f"{since.strftime('%H:%M:%S')} UTC · state {args.state}", flush=True)
    try:
        while True:
            relay.run_once()
            if args.once:
                return 0
            time.sleep(max(args.interval, relay.sleep_until - time.monotonic()))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
