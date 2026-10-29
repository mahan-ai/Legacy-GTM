"""Lead magnet reply tests (RA-2; F16 and F19, the reply turn).

No network: Slack, Smartlead, OpenRouter and Cal.com are `reply_agent._Fakes`;
S3 and Attio are fakes; the lead magnet modules built in parallel
(magnet_context, magnet_list, chase.magnet_dates, sales_send) are fakes of
their CONTEXT §3.14 contracts, installed through `reply_agent.MAGNET_MODULES`.
Byte-identity checks (F16.8, F16.16, F18.9, F20.1) compare with the
loop-reverted reference: this tree's HEAD reply_agent.py with the loop's own
commits reverted (every non-merge commit since the BASE-0 sha that touched
reply_agent.py and carries the trailer `Loop: sales-hook-magnet`, reverted
newest first with `git revert --no-commit` in a temporary detached worktree
of HEAD, removed afterwards). Other sessions' changes to reply_agent.py stay
in the reference; uncommitted edits to reply_agent.py are what gets tested.
If the reference can't be built, the named check `loop-reverted reference`
fails and every byte-identity check fails with it (no weaker fallback).
Wave 4b's no-link check (W4b-3) uses the same machinery on a smaller set:
HEAD's reply_agent.py with only wave 4b's own commits reverted (the
`wave-4b-reverted reference`, failing the same way).

    python3 -m tools.ingest.test_magnet_reply
"""
from __future__ import annotations

import contextlib
import inspect
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS

from . import attio as attio_mod
from . import cal as cal_mod
from . import dev_fixtures
from . import reply_agent as ra

FAILURES: list[str] = []
PASSED = [0]
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def check(label: str, cond) -> None:
    if cond:
        PASSED[0] += 1
        print(f"  PASS  {label}")
    else:
        FAILURES.append(label)
        print(f"  FAIL  {label}")


# ──────────────────────────────────────────────────────────── fixtures

NOW = datetime(2026, 10, 8, 7, 40, tzinfo=timezone.utc)      # Thu Oct 8, 03:40 ET
REPLY_AT = NOW - timedelta(seconds=40)
SALES_LINK = "https://cal.com/team/nairon-ai/nairon-demo-call"
VIDEO = "https://nairon.ai/dev-test-video"
DEMO = "https://naironai.com/demo"
ASSETS = {"tour_video_url": VIDEO, "calendars": {
    "sales": {"team": "nairon-ai", "event": "nairon-demo-call", "link": SALES_LINK},
    "podcast": {"user": "luka-eric-vuqogn", "event": "podcast-guest-call",
                "link": "https://cal.com/nairon-dev-test/25min"},
    "mentorship": {"user": "luka-eric-vuqogn", "event": "mentor-call",
                   "link": "https://cal.com/luka-eric-vuqogn/mentor-call"},
    "content": {"user": "luka-eric-vuqogn", "event": "content-advice-call",
                "link": "https://cal.com/luka-eric-vuqogn/content-advice-call"}}}
L4 = "lukaeric+e2e-ra-l4@naironapp.com"      # fixture: ids on the enrollment (H90 x 90)
L2 = "lukaeric+e2e-ra-l2@naironapp.com"      # fixture: ids in send_vars only (H91 x 91)
SAM = "luka.eric@naironapp.com"              # old sales (no ids)
DANA = "lukaeric@naironapp.com"              # podcast
MORGAN = "lukaeric@naironteam.com"           # mentorship (advice)
MAGNET_CID, OLD_CID, POD_CID, ADV_CID, CON_CID, REF_CID = (
    "4200901", "4102459", "4102456", "4102460", "4102461", "4104577")
CAMPAIGNS = {MAGNET_CID: "dev-e2e/sales/magnet", OLD_CID: "dev-fastreply/sales/slow-listing",
             POD_CID: "dev-fastreply/podcast/guest-invite", ADV_CID: "dev-fastreply/mentorship/advice",
             CON_CID: "dev-fastreply/content/advice", REF_CID: "dev-referral/L2"}
NAMES = {L4: "Quinn Testcase", L2: "Riley Testcase", SAM: "Sam Sales", DANA: "Dana Podcast",
         MORGAN: "Morgan Mentor"}
COPY_KEY = "dev/outreach-copy/latest.yaml"
COPY_TEXT = '# GENERATED (test)\nschema: 1\nversion: "oc-test000001"\n'
DELIVER_BY, DRAFT_DUE = "2026-10-13", "2026-10-09"   # chase.magnet_dates(Thu Oct 8)
HOOK_NOTES = {"H1": "Not their listing: apologise in one line and ask who handles leasing.",
              "H90": "Who are you: Luka runs a small family property company and Nairon.",
              "H91": "Not our listing: apologise, never argue, ask nothing else."}


def _hook(hid: str, name: str, signal: str = "none"):
    return NS(id=hid, name=name, approach="sales", status="live", subject="leasing calls",
              signal=signal, signal_text="", levels=("L4", "L3", "L2", "L1"), criteria={},
              criteria_text="", how_to_write="", example="", reply_notes=HOOK_NOTES.get(hid, ""))


def _magnet(mid: str, name: str, context: str, assets=()):
    return NS(id=mid, name=name, approach="sales", status="live", what_they_get="a link",
              copy="Want it? Just say yes and I'll send it.", email_2="One more thing, it's ready when you are.",
              email_3="Last note on this, happy to send it whenever.", reply_context=context,
              levels=("L4", "L3", "L2", "L1"), criteria={}, criteria_text="",
              placeholders=("first_name", "company"), assets=tuple(assets))


class FakeCopy:
    """`outreach_copy.OutreachCopy` by its §3.4 shape (only what the reply
    agent reads)."""

    def __init__(self, version: str = "oc-test000001") -> None:
        self.version = version
        self.hooks = {h.id: h for h in (_hook("H1", "Slow listing", "listing"),
                                        _hook("H90", "TEST · Direct"),
                                        _hook("H91", "TEST · Slow listing", "listing"))}
        rule = "Offer call times from the deliver-by date on."
        self.magnets = {m.id: m for m in (
            _magnet("24", "Get your listings leased quicker", f"Deliver it within 5 days. {rule}"),
            _magnet("90", "TEST · Walkthrough link", f"They get [asset 90] once they say yes. {rule}", ("90",)),
            _magnet("91", "TEST · Custom after-hours check", f"We send the check as a link within 5 days. {rule}"),
            _magnet("92", "TEST · No context", ""))}
        self.assets = {"90": NS(id="90", name="TEST · Demo walkthrough", approach="sales", status="live",
                                what="a demo walkthrough", when="after a yes", who="all", link=DEMO)}

    def hook(self, ident):
        return self.hooks.get(str(ident))

    def magnet(self, ident):
        return self.magnets.get(str(ident))

    def live_pairs(self, level=None):
        return [NS(key=k) for k in ("H90x90", "H90x91", "H91x90", "H91x91")]


def _raw_value(record, slug: str) -> str:
    for entry in ((record or {}).get("values") or {}).get(slug) or []:
        if isinstance(entry, dict) and isinstance(entry.get("value"), str) and entry["value"].strip():
            return entry["value"]
    return ""


def _ids(hook, magnet, version, source) -> dict | None:
    if hook and magnet:
        return {"hook_id": str(hook), "magnet_id": str(magnet), "config_version": str(version or ""),
                "source": source}
    return None


class FakeMagnetContext:
    """magnet_context by its contract: load(store, key) through get_text,
    ref_from_records (RAW records), ref_from_fixture, block, MAGNET_EXTRA."""

    MAGNET_EXTRA = "LEAD MAGNET FIELDS (test): magnet_yes, magnet_promised_by, times_from."

    def __init__(self) -> None:
        self.keys: list[str] = []
        self.calls: list[str] = []
        self.configs = {COPY_TEXT: FakeCopy()}

    def load(self, store, key):
        self.keys.append(key)
        try:
            text = store.get_text(key)
        except Exception as e:
            return None, f"{type(e).__name__}: {e}"
        if text is None:
            return None, "missing key"
        cfg = self.configs.get(text)
        return (cfg, None) if cfg is not None else (None, "config:unparseable")

    def ref_from_records(self, person_raw, enrollment_raw, campaign_name):
        self.calls.append("ref_from_records")
        got = _ids(_raw_value(enrollment_raw, "hook_id"), _raw_value(enrollment_raw, "magnet_id"),
                   _raw_value(enrollment_raw, "config_version"), "enrollment")
        if got:
            return got
        try:
            sv = json.loads(_raw_value(person_raw, "send_vars") or "null")
        except ValueError:
            sv = None
        if isinstance(sv, dict) and str(sv.get("_campaign") or "") == str(campaign_name or ""):
            return _ids(sv.get("_hook_id"), sv.get("_magnet_id"), sv.get("_config_version"), "send_vars")
        return None

    def ref_from_fixture(self, lead, campaign_name):
        self.calls.append("ref_from_fixture")
        enr = (lead or {}).get("enrollment") or {}
        got = _ids(enr.get("hook_id"), enr.get("magnet_id"), enr.get("config_version"), "enrollment")
        if got:
            return got
        sv = (lead or {}).get("send_vars")
        if isinstance(sv, dict) and str(sv.get("_campaign") or "") == str(campaign_name or ""):
            return _ids(sv.get("_hook_id"), sv.get("_magnet_id"), sv.get("_config_version"), "send_vars")
        return None

    def block(self, ref, magnet, hook, *, level, deliver_by, status_line, assets):
        self.calls.append("block")

        def fill(m):
            a = (assets or {}).get(m.group(1))
            return f"{a.name} ({a.link})" if a is not None else ""
        context = re.sub(r"(?i)\[asset\s+(\d+)\]", fill, magnet.reply_context or "")
        return "\n".join([
            f"LEAD MAGNET CAMPAIGN (Outreach Copy, config {ref.get('config_version') or '?'}).",
            f"Hook {hook.id} · {hook.name}: why we wrote. Reply notes: {hook.reply_notes or '(none)'}",
            f"Lead magnet {magnet.id} · {magnet.name}.",
            f"Reply context: {context or '(empty: draft only)'}",
            f"Their level: {level}. Magnet status: {status_line}. "
            f"Deliver by, if they say yes now: {deliver_by or '(not set)'}."])


def _prev_workday(day: date) -> date:
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _next_workday(day: date) -> date:
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


FAKE_CHASE = NS(magnet_dates=lambda d: {
    "draft_due": max(_prev_workday(d + timedelta(days=3)), _next_workday(d)).isoformat(),
    "deliver_by": (d + timedelta(days=5)).isoformat()})


class FakeMagnetList:
    """magnet_list by its contract: entry_values(...), sync(attio, ...) and
    the fenced remove(attio, person_id=, slug=) (RA-4b)."""

    MAGNET_LIST_SLUG, STAGE_NEEDED, STAGE_DRAFT = "magnet_needed", "Needed", "Draft in Slack"

    def __init__(self) -> None:
        self.synced: list[tuple] = []
        self.removed: list[tuple] = []
        self.fail: str | None = None

    def remove(self, attio, *, person_id, slug):
        if slug != self.MAGNET_LIST_SLUG:
            raise ValueError(f"refuses slug {slug!r}")
        self.removed.append((person_id, slug))
        return True

    def entry_values(self, ref, magnet, hook, *, said_yes_at, draft_due, deliver_by, stage="Needed",
                     campaign, slack_thread):
        values = {"magnet": f"{magnet.id} · {magnet.name}" if magnet is not None else ref.get("magnet_id"),
                  "hook": f"{hook.id} · {hook.name}" if hook is not None else ref.get("hook_id"),
                  "said_yes_at": said_yes_at, "draft_due": draft_due, "deliver_by": deliver_by,
                  "stage": stage, "campaign": campaign, "slack_thread": slack_thread}
        return {k: v for k, v in values.items() if v}

    def sync(self, attio, *, person_id, values):
        if self.fail:
            raise RuntimeError(self.fail)
        self.synced.append((person_id, dict(values)))
        return "created"


_E2E = re.compile(r"^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp|naironteam|naironworks|getnairon)\.com$")
FAKE_SALES_SEND = NS(
    is_magnet_campaign=lambda name: str(name or "").split("/")[-1].strip().lower() == "magnet",
    is_e2e=lambda email: bool(_E2E.match(str(email or "").strip().lower())))


# ──────────────────────────────────────────────────────────── harness

class Mods:
    """The fake magnet modules for one test, installed into reply_agent."""

    def __init__(self) -> None:
        self.mc, self.ml = FakeMagnetContext(), FakeMagnetList()

    def install(self) -> "Mods":
        ra.MAGNET_MODULES.clear()
        ra.MAGNET_MODULES.update(magnet_context=self.mc, magnet_list=self.ml, chase=FAKE_CHASE,
                                 sales_send=FAKE_SALES_SEND)
        return self


_BASE: list = []
RA_PATH = "tools/ingest/reply_agent.py"
BASE_SHA_FILE = os.path.join(ROOT, "loops", "sales-hook-magnet", "evidence", "BASE-0", "base-sha.txt")
LOOP_TRAILER = "sales-hook-magnet"           # the trailer line `Loop: sales-hook-magnet`
LOOP_CODE_RE = re.compile(r"MAGNET_|magnet_|delivery_refusal")   # the loop's identifiers; BASE-0 has none
REFERENCE_CHECK = ("loop-reverted reference: HEAD's reply_agent.py with the loop's own commits "
                   "reverted (git revert --no-commit, temp worktree)")


class ReferenceBuildError(RuntimeError):
    pass


def _git(*args: str, cwd: str = ROOT, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=45, check=check)


def trailered_commits(rev_range: str) -> list[str]:
    """Every non-merge commit in `rev_range` that touched reply_agent.py and
    carries the trailer `Loop: sales-hook-magnet`, newest first (a child
    always before its parent)."""
    out = _git("log", "--no-merges", "--full-history", "--topo-order",
               "--format=%H%x00%(trailers:key=Loop,valueonly,separator=%x2C)%x1e",
               rev_range, "--", RA_PATH).stdout
    found = []
    for rec in out.split("\x1e"):
        sha, _, values = rec.strip().partition("\x00")
        if sha and LOOP_TRAILER in [v.strip() for v in values.split(",")]:
            found.append(sha)
    return found


def loop_commits(base: str) -> list[str]:
    """The loop's own reply_agent.py commits since BASE-0, newest first."""
    return trailered_commits(f"{base}..HEAD")


def _reset_to_head(wt: str, path: str) -> None:
    """A path the reference never reads, conflicted by a whole-commit revert
    (the loop's own test files): back to HEAD so the next revert can run."""
    if _git("cat-file", "-e", f"HEAD:{path}", cwd=wt, check=False).returncode == 0:
        _git("checkout", "HEAD", "--", path, cwd=wt)
    else:
        _git("rm", "-q", "-f", "--", path, cwd=wt)


def reverted_source(commits: list[str], code_re: re.Pattern, what: str) -> tuple[str, list[str]]:
    """(reply_agent.py source, other paths reset to HEAD): HEAD's
    reply_agent.py with `commits` reverted. In a temporary detached worktree
    of HEAD, `git revert --no-commit` each commit in the order given (newest
    first), then read reply_agent.py. Raises ReferenceBuildError when there is
    nothing to revert, a revert doesn't apply cleanly to reply_agent.py, or
    `code_re` (the reverted code's identifiers) still matches. The worktree is
    removed on every path."""
    if not commits:
        raise ReferenceBuildError(f"no {what} commit touched {RA_PATH}")
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="w6-ref-"))
    wt, reset = os.path.join(tmp, "wt"), []
    try:
        _git("worktree", "add", "--detach", "-q", wt, "HEAD")
        for sha in commits:
            r = _git("revert", "--no-commit", sha, cwd=wt, check=False)
            if r.returncode == 0:
                continue
            unmerged = _git("diff", "--name-only", "--diff-filter=U", cwd=wt).stdout.splitlines()
            if not unmerged or RA_PATH in unmerged:
                raise ReferenceBuildError(
                    f"git revert --no-commit {sha[:8]} did not apply cleanly to {RA_PATH}: "
                    + " ".join(x.strip() for x in (r.stderr or r.stdout).splitlines()
                               if x.strip() and not x.startswith("hint:"))[-300:])
            for path in unmerged:
                _reset_to_head(wt, path)
            reset += [p for p in unmerged if p not in reset]
        with open(os.path.join(wt, RA_PATH)) as f:
            src = f.read()
    finally:
        if _git("worktree", "remove", "--force", wt, check=False).returncode != 0:
            shutil.rmtree(wt, ignore_errors=True)
            if wt in _git("worktree", "list", "--porcelain", check=False).stdout:
                _git("worktree", "prune", check=False)
        shutil.rmtree(tmp, ignore_errors=True)
    leaked = code_re.search(src)
    if leaked:
        line = src.count("\n", 0, leaked.start()) + 1
        raise ReferenceBuildError(f"{what} code survives the reverts ({leaked.group(0)!r} at line {line}): "
                                  f"a {what} change to {RA_PATH} outside the reverted (trailered) commits")
    return src, reset


def loop_reverted_source() -> tuple[str, list[str], list[str]]:
    """(reply_agent.py source, reverted shas, other paths reset to HEAD):
    HEAD's reply_agent.py with every loop commit since BASE-0 reverted.
    Raises ReferenceBuildError when a revert doesn't apply cleanly to
    reply_agent.py or loop code survives."""
    try:
        with open(BASE_SHA_FILE) as f:
            base = f.read().strip()
    except OSError as e:
        raise ReferenceBuildError(f"no BASE-0 sha: {e}") from e
    if not base:
        raise ReferenceBuildError(f"empty BASE-0 sha file {BASE_SHA_FILE}")
    commits = loop_commits(base)
    if not commits:
        raise ReferenceBuildError(f"no `Loop: {LOOP_TRAILER}` commit touched {RA_PATH} since {base[:8]}")
    src, reset = reverted_source(commits, LOOP_CODE_RE, "loop")
    return src, commits, reset


def base_module():
    """The loop-reverted reference reply_agent (built once), loaded beside
    this tree's modules so its relative imports resolve here. When it can't
    be built, REFERENCE_CHECK fails loudly and this returns None, so every
    byte-identity check fails too (never a weaker comparison)."""
    if _BASE:
        return _BASE[0]
    mod, name = None, "tools.ingest._reply_agent_base"
    try:
        src, commits, reset = loop_reverted_source()
        mod = types.ModuleType(name)
        mod.__package__ = "tools.ingest"
        mod.__file__ = ra.__file__
        sys.modules[name] = mod
        exec(compile(src, f"<HEAD minus {len(commits)} loop commits:{RA_PATH}>", "exec"), mod.__dict__)
        print(f"  (reference: HEAD's {RA_PATH} minus {len(commits)} `Loop: {LOOP_TRAILER}` commits "
              f"{' '.join(c[:8] for c in commits)}; temp worktree removed"
              + (f"; unread paths reset to HEAD: {', '.join(reset)}" if reset else "") + ")")
    except Exception as e:
        sys.modules.pop(name, None)
        mod = None
        check(f"{REFERENCE_CHECK}: built ({type(e).__name__}: {e})", False)
    _BASE.append(mod)
    return mod


def make(mod=None, *, mods: Mods | None = None, copy: bool = True, crm=None, **overrides) -> NS:
    """An agent of `mod` (this tree's reply_agent by default) on the shared
    fakes, now = NOW, dev fixtures on."""
    mod = mod or ra
    cfg = mod.Config(bucket="b", prefix="dev/", channel="C-TEST", slack_token="xoxb-test-SECRET",
                     smartlead_key="sl-test-SECRET", openrouter_key="or-test-SECRET", autosend=True,
                     send_delay_seconds=180, max_auto_sends=2, assets=ASSETS, dev_fixtures=True,
                     context_dir=mod.context_dir(), reply_cc="luka-cc@naironai.com")
    cfg.cal_key = "cal-test-SECRET"
    for k, v in overrides.items():
        setattr(cfg, k, v)
    fakes = ra._Fakes()
    fakes.campaigns.update(CAMPAIGNS)
    fakes.lead_cats.update({c: None for c in CAMPAIGNS})
    store = mod.MemoryStore()
    if copy and hasattr(store, "texts"):
        store.texts[COPY_KEY] = COPY_TEXT
    logs: list[str] = []
    agent = mod.Agent(cfg, store, opener=fakes.opener, crm=crm, now=lambda: NOW,
                      sleep=lambda s: None, log=logs.append)
    if not cfg.dev_fixtures:
        agent._attio_read_factory = lambda: None
    mods = (mods or Mods()).install()
    return NS(agent=agent, fakes=fakes, store=store, logs=logs, mods=mods, mod=mod)


def history(mid: str = "<r1@mail.com>", text: str = "Yes please, send it over.",
            reply_at: datetime = REPLY_AT, before: list | None = None) -> list[dict]:
    rows = [{"type": "SENT", "time": "2026-10-06T14:33:36.027Z", "stats_id": "st-1",
             "message_id": "<s1@naironscale.com>", "subject": "leasing calls",
             "email_body": "<p>Hi there,</p><p>A short note.</p><p>Best,<br>Luka</p>"}]
    rows += list(before or [])
    rows.append({"type": "REPLY", "time": ra._iso(reply_at), "stats_id": "st-1", "message_id": mid,
                 "subject": "Re: leasing calls", "email_body": f"<div>{text}</div>"})
    return rows


def event(email: str, cid: str, *, mid: str = "<r1@mail.com>", text: str = "Yes please, send it over.",
          reply_at: datetime = REPLY_AT, positive: bool = True, question: bool = False, **extra) -> dict:
    ev = {"lead_email": email, "lead_name": NAMES.get(email, "Pat Testcase"), "job_title": None,
          "person_id": "dev-person-0", "company_id": "dev-company-0", "company_name": "Nairon E2E Canary",
          "enrollment_id": "dev-enrollment-0", "campaign_id": cid, "campaign_name": CAMPAIGNS[cid],
          "reply_text": text, "reply_raw": f"<p>{text}</p>", "reply_time": ra._iso(reply_at),
          "smartlead": {"stats_id": "st-1", "message_id": mid, "lead_id": "4713616226",
                        "app_url": "https://app.smartlead.ai/app/master-inbox?x=1"},
          "reply_class": {"type": "question" if question else "interested", "confidence": 0.9},
          "is_positive": positive, "is_question": question, "is_auto_reply": False,
          "needs_reply": positive}
    ev.update(extra)
    return ev


ON_IT = "Thanks Quinn, on it. It'll be with you in the next few days.\nWould a short call to walk through it help?"


def mout(intent: str = "yes", ok: bool = True, text: str = ON_IT, *, magnet_yes=True,
         promised=None, times_from=DELIVER_BY, offer: bool = True, booking: dict | None = None,
         reason: str = "clean yes to the magnet") -> dict:
    out = {"intent": intent, "auto_send_ok": ok, "reason": reason, "reply_text": text,
           "follow_up_date": None, "offer_times": offer, "booking": booking or {"kind": "none"}}
    if magnet_yes is not None:
        out["magnet_yes"] = magnet_yes
    out["magnet_promised_by"] = promised
    out["times_from"] = times_from
    return out


def old_out(text: str, *, intent: str = "yes", ok: bool = True, offer: bool = False) -> dict:
    return {"intent": intent, "auto_send_ok": ok, "reason": "a yes", "reply_text": text,
            "follow_up_date": None, "offer_times": offer, "booking": {"kind": "none"}}


def run(t: NS, email: str, cid: str, outs, **kw) -> dict:
    """One reply turn: the history holds their reply, the model answers `outs`."""
    hist_kw = {k: kw.pop(k) for k in ("before",) if k in kw}
    t.fakes.history = history(kw.get("mid", "<r1@mail.com>"), kw.get("text", "Yes please, send it over."),
                              kw.get("reply_at", REPLY_AT), **hist_kw)
    t.fakes.model_outputs = list(outs) if isinstance(outs, list) else [outs]
    with contextlib.redirect_stdout(io.StringIO()):
        return t.agent.handle_reply(event(email, cid, **kw))


def logged(t: NS, kind: str | None = None) -> list[dict]:
    out = []
    for line in t.logs:
        if line.startswith("fastreply "):
            try:
                rec = json.loads(line.split(" ", 1)[1])
            except ValueError:
                continue
            if kind is None or rec.get("kind") == kind:
                out.append(rec)
    return out


def state(t: NS, email: str) -> dict:
    return t.store.data.get(t.agent.thread_key(email)) or {}


def posts(t: NS) -> list[dict]:
    """Every Slack post the fakes recorded, as a Slack message ({ts, thread_ts,
    blocks, text}); ts numbered the way the fake hands them out."""
    out = []
    for i, call in enumerate(c for c in t.fakes.calls if c["url"].endswith("postMessage")):
        body = call["body"] or {}
        ts = f"1760000000.{i + 1:06d}"
        out.append({"ts": ts, "thread_ts": body.get("thread_ts"), "blocks": body.get("blocks") or [],
                    "text": body.get("text") or ""})
    return out


def model_bodies(t: NS) -> list[dict]:
    return [c["body"] or {} for c in t.fakes.model_calls()]


def prompt(t: NS, n: int = -1) -> str:
    bodies = model_bodies(t)
    return "\n".join(str(m.get("content") or "") for m in bodies[n].get("messages") or []) if bodies else ""


def send_bodies(t: NS) -> list[dict]:
    return [c["body"] or {} for c in t.fakes.sends()]


def sent_text(t: NS) -> str:
    bodies = send_bodies(t)
    return ra.html_to_text(bodies[-1].get("email_body") or "") if bodies else ""


def draft(t: NS, result: dict) -> dict:
    return t.store.data.get(t.agent.draft_key(result.get("draft_id") or "x")) or {}


def section_texts(blocks: list) -> list[str]:
    return [str((b.get("text") or {}).get("text") or "") for b in blocks or [] if b.get("type") == "section"]


def field_texts(blocks: list) -> list[str]:
    """Every field's text in every fields-grid section block (Person,
    Company, Hook, Magnet, ...), flattened in order."""
    return [str(f.get("text") or "") for b in blocks or [] if b.get("type") == "section" and b.get("fields")
            for f in b["fields"]]


def dated_link(day: str) -> str:
    return f"{SALES_LINK}?month={day[:7]}&date={day}"


def top_level(t: NS) -> list[dict]:
    return [p for p in posts(t) if not p["thread_ts"]]


# ──────────────────────────────────────────────────────────── spec RA-2 1-11

def test_1_clean_yes() -> None:
    print("1 · a clean magnet yes (F16.3): 'on it' plus times as a draft Luka sends, registered, no magnet emoji")
    m = Mods()
    t = make(mods=m)
    r = run(t, L4, MAGNET_CID, mout())
    st, d = state(t, L4), draft(t, r)
    rec, text = st.get("magnet") or {}, d.get("reply_text") or ""
    check(f"a draft (Luka 2026-10-28), nothing sent, gated by '{ra.MAGNET_ONLY_YES_NOTE}'",
          r.get("decision") == "draft" and send_bodies(t) == [] and not st.get("auto_sends")
          and ra.MAGNET_ONLY_YES_NOTE in (r.get("gate") or []) and d.get("status") == "pending")
    check("registered this turn: thread magnet 90 needed, yes_at = the reply, due/by from chase.magnet_dates",
          rec.get("id") == "90" and rec.get("status") == "needed" and rec.get("hook_id") == "H90"
          and rec.get("yes_at") == ra._iso(REPLY_AT) and rec.get("draft_due") == DRAFT_DUE
          and rec.get("deliver_by") == DELIVER_BY and rec.get("name") == "TEST · Walkthrough link"
          and rec.get("config_version") == "oc-test000001" and st.get("magnets_done") == [])
    check("times_from stored on the record and on the draft's offered times",
          rec.get("times_from") == DELIVER_BY and (d.get("offered") or {}).get("times_from") == DELIVER_BY)
    first = cal_mod.first_offered_start(d.get("offered"))
    check("the first offered start is on or after times_from",
          first is not None and cal_mod.to_local(first).date().isoformat() >= DELIVER_BY)
    check("magnet_ref cached on the thread: enrollment ids, this campaign",
          (st.get("magnet_ref") or {}).get("source") == "enrollment"
          and st["magnet_ref"].get("hook_id") == "H90" and st["magnet_ref"].get("magnet_id") == "90"
          and st["magnet_ref"].get("campaign_id") == MAGNET_CID)
    body = (model_bodies(t) or [{}])[-1]
    schema = ((body.get("response_format") or {}).get("json_schema") or {}).get("schema") or {}
    words = prompt(t)
    check("the prompt holds the magnet block (Reply context, Reply notes, named asset with its link)",
          "LEAD MAGNET CAMPAIGN" in words and HOOK_NOTES["H90"] in words
          and "TEST · Demo walkthrough (https://naironai.com/demo)" in words and "[asset" not in words)
    check("the schema is MAGNET_OUTPUT_SCHEMA (magnet_yes, magnet_promised_by, times_from required)",
          {"magnet_yes", "magnet_promised_by", "times_from"} <= set(schema.get("required") or []))
    check("no tour video in a magnet thread's prompt", VIDEO not in words)
    links = {mt.group(0).rstrip(".,;:!?") for mt in ra._URL.finditer(text)}
    check("draft text: their 'on it' lines, then times, the one link dated month= and date=",
          "on it" in text and cal_mod.ASK_LINE in text and links == {dated_link(DELIVER_BY)}
          and "Oct 13" in text)
    check("no 'whenever works best' line, never 'attached'",
          cal_mod.HOSPITABLE_LINE not in text and "attached" not in text.lower())
    c = card(t, r.get("draft_id"))
    check("the draft card sits in the thread with Send; no Scheduled notice; the dates go on the sheet row",
          c.get("thread_ts") == st.get("thread_ts") and "Send" in ra.slack_buttons(c)
          and not [p for p in posts(t) if ra.slack_kind(p) == "scheduled"]
          and f"draft due {DRAFT_DUE} · deliver by {DELIVER_BY}" in str(t.agent._row.get("notes")))
    check("no magnet emoji line anywhere in Slack", "\U0001F9F2" not in json.dumps(posts(t)))
    tops = top_level(t)
    check("one parent card, with Hook and Magnet fields in the fields grid (sheet names)",
          len(tops) == 1 and "*Hook*\nH90 · TEST · Direct" in field_texts(tops[0]["blocks"])
          and "*Magnet*\n90 · TEST · Walkthrough link" in field_texts(tops[0]["blocks"])
          and not any(s.startswith(("Hook:", "Magnet:")) for s in section_texts(tops[0]["blocks"])))
    yes = logged(t, "magnet_yes")
    check("logged magnet_yes (registered) and magnet_list (dev: skipped, no Attio)",
          yes and yes[-1].get("registered") is True
          and any(x.get("result") == "skipped: no Attio" for x in logged(t, "magnet_list")))
    check("magnet_context.load asked for <prefix>outreach-copy/latest.yaml (F16.17)",
          m.mc.keys and set(m.mc.keys) == {COPY_KEY})


def test_2_yes_plus_question() -> None:
    print("2 · a yes plus a question: a draft for Luka, the magnet still registered")
    t = make()
    r = run(t, L4, MAGNET_CID, mout("question", False, "Happy to send it over. On weekends it covers every call.",
                                     reason="yes, plus a question about weekends"),
            text="Yes please. Does it cover weekends too?")
    rec = state(t, L4).get("magnet") or {}
    check("a draft (Send, Edit), nothing sent", r.get("decision") == "draft" and send_bodies(t) == [])
    check("registered: magnet 90 needed, deliver by +5 days",
          rec.get("id") == "90" and rec.get("status") == "needed" and rec.get("deliver_by") == DELIVER_BY)


def test_3_late_promise() -> None:
    print("3 · a promise after the deliver-by date: a draft")
    t = make()
    r = run(t, L4, MAGNET_CID, mout(promised="2026-10-20"))
    check("draft, noting the late promise",
          r.get("decision") == "draft" and send_bodies(t) == []
          and any("promises the magnet by 2026-10-20" in g for g in r.get("gate") or []))


def test_4_unreadable_config() -> None:
    print("4 · an unreadable copy: a draft, magnet_config_failed, the card shows the ids alone")
    t = make(copy=False)
    r = run(t, L4, MAGNET_CID, old_out(f"Thanks Quinn, on it.\n\nGrab a time: {SALES_LINK}"))
    tops = top_level(t)
    check("draft only, with the note", r.get("decision") == "draft" and send_bodies(t) == []
          and ra.MAGNET_CONFIG_NOTE in (r.get("gate") or []))
    check("magnet_config_failed logged", bool(logged(t, "magnet_config_failed")))
    check("parent card: '*Hook* H90' and '*Magnet* 90' fields, no failure",
          tops and any(f.startswith("*Hook*") and "H90" in f for f in field_texts(tops[0]["blocks"]))
          and any(f.startswith("*Magnet*") and "90" in f for f in field_texts(tops[0]["blocks"])))
    t2 = make()
    t2.store.texts[COPY_KEY] = "not: [valid"
    r2 = run(t2, L4, MAGNET_CID, old_out("Thanks Quinn, on it."))
    check("an unparseable copy: the same draft and log",
          r2.get("decision") == "draft" and bool(logged(t2, "magnet_config_failed")))
    m3 = Mods()
    m3.mc.configs[COPY_TEXT].magnets["90"].reply_context = ""
    t3 = make(mods=m3)
    r3 = run(t3, L4, MAGNET_CID, mout())
    check("an empty Reply context: draft only",
          r3.get("decision") == "draft" and any("has no Reply context" in g for g in r3.get("gate") or []))


def test_5_no_ref() -> None:
    print("5 · a magnet campaign with no ids: draft only, magnet_ref_failed (also with MAGNET_REPLY=off)")
    for label, flag in (("on", True), ("off", False)):
        t = make(magnet_reply=flag)
        r = run(t, SAM, MAGNET_CID, old_out(f"Thanks Sam.\n\nGrab a time: {SALES_LINK}"))
        check(f"MAGNET_REPLY={label}: draft with '{ra.MAGNET_NO_REF_NOTE}', magnet_ref_failed logged",
              r.get("decision") == "draft" and ra.MAGNET_NO_REF_NOTE in (r.get("gate") or [])
              and bool(logged(t, "magnet_ref_failed")) and send_bodies(t) == [])
    t = make(magnet_reply=False)
    r = run(t, L4, MAGNET_CID, old_out(f"Thanks Quinn.\n\nGrab a time: {SALES_LINK}"))
    tops = top_level(t)
    check("MAGNET_REPLY=off with ids: no magnet content, draft only, the card as before",
          r.get("decision") == "draft" and ra.MAGNET_OFF_NOTE in (r.get("gate") or [])
          and "LEAD MAGNET CAMPAIGN" not in prompt(t) and tops
          and not any(s.startswith(("Hook:", "Magnet:")) for s in section_texts(tops[0]["blocks"]))
          and not any(f.startswith(("*Hook*", "*Magnet*")) for f in field_texts(tops[0]["blocks"]))
          and not state(t, L4).get("magnet"))



def signature(t: NS, r: dict) -> dict:
    """What a lead sees and what the model got: the model request, the
    parent card, every Smartlead send, the decision and its gate."""
    body = (model_bodies(t) or [{}])[-1]
    tops = top_level(t)
    return {"messages": body.get("messages"), "format": body.get("response_format"),
            "parent": tops[0]["blocks"] if tops else None, "sends": send_bodies(t),
            "decision": r.get("decision"), "gate": r.get("gate")}


def same_as_base(label: str, email: str, cid: str, outs, *, text: str = "Yes please, send it over.",
                 mods: Mods | None = None) -> dict:
    """The turn on this tree with MAGNET_REPLY on and off, and on the
    loop-reverted reference: byte-identical model request, card, sends and
    decision. No reference = the check fails (never compared with off)."""
    sigs = {}
    for name, mod, extra in (("on", ra, {"magnet_reply": True}), ("off", ra, {"magnet_reply": False}),
                             ("base", base_module(), {})):
        if mod is None:
            continue
        t = make(mod, mods=mods, **extra)
        r = run(t, email, cid, [dict(o) for o in (outs if isinstance(outs, list) else [outs])], text=text)
        sigs[name] = signature(t, r)
    ref = sigs.get("base")
    check(f"{label}: MAGNET_REPLY on and off byte-identical to the loop-reverted reference: "
          "model request, card, sends, decision",
          ref is not None and bool(ref["messages"]) and bool(ref["parent"])
          and json.dumps(sigs["on"], sort_keys=True) == json.dumps(ref, sort_keys=True)
          and json.dumps(sigs["off"], sort_keys=True) == json.dumps(ref, sort_keys=True))
    return sigs


def test_6_old_sales_unchanged() -> None:
    print("6 · old sales (no ids) and MAGNET_REPLY=off: byte-identical, tour video still offered")
    sigs = same_as_base("old sales yes (Sam)", SAM, OLD_CID,
                        old_out(f"Thanks Sam, here's a quick tour: {VIDEO}"))
    words = json.dumps(sigs["on"]["messages"])
    check("old sales: the tour video is still in the prompt and in the email",
          VIDEO in words and any(VIDEO in (s.get("email_body") or "") for s in sigs["on"]["sends"]))
    same_as_base("old sales L2 (pointer intro ask, F16.14)", L2, OLD_CID,
                 old_out("Thanks Riley. Who runs leasing at Nairon E2E?", intent="question", ok=False))


def test_7_podcast_no_lookup() -> None:
    print("7 · podcast, advice, content: no ref lookup, no copy read, byte-identical")
    for label, email, cid, out in (
            ("podcast", DANA, POD_CID,
             old_out("Amazing, thanks Dana.\n\nGrab any time here: https://cal.com/nairon-dev-test/25min")),
            ("advice", MORGAN, ADV_CID, old_out("Great to hear, Morgan.", intent="question", ok=False)),
            ("content", DANA, CON_CID, old_out("Thanks Dana.", intent="question", ok=False))):
        m = Mods()
        same_as_base(label, email, cid, out, mods=m)
        check(f"{label}: magnet_context never touched (no ref lookup, no copy load)",
              m.mc.calls == [] and m.mc.keys == [])
    t = make()
    run(t, DANA, POD_CID, old_out("Amazing, thanks Dana.\n\nGrab any time here: https://cal.com/nairon-dev-test/25min"))
    check("podcast: no magnet_ref or magnet_* log line",
          not [x for x in logged(t) if str(x.get("kind", "")).startswith("magnet")])


def test_8_l1_l2_on_it() -> None:
    print("8 · L1/L2 magnet leads: 'on it', no pointer research, no intro ask (F16.14)")
    t = make(exa_key="exa-test-SECRET", apify_token="apify-test-SECRET")
    r = run(t, L2, MAGNET_CID, mout(text="Thanks Riley, on it. It'll be with you in the next few days."))
    st = state(t, L2)
    check("L2 (send_vars ids): 'on it' as a draft, nothing sent, magnet 91 registered",
          r.get("decision") == "draft" and send_bodies(t) == [] and "on it" in draft(t, r).get("reply_text", "")
          and (st.get("magnet") or {}).get("id") == "91"
          and (st.get("magnet_ref") or {}).get("source") == "send_vars")
    check("L2: 0 pointer research calls (no Exa query, one model call, no pointer log), no INTRO_ASK_NOTE",
          t.fakes.exa_queries == [] and len(t.fakes.model_calls()) == 1 and not logged(t, "pointer")
          and ra.INTRO_ASK_NOTE not in json.dumps(r) and "replier_level" not in st)
    lead_l1 = lambda ev: {**ra.fixture_crm(ev), "target_level": "L1", "job_title": "Leasing Agent"}  # noqa: E731
    t1 = make(crm=lead_l1, exa_key="exa-test-SECRET")
    r1 = run(t1, L4, MAGNET_CID, mout())
    check("L1: 'on it' as a draft, no pointer research",
          r1.get("decision") == "draft" and "on it" in draft(t1, r1).get("reply_text", "")
          and t1.fakes.exa_queries == [] and not logged(t1, "pointer"))
    t2 = make()
    r2 = run(t2, L2, OLD_CID, old_out("Thanks Riley.", intent="question", ok=False))
    check("control: the same L2 in an old sales campaign still gets the pointer intro ask",
          bool(logged(t2, "pointer")) and ra.INTRO_ASK_NOTE in (r2.get("gate") or []))


def test_9_links() -> None:
    print("9 · links: a Reply-context asset link passes the guards, others don't, no tour video")
    t = make()
    r = run(t, L4, MAGNET_CID, mout("question", False, f"Here's the walkthrough: {DEMO}\nIt covers weekends too.",
                                     offer=False), text="Yes. Does it cover weekends?")
    gate = r.get("gate") or []
    check("the named asset's link is allowed", r.get("decision") == "draft"
          and "contains a link that is not a configured asset" not in gate)
    check("offer_times false: the reply carries no tour video", VIDEO not in json.dumps(draft(t, r)))
    t2 = make()
    r2 = run(t2, L4, MAGNET_CID, mout("question", False, f"Here's a tour: {VIDEO}", offer=False),
             text="Yes. Does it cover weekends?")
    check("the tour video (not named by the Reply context) is not allowed",
          "contains a link that is not a configured asset" in (r2.get("gate") or []))
    t3 = make()
    r3 = run(t3, L4, MAGNET_CID, mout(text=f"Thanks Quinn, on it. Here it is: {DEMO}"))
    check("a link in the model's own lines on a clean yes: a draft",
          r3.get("decision") == "draft" and "a link in the model's own lines on a magnet yes" in (r3.get("gate") or []))


def _second_reply_history(first_mid: str = "<r1@mail.com>") -> list[dict]:
    return [{"type": "REPLY", "time": ra._iso(REPLY_AT), "stats_id": "st-1", "message_id": first_mid,
             "subject": "Re: leasing calls", "email_body": "<div>Yes please, send it over.</div>"},
            {"type": "SENT", "time": ra._iso(REPLY_AT + timedelta(seconds=20)), "stats_id": "st-1",
             "message_id": "<s2@naironscale.com>", "email_body": "<p>Thanks Quinn, on it.</p>"}]


def test_10_repeat_yes() -> None:
    print("10 · a repeat yes never gets a second 'on it' (F16.18)")
    t = make()
    first = run(t, L4, MAGNET_CID, mout())
    sent = click_send(t, first.get("draft_id") or "x")
    before = dict(state(t, L4).get("magnet") or {})
    r = run(t, L4, MAGNET_CID, mout(text="Great, talk soon."), mid="<r2@mail.com>", text="yes thanks!",
            reply_at=NOW - timedelta(seconds=5), before=_second_reply_history())
    st = state(t, L4)
    rec = st.get("magnet") or {}
    check("the first yes: a draft, Luka's Send sends it",
          first.get("decision") == "draft" and sent.get("action") == "sent")
    check(f"a draft with 'magnet already needed (deliver by {DELIVER_BY})'",
          r.get("decision") == "draft" and f"magnet already needed (deliver by {DELIVER_BY})" in (r.get("gate") or []))
    check("manual_sends stays 1, no auto-send; yes_at, draft_due and deliver_by unchanged",
          st.get("manual_sends") == 1 and not st.get("auto_sends")
          and all(rec.get(k) == before.get(k) for k in ("yes_at", "draft_due", "deliver_by", "times_from")))
    check("the block shows the registered deliver_by, never a fresh date",
          "already needed" in prompt(t) and f"Deliver by, if they say yes now: {DELIVER_BY}" in prompt(t))
    st["magnet"] = {**rec, "status": "delivered", "delivered_at": "2026-10-12T15:00:00.000Z"}
    t.store.put(t.agent.thread_key(L4), st)
    r3 = run(t, L4, MAGNET_CID, mout(text="Thanks Quinn, on it."), mid="<r3@mail.com>", text="yes!",
             reply_at=NOW - timedelta(seconds=2), before=_second_reply_history())
    check("a yes after delivery: a draft, flagged if it says 'on it', block shows delivered_at",
          r3.get("decision") == "draft"
          and any(g.startswith("magnet already delivered") for g in r3.get("gate") or [])
          and 'says "on it" after the magnet was delivered' in (r3.get("gate") or [])
          and "already delivered on 2026-10-12" in prompt(t)
          and "Deliver by, if they say yes now: 2026-10-12" in prompt(t))
    check("only the first yes went out (Luka's Send), once in this thread; nothing auto-sent",
          state(t, L4).get("manual_sends") == 1 and not state(t, L4).get("auto_sends") and len(send_bodies(t)) == 1)


def test_11_canary() -> None:
    print("11 · canaries: reply sheet row to 'Dev tests', call-prep skipped; a real lead unchanged")
    from . import call_prep as call_prep_mod
    sheet = dict(sheet_id="SHEET-1", sheet_tab="Replies", gsheets_client_id="cid-1",
                 gsheets_client_secret="gs-SECRET-xyz", gsheets_refresh_token="rt-SECRET-abc")
    calls: list = []
    real = call_prep_mod.append_call_prep
    call_prep_mod.append_call_prep = lambda **kw: calls.append(kw) or {"applied": True}
    try:
        ra._TOKEN_CACHE.clear()
        t = make(call_prep=True, **sheet)
        t.agent.call_prep_attio = NS(by_ids=lambda obj, ids: {})
        run(t, L4, MAGNET_CID, mout())
        e2e_urls = [c["url"] for c in t.fakes.sheet_calls(":append")]
        run(t, SAM, OLD_CID, old_out(f"Thanks Sam, here's a quick tour: {VIDEO}"))
        all_urls = [c["url"] for c in t.fakes.sheet_calls(":append")]
    finally:
        call_prep_mod.append_call_prep = real
    check("canary: its row goes to the 'Dev tests' tab",
          len(e2e_urls) == 1 and "Dev%20tests" in e2e_urls[0] and "Replies" not in e2e_urls[0])
    check("canary: call_prep returns early, logged 'call_prep skipped:e2e'",
          any(x.get("reason") == "call_prep skipped:e2e" and x.get("lead") == L4 for x in logged(t, "call_prep")))
    check("a real lead: its row on the main tab, call-prep runs as today",
          len(all_urls) == 2 and "Replies" in all_urls[1] and len(calls) == 1
          and calls[0].get("person_id") == "dev-person-0")



# ──────────────────────────────────────────────────────────── F16.10-F16.19

def fixture_lead_crm(lead: dict):
    """A CRM stand-in for one lead dict, with the dev fixture's own ref read."""
    return lambda ev: {"source": "dev_fixture", **lead,
                       **({"magnet_ref": ra.fixture_magnet_ref(ev, lead)} if ra.fixture_magnet_ref(ev, lead) else {})}


def check_real_bank_referral(real, call) -> None:
    """The call the reply agent made, bound to the REAL referrals.bank_referral
    signature (W5 adds `magnet_ref: dict | None = None`, keyword only). Before
    W5's referrals.py is merged the base signature has no magnet_ref, so the
    rest of the call must still bind and magnet_ref is the only extra."""
    params = inspect.signature(real).parameters
    if call is None:
        check("bank_referral was called", False)
        return
    writer, rec, args, kw = call
    if "magnet_ref" in params:
        p = params["magnet_ref"]
        ok = p.kind is inspect.Parameter.KEYWORD_ONLY
        try:
            inspect.signature(real).bind(writer, rec, *args, **kw)
        except TypeError:
            ok = False
        check("the call binds to the real bank_referral (magnet_ref keyword only)", ok)
    else:
        rest = {k: v for k, v in kw.items() if k != "magnet_ref"}
        try:
            inspect.signature(real).bind(writer, rec, *args, **rest)
            ok = True
        except TypeError:
            ok = False
        check("the call binds to the base bank_referral apart from magnet_ref (W5 adds the keyword)", ok)


def test_f16_10_referral() -> None:
    print("F16.10 · a referral from a magnet thread carries X's hook and magnet; Y's yes takes the magnet path")
    x, y = L2, "yara.testcase@e2e-canary.naironai.com"
    t = make(dev_fixtures=False, referral_attio_writes=True, referral_campaigns={"L2": REF_CID},
             crm=fixture_lead_crm({"email": y, "name": "Yara Testcase", "target_level": "L2",
                                   "enrollment": {"hook_id": "H91", "magnet_id": "91",
                                                  "config_version": "oc-test000001"}}))
    t.agent._attio_factory = lambda: object()
    t.store.put(t.agent.thread_key(x), {"lead_email": x, "channel": "C-TEST", "thread_ts": "1.1",
                                        "magnet_ref": {"hook_id": "H91", "magnet_id": "91",
                                                       "config_version": "oc-test000001", "source": "send_vars",
                                                       "campaign_id": MAGNET_CID}})
    t.store.put(t.agent.referral_key(y), {"y_email": y, "x_email": x, "status": "pending", "level": "L2",
                                          "first_name": "Yara", "last_name": "Testcase", "company": "Nairon E2E",
                                          "subject": "leasing calls", "body": "Hi Yara,\n\nRiley pointed me to you.",
                                          "bump": "Hi Yara, one more note."})
    seen: list = []
    real = ra.referrals_mod.bank_referral
    ra.referrals_mod.bank_referral = lambda writer, rec, *a, **kw: seen.append((writer, dict(rec), a, kw)) or {"ok": True}
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            t.agent._handle_referral_action("ref_approve", f"{y}|L2", "luka")
    finally:
        ra.referrals_mod.bank_referral = real
    x_ref = {"hook_id": "H91", "magnet_id": "91", "config_version": "oc-test000001"}
    check("bank_referral gets X's hook_id, magnet_id and config_version as its magnet_ref keyword",
          seen and seen[-1][3].get("magnet_ref") == x_ref and seen[-1][1].get("magnet_ref") == x_ref)
    check_real_bank_referral(real, seen[-1] if seen else None)
    r = run(t, y, REF_CID, mout(text="Thanks Yara, on it. It'll be with you in the next few days."))
    st = state(t, y)
    check("Y's yes (referral campaign, enrollment ids): 'on it' as a draft, nothing sent, magnet 91 registered",
          r.get("decision") == "draft" and send_bodies(t) == [] and "on it" in draft(t, r).get("reply_text", "")
          and (st.get("magnet") or {}).get("id") == "91"
          and (st.get("magnet_ref") or {}).get("source") == "enrollment")
    synced = t.mods.ml.synced
    check("Y lands on Magnet needed (magnet_list.sync, entry_values with the sheet names)",
          synced and synced[-1][0] == "dev-person-0"
          and synced[-1][1].get("magnet") == "91 · TEST · Custom after-hours check"
          and synced[-1][1].get("deliver_by") == DELIVER_BY and synced[-1][1].get("stage") == "Needed")


def test_f16_11_asset_token() -> None:
    print("F16.11 · an asset token can't auto-send")
    problems = ra.text_guards("Here it is: [asset 12]", intent="yes", asset_value="", allowed_links=set())
    check("text_guards flags [asset 12] (and '[Asset 3]')",
          "contains an asset token" in problems
          and "contains an asset token" in ra.text_guards("see [Asset 3]", intent="later", asset_value="",
                                                          allowed_links=set()))
    t = make()
    r = run(t, L4, MAGNET_CID, mout(text="Thanks Quinn, on it. [asset 90] is on its way."))
    check("a model reply holding [asset 90] is a draft, not an auto-send",
          r.get("decision") == "draft" and "contains an asset token" in (r.get("gate") or []))
    words = prompt(t)
    check("the prompt never holds a raw [asset N] token", "[asset" not in words.lower())
    try:
        from . import magnet_context as real_mc
    except ImportError:
        real_mc = None
    if real_mc is not None:
        cfg = FakeCopy()
        out = real_mc.block({"hook_id": "H90", "magnet_id": "90", "config_version": "oc-x"},
                            cfg.magnets["90"], cfg.hooks["H90"], level="L4", deliver_by=DELIVER_BY,
                            status_line="no yes yet", assets=cfg.assets)
        check("magnet_context.block (merged module): no '[asset', holds '<name> (<Link>)'",
              "[asset" not in out.lower() and f"TEST · Demo walkthrough ({DEMO})" in out)
    else:
        print("  (magnet_context not merged here: its block is checked by its own selftest)")


def test_f16_12_times() -> None:
    print("F16.12 · call times follow the Reply context's times_from; no timing rule in code")
    t = make()
    r = run(t, L4, MAGNET_CID, mout(times_from="2026-10-08"))
    d = draft(t, r)
    text = d.get("reply_text") or ""
    first = cal_mod.first_offered_start(d.get("offered"))
    check("a Reply context with no rule (times_from today): today's window, link dated today (in the draft)",
          r.get("decision") == "draft" and dated_link("2026-10-08") in text
          and cal_mod.HOSPITABLE_LINE not in text and first is not None
          and first >= NOW + timedelta(hours=20))
    for label, value in (("missing", None), ("before today", "2026-10-01"), ("unparseable", "Oct 13")):
        t2 = make()
        r2 = run(t2, L4, MAGNET_CID, mout(times_from=value))
        check(f"times_from {label}: a draft noting the times are not floored",
              r2.get("decision") == "draft" and send_bodies(t2) == []
              and any(g.startswith("times_from missing, unparseable or past") for g in r2.get("gate") or []))
    seen: list = []
    real = cal_mod.Cal.days

    def spy(self, cal, now, *a, not_before=None, **kw):
        seen.append(not_before)
        return real(self, cal, now, *a, **kw)
    cal_mod.Cal.days = spy
    try:
        t3 = make()
        r3 = run(t3, L4, MAGNET_CID, mout())
    finally:
        cal_mod.Cal.days = real
    check("Cal.days is asked with not_before = times_from",
          r3.get("decision") == "draft" and date(2026, 10, 13) in seen)
    t4 = make()
    t4.fakes.cal_ranges = {"2026-10-09": t4.fakes.cal_ranges["2026-10-09"]}
    r4 = run(t4, L4, MAGNET_CID, mout())
    check("no open time on or after times_from: a draft",
          r4.get("decision") == "draft" and any("no open call times" in g for g in r4.get("gate") or []))
    src = open(os.path.join(HERE, "reply_agent.py")).read()
    check("no code computes times_from (the F16.12 grep is empty)",
          not re.search(r"deliver_by.*(days|timedelta)|times_from *= ", src))
    t5 = make()
    run(t5, L4, MAGNET_CID, mout())
    n_top, n_all = len(top_level(t5)), len(posts(t5))
    with contextlib.redirect_stdout(io.StringIO()):
        t5.agent.handle_booking({"triggerEvent": "BOOKING_CREATED", "createdAt": ra._iso(NOW), "payload": {
            "uid": "bk-early", "type": "nairon-demo-call", "startTime": "2026-10-09T13:00:00Z",
            "attendees": [{"name": "Quinn Testcase", "email": L4}]}})
    card = top_level(t5)[-1]
    check("a booking before times_from: noted inside the existing booking card, no extra post",
          "booked before the magnet's call date 2026-10-13" in json.dumps(card["blocks"])
          and len(top_level(t5)) == n_top + 1 and len(posts(t5)) == n_all + 2)
    check("a booking on or after times_from: no note",
          t5.agent._magnet_booking_note(state(t5, L4), {"start": "2026-10-13T14:00:00Z", "status": "Accepted"}) == ""
          and t5.agent._magnet_booking_note({}, {"start": "2026-10-09T13:00:00Z"}) == "")


def test_f16_13_named_times() -> None:
    print("F16.13 · a named time on a magnet thread never books (Luka 2026-10-28: he sends and books); "
          "always registered")
    # Fri Oct 9 09:00 ET and Tue Oct 13 10:00 ET are OPEN fake Cal.com slots
    # past the 20 h cutoff, before and on times_from (Oct 13), with
    # REPLY_AUTOBOOK on: only the magnet thread's draft rule stops the booking.
    early = {"kind": "new_time_with_tz", "start_local": "2026-10-09T09:00", "tz": "America/New_York"}
    t = make(autobook=True)
    r = run(t, L4, MAGNET_CID, mout(text="Thanks Quinn, on it.", booking=early),
            text="Yes please, Friday at 9am ET works")
    check("Fri 9am (an open slot before Oct 13): a draft, registered, no Cal.com booking",
          r.get("decision") == "draft" and t.fakes.bookings == [] and send_bodies(t) == []
          and (state(t, L4).get("magnet") or {}).get("status") == "needed")
    check("the draft notes the booking for Luka and the magnet thread's draft rule",
          {"booking a time needs Luka", ra.MAGNET_ONLY_YES_NOTE} <= set(r.get("gate") or []))
    on_date = {**early, "start_local": "2026-10-13T10:00"}
    t1 = make(autobook=True)
    r1 = run(t1, L4, MAGNET_CID, mout(text="Thanks Quinn, on it.", booking=on_date),
             text="Yes please, Tuesday Oct 13 at 10am ET works")
    check("an open slot on times_from: no booking either, a draft noting 'booking a time needs Luka'",
          t1.fakes.bookings == [] and r1.get("decision") == "draft" and send_bodies(t1) == []
          and "booking a time needs Luka" in (r1.get("gate") or []))
    t3 = make(autobook=True)
    run(t3, SAM, OLD_CID, {**old_out("Thanks Sam, Tuesday works."), "booking": on_date},
        text="Yes please, Tuesday Oct 13 at 10am ET works")
    check("control: the same harness still books that slot for an old sales lead",
          len(t3.fakes.bookings) == 1)
    late = {"kind": "new_time_with_tz", "start_local": "2026-10-13T10:00", "tz": "America/New_York"}
    lead = dict(dev_fixtures.lookup(L4))
    t2 = make(autobook=True, dev_fixtures=False, crm=fixture_lead_crm(lead))
    t2.agent._attio_factory = lambda: object()
    r2 = run(t2, L4, MAGNET_CID, mout(text="Thanks Quinn, on it.", booking=late),
             text="Yes please, Tuesday Oct 13 at 10am ET works")
    check("Tue Oct 13 10am (on times_from, prod shaped): no booking, a draft, registered, a Magnet needed entry",
          t2.fakes.bookings == [] and r2.get("decision") == "draft" and send_bodies(t2) == []
          and (state(t2, L4).get("magnet") or {}).get("id") == "90" and bool(t2.mods.ml.synced))


def test_f16_15_magnet_yes_flag() -> None:
    print("F16.15 · a yes the model did not flag as a magnet yes never auto-sends")
    for label, flag in (("magnet_yes false", False), ("magnet_yes missing", None)):
        t = make()
        r = run(t, L4, MAGNET_CID, mout(magnet_yes=flag))
        check(f"{label}: a draft noting '{ra.MAGNET_NOT_YES_NOTE}', nothing registered",
              r.get("decision") == "draft" and ra.MAGNET_NOT_YES_NOTE in (r.get("gate") or [])
              and not state(t, L4).get("magnet"))
    m = Mods()
    m.ml.fail = "attio 500"
    t = make(mods=m, dev_fixtures=False, crm=fixture_lead_crm(dict(dev_fixtures.lookup(L4))))
    t.agent._attio_factory = lambda: object()
    r = run(t, L4, MAGNET_CID, mout())
    check("magnet_yes true, the Magnet needed write fails: a draft, magnet_register_failed logged",
          r.get("decision") == "draft" and bool(logged(t, "magnet_register_failed"))
          and any(g.startswith("magnet not registered") for g in r.get("gate") or []))
    t = make()
    r = run(t, L4, MAGNET_CID, mout("later", reason="yes to the magnet, a call next month"),
            text="Sure, send it over. Let's talk next month.")
    rec = state(t, L4).get("magnet") or {}
    check(f"intent later + magnet_yes: registered, but a draft noting '{ra.MAGNET_ONLY_YES_NOTE}'",
          r.get("decision") == "draft" and send_bodies(t) == [] and rec.get("id") == "90"
          and ra.MAGNET_ONLY_YES_NOTE in (r.get("gate") or []))



class FakeAttio:
    """Attio's read side, RAW records (the reply agent must read send_vars uncapped)."""

    def __init__(self, records: dict, enrollments: list | None = None) -> None:
        self.records, self.enrollments = records, list(enrollments or [])

    def by_ids(self, obj, ids):
        return {i: self.records[i] for i in ids if i in self.records}

    def referencing(self, obj, attribute, ids, **kw):
        return list(self.enrollments)


def _raw(values: dict) -> dict:
    return {"id": {"record_id": "r"}, "values": {k: [{"value": v}] for k, v in values.items()}}


def test_f16_16_card() -> None:
    print("F16.16 · the parent card's Hook and Magnet fields (sheet names), in the fields grid; old cards "
          "byte-identical")
    lead = {"email": "pat@slowlisting.com", "name": "Pat Testcase", "target_level": "L4",
            "enrollment": {"hook_id": "H1", "magnet_id": "24", "config_version": "oc-test000001"}}
    t = make(crm=fixture_lead_crm(lead))
    run(t, "pat@slowlisting.com", MAGNET_CID, mout(text="Thanks Pat, on it."))
    blocks = top_level(t)[0]["blocks"]
    fields = field_texts(blocks)
    check("H1 x 24: '*Hook* H1 · Slow listing' and '*Magnet* 24 · Get your listings leased quicker' fields",
          "*Hook*\nH1 · Slow listing" in fields and "*Magnet*\n24 · Get your listings leased quicker" in fields)
    grid = next((i for i, b in enumerate(blocks) if b.get("type") == "section" and b.get("fields")), None)
    check("Hook and Magnet are the last two fields of that one grid block; no separate 'Hook:'/'Magnet:' "
          "sections remain",
          grid is not None and blocks[grid]["fields"][-2:] == [
              {"type": "mrkdwn", "text": "*Hook*\nH1 · Slow listing"},
              {"type": "mrkdwn", "text": "*Magnet*\n24 · Get your listings leased quicker"}]
          and not any(b.get("type") == "section" and not b.get("fields")
                      and str((b.get("text") or {}).get("text") or "").startswith(("Hook:", "Magnet:"))
                      for b in blocks))
    sv = {"_campaign": CAMPAIGNS[MAGNET_CID], "_hook_id": "H91", "_magnet_id": "90",
          "_config_version": "oc-test000001", "_batch": "e2e-ra", "subject_1": "leasing calls",
          "email_1": "Hi Quinn,\n\n" + "A long approved email line. " * 85 + "\n\nBest,\nLuka",
          "email_2": "Quinn, one more note on the walkthrough.", "email_3": "Quinn, last note."}
    person = _raw({"send_vars": json.dumps(sv), "name": "Quinn Testcase"})
    enr_ids = _raw({"hook_id": "H90", "magnet_id": "91", "config_version": "oc-test000001"})
    ev = event(L4, MAGNET_CID)
    fa = FakeAttio({"dev-person-0": person, "dev-enrollment-0": enr_ids})
    Mods().install()
    out = ra.attio_crm(ev, attio=fa)
    check("enrollment H90 x 91 beats send_vars H91 x 90 (enrollment first)",
          (out.get("magnet_ref") or {}).get("hook_id") == "H90" and out["magnet_ref"]["magnet_id"] == "91"
          and out["magnet_ref"]["source"] == "enrollment")
    out2 = ra.attio_crm(ev, attio=FakeAttio({"dev-person-0": person, "dev-enrollment-0": _raw({"outcome": "Active"})}))
    check("a 2,400-char send_vars resolves from the RAW record (flatten caps it at 1500)",
          len(json.dumps(sv)) > 2400 and len(str((out2.get("person") or {}).get("send_vars"))) == 1500
          and (out2.get("magnet_ref") or {}).get("source") == "send_vars"
          and out2["magnet_ref"]["magnet_id"] == "90")
    out3 = ra.attio_crm({**ev, "campaign_name": "dev-fastreply/sales/slow-listing"},
                        attio=FakeAttio({"dev-person-0": person, "dev-enrollment-0": _raw({"outcome": "Active"})}))
    check("send_vars for another campaign never count", "magnet_ref" not in out3)
    replay_ev = {k: v for k, v in ev.items() if k != "enrollment_id"}
    row = _raw({"smartlead_campaign_id": MAGNET_CID, "hook_id": "H91", "magnet_id": "91"})
    out4 = ra.attio_crm(replay_ev, attio=FakeAttio({"dev-person-0": person}, [row]))
    check("a replay (no enrollment id): the person's enrollment in this campaign is found",
          (out4.get("magnet_ref") or {}).get("magnet_id") == "91" and out4["magnet_ref"]["source"] == "enrollment")
    base = base_module()
    same = base is not None
    for email, cid in ((SAM, OLD_CID), (DANA, POD_CID), (MORGAN, ADV_CID), (DANA, CON_CID)):
        if not same:
            break
        e = event(email, cid)
        lead_x = ra.fixture_crm(e)
        want = json.dumps(base.parent_blocks(e, lead_x, "Sounds good."), sort_keys=True)
        same = json.dumps(ra.parent_blocks(e, lead_x, "Sounds good."), sort_keys=True) == want and \
            json.dumps(ra.parent_blocks(e, lead_x, "Sounds good.", magnet_pair=None), sort_keys=True) == want
    check("old sales, podcast, advice, content (no ids): parent_blocks byte-identical to the loop-reverted reference",
          same)


def test_f16_17_stores() -> None:
    print("F16.17 · the reply stores read the YAML as text")
    try:
        from . import outreach_copy as oc
        text = oc.dumps(oc.load())
        source = "outreach_copy.dumps(load())"
    except Exception:
        text = ('# GENERATED: never edit\nschema: 1\nversion: "oc-3f9a1c2e7d"\nhooks:\n  - id: "H90"\n'
                '    name: "TEST · Direct"\n    reply_notes: |-\n      Who are you? Luka, café owner.\n')
        source = "a sample export (outreach_copy not merged here)"
    mem = ra.MemoryStore()
    mem.texts["dev/outreach-copy/latest.yaml"] = text
    check(f"MemoryStore.get_text: byte-equal ({source}), missing -> None",
          mem.get_text("dev/outreach-copy/latest.yaml") == text and mem.get_text("dev/nope.yaml") is None)
    mem.fail_reads = True
    try:
        mem.get_text("dev/outreach-copy/latest.yaml")
        raised = False
    except Exception:
        raised = True
    check("MemoryStore.get_text: an unreadable store raises", raised)
    handler, client_error, fake_s3 = load_reply_handler()
    if handler is None:
        check("deploy/reply_handler.py loads with stub boto3", False)
        return
    fs = fake_s3()
    fs.objects["prod/outreach-copy/latest.yaml"] = text.encode("utf-8")
    store = handler.S3Store("bucket", client=fs)
    check("S3Store.get_text: byte-equal, never JSON-parsed",
          store.get_text("prod/outreach-copy/latest.yaml") == text)
    check("S3Store.get_text: a missing key is None", store.get_text("prod/outreach-copy/none.yaml") is None)
    fs.deny.add("prod/outreach-copy/latest.yaml")
    try:
        store.get_text("prod/outreach-copy/latest.yaml")
        raised = False
    except client_error:
        raised = True
    check("S3Store.get_text: any other error raises", raised)
    t = make()
    real = handler.reply_agent.Agent.from_env
    handler.reply_agent.Agent.from_env = classmethod(lambda cls, store, **kw: t.agent)
    try:
        got = handler._handle({"kind": "outreach_copy"}, None)
        t.store.texts.clear()
        miss = handler._handle({"kind": "outreach_copy"}, None)
    finally:
        handler.reply_agent.Agent.from_env = real
    check("reply_handler kind outreach_copy: ok, key, the loaded version, live pairs, magnets missing a Reply context",
          got.get("ok") is True and got.get("key") == COPY_KEY and got.get("version") == "oc-test000001"
          and got.get("live_pairs") == ["H90x90", "H90x91", "H91x90", "H91x91"]
          and got.get("live_magnets_missing_reply_context") == ["92"])
    check("kind outreach_copy with no export: ok false", miss.get("ok") is False and miss.get("key") == COPY_KEY)


def load_reply_handler():
    """deploy/reply_handler.py with stub boto3/botocore and the `ingest`
    package pointed at this tree; every global it touches restored."""
    import importlib.util

    class ClientError(Exception):
        def __init__(self, response, operation_name="GetObject") -> None:
            super().__init__(str(response))
            self.response = response

    class Body:
        def __init__(self, data: bytes) -> None:
            self.data = data

        def read(self) -> bytes:
            return self.data

    class FakeS3:
        def __init__(self) -> None:
            self.objects: dict = {}
            self.deny: set = set()
            members = {"IfMatch": 1, "IfNoneMatch": 1}
            self.meta = NS(service_model=NS(operation_model=lambda name: NS(input_shape=NS(members=members))),
                           events=None)

        def get_object(self, Bucket, Key):
            if Key in self.deny:
                raise ClientError({"Error": {"Code": "AccessDenied"}, "ResponseMetadata": {"HTTPStatusCode": 403}})
            if Key not in self.objects:
                raise ClientError({"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}})
            return {"Body": Body(self.objects[Key]), "ETag": '"e1"'}

    names = ("boto3", "botocore", "botocore.exceptions", "ingest")
    saved = {n: sys.modules.get(n) for n in names}
    kept = (getattr(ra, "PHONE_FIND_TRIGGER", None), dev_fixtures.OVERLAY_READER)
    boto3 = types.ModuleType("boto3")
    boto3.client = lambda name, **kw: FakeS3()
    botocore, exc = types.ModuleType("botocore"), types.ModuleType("botocore.exceptions")
    exc.ClientError = ClientError
    botocore.exceptions = exc
    ingest = types.ModuleType("ingest")
    ingest.reply_agent, ingest.dev_fixtures = ra, dev_fixtures
    sys.modules.update({"boto3": boto3, "botocore": botocore, "botocore.exceptions": exc, "ingest": ingest})
    try:
        spec = importlib.util.spec_from_file_location(
            "_reply_handler_under_test", os.path.join(HERE, "deploy", "reply_handler.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:
        print(f"  (reply_handler failed to load: {type(e).__name__}: {e})")
        mod = None
    finally:
        for n, v in saved.items():
            if v is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = v
        ra.PHONE_FIND_TRIGGER, dev_fixtures.OVERLAY_READER = kept
    return mod, ClientError, FakeS3


def test_f16_19_replay() -> None:
    print("F16.19 · a missed yes, replayed: registered from the original reply time, still a draft")
    orig = datetime(2026, 10, 5, 14, 0, tzinfo=timezone.utc)     # Mon Oct 5
    t = make(dev_fixtures=False, crm=fixture_lead_crm(dict(dev_fixtures.lookup(L4))))
    t.agent._attio_factory = lambda: object()
    r = run(t, L4, MAGNET_CID, mout(times_from="2026-10-10"), reply_at=orig, replay=True, force_draft=True,
            reply_class=None)
    rec = state(t, L4).get("magnet") or {}
    synced = t.mods.ml.synced
    check("a draft (replay: draft only), never an auto-send",
          r.get("decision") == "draft" and ra.REPLAY_DRAFT_REASON in (r.get("gate") or [])
          and send_bodies(t) == [] and not state(t, L4).get("auto_sends"))
    check("registered from the original reply time: yes_at Oct 5, draft due Oct 8, deliver by Oct 10",
          rec.get("yes_at") == ra._iso(orig) and rec.get("draft_due") == "2026-10-08"
          and rec.get("deliver_by") == "2026-10-10" and rec.get("status") == "needed")
    check("a Magnet needed entry, dated from the original reply",
          synced and synced[-1][1].get("said_yes_at") == ra._iso(orig)
          and synced[-1][1].get("deliver_by") == "2026-10-10")
    sl = NS(_call=lambda method, path, params=None: {"id": 77, "lead_campaign_data": [
                {"campaign_id": 11}, {"campaign_id": 12}]},
            history=lambda cid, lid: {"11": [{"type": "REPLY", "time": "2026-10-05T10:00:00Z"}],
                                      "12": [{"type": "REPLY", "time": "2026-10-06T09:00:00Z"},
                                             {"type": "SENT", "time": "2026-10-07T09:00:00Z"}]}[cid])
    check("replay with no --campaign: the campaign of their newest REPLY",
          ra.latest_reply_campaign(sl, "x@y.com") == "12")



# ──────────────────────────────────────────────────────────── F19, the reader, the overlay

def test_f19_5_no_new_posts() -> None:
    print("F19.5 · the magnet flows post nothing new: one parent per thread, in-thread kinds as today")
    t = make()
    run(t, L4, MAGNET_CID, mout())
    run(t, L4, MAGNET_CID, mout(text="Great, talk soon."), mid="<r2@mail.com>", text="yes thanks!",
        reply_at=NOW - timedelta(seconds=5), before=_second_reply_history())
    run(t, L2, MAGNET_CID, mout("question", False, "Happy to send it. It covers weekends too."),
        text="Yes please, does it cover weekends?")
    run(t, SAM, MAGNET_CID, old_out("Thanks Sam."), replay=True, force_draft=True)
    ps = posts(t)
    tops = [p for p in ps if not p["thread_ts"]]
    threads = {state(t, e).get("thread_ts") for e in (L4, L2, SAM)}
    kinds = {ra.slack_kind(p) for p in ps if p["thread_ts"]}
    check("3 threads, 3 top-level posts (the parent cards), nothing else top-level",
          len(tops) == 3 and {p["ts"] for p in tops} == threads)
    check("every other post sits in a lead thread, of today's kinds (draft, their reply); no Scheduled notice",
          all(p["thread_ts"] in threads for p in ps if p["thread_ts"])
          and kinds <= {"draft", "their_reply", "warning"} and "draft" in kinds)
    check("no magnet emoji, no 'Magnet needed' or 'deliver by' line of its own",
          "\U0001F9F2" not in json.dumps(ps, ensure_ascii=False)
          and not any(ra.slack_kind(p) == "other" for p in ps if p["thread_ts"]))
    st = state(t, L4)
    mine = [p for p in ps if p["ts"] == st["thread_ts"] or p["thread_ts"] == st["thread_ts"]]
    t.agent.slack.replies = lambda channel, ts: list(reversed(mine))
    lines = ra.thread_lines(t.agent, L4) or []
    check("thread reader: one line per message, the parent card first (ts · thread_ts · kind · text · buttons)",
          len(lines) == len(mine) and lines[0].startswith(f"{st['thread_ts']} · - · parent · ")
          and any(" · draft · " in x and x.rsplit(" · ", 1)[1] != "-" and "Send" in x.rsplit(" · ", 1)[1]
                  for x in lines))
    check("thread reader: the parent line still carries the Hook/Magnet pair now that they live in the fields "
          "grid, not a section of their own (`_block_texts` pulls them back out)",
          "*Hook* H90 · TEST · Direct" in lines[0] and "*Magnet* 90 · TEST · Walkthrough link" in lines[0])
    check("thread reader: a lead with no thread gives None", ra.thread_lines(t.agent, "nobody@x.com") is None)
    t.agent.slack.history = lambda channel, oldest: list(tops) + [
        {"ts": "1760000099.000001", "text": "digest", "blocks": [ra._section("Morning digest")]}]
    top = ra.top_level_lines(t.agent, 1760000000000)
    check("--top-level-since: every top-level post, a parent card matched to its lead",
          top[0] == "top-level posts since 1760000000000: 4"
          and sum(1 for x in top[1:] if " · parent · " in x) == 3 and L4 in "\n".join(top)
          and any(x.endswith(" · Morning digest · -") for x in top))

    class PagedHttp:
        def __init__(self) -> None:
            self.urls: list[str] = []

        def call(self, method, url, timeout=15, headers=None, body=None):
            self.urls.append(url)
            if "cursor=c2" in url:
                return 200, {"ok": True, "messages": [{"ts": "2"}]}
            return 200, {"ok": True, "messages": [{"ts": "1"}], "response_metadata": {"next_cursor": "c2"}}
    http = PagedHttp()
    got = ra.Slack(http, "xoxb-test-SECRET").replies("C-TEST", "1.1")
    check("Slack.replies pages through conversations.replies (read-only GET)",
          [m["ts"] for m in got] == ["1", "2"] and all("conversations.replies" in u for u in http.urls))


def test_dev_overlay() -> None:
    print("dev overlay · dev_fixtures merges s3 dev/e2e/leads.json when DEV_FIXTURES_OVERLAY_KEY is set")
    seed = "lukaeric+e2e-d1-smoke@naironapp.com"
    entries = [{"email": seed, "first_name": "Sky", "last_name": "Seed", "title": "CEO", "level": "L4",
                "company": "Nairon E2E Canary",
                "send_vars": {"_campaign": "dev-e2e/sales/magnet", "_hook_id": "H91", "_magnet_id": "90"},
                "enrollment": {"campaign_name": "dev-e2e/sales/magnet", "smartlead_campaign_id": MAGNET_CID,
                               "lane": "sales", "outcome": "Active", "hook_id": "H90", "magnet_id": "91",
                               "config_version": "oc-test000001"}},
               {"email": L4.upper(), "first_name": "Quinn", "last_name": "Overlay", "title": "CEO", "level": "L4",
                "company": {"name": "Nairon E2E Canary"}, "enrollment": {"hook_id": "H91", "magnet_id": "90"}}]
    calls: list[str] = []
    saved = (os.environ.get(dev_fixtures.OVERLAY_ENV), dev_fixtures.OVERLAY_READER)
    base_count = len(dev_fixtures.load(dev_fixtures.FIXTURE_PATH))
    try:
        os.environ.pop(dev_fixtures.OVERLAY_ENV, None)
        dev_fixtures.OVERLAY_READER = lambda key: calls.append(key) or json.dumps(entries)
        dev_fixtures._OVERLAY_CACHE.clear()
        check("no DEV_FIXTURES_OVERLAY_KEY: the file alone, no read",
              len(dev_fixtures.load()) == base_count and calls == [])
        os.environ[dev_fixtures.OVERLAY_ENV] = "dev/e2e/leads.json"
        leads, again = dev_fixtures.load(), dev_fixtures.load()
        emails = [str(x.get("email")).lower() for x in leads]
        check("merged by email: a new seed appended, a file lead replaced; read once (60 s cache)",
              len(leads) == base_count + 1 and emails.count(L4) == 1 and seed in emails
              and next(x for x in leads if x["email"] == L4)["last_name"] == "Overlay"
              and calls == ["dev/e2e/leads.json"] and len(again) == len(leads))
        found = dev_fixtures.lookup(seed)
        check("the seed is found by its exact address, render-test shape mapped",
              found and found.get("first_name") == "Sky" and found.get("target_level") == "L4"
              and found.get("job_title") == "CEO" and (found.get("company") or {}).get("name") == "Nairon E2E Canary")
        Mods().install()
        ref = ra.fixture_magnet_ref({"campaign_name": "dev-e2e/sales/magnet"}, found or {})
        check("the reply agent reads the seed's ids (enrollment first)",
              (ref or {}).get("hook_id") == "H90" and ref.get("magnet_id") == "91" and ref.get("source") == "enrollment")
        dev_fixtures._OVERLAY_CACHE.clear()

        tries: list[str] = []

        def broken(key):
            tries.append(key)
            raise RuntimeError("s3 down")
        dev_fixtures.OVERLAY_READER = broken
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            leads = dev_fixtures.load()
            dev_fixtures.lookup(seed)
            dev_fixtures.load()
        check("an unreadable overlay: the file alone, one log line",
              len(leads) == base_count and "dev_overlay_failed" in out.getvalue())
        check("a failed read is cached 60 s: three lookups, one S3 read, one log line",
              len(tries) == 1 and out.getvalue().count("dev_overlay_failed") == 1)
    finally:
        if saved[0] is None:
            os.environ.pop(dev_fixtures.OVERLAY_ENV, None)
        else:
            os.environ[dev_fixtures.OVERLAY_ENV] = saved[0]
        dev_fixtures.OVERLAY_READER = saved[1]
        dev_fixtures._OVERLAY_CACHE.clear()
    lead = dev_fixtures.lookup(L2)
    check("fixture lead e2e-ra-l2: ids in send_vars only (its enrollment has none)",
          lead and not (lead.get("enrollment") or {}).get("magnet_id")
          and (lead.get("send_vars") or {}).get("_magnet_id") == "91")


PROBE0_BODY = b"Email added to the queue, will be sent out soon!"


def test_probe0_send_body() -> None:
    print("PROBE-0 · Smartlead's reply-email-thread 200 body is plain text: the send is a success")
    real = ra._Fakes.opener

    def plain(self, request, timeout):
        status, data = real(self, request, timeout)
        if status == 200 and urllib.parse.urlparse(request.full_url).path.endswith("/reply-email-thread"):
            return 200, PROBE0_BODY
        return status, data
    ra._Fakes.opener = plain
    try:
        # The old sales campaign still auto-sends (a magnet thread is a draft
        # Luka sends, 2026-10-28): the auto-send path is probed there.
        for label, delay in (("scheduled (+180 s)", 180), ("sent now (delay 0)", 0)):
            t = make(send_delay_seconds=delay)
            r = run(t, SAM, OLD_CID, old_out(f"Thanks Sam, here's a quick tour: {VIDEO}"))
            st = state(t, SAM)
            check(f"{label}: old sales auto-sent on the plain-text 200, counted, no send failure",
                  r.get("decision") == "auto_sent" and len(send_bodies(t)) == 1
                  and st.get("auto_sends") == 1 and not logged(t, "send_failed") and not r.get("error"))
        t = make()
        with contextlib.redirect_stdout(io.StringIO()):
            got = t.agent.smartlead.reply(MAGNET_CID, {"email_stats_id": "st-1", "email_body": "<p>x</p>"})
        check("Smartlead.reply returns the unparsed text instead of raising",
              isinstance(got, dict) and "Email added to the queue" in str(got.get("_unparsed")))
    finally:
        ra._Fakes.opener = real


# ──────────────────────────────────────────────────────────── RA-4b, the chase magnet track

DUE_RUN = datetime(2026, 10, 9, 13, 0, tzinfo=timezone.utc)   # Fri Oct 9 13:00 UTC: draft_due's weekday run
SLOT = "[MAGNET LINK]"
PERSON = "dev-person-0"


def dout(text: str = "Hi Quinn, the walkthrough is ready for you, as promised.", offer: bool = False) -> dict:
    """The model's delivery lines (chase.MAGNET_DELIVERY_SCHEMA)."""
    return {"reply_text": text, "offer_times": offer, "why": "delivers the walkthrough"}


def magnet_yes(email: str = L4, *, dev: bool = False, outs=None, **kw) -> NS:
    """A thread right after a magnet yes (a clean one unless `outs`), prod
    shaped unless `dev`: an Attio seam and the fake Magnet needed list. A
    clean yes is a draft (Luka 2026-10-28): Luka's Send sends its "on it"."""
    lead = dict(dev_fixtures.lookup(email))
    t = make(**({} if dev else {"dev_fixtures": False, "crm": fixture_lead_crm(lead)}))
    if not dev:
        t.agent._attio_factory = lambda: object()
    r = run(t, email, MAGNET_CID, outs or mout(), **kw)
    if outs is None:
        click_send(t, r.get("draft_id") or "x")
    return t


def chase_run(t: NS, moment: datetime, outs=(), *, apply: bool = True) -> dict:
    t.agent.now = lambda: moment
    t.fakes.model_outputs = [dict(o) for o in outs]
    with contextlib.redirect_stdout(io.StringIO()):
        return t.agent.chase(apply=apply, include_no_thread=False)


def item_for(r: dict, email: str) -> dict:
    return next((i for i in r.get("threads") or [] if i.get("lead") == email), {})


def click_send(t: NS, draft_id: str, user: str = "luka") -> dict:
    with contextlib.redirect_stdout(io.StringIO()):
        return t.agent.handle_action({"action": "send", "draft_id": draft_id, "user_name": user})


def click_edit(t: NS, draft_id: str, link: str = DEMO, user: str = "luka") -> dict:
    body = ra.edit_body(t.store.data[t.agent.draft_key(draft_id)]["reply_text"]).replace(SLOT, link)
    with contextlib.redirect_stdout(io.StringIO()):
        return t.agent.handle_action({"type": "view_submission", "user": {"name": user},
                                      "draft_id": draft_id, "text": body})


def drafted_id(r: dict, email: str) -> str:
    action = str(item_for(r, email).get("action") or "")
    return action.split("magnet: drafted ", 1)[1] if action.startswith("magnet: drafted ") else ""


def card(t: NS, draft_id: str) -> dict:
    """The Slack post carrying this draft's Send (or its first post)."""
    return next((p for p in posts(t) if draft_id and draft_id in json.dumps(p["blocks"])), {})


def test_ra4b_draft_refuse_deliver() -> None:
    print("RA-4b · draft_due: the delivery draft holds [MAGNET LINK]; Send refused; Edit + Send delivers "
          "(F18.3, F18.4, F18.6, F18.7, F18.12)")
    t = magnet_yes()
    m, key = t.mods, t.agent.thread_key(L4)
    early = chase_run(t, DUE_RUN - timedelta(days=1), [dout()])
    check("the day before draft_due: no draft, no model call; the listing names the dates",
          not drafted_id(early, L4) and len(model_bodies(t)) == 1
          and item_for(early, L4).get("magnet") == f"magnet: 90 needed · draft due {DRAFT_DUE} · deliver by {DELIVER_BY}")
    r = chase_run(t, DUE_RUN, [dout()])
    did = drafted_id(r, L4)
    st, d = state(t, L4), t.store.data.get(t.agent.draft_key(did or "x")) or {}
    rec = st.get("magnet") or {}
    check("on draft_due the weekday run drafts it: `magnet: drafted <id>`",
          bool(did) and item_for(r, L4).get("action") == f"magnet: drafted {did}")
    check("the draft: magnet_delivery, pending, the slot on its own line exactly once, never sent",
          d.get("magnet_delivery") is True and d.get("magnet_id") == "90" and d.get("status") == "pending"
          and d.get("reply_text", "").count(SLOT) == 1 and f"\n{SLOT}\n" in d.get("reply_text", "")
          and len(send_bodies(t)) == 1)
    c = card(t, did)
    check("the card sits in the lead's thread with Send and Edit, the dates inside its text (no line of its own)",
          c.get("thread_ts") == st.get("thread_ts") and {"Send", "Edit"} <= set(ra.slack_buttons(c))
          and f"deliver by {DELIVER_BY}" in json.dumps(c["blocks"]) and SLOT in json.dumps(c["blocks"]))
    check("thread: magnet drafted with this draft id, the only open draft",
          rec.get("status") == "drafted" and rec.get("draft_id") == did and rec.get("drafted_at")
          and st.get("open_drafts") == [did])
    check("Magnet needed stage -> Draft in Slack (magnet_list.sync, the record's own values)",
          m.ml.synced and m.ml.synced[-1][0] == PERSON and m.ml.synced[-1][1].get("stage") == "Draft in Slack"
          and m.ml.synced[-1][1].get("deliver_by") == DELIVER_BY)
    body = model_bodies(t)[-1]
    schema = ((body.get("response_format") or {}).get("json_schema") or {}).get("schema") or {}
    words = prompt(t)
    check("the delivery prompt: MAGNET_DELIVERY_INSTRUCTIONS, the magnet block, the brief; schema reply_text/offer_times/why",
          "You write the delivery email for a lead magnet" in words and "LEAD MAGNET CAMPAIGN" in words
          and "MAGNET DELIVERY" in words and "OPEN QUESTION" not in words
          and set(schema.get("required") or []) == {"reply_text", "offer_times", "why"})
    check("no tour video in the delivery prompt", VIDEO not in words)
    items = t.agent.digest_items()
    check("F18.12: the morning digest lists the open delivery draft; send_refusal alone never refuses it",
          any(i.get("ref") == f"draft:{did}" for i in items) and ra.send_refusal(d, did, st) == ""
          and ra.delivery_refusal(d) == ra.MAGNET_LINK_MISSING)
    n_posts = len(posts(t))
    refused = click_send(t, did)
    warn = posts(t)[n_posts:]
    check("F18.4: Send is refused while the slot is in: status magnet_link_missing, nothing sent",
          refused.get("status") == "magnet_link_missing" and refused.get("action") == "noop"
          and len(send_bodies(t)) == 1)
    check("one in-thread warning telling Luka to add the link, no attachment wording",
          len(warn) == 1 and warn[0]["thread_ts"] == st.get("thread_ts") and ra.slack_kind(warn[0]) == "warning"
          and "Add the magnet link first" in warn[0]["text"] and "attach" not in warn[0]["text"].lower())
    check("the refused draft stays pending and still in the digest",
          t.store.data[t.agent.draft_key(did)].get("status") == "pending"
          and any(i.get("ref") == f"draft:{did}" for i in t.agent.digest_items()))
    t.agent.now = lambda: DUE_RUN + timedelta(hours=2)
    saved = click_edit(t, did)
    check("Edit with the link saves it on the draft", saved.get("ok") is not False
          and DEMO in t.store.data[t.agent.draft_key(did)]["reply_text"]
          and SLOT not in t.store.data[t.agent.draft_key(did)]["reply_text"])
    sent = click_send(t, did)
    st, sends = state(t, L4), send_bodies(t)
    rec = st.get("magnet") or {}
    check("F18.6: Send delivers in the same thread: one more send, the link in it, no slot",
          sent.get("action") == "sent" and len(sends) == 2 and DEMO in ra.html_to_text(sends[-1].get("email_body"))
          and SLOT not in sends[-1].get("email_body", ""))
    check("thread: delivered via send by luka, chase_answer_at == delivered_at, no auto-send; manual_sends 2 "
          "(the yes, then the delivery)",
          rec.get("status") == "delivered" and rec.get("delivered_via") == "send" and rec.get("delivered_by") == "luka"
          and rec.get("delivered_at") and st.get("chase_answer_at") == rec.get("delivered_at")
          and not st.get("auto_sends") and st.get("manual_sends") == 2 and st.get("magnets_done") == ["90"])
    lines = ra.magnet_state_lines(st)
    check("the THREAD print: `magnet: 90 delivered … via send` and `answer==delivered: True`",
          lines and lines[0].startswith("magnet: 90 delivered yes ") and lines[0].endswith(" via send")
          and lines[1] == "answer==delivered: True")
    check("the Magnet needed entry comes off (magnet_list.remove, its own slug)",
          m.ml.removed == [(PERSON, "magnet_needed")] and any(x.get("kind") == "magnet_delivered" for x in logged(t)))
    p = ra.chase_mod.plan(st, DUE_RUN + timedelta(hours=3))
    check("F18.7: the nudges count from delivery: touch 1 due Mon Oct 12 (delivery Fri + 2, a workday)",
          p["status"] != ra.chase_mod.MAGNET and p["touch"] == 1 and p["due"] == "2026-10-12")
    later = chase_run(t, datetime(2026, 10, 10, 13, 0, tzinfo=timezone.utc), apply=False)
    check("a dry run the next day lists `touch 1 due 2026-10-12` and the delivered magnet",
          item_for(later, L4).get("touch") == 1 and item_for(later, L4).get("due") == "2026-10-12"
          and str(item_for(later, L4).get("magnet") or "").startswith("magnet: 90 delivered 2026-10-09 via send"))


def test_f18_4_refusal_switch_off() -> None:
    print("F18.4 / F16.7 off · the [MAGNET LINK] Send refusal stays on with MAGNET_REPLY=off")
    t = magnet_yes()
    did = drafted_id(chase_run(t, DUE_RUN, [dout()]), L4)
    st = state(t, L4)
    off = make(magnet_reply=False, dev_fixtures=False, crm=t.agent.crm)
    off.agent = t.mod.Agent(off.agent.config, t.store, opener=t.fakes.opener, crm=t.agent.crm,
                            now=lambda: DUE_RUN + timedelta(hours=1), sleep=lambda s: None,
                            log=t.logs.append)
    off.agent._attio_read_factory = lambda: None
    off.agent._attio_factory = lambda: object()
    off.fakes, off.store, off.logs = t.fakes, t.store, t.logs
    n_posts, n_sends = len(posts(t)), len(send_bodies(t))
    refused = click_send(off, did)
    warn = posts(t)[n_posts:]
    check("a slot-holding delivery draft exists, and this agent runs with MAGNET_REPLY=off",
          bool(did) and off.agent.config.magnet_reply is False and SLOT in t.store.data[t.agent.draft_key(did)]["reply_text"])
    check("MAGNET_REPLY=off: Send still refused: status magnet_link_missing, no new send",
          refused.get("status") == "magnet_link_missing" and refused.get("action") == "noop"
          and len(send_bodies(t)) == n_sends)
    check("MAGNET_REPLY=off: one in-thread warning, the draft stays pending and still in the digest",
          len(warn) == 1 and warn[0]["thread_ts"] == st.get("thread_ts")
          and t.store.data[t.agent.draft_key(did)].get("status") == "pending"
          and any(i.get("ref") == f"draft:{did}" for i in off.agent.digest_items()))
    check("MAGNET_REPLY=off: the magnet stays drafted (nothing delivered)",
          (state(t, L4).get("magnet") or {}).get("status") == "drafted")


def test_f18_5_placeholder_rule() -> None:
    print("F18.5 · the placeholder check is the delivery draft's own: a normal draft with a [ sends")
    base = {"created_at": "2026-10-09T13:00:00.000Z"}
    check("delivery_refusal: the slot, [ADD LINK], {{link}} refuse a delivery draft; its link in, it goes",
          ra.delivery_refusal({**base, "magnet_delivery": True, "reply_text": f"Here it is\n{SLOT}"}) == "magnet_link_missing"
          and ra.delivery_refusal({**base, "magnet_delivery": True, "reply_text": "Here: [ADD LINK]"}) == "magnet_link_missing"
          and ra.delivery_refusal({**base, "magnet_delivery": True, "reply_text": "Here: {{link}}"}) == "magnet_link_missing"
          and ra.delivery_refusal({**base, "magnet_delivery": True, "reply_text": f"Here: {DEMO}"}) == "")
    check("a normal draft with brackets is never refused by it; the slot itself is reserved everywhere",
          ra.delivery_refusal({**base, "reply_text": "Happy to [briefly] walk you through it [ADD LINK]"}) == ""
          and ra.delivery_refusal({**base, "reply_text": f"oops {SLOT}"}) == "magnet_link_missing"
          and ra.delivery_refusal(None) == "")
    t = magnet_yes(L2, outs=mout("question", False, "Happy to send it [it covers weekends too]."),
                   text="Yes please, does it cover weekends?")
    did = (state(t, L2).get("open_drafts") or [""])[0]
    r = click_send(t, did)
    check("end to end: a normal draft holding a [ goes out on Send",
          did and r.get("action") == "sent" and "[it covers weekends too]" in sent_text(t))


def test_f18_10_open_draft() -> None:
    print("F18.10 · an open yes-plus-question draft never blocks the delivery: superseded, its question answered")
    t = magnet_yes(L2, outs=mout("question", False, "Happy to send it. It covers weekends too."),
                   text="Yes please, does it cover weekends?")
    st = state(t, L2)
    old = (st.get("open_drafts") or [""])[0]
    check("setup: the yes plus a question is a draft and the magnet is registered",
          old and (st.get("magnet") or {}).get("status") == "needed")
    r = chase_run(t, DUE_RUN, [dout("Hi Riley, the after-hours check is ready. It covers weekends too.")])
    did, st, words = drafted_id(r, L2), state(t, L2), prompt(t)
    check("the delivery draft lands on draft_due although a draft was open",
          did and did != old and st.get("open_drafts") == [did] and (st.get("magnet") or {}).get("draft_id") == did)
    check("the older draft is superseded (the one-open-draft rule)",
          t.store.data[t.agent.draft_key(old)].get("status") == "superseded")
    check("the delivery prompt carries their open question and the unsent draft's text",
          "OPEN QUESTION" in words and "does it cover weekends?" in words and "It covers weekends too." in words)
    check("the delivery draft names the draft it replaced",
          t.store.data[t.agent.draft_key(did)].get("replaces_draft") == old)


def test_f18_11_reconcile() -> None:
    print("F18.11 · the magnet follows what actually went out (reconcile before re-open)")
    sat = datetime(2026, 10, 10, 13, 0, tzinfo=timezone.utc)
    t = magnet_yes()
    did = drafted_id(chase_run(t, DUE_RUN, [dout()]), L4)
    key = t.agent.draft_key(did)
    t.store.data[key].update(status="sent", sent_at="2026-10-09T15:00:00.000Z", sent_by="luka",
                             reply_text=t.store.data[key]["reply_text"].replace(SLOT, DEMO))
    r = chase_run(t, sat)
    st = state(t, L4)
    rec = st.get("magnet") or {}
    check("a delivery draft `sent` while the magnet reads drafted: delivered via send at the draft's sent_at",
          rec.get("status") == "delivered" and rec.get("delivered_via") == "send" and rec.get("delivered_by") == "luka"
          and rec.get("delivered_at") == "2026-10-09T15:00:00.000Z"
          and st.get("chase_answer_at") == "2026-10-09T15:00:00.000Z"
          and "reconciled: its delivery draft was sent" in str(item_for(r, L4).get("magnet")))
    check("...and its Magnet needed entry removed", t.mods.ml.removed == [(PERSON, "magnet_needed")])

    t = magnet_yes()
    did = drafted_id(chase_run(t, DUE_RUN, [dout()]), L4)
    t.agent.now = lambda: DUE_RUN + timedelta(hours=2)
    click_edit(t, did)
    t.fakes.history = history() + [{"type": "SENT", "time": ra._iso(DUE_RUN + timedelta(hours=1)), "stats_id": "st-1",
                                    "message_id": "<s9@naironscale.com>", "email_body": f"<p>Here it is: {DEMO}</p>"}]
    answered = click_send(t, did)
    models = len(model_bodies(t))
    r = chase_run(t, sat)
    st = state(t, L4)
    rec = st.get("magnet") or {}
    check("setup: an uncertain Send that landed, then a click: superseded ANSWERED_IN_SMARTLEAD, nothing sent",
          answered.get("status") == "answered_in_smartlead" and len(send_bodies(t)) == 1
          and t.store.data[t.agent.draft_key(did)].get("superseded_header") == ra.ANSWERED_IN_SMARTLEAD)
    check("the next run: delivered via manual, never re-drafted (no model call), entry removed",
          rec.get("status") == "delivered" and rec.get("delivered_via") == "manual"
          and rec.get("delivered_at") == t.store.data[t.agent.draft_key(did)].get("superseded_at")
          and len(model_bodies(t)) == models and t.mods.ml.removed == [(PERSON, "magnet_needed")])
    check("...and the nudges resume from it",
          ra.chase_mod.plan(st, sat)["status"] != ra.chase_mod.MAGNET and ra.chase_mod.plan(st, sat)["touch"] == 1)

    t = magnet_yes()
    did = drafted_id(chase_run(t, DUE_RUN, [dout()]), L4)
    t.agent.now = lambda: DUE_RUN + timedelta(hours=2)
    run(t, L4, MAGNET_CID, mout("question", False, "It's on its way, Quinn.", magnet_yes=False), mid="<r2@mail.com>",
        text="When will it come?", reply_at=DUE_RUN + timedelta(hours=1, minutes=58), before=_second_reply_history())
    old = t.store.data[t.agent.draft_key(did)]
    check("their reply supersedes the delivery draft as REPLACED_BY_REPLY",
          old.get("status") == "superseded" and old.get("superseded_header") == ra.REPLACED_BY_REPLY
          and (state(t, L4).get("magnet") or {}).get("status") == "drafted")
    r = chase_run(t, datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc), [dout("Hi Quinn, here it is, sorry for the wait.")])
    again, st = drafted_id(r, L4), state(t, L4)
    rec = st.get("magnet") or {}
    check("the next run re-opens it to needed and redrafts it (its question carried)",
          again and again != did and rec.get("status") == "drafted" and rec.get("draft_id") == again
          and rec.get("replaced_drafts") == [did] and "When will it come?" in prompt(t))
    stages = [v.get("stage") for _, v in t.mods.ml.synced]
    check("Magnet needed stage: Draft in Slack, back to Needed, Draft in Slack again",
          stages[-3:] == ["Draft in Slack", "Needed", "Draft in Slack"])


def test_f18_8_edges() -> None:
    print("F18.8 · an opt-out cancels and removes; a booking keeps the step; a dry run writes nothing; --as-of")
    t = magnet_yes()
    st = state(t, L4)
    st["opted_out"] = True
    t.store.put(t.agent.thread_key(L4), st)
    r = chase_run(t, DUE_RUN, [dout()])
    rec = state(t, L4).get("magnet") or {}
    check("an opt-out after the yes: cancelled on the next run, no draft, no model call, the entry removed",
          rec.get("status") == "cancelled" and rec.get("cancel_reason") == "opted out" and not drafted_id(r, L4)
          and len(model_bodies(t)) == 1 and t.mods.ml.removed == [(PERSON, "magnet_needed")])
    t = magnet_yes()
    with contextlib.redirect_stdout(io.StringIO()):
        t.agent._chase_on_reply(event(L4, MAGNET_CID), L4, {"ok": True, "action": "objection_closed"})
    rec = state(t, L4).get("magnet") or {}
    check("a stop on their reply (_chase_on_reply) cancels it at once and removes the entry",
          rec.get("status") == "cancelled" and rec.get("cancel_reason") and rec.get("cancelled_at")
          and t.mods.ml.removed == [(PERSON, "magnet_needed")])
    t = magnet_yes()
    st = state(t, L4)
    st["bookings"] = [{"uid": "u-1", "start": "2026-10-14T14:00:00.000Z", "status": "accepted"}]
    t.store.put(t.agent.thread_key(L4), st)
    r = chase_run(t, DUE_RUN, [dout()])
    st = state(t, L4)
    check("a booking keeps the magnet step: the delivery is drafted, the magnet never cancelled",
          drafted_id(r, L4) and (st.get("magnet") or {}).get("status") == "drafted"
          and ra.chase_mod.plan(st, DUE_RUN)["status"] == ra.chase_mod.BOOKED)
    t = magnet_yes()
    before, n_posts, n_model = json.dumps(t.store.data, sort_keys=True), len(posts(t)), len(model_bodies(t))
    r = chase_run(t, DUE_RUN, [dout()], apply=False)
    check("a dry run on draft_due writes nothing, posts nothing, calls no model; it says what it would do",
          json.dumps(t.store.data, sort_keys=True) == before and len(posts(t)) == n_posts
          and len(model_bodies(t)) == n_model
          and f"would draft the delivery (due {DRAFT_DUE})" in str(item_for(r, L4).get("magnet")))
    dry = t.agent.magnet_draft(L4, apply=False)
    check("magnet-draft dry: the same line, nothing written",
          dry.get("ok") and "would draft the delivery" in dry.get("line", "")
          and json.dumps(t.store.data, sort_keys=True) == before)
    calls: list = []
    saved = (ra._invoke, ra.chase_mod.AwsCliStore)
    ra._invoke = lambda fn, payload, read_timeout=None: calls.append((fn, payload)) or {"ok": True, "threads": []}
    ra.chase_mod.AwsCliStore = lambda bucket: ra.MemoryStore()
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            prod_apply = ra.main(["chase", "--env", "prod", "--apply", "--as-of", "2026-10-09"])
            dev_apply = ra.main(["chase", "--env", "dev", "--apply", "--as-of", "2026-10-09"])
            prod_dry = ra.main(["chase", "--env", "prod", "--as-of", "2026-10-09"])
    finally:
        ra._invoke, ra.chase_mod.AwsCliStore = saved
    check("--as-of with --apply in prod: refused, exit 2, no invoke",
          prod_apply == 2 and "refused: --as-of with --apply runs in dev only" in out.getvalue()
          and all(fn != "gtm-reply-agent" for fn, _ in calls))
    check("--as-of with --apply in dev: one invoke of the dev Lambda carrying as_of",
          dev_apply == 0 and calls == [("gtm-reply-agent-dev", {"kind": "chase", "apply": True, "as_of": "2026-10-09"})])
    check("a dry --as-of runs in prod, locally, as of that day",
          prod_dry == 0 and "chase · prod · today 2026-10-09 (ET) · dry run" in out.getvalue())


def test_f18_9_plans_unchanged() -> None:
    print("F18.9 · threads without a magnet: the chase listing is byte-identical to the loop-reverted reference")
    days = (DUE_RUN, datetime(2026, 10, 12, 13, 0, tzinfo=timezone.utc), datetime(2026, 10, 20, 13, 0, tzinfo=timezone.utc))
    outs: dict = {}
    for name, mod in (("this", ra), ("base", base_module())):
        if mod is None:
            continue
        t = make(mod)
        run(t, SAM, OLD_CID, old_out(f"Thanks Sam, here's a quick tour: {VIDEO}"))
        run(t, DANA, POD_CID, old_out("Amazing, thanks Dana.\n\nGrab any time here: https://cal.com/nairon-dev-test/25min"))
        for moment in days:
            r = chase_run(t, moment, apply=False)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                mod.print_chase(r, "dev")
            outs.setdefault(name, []).append(buf.getvalue())
    this = outs.get("this") or []
    check("two threads listed on each day, no magnet line for them",
          all(x.count("\n- ") + x.startswith("- ") >= 2 for x in this) and not any("magnet:" in x for x in this))
    check("the dry chase listing equals the loop-reverted reference's, day for day",
          "base" in outs and this == outs["base"])


def test_f21_9_rollback_supersede() -> None:
    print("F21.9 · the hard rollback's first step: every open delivery draft superseded, which old code refuses")
    t = magnet_yes()
    did = drafted_id(chase_run(t, DUE_RUN, [dout()]), L4)
    dry = t.agent.supersede_delivery_drafts(apply=False)
    check("dry: lists it, changes nothing",
          dry.get("would_supersede") == 1 and dry.get("superseded") == 0
          and t.store.data[t.agent.draft_key(did)].get("status") == "pending" and state(t, L4).get("open_drafts") == [did])
    done = t.agent.supersede_delivery_drafts(apply=True)
    d, st = t.store.data[t.agent.draft_key(did)], state(t, L4)
    check("apply: `superseded 1`, the draft superseded (text kept), out of open_drafts",
          done.get("superseded") == 1 and d.get("status") == "superseded"
          and d.get("superseded_header") == ra.MAGNET_ROLLBACK_HEADER and did not in (st.get("open_drafts") or []))
    r = click_send(t, did)
    check("its Send now hits the existing `superseded` refusal; nothing sent",
          r.get("status") == "superseded" and len(send_bodies(t)) == 1)
    base = base_module()
    check("the pre-loop send_refusal (loop-reverted reference) refuses it too",
          base is not None and base.send_refusal(d, did, st) == "superseded")
    reopened = chase_run(t, DUE_RUN + timedelta(days=3), apply=False)
    check("a rolled-back draft never re-opens the magnet", "re-opened" not in str(item_for(reopened, L4).get("magnet")))
    calls: list = []
    saved = ra._invoke
    ra._invoke = lambda fn, payload, read_timeout=None: calls.append((fn, payload)) or {
        "ok": True, "superseded": 2, "drafts": [{"lead": L4, "draft_id": "d1"}, {"lead": L2, "draft_id": "d2"}]}
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = ra.main(["magnet-check", "--env", "prod", "--supersede-delivery-drafts", "--apply"])
    finally:
        ra._invoke = saved
    check("CLI: one invoke of the prod Lambda (kind magnet_draft, op supersede), prints `superseded 2 delivery drafts`",
          code == 0 and calls == [("gtm-reply-agent", {"kind": "magnet_draft", "op": "supersede", "apply": True})]
          and "superseded 2 delivery drafts" in out.getvalue())


def test_f19_5_delivery_posts() -> None:
    print("F19.5 · the delivery flows post nothing new: the draft card, the warning, the Sent line, in the thread")
    t = magnet_yes(dev=True)
    did = drafted_id(chase_run(t, DUE_RUN, [dout()]), L4)
    click_send(t, did)
    t.agent.now = lambda: DUE_RUN + timedelta(hours=2)
    click_edit(t, did)
    sent = click_send(t, did)
    ps = posts(t)
    tops = [p for p in ps if not p["thread_ts"]]
    kinds = [ra.slack_kind(p) for p in ps if p["thread_ts"]]
    words = json.dumps(ps, ensure_ascii=False)
    check("dev: delivered via send (the list skipped: no Attio)",
          sent.get("action") == "sent" and (state(t, L4).get("magnet") or {}).get("status") == "delivered"
          and any(x.get("op") == "remove" and x.get("result") == "skipped: no Attio" for x in logged(t, "magnet_list")))
    check("one top-level post (the parent card), every other post in that thread",
          len(tops) == 1 and all(p["thread_ts"] == tops[0]["ts"] for p in ps if p["thread_ts"]))
    check("in-thread kinds only as today: draft, warning, sent (the yes draft and its Sent line, then the "
          "delivery's); no Scheduled notice",
          set(kinds) <= {"draft", "warning", "sent"} and kinds.count("draft") == 2
          and kinds.count("sent") == 2 and kinds.count("warning") == 1)
    check("no magnet emoji, no 'Magnet delivered' or 'Magnet needed' line",
          "\U0001F9F2" not in words and "Magnet delivered" not in words and "Magnet needed" not in words)


class FakeCheckAttio:
    """Attio's read side for magnet-check: enrollments by campaign, people by id/email."""

    def __init__(self, people: dict, enrollments: list) -> None:
        self.people, self.enrollments = people, enrollments

    def query(self, obj, filter=None, limit=500):
        cid = (filter or {}).get("smartlead_campaign_id")
        return [e for e in self.enrollments if attio_mod.Attio.value(e, "smartlead_campaign_id") == cid]

    def by_ids(self, obj, ids):
        return {i: self.people[i] for i in ids if i in self.people}

    def resolve_by(self, obj, attribute, value):
        return next((p for p in self.people.values() if attio_mod.Attio.value(p, "email_addresses") == value), None)

    def referencing(self, obj, attribute, ids, **kw):
        return [e for e in self.enrollments if e["values"]["person"][0]["target_record_id"] in ids]


def _person(pid: str, email: str, send_vars: dict | None = None) -> dict:
    values = {"email_addresses": [{"email_address": email}]}
    if send_vars is not None:
        values["send_vars"] = [{"value": json.dumps(send_vars)}]
    return {"id": {"record_id": pid}, "values": values}


def _enrollment(pid: str, cid: str, name: str, outcome: str = "Active", **ids) -> dict:
    values = {"person": [{"target_record_id": pid}], "smartlead_campaign_id": [{"value": cid}],
              "campaign_name": [{"value": name}], "outcome": [{"option": {"title": outcome}}]}
    values.update({k: [{"value": v}] for k, v in ids.items()})
    return {"id": {"record_id": f"e-{pid}"}, "values": values}


def test_magnet_check() -> None:
    print("magnet-check · every lead's ids resolved like the reply agent; missing and unknown counted")
    name = "sales/Leasing/L4/C-suite/11-250/magnet"
    people = {"p1": _person("p1", "a@x.com"), "p2": _person("p2", "b@x.com", {"_campaign": name, "_hook_id": "H91",
                                                                              "_magnet_id": "91"}),
              "p3": _person("p3", "c@x.com"), "p4": _person("p4", "d@x.com"), "p5": _person("p5", "e@x.com")}
    enrollments = [_enrollment("p1", "4300001", name, hook_id="H90", magnet_id="90", config_version="oc-1"),
                   _enrollment("p2", "4300001", name),
                   _enrollment("p3", "4300001", name, hook_id="H90", magnet_id="77"),
                   _enrollment("p4", "4300001", name),
                   _enrollment("p5", "4300001", name, outcome="Never sent", hook_id="H90", magnet_id="90")]
    Mods().install()
    rows = ra.magnet_check_rows(env="prod", campaigns=["4300001"], attio=FakeCheckAttio(people, enrollments))
    lines, n = ra.magnet_check_summary(rows, FakeCopy())
    check("prod by campaign: Never sent skipped; enrollment, send_vars, unknown and missing counted",
          lines[-1] == "4 leads · 3 resolved (enrollment 2 / send_vars 1) · 1 missing · 1 unknown magnet"
          and any(x.startswith("c@x.com · ") and x.endswith("unknown magnet") for x in lines))
    clean = ra.magnet_check_rows(env="prod", campaigns=["4300001"],
                                 attio=FakeCheckAttio(people, [enrollments[0], enrollments[1]]))
    check("the clean case prints the summary the go-live check greps",
          ra.magnet_check_summary(clean, FakeCopy())[0][-1]
          == "2 leads · 2 resolved (enrollment 1 / send_vars 1) · 0 missing · 0 unknown magnet")
    by_lead = ra.magnet_check_rows(env="prod", leads=["A@x.com", "nobody@x.com"],
                                   attio=FakeCheckAttio(people, enrollments))
    check("prod by lead: their magnet enrollment, an unknown address is missing",
          [(r["email"], bool(r["ref"])) for r in by_lead] == [("nobody@x.com", False), ("a@x.com", True)])
    seed = {"email": "lukaeric+e2e-d1-x@naironapp.com", "enrollment": {
        "campaign_name": "dev-e2e/sales/magnet", "smartlead_campaign_id": MAGNET_CID, "hook_id": "H90", "magnet_id": "90"}}
    other = {"email": "z@x.com", "enrollment": {"campaign_name": "dev-e2e/sales/magnet", "smartlead_campaign_id": "1"}}
    dev = ra.magnet_check_rows(env="dev", campaigns=[MAGNET_CID], leads=[L2], fixtures=[seed, other,
                                                                                        dict(dev_fixtures.lookup(L2))])
    check("dev: the fixture leads (overlay seeds), enrollment first, else send_vars",
          ra.magnet_check_summary(dev, FakeCopy())[0][-1]
          == "2 leads · 2 resolved (enrollment 1 / send_vars 1) · 0 missing · 0 unknown magnet")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        refused = ra.main(["magnet-check", "--env", "prod", "--apply", "--campaign", "1"])
    check("magnet-check is read-only: --apply without --supersede-delivery-drafts is refused",
          refused == 2 and "read-only" in out.getvalue())


def test_magnet_draft_and_delivered() -> None:
    print("magnet-draft / magnet-delivered · a delivery draft now (F17.3); a manual delivery from Smartlead")
    t = magnet_yes()
    t.fakes.model_outputs = [dout()]
    with contextlib.redirect_stdout(io.StringIO()):
        r = t.agent.magnet_draft(L4, apply=True)
    st = state(t, L4)
    check("magnet-draft --apply before draft_due: drafted now, `magnet: drafted <id>`, stage Draft in Slack",
          r.get("ok") and r.get("line") == f"magnet: drafted {r.get('draft_id')}"
          and (st.get("magnet") or {}).get("status") == "drafted"
          and t.mods.ml.synced[-1][1].get("stage") == "Draft in Slack")
    t.fakes.model_outputs = [dout()]
    again = t.agent.magnet_draft(L4, apply=True)
    check("a second magnet-draft never drafts twice: it names the open draft, no model call",
          again.get("ok") and "draft_id" not in again and len(model_bodies(t)) == 2
          and again.get("line", "").startswith("magnet: 90 drafted") and r.get("draft_id", "?") in again.get("line", ""))
    m = t.agent.magnet_mark_delivered(L4, by="luka", apply=True)
    st, d = state(t, L4), t.store.data[t.agent.draft_key(r["draft_id"])]
    rec = st.get("magnet") or {}
    check("magnet-delivered: via manual, the open delivery draft closed as answered in Smartlead, entry removed",
          m.get("ok") and rec.get("status") == "delivered" and rec.get("delivered_via") == "manual"
          and d.get("status") == "superseded" and d.get("superseded_header") == ra.ANSWERED_IN_SMARTLEAD
          and r["draft_id"] not in (st.get("open_drafts") or []) and t.mods.ml.removed == [(PERSON, "magnet_needed")]
          and st.get("chase_answer_at") == rec.get("delivered_at"))
    t2 = magnet_yes()
    t2.fakes.model_outputs = [dout()]
    with contextlib.redirect_stdout(io.StringIO()):
        r2 = t2.agent.magnet_draft(L4, apply=True)
    key2 = t2.agent.draft_key(r2.get("draft_id") or "x")
    t2.store.data[key2] = {**t2.store.data[key2], "status": "sent", "sent_by": "luka",
                           "sent_at": "2026-10-09T15:00:00.000Z"}
    dry2 = t2.agent.magnet_mark_delivered(L4, by="manual", apply=False)
    m2 = t2.agent.magnet_mark_delivered(L4, by="manual", apply=True)
    rec2 = state(t2, L4).get("magnet") or {}
    check("magnet-delivered on a drafted magnet whose draft was already sent: reconciled first, via send at its sent_at",
          dry2.get("ok") and "its delivery draft was sent" in str(dry2.get("line"))
          and m2.get("ok") and rec2.get("status") == "delivered" and rec2.get("delivered_via") == "send"
          and rec2.get("delivered_by") == "luka" and rec2.get("delivered_at") == "2026-10-09T15:00:00.000Z"
          and t2.store.data[key2].get("status") == "sent")
    check("a lead with no magnet: refused",
          t.agent.magnet_draft(SAM, apply=True).get("ok") is False
          and t.agent.magnet_mark_delivered("nobody@x.com", apply=True).get("ok") is False)


def test_reply_handler_kinds() -> None:
    print("reply_handler · kind magnet_draft; kind chase honours as_of only when DEV_FIXTURES == '1'")
    mod, _, _ = load_reply_handler()
    check("reply_handler loads", mod is not None)
    if mod is None:
        return
    stores: list = []

    def fresh(bucket):
        stores.append(ra.MemoryStore())
        return stores[-1]
    saved_env, saved_store = os.environ.get("DEV_FIXTURES"), mod.S3Store
    mod.S3Store = fresh
    try:
        os.environ.pop("DEV_FIXTURES", None)
        with contextlib.redirect_stdout(io.StringIO()):
            prod = mod._handle({"kind": "chase", "apply": False, "as_of": "2026-10-09"}, None)
        os.environ["DEV_FIXTURES"] = "1"
        with contextlib.redirect_stdout(io.StringIO()):
            dev = mod._handle({"kind": "chase", "apply": False, "as_of": "2026-10-09"}, None)
            malformed = mod._handle({"kind": "chase", "apply": False, "as_of": "next friday"}, None)
            draft = mod._handle({"kind": "magnet_draft", "lead": L4, "apply": False}, None)
            sup = mod._handle({"kind": "magnet_draft", "op": "supersede", "apply": False}, None)
            bad = mod._handle({"kind": "magnet_draft", "op": "nope"}, None)
    finally:
        mod.S3Store = saved_store
        if saved_env is None:
            os.environ.pop("DEV_FIXTURES", None)
        else:
            os.environ["DEV_FIXTURES"] = saved_env
    check("chase with as_of outside dev: refused, the run never starts",
          prod.get("ok") is False and "dev" in str(prod.get("error")) and "threads" not in prod)
    check("chase with as_of in dev: the run as of that day", dev.get("ok") and dev.get("today") == "2026-10-09")
    check("chase with a malformed as_of in dev: a clean error, no crash, the run never starts",
          malformed.get("ok") is False and "not a date" in str(malformed.get("error")) and "threads" not in malformed)
    check("magnet_draft routes to the agent (no thread here: refused by the agent, not an unknown kind)",
          draft.get("ok") is False and "unknown kind" not in str(draft.get("error"))
          and sup.get("ok") is True and sup.get("would_supersede") == 0
          and "unknown magnet_draft op" in str(bad.get("error")))


# ─────────────────────── wave 4b: link magnets and the times lead-in (Luka 2026-10-28)
#
# (A) A magnet whose Reply context holds a link is a LINK magnet (TEST M92,
# "Direct pitch + video"): the clean yes is a draft carrying exactly that link
# (Luka 2026-10-28: "Draft in Slack, I send"); his Send delivers it, so the
# chase drafts no day-3 delivery.
# (B) The model never announces the times: cal.ASK_LINE is the block's own
# lead-in ("Here are a few times that work:" then "Would any of these times
# work for you?" went out).

M92_VIDEO = "https://www.loom.com/share/e2e-m92-walkthrough"
M92_CONTEXT = (f"They get the video in the reply, right away: {M92_VIDEO}. "
               "Offer call times from the deliver-by date on.")
LINK_YES = f"Thanks Quinn, here it is:\n{M92_VIDEO}\nWould a short call to walk through it help?"
EXTRA_LINE = "Pricing is here too: https://example.com/pricing"
# "Today" for the no-link flow (F16/F18 as built) is the wave-4b-reverted
# reference: HEAD's reply_agent.py with wave 4b's own commits reverted (the
# trailered commits that touched it, reachable from the merge of sm/W6h's
# second parent and not from its first). Other changes to reply_agent.py since
# (the 2026-10-27 Kill / Not a real reply buttons) stay in the reference, so
# only wave 4b's own change is compared; never a pinned sha (a pin breaks on
# every later non-loop change).
W4B_MERGE = "815bf87311a16b056a73d104d9bb186bd77f5f8b"     # Merge sm/W6h (wave 4b, verified PASS)
W4B_SUBJECT_RE = re.compile(r"link magnet|wave 4b|\bW4b\b", re.I)
W4B_CODE_RE = re.compile(r"magnet_reply_links|MAGNET_TIMES_RULE|drop_times_lead_in|LINK MAGNET|times_lead_in")
W4B_REFERENCE_CHECK = ("wave-4b-reverted reference: HEAD's reply_agent.py with wave 4b's own commits "
                       "reverted (git revert --no-commit, temp worktree)")


def link_mods(context: str = M92_CONTEXT) -> Mods:
    """M92's shape: the video's URL in its Reply context; the L4 seed's ids
    (H90 x 90) are read as H90 x 92, through the fixture and the CRM ref."""
    m = Mods()
    m.mc.configs[COPY_TEXT].magnets["92"] = _magnet("92", "TEST · Direct pitch + video", context)
    for name in ("ref_from_fixture", "ref_from_records"):
        real = getattr(m.mc, name)

        def swapped(*a, _real=real):
            got = _real(*a)
            return {**got, "magnet_id": "92"} if got and got.get("magnet_id") == "90" else got
        setattr(m.mc, name, swapped)
    return m


def prod_yes(mod=None, *, mods: Mods | None = None, outs=None, config: dict | None = None,
             **kw) -> tuple[NS, dict]:
    """(agent, result): a prod-shaped L4 magnet yes (an Attio seam, the fake
    Magnet needed list), like `magnet_yes`, on `mod` (this tree by default)."""
    mod = mod or ra
    lead = dict(dev_fixtures.lookup(L4))
    t = make(mod, mods=mods, dev_fixtures=False, crm=fixture_lead_crm(lead), **(config or {}))
    if mod is not ra:
        mod.MAGNET_MODULES.clear()
        mod.MAGNET_MODULES.update(ra.MAGNET_MODULES)
    t.agent._attio_factory = lambda: object()
    r = run(t, L4, MAGNET_CID, outs or mout(), **kw)
    return t, r


def delivery_drafts(t: NS) -> list[dict]:
    return [d for k, d in t.store.data.items() if "draft" in k and isinstance(d, dict) and d.get("magnet_delivery")]


def test_w4b_1_link_magnet_yes() -> None:
    print("W4b-1 · a link magnet's clean yes is a draft carrying its Reply-context link (Luka 2026-10-28, "
          "'Draft in Slack, I send'); Send delivers it via send; no day-3 delivery draft")
    check("magnet_reply_links: the Reply context's own URL, trailing full stop off",
          ra.magnet_reply_links(link_mods().mc.configs[COPY_TEXT].magnets["92"]) == [M92_VIDEO])
    m = link_mods()
    t, r = prod_yes(mods=m, outs=mout(text=LINK_YES))
    st, text = state(t, L4), draft(t, r).get("reply_text") or ""
    rec = st.get("magnet") or {}
    check("a draft, nothing sent, never auto-sent",
          r.get("decision") == "draft" and send_bodies(t) == [] and not st.get("auto_sends")
          and ra.MAGNET_ONLY_YES_NOTE in (r.get("gate") or []))
    check("the draft: the Reply-context link exactly, then the times and the dated calendar link; no [MAGNET LINK]",
          ra._urls(text) == {M92_VIDEO, dated_link(DELIVER_BY)} and SLOT not in text
          and text.index(M92_VIDEO) < text.index(cal_mod.ASK_LINE))
    check("thread: magnet 92 needed with its links, not delivered; Magnet needed synced, not removed",
          rec.get("id") == "92" and rec.get("status") == "needed" and rec.get("links") == [M92_VIDEO]
          and rec.get("delivered_via") is None and bool(m.ml.synced) and m.ml.removed == []
          and not logged(t, "magnet_delivered"))
    words = prompt(t)
    check("the prompt: the LINK MAGNET rule naming the link", "LINK MAGNET" in words
          and ra.magnet_link_rule([M92_VIDEO]) in words)
    check("no Scheduled notice; the sheet row says the link is in this reply (no draft-due date)",
          not [p for p in posts(t) if ra.slack_kind(p) == "scheduled"]
          and "magnet 92 yes · link in this reply" in str(t.agent._row.get("notes"))
          and "draft due" not in str(t.agent._row.get("notes")))
    sent = click_send(t, r.get("draft_id") or "x")
    st = state(t, L4)
    rec = st.get("magnet") or {}
    check("Luka's Send: the link goes out, magnet 92 delivered via send by luka, chase_answer_at = it",
          sent.get("action") == "sent" and len(send_bodies(t)) == 1 and M92_VIDEO in sent_text(t)
          and rec.get("status") == "delivered" and rec.get("delivered_via") == "send"
          and rec.get("delivered_by") == "luka" and st.get("chase_answer_at") == rec.get("delivered_at")
          and st.get("magnets_done") == ["92"] and st.get("manual_sends") == 1 and not st.get("auto_sends"))
    check("the Magnet needed entry comes off; magnet_delivered logged via send",
          m.ml.removed == [(PERSON, "magnet_needed")]
          and any(x.get("via") == "send" for x in logged(t, "magnet_delivered")))
    calls = len(model_bodies(t))
    c = chase_run(t, DUE_RUN, [dout()])
    check("the next chase on draft_due: no delivery draft, no model call, the listing shows it delivered via send",
          not drafted_id(c, L4) and delivery_drafts(t) == [] and len(model_bodies(t)) == calls
          and str(item_for(c, L4).get("magnet") or "").startswith("magnet: 92 delivered 2026-10-08 via send"))
    check("the chase MAGNET track never fires for it",
          ra.chase_mod.plan(state(t, L4), DUE_RUN)["status"] != ra.chase_mod.MAGNET
          and not ra.chase_mod.magnet_open(state(t, L4)))
    late = {"kind": "new_time_with_tz", "start_local": "2026-10-13T10:00", "tz": "America/New_York"}
    tb, rb = prod_yes(mods=link_mods(), outs=mout(text=LINK_YES, booking=late), config={"autobook": True},
                      text="Yes please, and Tuesday Oct 13 at 10am ET works for a call")
    recb = state(tb, L4).get("magnet") or {}
    check("a yes naming Tue Oct 13 10am (on times_from), REPLY_AUTOBOOK on: no booking, a draft with the link, "
          "not delivered",
          tb.fakes.bookings == [] and rb.get("decision") == "draft" and send_bodies(tb) == []
          and M92_VIDEO in (draft(tb, rb).get("reply_text") or "") and recb.get("status") == "needed"
          and "booking a time needs Luka" in (rb.get("gate") or []))


def test_w4b_2_extra_link() -> None:
    print("W4b-2 · a link magnet yes with a link not in its Reply context: a draft; Luka's Send delivers it")
    m = link_mods()
    t, r = prod_yes(mods=m, outs=mout(text=f"{LINK_YES}\n{EXTRA_LINE}"))
    gate, rec = r.get("gate") or [], state(t, L4).get("magnet") or {}
    check("refused to a draft: nothing sent", r.get("decision") == "draft" and send_bodies(t) == [])
    check("the text guard names it (a link that is not a configured asset)",
          "contains a link that is not a configured asset" in gate)
    check("the magnet check names it (a link not in the magnet's Reply context)",
          "a link in the model's own lines that is not in the magnet's Reply context" in gate)
    check("still registered, not delivered", rec.get("id") == "92" and rec.get("status") == "needed"
          and rec.get("delivered_via") is None and not logged(t, "magnet_delivered"))
    t2, r2 = prod_yes(mods=link_mods(), outs=mout(text=f"{LINK_YES}\nA quick tour: {VIDEO}"))
    check("the sales tour video (allowed in sales, not in this Reply context): a draft too",
          r2.get("decision") == "draft" and send_bodies(t2) == []
          and "a link in the model's own lines that is not in the magnet's Reply context" in (r2.get("gate") or []))
    t3, r3 = prod_yes(mods=link_mods(), outs=mout())
    check("'on it' without the link: a draft, the link named missing",
          r3.get("decision") == "draft" and send_bodies(t3) == []
          and "the magnet's link is missing from the model's lines" in (r3.get("gate") or []))
    did = r.get("draft_id")
    body = ra.edit_body(draft(t, r).get("reply_text") or "").replace(f"\n\n{EXTRA_LINE}", "")
    with contextlib.redirect_stdout(io.StringIO()):
        t.agent.handle_action({"type": "view_submission", "user": {"name": "luka"}, "draft_id": did, "text": body})
    sent = click_send(t, did)
    st = state(t, L4)
    rec = st.get("magnet") or {}
    check("Luka edits the extra link out and taps Send: the link goes out, delivered via send by luka",
          sent.get("action") == "sent" and M92_VIDEO in sent_text(t) and "example.com" not in sent_text(t)
          and rec.get("status") == "delivered" and rec.get("delivered_via") == "send"
          and rec.get("delivered_by") == "luka" and st.get("chase_answer_at") == rec.get("delivered_at"))
    c = chase_run(t, DUE_RUN, [dout()])
    check("the next chase drafts no delivery", not drafted_id(c, L4) and delivery_drafts(t) == [])


def _no_link_flow(mod) -> dict:
    """The M90 (no link in its Reply context) flow on `mod`: the clean yes
    (a draft, then Luka's Send), the day-3 chase, Send on the delivery draft
    (draft ids normalised). Everything a lead, Luka or
    Attio sees; the model request is left out (wave 4b changes the magnet
    prompt's times rule on purpose)."""
    m = Mods()
    t, r = prod_yes(mod, mods=m)
    yes_id = r.get("draft_id") or ""
    yes_sent = click_send(t, yes_id) if yes_id else None     # the yes is a draft Luka sends (2026-10-28)
    yes = {"decision": r.get("decision"), "gate": r.get("gate"), "sends": send_bodies(t), "posts": posts(t),
           "magnet": state(t, L4).get("magnet"), "synced": list(m.ml.synced), "send": yes_sent}
    c = chase_run(t, DUE_RUN, [dout()])
    did = drafted_id(c, L4)
    d = t.store.data.get(t.agent.draft_key(did or "x")) or {}
    refused = click_send(t, did)
    out = {"yes": yes, "chase": item_for(c, L4), "draft": {k: d.get(k) for k in ("reply_text", "gate", "status")},
           "delivery_refusal": mod.delivery_refusal(d), "send": refused, "magnet": state(t, L4).get("magnet"),
           "posts": posts(t), "sends": len(send_bodies(t)), "removed": list(m.ml.removed)}
    text = json.dumps(out, sort_keys=True, default=str).replace(did or "\0", "<draft>")
    return json.loads(text.replace(yes_id or "\0", "<yes-draft>"))


def w4b_commits() -> list[str]:
    """Wave 4b's own commits that touched reply_agent.py, newest first: the
    trailered non-merge commits reachable from W4B_MERGE's second parent
    (sm/W6h) and not from its first. Raises ReferenceBuildError when the merge
    isn't in HEAD's history, it finds none, or one isn't a wave 4b commit."""
    if _git("merge-base", "--is-ancestor", W4B_MERGE, "HEAD", check=False).returncode != 0:
        raise ReferenceBuildError(f"wave 4b's merge {W4B_MERGE[:8]} is not in HEAD's history")
    commits = trailered_commits(f"{W4B_MERGE}^1..{W4B_MERGE}^2")
    if not commits:
        raise ReferenceBuildError(f"no `Loop: {LOOP_TRAILER}` commit of {W4B_MERGE[:8]}^2 touched {RA_PATH}")
    for sha in commits:
        subject = _git("log", "-1", "--format=%s", sha).stdout.strip()
        if not W4B_SUBJECT_RE.search(subject):
            raise ReferenceBuildError(f"{sha[:8]} is not a wave 4b commit: {subject[:120]!r}")
    return commits


def today_module():
    """The wave-4b-reverted reference reply_agent (built once), loaded beside
    this tree's modules. When it can't be built, W4B_REFERENCE_CHECK fails
    loudly and this returns None, so the equality check fails too."""
    name = "tools.ingest._reply_agent_w4b_today"
    if name in sys.modules:
        return sys.modules[name]
    try:
        commits = w4b_commits()
        src, reset = reverted_source(commits, W4B_CODE_RE, "wave 4b")
        mod = types.ModuleType(name)
        mod.__package__, mod.__file__ = "tools.ingest", ra.__file__
        sys.modules[name] = mod
        exec(compile(src, f"<HEAD minus {len(commits)} wave 4b commits:{RA_PATH}>", "exec"), mod.__dict__)
        print(f"  (today: HEAD's {RA_PATH} minus wave 4b's {len(commits)} commits "
              f"{' '.join(c[:8] for c in commits)}; temp worktree removed"
              + (f"; unread paths reset to HEAD: {', '.join(reset)}" if reset else "") + ")")
        return mod
    except Exception as e:
        sys.modules.pop(name, None)
        check(f"{W4B_REFERENCE_CHECK}: built ({type(e).__name__}: {e})", False)
        return None


def test_w4b_3_no_link_unchanged() -> None:
    print("W4b-3 · a magnet with no link in its Reply context: today's flow, byte for byte (on it, day-3 "
          "draft with [MAGNET LINK], Send refused until replaced)")
    cfg = Mods().mc.configs[COPY_TEXT]
    check("M90 ([asset 90] only), M91 and M24: no link, so no link magnet",
          [ra.magnet_reply_links(cfg.magnets[i]) for i in ("90", "91", "24")] == [[], [], []])
    today = today_module()
    now_flow = _no_link_flow(ra)
    check("the M90 yes, day-3 draft and refused Send equal HEAD's reply_agent minus wave 4b's own commits "
          "(sends, Slack, thread record, draft, refusal, Magnet needed)",
          today is not None and json.dumps(now_flow, sort_keys=True) == json.dumps(_no_link_flow(today), sort_keys=True))
    rec = now_flow["magnet"] or {}
    check("the record: drafted, no `links`, never delivered; the draft holds the slot; Send refused",
          rec.get("status") == "drafted" and "links" not in rec and rec.get("delivered_via") is None
          and SLOT in str(now_flow["draft"]["reply_text"]) and now_flow["delivery_refusal"] == ra.MAGNET_LINK_MISSING
          and now_flow["send"].get("status") == ra.MAGNET_LINK_MISSING)
    t = make()
    run(t, L4, MAGNET_CID, mout())
    check("no LINK MAGNET rule in an M90 prompt", "LINK MAGNET" not in prompt(t))


LEAD_IN = "Thanks Quinn, on it. It'll be with you in the next few days.\nHere are a few times that work:"
PLAIN = "Thanks Quinn, on it. It'll be with you in the next few days."


def test_w4b_4_times_lead_in() -> None:
    print("W4b-4 · the reply never announces the times above cal.ASK_LINE (cleaned, or a draft)")
    t = make()
    r = run(t, L4, MAGNET_CID, mout(text=LEAD_IN))
    text = draft(t, r).get("reply_text") or ""
    plain = make()
    rp = run(plain, L4, MAGNET_CID, mout(text=PLAIN))
    check("cleaned: the draft has no 'times that work' anywhere, ASK_LINE right after their lines",
          r.get("decision") == "draft" and "times that work" not in text.lower()
          and f"next few days.\n\n{cal_mod.ASK_LINE}" in text)
    check("the draft equals the one without the lead-in, byte for byte; the drop is logged",
          text == draft(plain, rp).get("reply_text") and send_bodies(t) == send_bodies(plain) == []
          and any(x.get("dropped") == "Here are a few times that work:" for x in logged(t, "times_lead_in_dropped")))
    tl, rl = prod_yes(mods=link_mods(), outs=mout(text=f"{LINK_YES} Here are some times:"))
    tl_text = draft(tl, rl).get("reply_text") or ""
    check("a link magnet too: a draft with the link, the lead-in gone",
          rl.get("decision") == "draft" and "Here are some times" not in tl_text
          and M92_VIDEO in tl_text and (state(tl, L4).get("magnet") or {}).get("status") == "needed")
    t2 = make()
    r2 = run(t2, L4, MAGNET_CID, mout(text="Here are a few times that work:"))
    check("lines that only announce the times: refused to a draft, nothing sent",
          r2.get("decision") == "draft" and send_bodies(t2) == []
          and "the model's lines only announce the times: needs Luka" in (r2.get("gate") or []))
    keep = ["Would a short call help?", "Happy to find a time that works.", f"Here's the video: {M92_VIDEO}",
            "It'll be with you in the next few days."]
    check("kept: a question, 'a time that works', a line with a link, a delivery line",
          all(ra.drop_times_lead_in(s) == (s, "") for s in keep))
    check("dropped: 'Some options:', 'Here's when I'm free:', the lead-in after a question",
          ra.drop_times_lead_in("Thanks. Some options:") == ("Thanks.", "Some options:")
          and ra.drop_times_lead_in("Here's when I'm free:") == ("", "Here's when I'm free:")
          and ra.drop_times_lead_in("Would a call help? Here are a few times that work.")
          == ("Would a call help?", "Here are a few times that work."))
    words = prompt(t)
    check("the magnet prompt: the times rule, never 'Lead into it naturally'",
          ra.MAGNET_TIMES_RULE in words and "Lead into it naturally" not in words
          and cal_mod.ASK_LINE in ra.MAGNET_TIMES_RULE and "Lead into it naturally" in ra.INSTRUCTIONS)


def test_m92_yes_is_a_draft() -> None:
    print("M92 · Luka 2026-10-28 'Draft in Slack, I send': a clean yes on a link magnet thread is 1 draft, "
          "0 auto-sends; Send delivers it and takes the Magnet needed entry off")
    m = link_mods()
    t, r = prod_yes(mods=m, outs=mout(text=LINK_YES))
    st = state(t, L4)
    drafts = [d for k, d in t.store.data.items() if k.startswith(t.agent.draft_key("").rsplit("/", 1)[0] + "/")]
    text = (drafts[0].get("reply_text") or "") if len(drafts) == 1 else ""
    check("0 auto-sends: nothing went to Smartlead, no auto_sends, no Scheduled notice",
          send_bodies(t) == [] and not st.get("auto_sends") and r.get("decision") == "draft"
          and not [p for p in posts(t) if ra.slack_kind(p) == "scheduled"])
    check("1 draft, posted in the thread with Send, holding exactly the Reply-context link (once) beside the "
          "calendar link of the times",
          len(drafts) == 1 and drafts[0].get("id") == r.get("draft_id") and st.get("open_drafts") == [r.get("draft_id")]
          and [ra.slack_kind(p) for p in posts(t)].count("draft") == 1
          and "Send" in ra.slack_buttons(card(t, r.get("draft_id")))
          and ra._urls(text) - {dated_link(DELIVER_BY)} == {M92_VIDEO} and text.count(M92_VIDEO) == 1)
    check("registered, not delivered: magnet 92 needed, its Magnet needed entry synced",
          (st.get("magnet") or {}).get("status") == "needed" and bool(m.ml.synced) and m.ml.removed == [])
    sent = click_send(t, r.get("draft_id") or "x")
    st = state(t, L4)
    rec = st.get("magnet") or {}
    check("after Send: the link went out, delivered via send by luka, the Magnet needed entry removed",
          sent.get("action") == "sent" and len(send_bodies(t)) == 1 and M92_VIDEO in sent_text(t)
          and rec.get("status") == "delivered" and rec.get("delivered_via") == "send"
          and rec.get("delivered_by") == "luka" and m.ml.removed == [(PERSON, "magnet_needed")]
          and st.get("manual_sends") == 1 and not st.get("auto_sends"))


TESTS = [test_1_clean_yes, test_2_yes_plus_question, test_3_late_promise, test_4_unreadable_config,
         test_5_no_ref, test_6_old_sales_unchanged, test_7_podcast_no_lookup, test_8_l1_l2_on_it,
         test_9_links, test_10_repeat_yes, test_11_canary, test_f16_10_referral, test_f16_11_asset_token,
         test_f16_12_times, test_f16_13_named_times, test_f16_15_magnet_yes_flag, test_f16_16_card,
         test_f16_17_stores, test_f16_19_replay, test_f19_5_no_new_posts, test_dev_overlay,
         test_probe0_send_body, test_ra4b_draft_refuse_deliver, test_f18_4_refusal_switch_off,
         test_f18_5_placeholder_rule,
         test_f18_10_open_draft, test_f18_11_reconcile, test_f18_8_edges, test_f18_9_plans_unchanged,
         test_f21_9_rollback_supersede, test_f19_5_delivery_posts, test_magnet_check,
         test_magnet_draft_and_delivered, test_reply_handler_kinds, test_w4b_1_link_magnet_yes,
         test_w4b_2_extra_link, test_w4b_3_no_link_unchanged, test_w4b_4_times_lead_in,
         test_m92_yes_is_a_draft]


def main() -> int:
    real_urlopen, real_request = urllib.request.urlopen, attio_mod.Attio._request

    def blocked(*a, **k):
        raise RuntimeError("network blocked in test_magnet_reply")
    urllib.request.urlopen = blocked
    attio_mod.Attio._request = blocked
    saved = dict(ra.MAGNET_MODULES)
    try:
        for test in TESTS:
            try:
                test()
            except Exception as e:  # a crash is a failure, never a skip
                import traceback
                traceback.print_exc()
                check(f"{test.__name__} ran without crashing ({type(e).__name__}: {e})", False)
    finally:
        urllib.request.urlopen, attio_mod.Attio._request = real_urlopen, real_request
        ra.MAGNET_MODULES.clear()
        ra.MAGNET_MODULES.update(saved)
    if FAILURES:
        print(f"\n{len(FAILURES)} of {PASSED[0] + len(FAILURES)} magnet reply tests failed")
        return 1
    print(f"\nall {PASSED[0]} magnet reply tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
