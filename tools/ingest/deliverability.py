"""
tools/ingest/deliverability.py — the weekly, READ-ONLY deliverability
collector for the cold-email fleet. It re-measures, the same way every
week, everything `context/research/deliverability-audit-2026-09-28.md`
measured by hand: DNS and blocklists per domain, Smartlead warm-up and
InboxKit bounce data per mailbox, Smartlead campaign analytics and
settings. The `deliverability-report` skill reads its output and explains it.

    python3 -m tools.ingest.deliverability [--days 7] [--label deliverability]
        [--skip-inboxkit] [--skip-dns] [--bounce-sample 50] [--workspace ID]

Four ledger stages (`reasons.DELIV_*`, the ledger law in `tools/CLAUDE.md`).
A RED finding is a stop, an AMBER finding is a flag; a stopped row is a
finding, never a crash, and the run still exits 0 as long as every stage
balances:

    controls   arrived = the two blocklist control queries (Spamhaus DBL
               `dbltest.com` must answer 127.0.1.2; SURBL `test.surbl.org`
               must answer 127.0.0.x, x != 1). A failed control stops
               `deliv:blocklist_unverified`, and that list's results for
               every domain this run read "unverified", never "clean".
    domains    arrived = every fleet sending domain (the Smartlead fleet's
               email domains minus `exclude_domains`) plus `brand_domains`.
    mailboxes  arrived = every fleet mailbox in Smartlead.
    campaigns  arrived = every Smartlead campaign that is not DRAFTED or
               has sent at least once.

Hard rules:

1. **Nothing here writes to any vendor.** Smartlead is read through
   `SmartleadProvider`'s GET methods only (`accounts`, `campaigns`,
   `analytics`); InboxKit only through the four read-only MCP tools in
   `READ_ONLY_TOOLS` — `InboxKitMCP.call` refuses any other tool name and
   any argument named `confirm`, so `run_inbox_placement_test` (paid) can
   never be reached from here. DNS is `dig`, the redirect check is `curl`.
2. **No secret reaches a report or a print.** A Smartlead account row
   carries `password`/`imap_password`; only named fields are ever copied
   out of it. The InboxKit key rides in a header and is never logged.
3. **Thresholds live in `fleet_config.json`'s `deliverability` block.**
   Bands: a percentage ABOVE `red` is red and ABOVE `amber` is amber; a
   reputation BELOW `red` is red and BELOW `amber` is amber.

Output: `tools/ingest/runs/<UTC date>-<label>.json` (the ledgered run
report; `report.snapshot` holds every raw metric so next week can diff
against it) and `tools/ingest/runs/<same stem>.md` (the data tables).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from .fleet import DEFAULT_CONFIG, _repo_root, _resolve, platform_of
from .ledger import Ledger, LedgerError
from .reasons import DELIV_FLAGS, DELIV_REASONS
from .report import now_iso, runs_dir, write_report

TOOL = "ingest"
DEFAULT_LABEL = "deliverability"
DEFAULT_WORKSPACE = "da5d0fb6-a59d-433a-915f-28a44e56f5b6"
DEFAULT_BOUNCE_SAMPLE = 50
PLATFORMS = ("google", "microsoft")

# ---- InboxKit MCP (no REST equivalent exists for mailbox insights) --------
INBOXKIT_MCP_URL = "https://mcp.inboxkit.com/mcp"
MCP_PROTOCOL = "2025-03-26"
# Without a browser User-Agent the endpoint answers 403 (2026-09-28).
MCP_USER_AGENT = "Mozilla/5.0"
# 8 concurrent calls produced ~10 % failures on 2026-09-28; 4 did not.
MCP_MAX_WORKERS = 4
MCP_ATTEMPTS = 4
MCP_TIMEOUT = 90
BOUNCE_PAGE = 50
BOUNCE_MAX_PAGES = 6
# The only InboxKit tools this module may call. Every one is a read.
READ_ONLY_TOOLS = frozenset({"list_inboxes", "get_mailbox_insights",
                             "get_mailboxes_health", "get_inbox_placement_tests"})

# ---- DNS + blocklists ------------------------------------------------------
DNS_WORKERS = 6
DNS_ATTEMPTS = 3
DIG_ARGS = ("+short", "+time=4", "+tries=2")
DBL_ZONE = "dbl.spamhaus.org"
DBL_CONTROL = "dbltest.com"
DBL_CONTROL_ANSWER = "127.0.1.2"
SURBL_ZONE = "multi.surbl.org"
SURBL_CONTROL = "test.surbl.org"
# A 2048-bit RSA key is ~392 base64 chars, a 1024-bit one ~216.
DKIM_2048_MIN_CHARS = 300
WUP_MARKER = "-wup@"  # Smartlead warm-up pool recipients

# First stop in each tuple wins the ledger stop; the rest ride in `detail`.
DOMAIN_PRECEDENCE = (
    "deliv:dbl_listed", "deliv:surbl_listed", "deliv:mx_wrong", "deliv:spf_missing",
    "deliv:spf_multiple", "deliv:dkim_missing", "deliv:dmarc_missing",
    "deliv:dmarc_multiple", "deliv:dmarc_policy_drift", "deliv:redirect_broken",
    "deliv:ns_not_cloudflare", "deliv:dns_lookup_failed",
)
MAILBOX_PRECEDENCE = (
    "deliv:emergency_code", "deliv:warmup_blocked", "deliv:connection_failed",
    "deliv:warmup_not_active", "deliv:reputation_low", "deliv:spam_saves_high",
    "deliv:hard_bounce_high", "deliv:inboxkit_critical", "deliv:not_in_inboxkit",
)
CAMPAIGN_PRECEDENCE = (
    "deliv:campaign_bounce_high", "deliv:campaign_unsubscribe_high",
    "deliv:campaign_settings_drift",
)

CONFIG_KEYS = (
    "window_days", "brand_domains", "exclude_domains", "redirect_to",
    "expected_dmarc_policy", "mailbox_hard_bounce_pct", "spam_save_pct",
    "warmup_reputation_min", "campaign_bounce_pct", "campaign_unsubscribe_pct",
    "emergency_codes", "emergency_remote_classifiable_codes", "emergency_own_side_min_domains",
    "expected_campaign_settings",
)


# ══════════════════════════════════════════════════════════════ config

def load_config(path: str | None = None) -> dict:
    """The `deliverability` block of `fleet_config.json`. No defaults in
    code: a missing block or key raises, so a threshold can never silently
    fall back to a number nobody chose."""
    with open(_resolve(path or DEFAULT_CONFIG)) as f:
        data = json.load(f) or {}
    block = data.get("deliverability")
    if not isinstance(block, dict):
        raise ValueError("fleet_config.json has no `deliverability` block")
    missing = [k for k in CONFIG_KEYS if k not in block]
    if missing:
        raise ValueError(f"fleet_config.json deliverability block is missing {missing}")
    return {k: v for k, v in block.items() if not k.startswith("_")}


# ══════════════════════════════════════════════════════════════ pure helpers

def window_dates(today: date, days: int) -> list[str]:
    """The last `days` COMPLETE UTC dates, oldest first; today is excluded."""
    return [(today - timedelta(days=i)).isoformat() for i in range(days, 0, -1)]


def pct(num, den) -> float | None:
    return round(100.0 * num / den, 2) if den else None


def band_high(value, bands: dict) -> str | None:
    """Higher is worse: above `red` -> 'red', above `amber` -> 'amber'."""
    if value is None:
        return None
    if value > bands["red"]:
        return "red"
    if value > bands["amber"]:
        return "amber"
    return None


def band_low(value, bands: dict) -> str | None:
    """Lower is worse: below `red` -> 'red', below `amber` -> 'amber'."""
    if value is None:
        return None
    if value < bands["red"]:
        return "red"
    if value < bands["amber"]:
        return "amber"
    return None


def parse_reputation(value) -> float | None:
    """'99%' / '99' / 99 -> 99.0; anything unparseable -> None."""
    if value is None:
        return None
    m = re.search(r"\d+(?:\.\d+)?", str(value))
    return float(m.group(0)) if m else None


def to_int(value) -> int:
    """Smartlead analytics counts arrive as strings ('0')."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


# ---- DNS parsing ----------------------------------------------------------

_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
_IPV4 = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$")


def txt_records(lines: list[str]) -> list[str]:
    """`dig +short TXT` lines -> one string per record. A long record is
    split into several quoted chunks on one line; they are joined. Lines
    that are not quoted (a CNAME hop) are not TXT records and are dropped."""
    out = []
    for line in lines:
        line = line.strip()
        if not line.startswith('"'):
            continue
        out.append("".join(_QUOTED.findall(line)))
    return out


def tag_value(record: str, tag: str) -> str | None:
    """`v=DMARC1; p=none; rua=...` -> tag_value(..., 'p') == 'none'."""
    for part in record.split(";"):
        key, _, value = part.strip().partition("=")
        if key.strip().lower() == tag.lower() and _:
            return value.strip()
    return None


def a_answers(lines: list[str]) -> list[str]:
    return [line.strip() for line in lines if _IPV4.match(line.strip())]


def mx_hosts(lines: list[str]) -> list[str]:
    return [line.split()[-1].rstrip(".").lower() for line in lines if line.strip()]


def mx_platform(lines: list[str]) -> str:
    hosts = " ".join(mx_hosts(lines))
    if "google" in hosts:
        return "google"
    if "outlook.com" in hosts:
        return "microsoft"
    return ""


def classify_dbl(answers: list[str]) -> str:
    """Spamhaus DBL: no answer = clean; 127.0.1.x = listed; 127.255.255.x
    = the resolver was refused (public/open resolver) = unverified, NOT
    listed; anything else is unexpected and also unverified."""
    if any(a.startswith("127.0.1.") for a in answers):
        return "listed"
    if answers:
        return "unverified"
    return "clean"


def classify_surbl(answers: list[str]) -> str:
    """SURBL multi: no answer = clean; 127.0.0.x with x != 1 = listed;
    127.0.0.1 means the query was blocked (the resolver is not allowed) =
    unverified; anything else is unexpected and also unverified."""
    if any(a.startswith("127.0.0.") and a != "127.0.0.1" for a in answers):
        return "listed"
    if answers:
        return "unverified"
    return "clean"


def dbl_control_ok(answers: list[str]) -> bool:
    return DBL_CONTROL_ANSWER in answers


def surbl_control_ok(answers: list[str]) -> bool:
    return any(a.startswith("127.0.0.") and a != "127.0.0.1" for a in answers)


def _norm_url(url: str) -> str:
    return (url or "").strip().rstrip("/").lower()


# ══════════════════════════════════════════════════════════════ DNS I/O

class DigResolver:
    """`dig` + `curl` via subprocess. A lookup that times out is retried
    and, if it never answers, comes back `ok: False` — a failed lookup is
    never read as a missing record (the local resolver drops queries
    intermittently; seen 2026-09-29)."""

    def __init__(self, *, attempts: int = DNS_ATTEMPTS, sleep=time.sleep, runner=subprocess.run):
        self.attempts = attempts
        self._sleep = sleep
        self._run = runner

    def query(self, name: str, rtype: str) -> dict:
        error = ""
        for attempt in range(self.attempts):
            try:
                p = self._run(["dig", *DIG_ARGS, name, rtype], capture_output=True,
                              text=True, timeout=30)
                lines = [ln.strip() for ln in (p.stdout or "").splitlines() if ln.strip()]
                if p.returncode == 0 and not any(ln.startswith(";") for ln in lines):
                    return {"ok": True, "lines": lines}
                error = (" ".join(lines) or f"dig exit {p.returncode}")[:200]
            except (subprocess.TimeoutExpired, OSError) as e:
                error = str(e)[:200]
            if attempt < self.attempts - 1:
                self._sleep(1 + attempt)
        return {"ok": False, "lines": [], "error": error}

    def https(self, domain: str) -> dict:
        error = ""
        for attempt in range(self.attempts):
            try:
                p = self._run(["curl", "-s", "-o", "/dev/null", "-w",
                               "%{http_code} %{redirect_url}", "--max-time", "15",
                               f"https://{domain}/"], capture_output=True, text=True, timeout=30)
                code, _, location = (p.stdout or "").strip().partition(" ")
                if code.isdigit() and code != "000":
                    return {"ok": True, "status": int(code), "location": location.strip()}
                error = f"curl exit {p.returncode}, http_code {code or 'none'}"
            except (subprocess.TimeoutExpired, OSError) as e:
                error = str(e)[:200]
            if attempt < self.attempts - 1:
                self._sleep(1 + attempt)
        return {"ok": False, "status": None, "location": "", "error": error}


def run_controls(resolver) -> dict:
    dbl = resolver.query(f"{DBL_CONTROL}.{DBL_ZONE}", "A")
    surbl = resolver.query(f"{SURBL_CONTROL}.{SURBL_ZONE}", "A")
    dbl_ans, surbl_ans = a_answers(dbl["lines"]), a_answers(surbl["lines"])
    return {
        "dbl": {"id": f"dbl:{DBL_CONTROL}", "answers": dbl_ans, "lookup_ok": dbl["ok"],
                "ok": dbl["ok"] and dbl_control_ok(dbl_ans)},
        "surbl": {"id": f"surbl:{SURBL_CONTROL}", "answers": surbl_ans, "lookup_ok": surbl["ok"],
                  "ok": surbl["ok"] and surbl_control_ok(surbl_ans)},
    }


def collect_domain(domain: str, resolver, *, brand: bool, platform: str) -> dict:
    """Every lookup one domain needs, raw. `platform` is the fleet's own
    platform for the domain; a brand domain (or an unknown platform) is
    read from its MX instead."""
    lookups = {"mx": resolver.query(domain, "MX"),
               "txt": resolver.query(domain, "TXT"),
               "dmarc": resolver.query(f"_dmarc.{domain}", "TXT")}
    plat = platform if platform in PLATFORMS else mx_platform(lookups["mx"]["lines"])
    if plat == "google":
        lookups["dkim_google"] = resolver.query(f"google._domainkey.{domain}", "TXT")
    elif plat == "microsoft":
        lookups["dkim_selector1"] = resolver.query(f"selector1._domainkey.{domain}", "CNAME")
        lookups["dkim_selector2"] = resolver.query(f"selector2._domainkey.{domain}", "CNAME")
    lookups["dbl"] = resolver.query(f"{domain}.{DBL_ZONE}", "A")
    lookups["surbl"] = resolver.query(f"{domain}.{SURBL_ZONE}", "A")
    facts = {"domain": domain, "platform": plat or "unknown", "brand": brand, "lookups": lookups}
    if not brand:
        lookups["ns"] = resolver.query(domain, "NS")
        facts["https"] = resolver.https(domain)
    return facts


def _blocklist_status(lookup: dict, classify, verified: bool) -> tuple[str, list[str]]:
    if not lookup["ok"]:
        return "unverified", []
    answers = a_answers(lookup["lines"])
    status = classify(answers)
    if status == "clean" and not verified:
        status = "unverified"
    return status, answers


def judge_domain(facts: dict, cfg: dict, *, dbl_verified: bool = True,
                 surbl_verified: bool = True) -> dict:
    """PURE: one domain's raw lookups -> its table row, stops and flags."""
    L = facts["lookups"]
    brand, plat = facts["brand"], facts["platform"]
    stops: list[tuple[str, str]] = []
    flags: list[tuple[str, str]] = []
    failed: list[str] = []
    row = {"domain": facts["domain"], "platform": plat, "brand": brand}

    # MX
    if not L["mx"]["ok"]:
        failed.append("MX")
        row["mx"] = "lookup failed"
    else:
        hosts = mx_hosts(L["mx"]["lines"])
        found = mx_platform(L["mx"]["lines"])
        row["mx"] = ", ".join(hosts) or "none"
        if not found or found != plat:
            stops.append(("deliv:mx_wrong", f"MX {row['mx']} for platform {plat}"))

    # SPF
    if not L["txt"]["ok"]:
        failed.append("TXT")
        row["spf"] = "lookup failed"
    else:
        spf = [t for t in txt_records(L["txt"]["lines"]) if t.lower().startswith("v=spf1")]
        row["spf_count"] = len(spf)
        row["spf"] = spf[0] if len(spf) == 1 else (f"{len(spf)} records" if spf else "missing")
        if not spf:
            stops.append(("deliv:spf_missing", "no v=spf1 TXT record"))
        elif len(spf) > 1:
            stops.append(("deliv:spf_multiple", f"{len(spf)} v=spf1 records: {spf}"))

    # DKIM
    dkim_ok, dkim_failed = False, False
    if plat == "google":
        look = L.get("dkim_google") or {"ok": False, "lines": []}
        if not look["ok"]:
            dkim_failed = True
        else:
            keys = [tag_value(t, "p") or "" for t in txt_records(look["lines"])]
            key_len = max((len(k) for k in keys), default=0)
            dkim_ok = key_len >= DKIM_2048_MIN_CHARS
            row["dkim"] = f"google p={key_len} chars" if key_len else "missing"
    elif plat == "microsoft":
        s1 = L.get("dkim_selector1") or {"ok": False, "lines": []}
        s2 = L.get("dkim_selector2") or {"ok": False, "lines": []}
        if not (s1["ok"] and s2["ok"]):
            dkim_failed = True
        else:
            have = [n for n, lk in (("selector1", s1), ("selector2", s2)) if lk["lines"]]
            dkim_ok = len(have) == 2
            row["dkim"] = "+".join(have) if have else "missing"
    else:
        row["dkim"] = "unknown platform"
    if dkim_failed:
        failed.append("DKIM")
        row["dkim"] = "lookup failed"
    elif not dkim_ok:
        if brand:
            flags.append(("deliv:brand_dkim_missing", f"DKIM {row.get('dkim')}"))
        else:
            stops.append(("deliv:dkim_missing", f"DKIM {row.get('dkim')}"))

    # DMARC
    if not L["dmarc"]["ok"]:
        failed.append("DMARC")
        row["dmarc"] = "lookup failed"
    else:
        recs = [t for t in txt_records(L["dmarc"]["lines"]) if t.lower().startswith("v=dmarc1")]
        row["dmarc_count"] = len(recs)
        policy = (tag_value(recs[0], "p") or "").lower() if len(recs) == 1 else ""
        row["dmarc"] = f"p={policy}" if len(recs) == 1 else (f"{len(recs)} records" if recs else "missing")
        row["dmarc_record"] = recs[0] if len(recs) == 1 else recs
        if not recs:
            stops.append(("deliv:dmarc_missing", "no v=DMARC1 record at _dmarc"))
        elif len(recs) > 1:
            stops.append(("deliv:dmarc_multiple", f"{len(recs)} DMARC records"))
        elif not brand and policy != str(cfg["expected_dmarc_policy"]).lower():
            stops.append(("deliv:dmarc_policy_drift",
                          f"p={policy or 'none set'}, expected p={cfg['expected_dmarc_policy']}"))

    # Blocklists
    row["dbl"], row["dbl_answers"] = _blocklist_status(L["dbl"], classify_dbl, dbl_verified)
    row["surbl"], row["surbl_answers"] = _blocklist_status(L["surbl"], classify_surbl, surbl_verified)
    if row["dbl"] == "listed":
        stops.append(("deliv:dbl_listed", f"DBL answered {row['dbl_answers']}"))
    if row["surbl"] == "listed":
        stops.append(("deliv:surbl_listed", f"SURBL answered {row['surbl_answers']}"))
    unverified = [n for n in ("dbl", "surbl") if row[n] == "unverified"]
    if unverified:
        flags.append(("deliv:blocklist_unverified",
                      ", ".join(f"{n.upper()} {row[n + '_answers'] or 'no trusted answer'}"
                                for n in unverified)))

    # Fleet-only: the redirect and the nameservers
    if not brand:
        h = facts.get("https") or {"ok": False, "status": None, "location": ""}
        row["redirect"] = (f"{h['status']} {h.get('location') or ''}".strip()
                           if h["ok"] else "no response")
        if not (h["ok"] and h["status"] == 301
                and _norm_url(h.get("location")) == _norm_url(cfg["redirect_to"])):
            stops.append(("deliv:redirect_broken",
                          f"https answered {row['redirect']}, expected 301 {cfg['redirect_to']}"))
        ns = L.get("ns") or {"ok": False, "lines": []}
        if not ns["ok"]:
            failed.append("NS")
            row["ns"] = "lookup failed"
        else:
            row["ns"] = ", ".join(x.rstrip(".") for x in ns["lines"]) or "none"
            if "cloudflare" not in row["ns"].lower():
                stops.append(("deliv:ns_not_cloudflare", f"NS {row['ns']}"))
    else:
        row["redirect"] = "n/a (brand)"
        row["ns"] = "n/a (brand)"

    if failed:
        stops.append(("deliv:dns_lookup_failed", f"no answer after retries: {', '.join(failed)}"))
    stops.sort(key=lambda s: DOMAIN_PRECEDENCE.index(s[0]))
    row["stops"] = [{"reason": r, "detail": d} for r, d in stops]
    row["flags"] = [{"reason": r, "detail": d} for r, d in flags]
    row["verdict"] = "red" if stops else ("amber" if flags else "green")
    return row


# ══════════════════════════════════════════════════════════════ InboxKit MCP

class InboxKitError(RuntimeError):
    """One MCP call failed (transport, JSON-RPC or tool-level error)."""


def parse_sse(text: str) -> list[dict]:
    """Server-sent events -> the JSON-RPC messages on its `data:` lines."""
    out = []
    for line in (text or "").splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload:
                try:
                    out.append(json.loads(payload))
                except json.JSONDecodeError:
                    continue
    return out


def parse_messages(content_type: str, text: str) -> list[dict]:
    if "event-stream" in (content_type or "") or (text or "").lstrip().startswith(("event:", "data:")):
        return parse_sse(text)
    text = (text or "").strip()
    if not text:
        return []
    data = json.loads(text)
    return data if isinstance(data, list) else [data]


def tool_payload(messages: list[dict]) -> dict:
    """The tool's own JSON (`result.content[0].text`, itself a JSON string).
    A JSON-RPC error, `isError`, `error: true` or `success: false` raises."""
    for msg in messages:
        if msg.get("error"):
            raise InboxKitError(f"json-rpc error: {str(msg['error'])[:300]}")
        result = msg.get("result")
        if not isinstance(result, dict) or "content" not in result:
            continue
        content = result.get("content") or []
        text = content[0].get("text", "") if content else ""
        if result.get("isError"):
            raise InboxKitError(f"tool error: {text[:300]}")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise InboxKitError(f"tool returned non-JSON text: {text[:200]}") from None
        if isinstance(data, dict) and (data.get("error") is True or data.get("success") is False):
            raise InboxKitError(f"tool reported failure: {str(data.get('message') or data)[:300]}")
        return data
    raise InboxKitError("no tool result in response")


class InboxKitMCP:
    """InboxKit's MCP server spoken over plain HTTP: `initialize`, read the
    `mcp-session-id` header, `notifications/initialized`, then `tools/call`.
    `transport(body, session_id) -> (headers, text)` is the one seam a test
    replaces. `call` retries with backoff and, when every attempt fails,
    records the failure and returns None — a failed call is counted, never
    a crash. Thread-safe: callers fan out on a 4-worker pool."""

    def __init__(self, api_key: str, workspace_id: str = DEFAULT_WORKSPACE, *,
                 url: str = INBOXKIT_MCP_URL, transport=None, sleep=time.sleep,
                 attempts: int = MCP_ATTEMPTS):
        self._api_key = api_key
        self.workspace_id = workspace_id
        self.url = url
        self.transport = transport or self._http
        self._sleep = sleep
        self.attempts = attempts
        self.session_id: str | None = None
        # The tools this client may call (every one a read). The inbox check
        # (inbox_check.py) widens it to `list_email_threads` only.
        self.allowed_tools = READ_ONLY_TOOLS
        self._lock = threading.RLock()  # connect() takes it again via _id()
        self._next_id = 0
        self.calls = 0
        self.failures: list[dict] = []

    def _http(self, body: dict, session_id: str | None) -> tuple[dict, str]:
        headers = {"Authorization": f"Bearer {self._api_key}",
                   "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "User-Agent": MCP_USER_AGENT}
        if session_id:
            headers["mcp-session-id"] = session_id
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=MCP_TIMEOUT) as r:
            return {k.lower(): v for k, v in r.headers.items()}, r.read().decode(errors="replace")

    def _id(self) -> int:
        with self._lock:
            self._next_id += 1
            return self._next_id

    def connect(self) -> None:
        headers, text = self.transport(
            {"jsonrpc": "2.0", "id": self._id(), "method": "initialize",
             "params": {"protocolVersion": MCP_PROTOCOL, "capabilities": {},
                        "clientInfo": {"name": "gtm-hub-deliverability", "version": "1.0"}}},
            None)
        headers = {k.lower(): v for k, v in (headers or {}).items()}
        for msg in parse_messages(headers.get("content-type", ""), text):
            if msg.get("error"):
                raise InboxKitError(f"initialize failed: {str(msg['error'])[:300]}")
        session = headers.get("mcp-session-id")
        if not session:
            raise InboxKitError("initialize returned no mcp-session-id header")
        self.transport({"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
        self.session_id = session

    def _ensure_session(self) -> str:
        with self._lock:
            if self.session_id is None:
                self.connect()
            return self.session_id

    def call(self, name: str, args: dict) -> dict | None:
        if name not in self.allowed_tools:
            raise ValueError(f"{name} is not a read-only InboxKit tool; this collector never writes")
        if "confirm" in args:
            raise ValueError("this collector never sends `confirm` to InboxKit")
        args = {**args, "workspace_id": self.workspace_id}
        error = ""
        for attempt in range(self.attempts):
            try:
                session = self._ensure_session()
                with self._lock:
                    self.calls += 1
                headers, text = self.transport(
                    {"jsonrpc": "2.0", "id": self._id(), "method": "tools/call",
                     "params": {"name": name, "arguments": args}}, session)
                headers = {k.lower(): v for k, v in (headers or {}).items()}
                return tool_payload(parse_messages(headers.get("content-type", ""), text))
            except ValueError:
                raise
            except Exception as e:  # transport, timeout, parse, tool error
                error = f"{type(e).__name__}: {e}"[:300]
                if isinstance(e, urllib.error.HTTPError) and e.code in (400, 404):
                    with self._lock:
                        self.session_id = None  # expired session: reconnect next attempt
            if attempt < self.attempts - 1:
                self._sleep(2 ** attempt)
        with self._lock:
            self.failures.append({"tool": name, "uid": args.get("uid"),
                                  "action": args.get("action"), "error": error})
        return None


def ik_list_inboxes(client) -> list[dict] | None:
    """Every inbox in the workspace, or None when any page failed (a partial
    listing would turn into false `not_in_inboxkit` stops)."""
    out, page = [], 1
    while True:
        payload = client.call("list_inboxes", {"limit": 50, "page": page})
        if payload is None:
            return None
        data = payload.get("data") or {}
        inboxes = data.get("inboxes") or []
        out.extend(inboxes)
        pages = (data.get("pagination") or {}).get("pages")
        if not inboxes or (pages and page >= pages) or (not pages and len(inboxes) < 50):
            return out
        page += 1


def ik_health(client) -> dict[str, dict] | None:
    out, page = {}, 1
    while page <= 50:
        payload = client.call("get_mailboxes_health", {"limit": 50, "page": page})
        if payload is None:
            return None
        rows = payload.get("data") or []
        for row in rows:
            out[str(row.get("mailbox_id"))] = row
        if len(rows) < 50:
            return out
        page += 1
    return out


def ik_trends(client, uid: str, period: int) -> list[dict] | None:
    payload = client.call("get_mailbox_insights", {"uid": uid, "action": "trends", "period": period})
    return None if payload is None else list(payload.get("data") or [])


def ik_bounce_events(client, uid: str, period: int) -> list[dict] | None:
    """Every bounce event in `period` days, paged by offset. The NDR body is
    read once for the two Microsoft region tokens (`ndr_regions`) and then
    dropped: it is large and quotes other people's headers."""
    out, offset = [], 0
    for _ in range(BOUNCE_MAX_PAGES):
        payload = client.call("get_mailbox_insights", {
            "uid": uid, "action": "bounce-events", "period": period,
            "limit": BOUNCE_PAGE, "offset": offset})
        if payload is None:
            return None
        data = payload.get("data") or {}
        events = data.get("events") or []
        for ev in events:
            generating, sender = ndr_regions(ev)
            kept = {k: v for k, v in ev.items() if k not in ("body_text", "snippet")}
            kept.update({"generating_region": generating, "sender_region": sender})
            out.append(kept)
        total = data.get("total")
        offset += len(events)
        if not events or len(events) < BOUNCE_PAGE or (total is not None and offset >= total):
            break
    return out


def ik_placement_tests(client) -> dict | None:
    return client.call("get_inbox_placement_tests", {"action": "list"})


# ══════════════════════════════════════════════════════════════ mailbox facts

def spam_save_window(stats_by_date: list[dict], window: list[str]) -> tuple[int, int, dict]:
    """Smartlead warm-up `stats_by_date` -> (sent, spam saves, per-date) over
    the window's complete dates only (today's partial day is excluded)."""
    wanted = set(window)
    by_date: dict[str, dict] = {}
    for row in stats_by_date or []:
        d = str(row.get("date") or "")[:10]
        if d in wanted:
            by_date[d] = {"sent": to_int(row.get("sent_count")),
                          "spam_saves": to_int(row.get("save_from_spam_count"))}
    sent = sum(v["sent"] for v in by_date.values())
    saves = sum(v["spam_saves"] for v in by_date.values())
    return sent, saves, by_date


def smartlead_facts(acct, window: list[str]) -> dict:
    """PURE: one Smartlead `Account` -> the named fields this collector
    reads. The raw row carries passwords; nothing else is copied out."""
    raw = acct.raw or {}
    details = raw.get("warmup_details") or {}
    stats = raw.get("warmup_stats") or {}
    error = stats.get("error") if isinstance(stats, dict) else None
    sent, saves, by_date = spam_save_window(
        (stats.get("stats_by_date") if isinstance(stats, dict) else None) or [], window)
    email = acct.email.lower()
    return {
        "email": email,
        "domain": email.split("@")[-1],
        "platform": platform_of(raw),
        "warmup_status": details.get("status") or raw.get("warmup_status"),
        "reputation": parse_reputation(details.get("warmup_reputation")
                                       or (stats.get("warmup_reputation") if isinstance(stats, dict) else None)),
        "blocked_reason": details.get("blocked_reason"),
        "smtp_ok": raw.get("is_smtp_success"),
        "imap_ok": raw.get("is_imap_success"),
        "message_per_day": raw.get("message_per_day"),
        "daily_sent_count": raw.get("daily_sent_count"),
        "sl_sent": sent,
        "spam_saves": saves,
        "spam_save_pct": pct(saves, sent),
        "sl_by_date": by_date,
        "warmup_stats_error": error,
    }


def trend_window(rows: list[dict], window: list[str]) -> dict:
    """InboxKit `trends` rows -> window totals. outgoing = warm-up + other
    sends; hard % = hard bounces / outgoing."""
    wanted = set(window)
    by_date: dict[str, dict] = {}
    for row in rows or []:
        d = str(row.get("bucket") or "")[:10]
        if d in wanted:
            by_date[d] = {k: to_int(row.get(k)) for k in
                          ("warmup_sent", "sent", "bounce_hard", "bounce_soft")}
    ws = sum(v["warmup_sent"] for v in by_date.values())
    other = sum(v["sent"] for v in by_date.values())
    hard = sum(v["bounce_hard"] for v in by_date.values())
    soft = sum(v["bounce_soft"] for v in by_date.values())
    return {"warmup_sent": ws, "other_sent": other, "hard": hard, "soft": soft,
            "outgoing": ws + other, "hard_pct": pct(hard, ws + other), "ik_by_date": by_date}


def dedupe_events(events: list[dict]) -> list[dict]:
    """InboxKit sometimes returns the same bounce twice; one per message_id."""
    seen, out = set(), []
    for ev in events or []:
        key = ev.get("message_id") or (ev.get("to"), ev.get("received_at"), ev.get("bounce_enhanced_code"))
        if key in seen:
            continue
        seen.add(key)
        out.append(ev)
    return out


def events_in_window(events: list[dict], window: list[str]) -> list[dict]:
    wanted = set(window)
    return [ev for ev in events if str(ev.get("received_at") or "")[:10] in wanted]


def recipient(ev: dict) -> str:
    to = (ev.get("to") or "").strip()
    if not to and ev.get("failed_recipients"):
        to = str(ev["failed_recipients"][0]).strip()
    return to.lower()


_MS_HOST = re.compile(r"\b[A-Za-z0-9-]+\.([A-Za-z0-9]+)\.prod\.outlook\.com\b", re.IGNORECASE)


def region_token(text: str) -> str | None:
    """The Microsoft datacenter region of the first Exchange Online host in
    `text`: `SCVP298MB0031.CHLP298.PROD.OUTLOOK.COM` -> 'CHLP298'. Hosts
    without a region label (`*.outbound.protection.outlook.com`, Google)
    give None."""
    m = _MS_HOST.search(text or "")
    return m.group(1).upper() if m else None


def ndr_regions(ev: dict) -> tuple[str | None, str | None]:
    """PURE: (generating region, sender region) of one bounce event.
    Generating = the server that wrote the NDR (`bounce_reporting_mta`, else
    the body's "Generating server:" line). Sender = the chronologically FIRST
    Received hop of the original headers (the LAST `Received:` header, the
    MAPI submission on the sending mailbox's own server). Verified on the
    2026-09-19 burst (INDPRD01 == INDPRD01, our tenant) and the 2026-09-27
    refusals (CHLP298 / ESPP292 != INDP287, the recipient's tenant)."""
    body = ev.get("body_text") or ""
    generating = region_token(ev.get("bounce_reporting_mta") or "")
    if not generating:
        m = re.search(r"Generating server:\s*(\S+)", body)
        generating = region_token(m.group(1)) if m else None
    part = body.split("Original message headers:", 1)[1] if "Original message headers:" in body else body
    unfolded = re.sub(r"\r?\n[ \t]+", " ", part)
    received = [ln for ln in unfolded.splitlines() if ln.lower().startswith("received:")]
    sender = region_token(received[-1]) if received else None
    return generating, sender


def learn_own_region(events: list[dict]) -> str | None:
    """A mailbox's own outbound region, learned from all its NDRs: the most
    common parsed sender region. Lets an NDR whose body lacked the original
    headers still be classified."""
    counts = Counter(ev.get("sender_region") for ev in events if ev.get("sender_region"))
    return counts.most_common(1)[0][0] if counts else None


def classify_emergency(events: list[dict], cfg: dict, own_region: str | None = None) -> list[dict]:
    """PURE: one mailbox's (windowed) bounce events -> one hit per
    emergency-class code, each OWN-SIDE or REMOTE (coordinator's rule,
    2026-09-29). Codes outside `emergency_remote_classifiable_codes`
    (5.1.8, 5.7.705, the Google codes) are always own-side. A classifiable
    code is own-side when the mailbox hit it at >= `emergency_own_side_min_domains`
    recipient domains that UTC day (the spread rule), else when the
    generating region equals the sender's own region; remote when both
    regions are known and differ; own-side "unclassified" otherwise."""
    codes = {str(c) for c in cfg["emergency_codes"]}
    classifiable = {str(c) for c in cfg["emergency_remote_classifiable_codes"]}
    spread_min = int(cfg["emergency_own_side_min_domains"])
    hits = [ev for ev in events if str(ev.get("bounce_enhanced_code") or "") in codes]
    spread: dict[tuple[str, str], set] = {}
    for ev in hits:
        key = (str(ev.get("bounce_enhanced_code")), str(ev.get("received_at") or "")[:10])
        spread.setdefault(key, set()).add(recipient(ev).split("@")[-1])
    out = []
    for ev in hits:
        code = str(ev.get("bounce_enhanced_code"))
        day = str(ev.get("received_at") or "")[:10]
        to = recipient(ev)
        generating = ev.get("generating_region")
        sender = ev.get("sender_region") or own_region
        domains = len(spread[(code, day)])
        if code not in classifiable:
            side, basis = "own", "always own-side"
        elif domains >= spread_min:
            side, basis = "own", f"spread: {domains} recipient domains that day"
        elif generating and sender:
            side = "own" if generating == sender else "remote"
            basis = f"region {generating} {'==' if side == 'own' else '!='} sender {sender}"
        else:
            side, basis = "own", "unclassified: region not parseable"
        out.append({"code": code, "date": day, "to": to, "recipient_domain": to.split("@")[-1],
                    "type": ev.get("event_type"), "side": side, "basis": basis,
                    "generating_region": generating, "sender_region": sender})
    return out


def bounce_anatomy(events_by_mailbox: dict[str, list[dict]], cfg: dict,
                   own_regions: dict[str, str | None] | None = None) -> dict:
    """One platform's sampled bounce events (already windowed) -> codes
    histogram (with own-side / remote counts for emergency-class codes),
    `-wup` share, distinct recipient domains, repeat addresses and every
    emergency-class hit with its mailbox, date and side."""
    events: list[dict] = []
    hits: list[dict] = []
    for mailbox, evs in sorted(events_by_mailbox.items()):
        evs = dedupe_events(evs)
        events.extend(evs)
        hits.extend({"mailbox": mailbox, **hit} for hit in
                    classify_emergency(evs, cfg, (own_regions or {}).get(mailbox)))
    sides: dict[str, dict] = {}
    for hit in hits:
        sides.setdefault(hit["code"], {"own": 0, "remote": 0})[hit["side"]] += 1
    events = dedupe_events(events)
    recipients = [recipient(ev) for ev in events]
    counts = Counter(r for r in recipients if r)
    wup = sum(1 for r in recipients if WUP_MARKER in r)
    return {
        "mailboxes_sampled": len(events_by_mailbox),
        "events": len(events),
        "hard": sum(1 for ev in events if ev.get("event_type") == "bounce_hard"),
        "soft": sum(1 for ev in events if ev.get("event_type") == "bounce_soft"),
        "codes": dict(Counter(str(ev.get("bounce_enhanced_code") or "none") for ev in events).most_common()),
        "wup": wup,
        "wup_share_pct": pct(wup, len(events)),
        "recipient_domains": len({r.split("@")[-1] for r in recipients if "@" in r}),
        "repeat_addresses": [[a, n] for a, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])) if n > 1],
        "code_sides": sides,
        "emergency": sorted((h for h in hits if h["side"] == "own"), key=lambda e: (e["date"], e["mailbox"])),
        "remote_refused": sorted((h for h in hits if h["side"] == "remote"), key=lambda e: (e["date"], e["mailbox"])),
    }


def judge_mailbox(m: dict, cfg: dict) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """PURE: one mailbox's merged Smartlead + InboxKit facts -> (stops, flags),
    stops ordered by MAILBOX_PRECEDENCE."""
    stops: list[tuple[str, str]] = []
    flags: list[tuple[str, str]] = []
    emergency = m.get("emergency") or []
    if emergency:
        shown = "; ".join(f"{e['code']} {e['date']} to {e['to']} (own-side, {e.get('basis', 'always own-side')})"
                          for e in emergency[:3])
        more = f" (+{len(emergency) - 3} more)" if len(emergency) > 3 else ""
        stops.append(("deliv:emergency_code", shown + more))
    remote = m.get("remote_refused") or []
    if remote:
        shown = "; ".join(f"{e['code']} from {e['recipient_domain']} on {e['date']} ({e['basis']})"
                          for e in remote[:3])
        more = f" (+{len(remote) - 3} more)" if len(remote) > 3 else ""
        flags.append(("deliv:remote_ip_refused", shown + more))
    if m.get("blocked_reason"):
        stops.append(("deliv:warmup_blocked", str(m["blocked_reason"])[:200]))
    if m.get("smtp_ok") is False or m.get("imap_ok") is False:
        stops.append(("deliv:connection_failed", f"smtp={m.get('smtp_ok')} imap={m.get('imap_ok')}"))
    if str(m.get("warmup_status") or "").upper() != "ACTIVE":
        stops.append(("deliv:warmup_not_active", f"status={m.get('warmup_status')}"))

    rep = band_low(m.get("reputation"), cfg["warmup_reputation_min"])
    if rep == "red":
        stops.append(("deliv:reputation_low", f"reputation {m.get('reputation')}%"))
    elif rep == "amber":
        flags.append(("deliv:reputation_amber", f"reputation {m.get('reputation')}%"))

    spam = band_high(m.get("spam_save_pct"), cfg["spam_save_pct"])
    spam_detail = f"{m.get('spam_saves')} saves / {m.get('sl_sent')} sent = {m.get('spam_save_pct')}%"
    if spam == "red":
        stops.append(("deliv:spam_saves_high", spam_detail))
    elif spam == "amber":
        flags.append(("deliv:spam_saves_amber", spam_detail))

    hard = band_high(m.get("hard_pct"), cfg["mailbox_hard_bounce_pct"])
    hard_detail = f"{m.get('hard')} hard / {m.get('outgoing')} outgoing = {m.get('hard_pct')}%"
    if hard == "red":
        stops.append(("deliv:hard_bounce_high", hard_detail))
    elif hard == "amber":
        flags.append(("deliv:hard_bounce_amber", hard_detail))

    health = m.get("health_status")
    if health == "critical":
        stops.append(("deliv:inboxkit_critical", f"InboxKit health critical, 7d bounce {m.get('health_bounce_rate_pct')}%"))
    elif health == "warning":
        flags.append(("deliv:inboxkit_warning", f"InboxKit health warning, 7d bounce {m.get('health_bounce_rate_pct')}%"))
    if m.get("ik_listed") is False:
        stops.append(("deliv:not_in_inboxkit", "no InboxKit inbox with this address"))
    if m.get("ik_fetch_failed"):
        flags.append(("deliv:inboxkit_fetch_failed", ", ".join(m["ik_fetch_failed"])))
    if m.get("warmup_stats_error"):
        flags.append(("deliv:warmup_stats_failed", str(m["warmup_stats_error"])[:200]))
    stops.sort(key=lambda s: MAILBOX_PRECEDENCE.index(s[0]))
    return stops, flags


def choose_bounce_sample(mailboxes: dict[str, dict], cfg: dict, per_platform: int) -> list[str]:
    """Bounce events are fetched for every mailbox amber/red on bounces (or
    InboxKit health warning/critical), plus the `per_platform` mailboxes per
    platform with the most window bounces. A mailbox with no bounces in the
    window has no events to read and is never sampled."""
    chosen = [e for e, m in sorted(mailboxes.items()) if m.get("ik_uid") and (
        band_high(m.get("hard_pct"), cfg["mailbox_hard_bounce_pct"])
        or m.get("health_status") in ("critical", "warning"))]
    taken = set(chosen)
    for plat in sorted({m["platform"] for m in mailboxes.values()}):
        cands = [e for e, m in mailboxes.items() if m["platform"] == plat and e not in taken
                 and m.get("ik_uid") and (m.get("hard") or 0) + (m.get("soft") or 0) > 0]
        cands.sort(key=lambda e: (-((mailboxes[e].get("hard") or 0) + (mailboxes[e].get("soft") or 0)), e))
        chosen.extend(cands[:per_platform])
    return chosen


# ══════════════════════════════════════════════════════════════ campaigns

def campaign_counts(row: dict) -> dict:
    return {"sent": to_int(row.get("sent_count")), "replies": to_int(row.get("reply_count")),
            "bounces": to_int(row.get("bounce_count")),
            "unsubscribes": to_int(row.get("unsubscribed_count"))}


def campaign_arrives(status: str, lifetime_sent: int) -> bool:
    return str(status or "").upper() != "DRAFTED" or lifetime_sent > 0


def campaign_delta(current: dict, previous: dict | None) -> tuple[dict, str]:
    """Week delta against the previous snapshot's lifetime counts for the
    same campaign; with no previous counts, lifetime (basis 'lifetime')."""
    if not previous:
        return dict(current), "lifetime"
    return {k: max(0, current[k] - to_int(previous.get(k))) for k in current}, "week"


def settings_drift(raw: dict, expected: dict) -> list[str]:
    drift = []
    for key, want in expected.items():
        have = raw.get(key)
        if isinstance(want, list):
            if set(have or []) != set(want):
                drift.append(f"{key}={sorted(have or [])} (want {sorted(want)})")
        elif have != want:
            drift.append(f"{key}={have} (want {want})")
    return drift


def judge_campaign(delta: dict, drift: list[str], cfg: dict) -> tuple[list, list]:
    stops, flags = [], []
    sent = delta["sent"]
    if sent <= 0:
        flags.append(("deliv:no_campaign_sends", "0 sent in window"))
    bounce = band_high(pct(delta["bounces"], sent), cfg["campaign_bounce_pct"])
    unsub = band_high(pct(delta["unsubscribes"], sent), cfg["campaign_unsubscribe_pct"])
    b_detail = f"{delta['bounces']} / {sent} sent = {pct(delta['bounces'], sent)}%"
    u_detail = f"{delta['unsubscribes']} / {sent} sent = {pct(delta['unsubscribes'], sent)}%"
    if bounce == "red":
        stops.append(("deliv:campaign_bounce_high", b_detail))
    elif bounce == "amber":
        flags.append(("deliv:campaign_bounce_amber", b_detail))
    if unsub == "red":
        stops.append(("deliv:campaign_unsubscribe_high", u_detail))
    elif unsub == "amber":
        flags.append(("deliv:campaign_unsubscribe_amber", u_detail))
    if drift:
        stops.append(("deliv:campaign_settings_drift", "; ".join(drift)))
    stops.sort(key=lambda s: CAMPAIGN_PRECEDENCE.index(s[0]))
    return stops, flags


# ══════════════════════════════════════════════════════════════ aggregates

def platform_daily(mailboxes: dict[str, dict], window: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for plat in sorted({m["platform"] for m in mailboxes.values()}):
        rows = []
        for d in window:
            t = {"date": d, "warmup_sent": 0, "other_sent": 0, "hard": 0, "soft": 0,
                 "sl_sent": 0, "spam_saves": 0}
            for m in mailboxes.values():
                if m["platform"] != plat:
                    continue
                ik = (m.get("ik_by_date") or {}).get(d) or {}
                t["warmup_sent"] += ik.get("warmup_sent", 0)
                t["other_sent"] += ik.get("sent", 0)
                t["hard"] += ik.get("bounce_hard", 0)
                t["soft"] += ik.get("bounce_soft", 0)
                sl = (m.get("sl_by_date") or {}).get(d) or {}
                t["sl_sent"] += sl.get("sent", 0)
                t["spam_saves"] += sl.get("spam_saves", 0)
            t["hard_pct"] = pct(t["hard"], t["warmup_sent"] + t["other_sent"])
            t["spam_save_pct"] = pct(t["spam_saves"], t["sl_sent"])
            rows.append(t)
        out[plat] = rows
    return out


def platform_summary(mailboxes: dict[str, dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for plat in sorted({m["platform"] for m in mailboxes.values()}):
        ms = [m for m in mailboxes.values() if m["platform"] == plat]
        s = {k: sum((m.get(k) or 0) for m in ms)
             for k in ("warmup_sent", "other_sent", "outgoing", "hard", "soft", "sl_sent", "spam_saves")}
        reps = [m["reputation"] for m in ms if m.get("reputation") is not None]
        s.update({
            "mailboxes": len(ms),
            "red": sum(1 for m in ms if m.get("verdict") == "red"),
            "amber": sum(1 for m in ms if m.get("verdict") == "amber"),
            "green": sum(1 for m in ms if m.get("verdict") == "green"),
            "hard_pct": pct(s["hard"], s["outgoing"]),
            "spam_save_pct": pct(s["spam_saves"], s["sl_sent"]),
            "min_reputation": min(reps) if reps else None,
        })
        out[plat] = s
    return out


WOW_METRICS = ("hard_pct", "spam_save_pct", "min_reputation", "red", "amber")


def week_over_week(current: dict[str, dict], previous: dict[str, dict] | None) -> list[dict]:
    """Per platform and metric: this week, previous, change. Empty when
    there is no previous snapshot (the caller says so)."""
    if not previous:
        return []
    rows = []
    for plat in sorted(set(current) | set(previous)):
        now, prev = current.get(plat) or {}, previous.get(plat) or {}
        for metric in WOW_METRICS:
            a, b = now.get(metric), prev.get(metric)
            change = round(a - b, 2) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None
            rows.append({"platform": plat, "metric": metric, "now": a, "previous": b, "change": change})
    return rows


def find_previous_snapshot(directory: str, before_date: str) -> tuple[str | None, dict | None]:
    """The newest `*-deliverability*.json` run report with a snapshot whose
    run started on an EARLIER UTC date than `before_date` (a same-day re-run
    is not last week)."""
    best: tuple[str, str, dict] | None = None
    for path in glob.glob(os.path.join(directory, "*-deliverability*.json")):
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        snap = (data.get("report") or {}).get("snapshot") if isinstance(data, dict) else None
        started = str(data.get("started") or "") if isinstance(data, dict) else ""
        if not snap or not started or started[:10] >= before_date:
            continue
        if best is None or started > best[0]:
            best = (started, path, snap)
    return (best[1], best[2]) if best else (None, None)


# ══════════════════════════════════════════════════════════════ the run

def _pool_map(fn, items, workers: int) -> list:
    """Map with a small thread pool; an exception becomes None for that item
    (callers already treat None as a failed fetch)."""
    def safe(x):
        try:
            return fn(x)
        except Exception:
            return None
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(safe, items))


def _record(stage, row_id: str, stops, flags, ledger_errors: list) -> None:
    """Arrive, then exactly one fate, then every flag. A code missing from
    reasons.py is caught and kept so the report can say so."""
    try:
        stage.arrive(row_id)
        if stops:
            first, first_detail = stops[0]
            rest = "; ".join(f"{r}: {d}" for r, d in stops[1:])
            stage.stop(row_id, first, detail=first_detail + (f" | also {rest}" if rest else ""))
        else:
            stage.pass_on(row_id)
        for reason, detail in flags:
            stage.flag(row_id, reason, detail=detail)
    except LedgerError as e:
        ledger_errors.append(e)


def collect(*, smartlead, inboxkit, resolver, cfg: dict, today: date, days: int,
            bounce_sample: int = DEFAULT_BOUNCE_SAMPLE, label: str = DEFAULT_LABEL,
            skip_inboxkit: bool = False, skip_dns: bool = False,
            directory: str | None = None, previous_directory: str | None = None,
            started: str | None = None, quiet: bool = False) -> tuple[int, dict, str | None]:
    """The whole weekly collection. Every dependency is injected (tests hand
    in fakes): `smartlead` exposes `accounts`, `campaigns`, `analytics`;
    `inboxkit` exposes `call`, `calls`, `failures`; `resolver` exposes
    `query` and `https`. Returns (exit code, report, markdown path)."""
    started = started or now_iso()
    window = window_dates(today, days)
    led = Ledger("deliverability", vocabulary=DELIV_REASONS, flag_vocabulary=DELIV_FLAGS)
    ledger_errors: list = []
    skipped = [s for s, on in (("inboxkit", skip_inboxkit), ("dns", skip_dns)) if on]
    out_dir = directory if directory is not None else runs_dir(TOOL)
    prev_path, prev = find_previous_snapshot(previous_directory or out_dir, today.isoformat())

    # ---- Smartlead fleet -------------------------------------------------
    exclude = {d.lower() for d in cfg["exclude_domains"]}
    accounts = smartlead.accounts(warmup_stats=True)
    fleet = {e.lower(): a for e, a in accounts.items() if e.split("@")[-1].lower() not in exclude}
    mailboxes = {e: smartlead_facts(a, window) for e, a in sorted(fleet.items())}
    domain_platforms: dict[str, Counter] = {}
    for m in mailboxes.values():
        domain_platforms.setdefault(m["domain"], Counter())[m["platform"]] += 1

    # ---- 1. controls + 2. domains ---------------------------------------
    controls: dict = {}
    domain_rows: list[dict] = []
    if not skip_dns:
        controls = run_controls(resolver)
        ctl_stage = led.stage("controls")
        for key in ("dbl", "surbl"):
            c = controls[key]
            stops = [] if c["ok"] else [("deliv:blocklist_unverified",
                                         f"control answered {c['answers'] or 'nothing'}"
                                         + ("" if c["lookup_ok"] else " (lookup failed)"))]
            _record(ctl_stage, c["id"], stops, [], ledger_errors)
        brand = [d.lower() for d in cfg["brand_domains"]]
        plan = [(d, False, domain_platforms[d].most_common(1)[0][0]) for d in sorted(domain_platforms)]
        plan += [(d, True, "") for d in brand if d not in domain_platforms]
        facts = _pool_map(lambda p: collect_domain(p[0], resolver, brand=p[1], platform=p[2]),
                          plan, DNS_WORKERS)
        dstage = led.stage("domains")
        for (d, is_brand, plat), f in zip(plan, facts):
            if f is None:  # the lookups themselves raised: say so, guess nothing
                row = {"domain": d, "platform": plat or "unknown", "brand": is_brand,
                       "stops": [{"reason": "deliv:dns_lookup_failed", "detail": "domain collector raised"}],
                       "flags": [], "verdict": "red"}
            else:
                row = judge_domain(f, cfg, dbl_verified=controls["dbl"]["ok"],
                                   surbl_verified=controls["surbl"]["ok"])
            domain_rows.append(row)
            _record(dstage, d, [(s["reason"], s["detail"]) for s in row["stops"]],
                    [(x["reason"], x["detail"]) for x in row["flags"]], ledger_errors)

    # ---- 3. mailboxes ------------------------------------------------------
    ik_meta: dict = {"skipped": skip_inboxkit}
    anatomy: dict = {}
    placement: dict | None = None
    if not skip_inboxkit:
        inboxes = ik_list_inboxes(inboxkit)
        health = ik_health(inboxkit)
        by_email = {(i.get("email_address") or "").lower(): i for i in (inboxes or [])}
        ik_meta.update({"inboxes_listed": None if inboxes is None else len(inboxes),
                        "health_rows": None if health is None else len(health)})
        for email, m in mailboxes.items():
            inbox = by_email.get(email)
            m["ik_listed"] = None if inboxes is None else inbox is not None
            m["ik_uid"] = (inbox or {}).get("mailbox_uid")
            m["ik_fetch_failed"] = []
            if inboxes is None:
                m["ik_fetch_failed"].append("list_inboxes")
            if health is None:
                m["ik_fetch_failed"].append("health")
            h = (health or {}).get(str(m["ik_uid"])) if m["ik_uid"] else None
            if h:
                m.update({"health_status": h.get("status"),
                          "health_bounce_rate_pct": round(float(h.get("bounce_rate_percent") or 0), 2),
                          "health_sent_7d": h.get("sent_7d"), "health_bounce_7d": h.get("bounce_7d")})
        with_uid = [e for e, m in mailboxes.items() if m.get("ik_uid")]
        trends = _pool_map(lambda e: ik_trends(inboxkit, mailboxes[e]["ik_uid"], days),
                           with_uid, MCP_MAX_WORKERS)
        for email, rows in zip(with_uid, trends):
            if rows is None:
                mailboxes[email]["ik_fetch_failed"].append("trends")
            else:
                mailboxes[email].update(trend_window(rows, window))
        sample = choose_bounce_sample(mailboxes, cfg, bounce_sample)
        # period + 1: "last N days" is counted from now, so +1 day covers
        # the window's first date whole; events are then cut to the window.
        events = _pool_map(lambda e: ik_bounce_events(inboxkit, mailboxes[e]["ik_uid"], days + 1),
                           sample, MCP_MAX_WORKERS)
        per_platform: dict[str, dict[str, list]] = {}
        own_regions: dict[str, str | None] = {}
        for email, evs in zip(sample, events):
            m = mailboxes[email]
            if evs is None:
                m["ik_fetch_failed"].append("bounce-events")
                m["bounce_events"] = "failed"
                continue
            evs = dedupe_events(evs)
            # Own region is learned from EVERY fetched NDR, the window cut
            # comes after: an older NDR still says where this mailbox sends from.
            own_regions[email] = m["own_region"] = learn_own_region(evs)
            evs = events_in_window(evs, window)
            m["bounce_events"] = len(evs)
            hits = classify_emergency(evs, cfg, own_regions[email])
            m["emergency"] = [h for h in hits if h["side"] == "own"]
            m["remote_refused"] = [h for h in hits if h["side"] == "remote"]
            per_platform.setdefault(m["platform"], {})[email] = evs
        anatomy = {plat: bounce_anatomy(per_platform.get(plat, {}), cfg, own_regions)
                   for plat in sorted({m["platform"] for m in mailboxes.values()})}
        placement = ik_placement_tests(inboxkit)
        ik_meta.update({"calls": inboxkit.calls, "failures": len(inboxkit.failures),
                        "failure_samples": inboxkit.failures[:20], "bounce_sampled": len(sample)})

    mstage = led.stage("mailboxes")
    for email, m in mailboxes.items():
        stops, flags = judge_mailbox(m, cfg)
        m["stops"] = [{"reason": r, "detail": d} for r, d in stops]
        m["flags"] = [{"reason": r, "detail": d} for r, d in flags]
        m["verdict"] = "red" if stops else ("amber" if flags else "green")
        _record(mstage, email, stops, flags, ledger_errors)

    # ---- 4. campaigns ------------------------------------------------------
    campaigns = smartlead.campaigns()
    analytics = {str(r.get("campaign_id")): r for r in smartlead.analytics()}
    prev_campaigns = (prev or {}).get("campaigns") or {}
    expected = cfg["expected_campaign_settings"]
    campaign_rows: list[dict] = []
    camp_stage = led.stage("campaigns")
    for c in sorted(campaigns, key=lambda c: (c.name or "", c.id)):
        raw = c.raw or {}
        status = str(raw.get("status") or c.status)
        counts = campaign_counts(analytics.get(str(c.id)) or {})
        drift = settings_drift(raw, expected)
        row = {"id": str(c.id), "name": c.name, "status": status, "lifetime": counts,
               "analytics_missing": str(c.id) not in analytics, "drift": drift,
               "settings": {k: raw.get(k) for k in expected}}
        if campaign_arrives(status, counts["sent"]):
            delta, basis = campaign_delta(counts, (prev_campaigns.get(str(c.id)) or {}).get("lifetime"))
            stops, flags = judge_campaign(delta, drift, cfg)
            row.update({"arrived": True, "delta": delta, "basis": basis,
                        "reply_pct": pct(delta["replies"], delta["sent"]),
                        "bounce_pct": pct(delta["bounces"], delta["sent"]),
                        "unsubscribe_pct": pct(delta["unsubscribes"], delta["sent"]),
                        "stops": [{"reason": r, "detail": d} for r, d in stops],
                        "flags": [{"reason": r, "detail": d} for r, d in flags],
                        "verdict": "red" if stops else ("amber" if flags else "green")})
            _record(camp_stage, str(c.id), stops, flags, ledger_errors)
        else:
            row["arrived"] = False
        campaign_rows.append(row)
    arrived_campaigns = [r for r in campaign_rows if r["arrived"]]
    statuses = Counter(r["status"] for r in campaign_rows)
    campaign_note = ("" if arrived_campaigns else
                     "no campaign sends in window ("
                     + f"{len(campaign_rows)} campaigns: "
                     + ", ".join(f"{n} {s}" for s, n in sorted(statuses.items())) + ")")

    # ---- aggregates, week-over-week, report -----------------------------------
    summary_by_platform = platform_summary(mailboxes)
    daily = platform_daily(mailboxes, window)
    wow = week_over_week(summary_by_platform, (prev or {}).get("platform_summary"))
    snapshot = {
        "today": today.isoformat(),
        "window": {"start": window[0], "end": window[-1], "days": days},
        "controls": controls,
        "domains": domain_rows,
        "mailboxes": mailboxes,
        "platform_daily": daily,
        "platform_summary": summary_by_platform,
        "bounce_anatomy": anatomy,
        "campaigns": {r["id"]: {k: r[k] for k in ("name", "status", "lifetime", "settings")}
                      for r in campaign_rows},
        "placement_tests": placement,
    }
    domain_verdicts = Counter(r["verdict"] for r in domain_rows)
    summary = {
        "window": f"{window[0]}..{window[-1]}",
        "mailboxes": {p: s["mailboxes"] for p, s in summary_by_platform.items()},
        "mailbox_verdicts": dict(Counter(m["verdict"] for m in mailboxes.values())),
        "domains": len(domain_rows),
        "domain_verdicts": dict(domain_verdicts),
        "controls_verified": (None if skip_dns else
                              bool(controls["dbl"]["ok"] and controls["surbl"]["ok"])),
        "campaigns_total": len(campaign_rows),
        "campaigns_arrived": len(arrived_campaigns),
        "campaign_note": campaign_note,
        "inboxkit_calls": ik_meta.get("calls"),
        "inboxkit_failures": ik_meta.get("failures"),
        "findings": dict(Counter(s["reason"] for coll in (domain_rows, list(mailboxes.values()),
                                                          arrived_campaigns)
                                 for r in coll for s in r.get("stops", []) + r.get("flags", []))),
    }
    extra = {
        "window": snapshot["window"],
        "skipped": skipped,
        "summary": summary,
        "previous_snapshot": os.path.relpath(prev_path, _repo_root()) if prev_path else None,
        "week_over_week": wow,
        "inboxkit": ik_meta,
        "campaign_rows": campaign_rows,
        "snapshot": snapshot,
    }
    ended = now_iso()
    path, report = write_report(tool=TOOL, label=label, ledger=led, started=started, ended=ended,
                                applied=False, extra=extra, directory=out_dir,
                                ledger_errors=ledger_errors)
    md_path = None
    if path:
        md_path = os.path.splitext(path)[0] + ".md"
        try:
            with open(md_path, "w") as f:
                f.write(render_markdown(report, json_path=path))
        except OSError as e:
            report["markdown_error"] = str(e)
            md_path = None
    if not quiet:
        for line in summary_lines(report, json_path=path, md_path=md_path):
            print(line)
    if not report.get("balanced", True):
        print(led.render(), file=sys.stderr)
        return 1, report, md_path
    return 0, report, md_path


# ══════════════════════════════════════════════════════════════ rendering

def _fmt_pct(v) -> str:
    return "-" if v is None else f"{v:.1f}%"


def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _rel(path: str | None) -> str:
    if not path:
        return "-"
    try:
        return os.path.relpath(path, _repo_root())
    except ValueError:
        return path


def md_table(headers: list[str], rows: list[list]) -> str:
    def cell(x) -> str:
        return str(x).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(x) for x in r) + " |" for r in rows]
    return "\n".join(lines)


def summary_lines(report: dict, *, json_path: str | None = None, md_path: str | None = None) -> list[str]:
    extra = report.get("report") or {}
    s = extra.get("summary") or {}
    snap = extra.get("snapshot") or {}
    stages = {st["name"]: st for st in report.get("stages", [])}
    lines = [f"deliverability  window {s.get('window')}  skipped: {', '.join(extra.get('skipped') or []) or 'none'}"]
    if s.get("controls_verified") is not None:
        c = snap.get("controls") or {}
        lines.append(f"controls: {'verified' if s['controls_verified'] else 'NOT verified'} "
                     f"(DBL {c.get('dbl', {}).get('answers')}, SURBL {c.get('surbl', {}).get('answers')})")
    for name in ("controls", "domains", "mailboxes", "campaigns"):
        st = stages.get(name)
        if st:
            lines.append(f"{name}: arrived {st['arrived']}  passed {st['passed']}  "
                         f"stopped {len(st['stopped'])}  flagged rows {len({f['id'] for f in st['flags']})}")
    lines.append(f"domain verdicts: {s.get('domain_verdicts')}")
    lines.append(f"mailboxes: {s.get('mailboxes')}  verdicts: {s.get('mailbox_verdicts')}")
    for plat, ps in sorted((snap.get("platform_summary") or {}).items()):
        lines.append(f"  {plat}: hard {_fmt_pct(ps.get('hard_pct'))}  spam-save {_fmt_pct(ps.get('spam_save_pct'))}  "
                     f"min rep {_fmt(ps.get('min_reputation'))}  red {ps.get('red')}  amber {ps.get('amber')}")
    anat = (snap.get("bounce_anatomy") or {}).values()
    lines.append(f"emergency-class codes in window: own-side {sum(len(a.get('emergency', [])) for a in anat)}, "
                 f"remote {sum(len(a.get('remote_refused', [])) for a in anat)}")
    lines.append(f"campaigns: {s.get('campaigns_arrived')} of {s.get('campaigns_total')} arrived"
                 + (f" - {s['campaign_note']}" if s.get("campaign_note") else ""))
    if s.get("inboxkit_calls") is not None:
        lines.append(f"inboxkit: {s.get('inboxkit_calls')} calls, {s.get('inboxkit_failures')} failed after retries")
    lines.append(f"findings: {s.get('findings') or 'none'}")
    lines.append(f"previous snapshot: {extra.get('previous_snapshot') or 'none (this run is the baseline)'}")
    lines.append(f"ledger: {'balanced' if report.get('balanced') else 'UNBALANCED'}")
    lines.append(f"wrote {_rel(json_path)}")
    lines.append(f"wrote {_rel(md_path)}")
    return lines


def render_markdown(report: dict, *, json_path: str | None = None) -> str:
    extra = report.get("report") or {}
    s = extra.get("summary") or {}
    snap = extra.get("snapshot") or {}
    ps = snap.get("platform_summary") or {}
    plats = sorted(ps)
    out: list[str] = []
    w = snap.get("window") or {}
    out.append(f"# Deliverability data, {snap.get('today')} (window {w.get('start')}..{w.get('end')}, {w.get('days')} days)\n")
    out.append(f"Collected by `python3 -m tools.ingest.deliverability`; run report `{_rel(json_path)}`. "
               f"Skipped: {', '.join(extra.get('skipped') or []) or 'nothing'}.\n")

    # Summary
    out.append("## Summary\n")
    out.append("Per platform over the window; red = at least one stop, amber = flags only.\n")
    def total(key):
        vals = [ps[p].get(key) or 0 for p in plats]
        return sum(vals)
    rows = [["Mailboxes"] + [ps[p]["mailboxes"] for p in plats] + [total("mailboxes")],
            ["Red"] + [ps[p]["red"] for p in plats] + [total("red")],
            ["Amber"] + [ps[p]["amber"] for p in plats] + [total("amber")],
            ["Green"] + [ps[p]["green"] for p in plats] + [total("green")],
            ["Hard-bounce %"] + [_fmt_pct(ps[p]["hard_pct"]) for p in plats]
            + [_fmt_pct(pct(total("hard"), total("outgoing")))],
            ["Spam-save %"] + [_fmt_pct(ps[p]["spam_save_pct"]) for p in plats]
            + [_fmt_pct(pct(total("spam_saves"), total("sl_sent")))],
            ["Min reputation"] + [_fmt(ps[p]["min_reputation"]) for p in plats]
            + [_fmt(min((ps[p]["min_reputation"] for p in plats if ps[p]["min_reputation"] is not None), default=None))]]
    out.append(md_table(["Measure"] + plats + ["Total"], rows) + "\n")
    cv = s.get("controls_verified")
    c = snap.get("controls") or {}
    dv = s.get("domain_verdicts") or {}
    out.append(md_table(["Check", "Value"], [
        ["Blocklist controls verified", "skipped" if cv is None else
         f"{'yes' if cv else 'NO'} (DBL {c.get('dbl', {}).get('answers')}, SURBL {c.get('surbl', {}).get('answers')})"],
        ["Domains", f"{s.get('domains')} (green {dv.get('green', 0)}, amber {dv.get('amber', 0)}, red {dv.get('red', 0)})"],
        ["InboxKit calls / failed after retries", f"{_fmt(s.get('inboxkit_calls'))} / {_fmt(s.get('inboxkit_failures'))}"],
        ["Campaigns arrived", f"{s.get('campaigns_arrived')} of {s.get('campaigns_total')}"],
        ["Ledger", "balanced" if report.get("balanced") else "UNBALANCED"],
    ]) + "\n")

    # Domains
    out.append("## Domains\n")
    if not snap.get("domains"):
        out.append("DNS checks skipped this run.\n")
    else:
        out.append("One row per domain; brand domains skip the redirect and nameserver checks.\n")
        out.append(md_table(["Domain", "Platform", "MX", "SPF", "DKIM", "DMARC", "DBL", "SURBL", "Redirect", "NS", "Verdict"], [
            [d["domain"] + (" (brand)" if d["brand"] else ""), d["platform"], d.get("mx"),
             "1 record" if d.get("spf_count") == 1 else d.get("spf"), d.get("dkim"), d.get("dmarc"),
             d.get("dbl"), d.get("surbl"), d.get("redirect"),
             "cloudflare" if "cloudflare" in str(d.get("ns")).lower() else d.get("ns"),
             d["verdict"] + (": " + ", ".join(x["reason"] for x in d["stops"] + d["flags"])
                             if d["stops"] or d["flags"] else "")]
            for d in snap["domains"]]) + "\n")

    # Platform daily trend
    out.append("## Platform daily trend\n")
    out.append("InboxKit sends and bounces, Smartlead warm-up spam saves, per UTC day.\n")
    trend_rows = []
    for plat, days_rows in sorted((snap.get("platform_daily") or {}).items()):
        for t in days_rows:
            trend_rows.append([plat, t["date"], t["warmup_sent"], t["other_sent"], t["hard"], t["soft"],
                               _fmt_pct(t["hard_pct"]), t["spam_saves"], _fmt_pct(t["spam_save_pct"])])
    out.append(md_table(["Platform", "Date", "Warm-up sent", "Other sent", "Hard", "Soft", "Hard %",
                         "Spam saves", "Spam-save %"], trend_rows) + "\n")

    # Worst mailboxes
    mbs = list((snap.get("mailboxes") or {}).values())
    out.append("## Worst 10 mailboxes by hard-bounce %\n")
    out.append("Hard bounces over warm-up plus other sends in the window (InboxKit).\n")
    worst_hard = sorted([m for m in mbs if m.get("hard_pct") is not None],
                        key=lambda m: (-m["hard_pct"], m["email"]))[:10]
    out.append(md_table(["Mailbox", "Platform", "Outgoing", "Hard", "Hard %", "Soft", "Verdict"], [
        [m["email"], m["platform"], m.get("outgoing"), m.get("hard"), _fmt_pct(m.get("hard_pct")),
         m.get("soft"), m["verdict"]] for m in worst_hard]) + "\n")
    out.append("## Worst 10 mailboxes by spam-save %\n")
    out.append("Smartlead warm-up saves from spam over warm-up sends in the window.\n")
    worst_spam = sorted([m for m in mbs if m.get("spam_save_pct") is not None],
                        key=lambda m: (-m["spam_save_pct"], -(m.get("spam_saves") or 0), m["email"]))[:10]
    out.append(md_table(["Mailbox", "Platform", "Smartlead sent", "Spam saves", "Spam-save %", "Reputation", "Verdict"], [
        [m["email"], m["platform"], m.get("sl_sent"), m.get("spam_saves"), _fmt_pct(m.get("spam_save_pct")),
         _fmt(m.get("reputation")), m["verdict"]] for m in worst_spam]) + "\n")

    # Bounce anatomy
    out.append("## Bounce anatomy\n")
    anatomy = snap.get("bounce_anatomy") or {}
    if not anatomy:
        out.append("InboxKit skipped this run.\n")
    else:
        out.append("Sampled mailboxes: all amber/red on bounces plus the most-bounced per platform; deduplicated by message id.\n")
        out.append(md_table(["Platform", "Mailboxes sampled", "Events", "Hard", "Soft", "-wup share",
                             "Recipient domains", "Repeat addresses"], [
            [p, a["mailboxes_sampled"], a["events"], a["hard"], a["soft"], _fmt_pct(a["wup_share_pct"]),
             a["recipient_domains"], len(a["repeat_addresses"])] for p, a in sorted(anatomy.items())]) + "\n")
        out.append("### Codes (top 15 per platform plus every emergency-class code; full histogram in the JSON)\n")
        code_rows = []
        for p, a in sorted(anatomy.items()):
            sides = a.get("code_sides") or {}
            shown = list(a["codes"].items())[:15]
            shown += [(c, n) for c, n in a["codes"].items() if c in sides and (c, n) not in shown]
            for code, n in shown:
                sd = sides.get(code)
                code_rows.append([p, code, n, sd["own"] if sd else "-", sd["remote"] if sd else "-"])
        out.append(md_table(["Platform", "Code", "Count", "Own-side", "Remote"], code_rows) + "\n")
        out.append("### Repeat addresses (top 10 per platform)\n")
        out.append(md_table(["Platform", "Address", "Bounces"], [
            [p, addr, n] for p, a in sorted(anatomy.items()) for addr, n in a["repeat_addresses"][:10]]) + "\n")
        out.append("### Emergency-class codes in window\n")
        hits = [(p, e) for p, a in sorted(anatomy.items())
                for e in a["emergency"] + a.get("remote_refused", [])]
        if hits:
            out.append("Own-side = our tenant or IP blocked (red); remote = one recipient's tenant refused our IP (amber).\n")
            out.append(md_table(["Mailbox", "Platform", "Code", "Date", "Recipient", "Side", "Basis"], [
                [e["mailbox"], p, e["code"], e["date"], e["to"], e.get("side", "own"), e.get("basis", "")]
                for p, e in sorted(hits, key=lambda x: (x[1]["side"] != "own", x[1]["date"], x[1]["mailbox"]))]) + "\n")
        else:
            out.append("None in window.\n")

    # Campaigns
    out.append("## Campaigns\n")
    crow = extra.get("campaign_rows") or []
    arrived = [r for r in crow if r.get("arrived")]
    if not arrived:
        out.append(f"No campaign arrived this window: {s.get('campaign_note') or 'no campaigns'}.\n")
    else:
        basis = sorted({r["basis"] for r in arrived})
        out.append(f"Counts are the {' / '.join(basis)} delta (week = against the previous snapshot).\n")
        out.append(md_table(["Campaign", "Status", "Basis", "Sent", "Replies", "Reply %", "Bounces", "Bounce %",
                             "Unsubscribes", "Verdict"], [
            [r["name"], r["status"], r["basis"], r["delta"]["sent"], r["delta"]["replies"], _fmt_pct(r["reply_pct"]),
             r["delta"]["bounces"], _fmt_pct(r["bounce_pct"]), r["delta"]["unsubscribes"], r["verdict"]]
            for r in arrived]) + "\n")
    out.append("### Settings drift\n")
    drifted = [r for r in crow if r.get("drift")]
    if drifted:
        out.append(md_table(["Campaign", "Status", "Drift"], [[r["name"], r["status"], "; ".join(r["drift"])]
                                                              for r in drifted]) + "\n")
    else:
        out.append(f"All {len(crow)} campaigns match the expected settings.\n")

    # Placement tests
    out.append("## Placement tests\n")
    placement = snap.get("placement_tests")
    if placement is None:
        out.append("Not read this run (InboxKit skipped or the call failed).\n")
    else:
        tests = placement.get("tests") or []
        total_tests = (placement.get("pagination") or {}).get("total", len(tests))
        latest = tests[0] if tests else None
        out.append(md_table(["Tests on record", "Latest"], [[
            total_tests, "none" if latest is None else json.dumps(
                {k: latest.get(k) for k in list(latest)[:8]}, default=str)[:300]]]) + "\n")

    # Week-over-week
    out.append("## Week-over-week\n")
    wow = extra.get("week_over_week") or []
    if not wow:
        out.append("No previous deliverability snapshot; this run is the baseline.\n")
    else:
        out.append(f"Against `{extra.get('previous_snapshot')}`.\n")
        out.append(md_table(["Platform", "Measure", "This week", "Previous", "Change"], [
            [r["platform"], r["metric"], _fmt(r["now"]), _fmt(r["previous"]), _fmt(r["change"])] for r in wow]) + "\n")

    # Findings
    out.append("## Findings by reason\n")
    out.append("Every stop (red) and flag (amber) this run, grouped by reason code.\n")
    groups: dict[tuple[str, str, str], list[str]] = {}
    for stage_name, id_key, rows_ in (("domains", "domain", snap.get("domains") or []),
                                      ("mailboxes", "email", mbs),
                                      ("campaigns", "name", [r for r in crow if r.get("arrived")])):
        for r in rows_:
            rid = str(r.get(id_key) or r.get("id"))
            for x in r.get("stops", []):
                groups.setdefault((stage_name, x["reason"], "red"), []).append(rid)
            for x in r.get("flags", []):
                groups.setdefault((stage_name, x["reason"], "amber"), []).append(rid)
    for st in report.get("stages", []):
        if st["name"] == "controls":
            for x in st["stopped"]:
                groups.setdefault(("controls", x["reason"], "red"), []).append(x["id"])
    if groups:
        out.append(md_table(["Stage", "Reason", "Band", "Count", "Examples"], [
            [k[0], k[1], k[2], len(v), ", ".join(v[:4]) + (" ..." if len(v) > 4 else "")]
            for k, v in sorted(groups.items(), key=lambda kv: (kv[0][2] != "red", kv[0][0], -len(kv[1])))]) + "\n")
    else:
        out.append("None.\n")
    return "\n".join(out)


# ══════════════════════════════════════════════════════════════ CLI

def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "--selftest":
        from . import test_deliverability
        return test_deliverability.main()

    parser = argparse.ArgumentParser(prog="python3 -m tools.ingest.deliverability",
                                     description="Weekly read-only deliverability collector.")
    parser.add_argument("--days", type=int, default=None,
                        help="window in complete UTC days (default: fleet_config deliverability.window_days)")
    parser.add_argument("--label", default=DEFAULT_LABEL)
    parser.add_argument("--skip-inboxkit", action="store_true")
    parser.add_argument("--skip-dns", action="store_true")
    parser.add_argument("--bounce-sample", type=int, default=DEFAULT_BOUNCE_SAMPLE,
                        help="mailboxes per platform whose bounce events are read, beyond every amber/red one")
    parser.add_argument("--workspace", default=DEFAULT_WORKSPACE, help="InboxKit workspace id")
    args = parser.parse_args(argv)

    cfg = load_config()
    days = args.days if args.days is not None else int(cfg["window_days"])
    sl_key = os.environ.get("SMARTLEAD_API_KEY")
    if not sl_key:
        print("SMARTLEAD_API_KEY not set in the environment", file=sys.stderr)
        return 2
    ik_key = os.environ.get("INBOXKIT_API_KEY")
    if not args.skip_inboxkit and not ik_key:
        print("INBOXKIT_API_KEY not set in the environment (or pass --skip-inboxkit)", file=sys.stderr)
        return 2

    from .smartlead import SmartleadProvider, SmartleadError
    smartlead = SmartleadProvider(sl_key, dry_run=True)
    inboxkit = None if args.skip_inboxkit else InboxKitMCP(ik_key, args.workspace)
    try:
        code, _, _ = collect(smartlead=smartlead, inboxkit=inboxkit, resolver=DigResolver(), cfg=cfg,
                             today=datetime.now(timezone.utc).date(), days=days,
                             bounce_sample=args.bounce_sample, label=args.label,
                             skip_inboxkit=args.skip_inboxkit, skip_dns=args.skip_dns)
    except SmartleadError as e:
        print(f"Smartlead read failed, nothing written: {e}", file=sys.stderr)
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
