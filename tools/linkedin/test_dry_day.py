"""
`python3 -m tools.linkedin.test_dry_day <date>` and
`python3 -m tools.linkedin.test_dry_day --ledger <date>` — WPU10b's two
acceptance passes over the whole-loop DRY day on LinkedIn
(`context/process/wp-specs.json` → WPU10b; the bands binding for 2026-09-24
are in its constraints and in `decisions.md` 2026-09-24). Both passes only
READ run reports; neither writes anything anywhere. Exit 0 when green, 1 on
the FIRST violation (printed with its evidence), per `tools/CLAUDE.md`.

PASS 1, `<date>` — the bands, over the day's OWN reports: every report
under `tools/*/runs/` dated `<date>` whose label or run id carries the run
label (default `linkedin-dry-day`, the `label` daily-loop.js was launched
with), the day's `sweep-completed` report, and the engine's daily roll-up
`tools/linkedin/runs/<date>-daily.json` (`tools.linkedin.daily`). In order:

  1. the chain is present: a planner plan report (stages `accounts` and
     `route`), a dispatch report, the daily roll-up;
  2. every stage of every own report balances, re-derived here
     (`arrived == passed + len(stopped)`), and no report claims otherwise;
  3. no real write: `applied` is false on every own report; the dispatch
     report pushed nothing and counted no invitation sent. The engine
     roll-up is judged by its `send` and `record` stages instead of its
     top-level `applied`, which `convex/report.ts` ORs over every non-alert
     run of the day, and the engine's own daily sweep (`convex/sweep.ts`)
     always writes `applied: true` for an internal database pass, not a
     network write. A roll-up whose `send` or `record` stage passed anything
     is the evidence of a real write;
  4. no FORBIDDEN reason anywhere in the own reports (api-error shapes,
     below);
  5. no UNEXPECTED reason in the chain reports (planner, dispatch, engine
     roll-up): every stop cites a code from `ALLOWED` below. The sweep,
     finder and research reports (step 0, the refill and the hooks) are
     held to 2-4 but not to this list; their own closed vocabularies are
     enforced when the report is written (`LedgerError`), and the sweep's
     holds (`sweep:not_sent`, `sweep:window_open`, ...) are its daily norm;
  6. accounts: the latest plan report took exactly the pinned cohort
     (`tools/planner/runs/2026-09-15-cohort.txt`), 25 arrived, 25 passed;
  7. orders: with P per LinkedIn lane from the plan doc's demand and the
     Campaigns tab's live LinkedIn rows (read through the planner's own
     reader, or `--live-lanes`), the orders that would be placed never
     exceed the sum of P over live lanes, and orders plus LinkedIn leads
     held `gate:hook_not_approved` (a correct dry outcome) equal it.

PASS 2, `--ledger <date>` — the second, independent pass: every JSON report
dated `<date>` anywhere under `tools/*/runs/` (the file name or a parent
directory starts with `<date>-`), own or not, re-derived stage by stage,
never trusting the report's own `balanced` flag; then the funnel table in
`context/process/loop-ledger.md`. The ledger contract this pass reads:

    ### <date> ... WPU10b ... (a heading carrying the date and "WPU10b"
                              or "dry day"; the last such heading wins)
    | Stage | Arrived | Passed | Stopped | ... |
    |---|---|---|---|---|
    | planner · accounts | 25 | 25 | 0 | ... |
    | dispatch · pre-flight | ... |

  The section names every own report path, a workflow run id (`wf_...`),
  and the reason-list result (a line saying "reason list" or "reason-list").
  A row label is `<tool> · <stage>`; tool `planner`, `dispatch`/`ingest`
  (the dispatch report) or `engine`/`linkedin` (the daily roll-up); the
  stage's first word is the report's stage name or an alias in
  `STAGE_ALIASES` ("pre-flight", "would push", "governed slots"). Every
  row that maps to a stage must match that stage's numbers; rows that map
  to none (derived counts such as "fake accepts") are listed, not checked.
  The five core rows in `CORE_ROWS` must be present.

`--selftest` runs the house-style self-test (`test_daily.py`'s shape: a
plain script, a check list, no pytest, no network) against synthetic
reports in a temp directory; the real `tools/*/runs/` is never touched.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_LABEL = "linkedin-dry-day"
COHORT_REL = "tools/planner/runs/2026-09-15-cohort.txt"
COHORT_SIZE = 25
LEDGER_REL = "context/process/loop-ledger.md"

# ─────────────────────────────────────────────────────────── the reason lists

# WPU10b's own ALLOWED list, verbatim (wp-specs.json, WPU10b scope).
ALLOWED_SPEC = frozenset({
    "govern:no_window_today", "fill:channel_busy", "fill:account_cap", "gate:hook_not_approved",
})
# The pre-existing email-side reasons the WP8 baseline already named
# (context/process/08-whole-loop-run.md, funnel table, "Top stop reasons").
WP8_BASELINE = frozenset({
    "demand:lane_dropped", "fill:slice_taken", "fill:no_email", "fill:catch_all_cap",
    "fill:not_verified", "route:sub_niche_excluded", "research:hook_pending",
    "dispatch:not_in_batch", "route:unrouted_segment", "preflight:hook",
})
# The day's own configuration, each with the fact that makes it expected.
DAY_CONFIG = {
    "demand:no_demand": "email lanes carry P = 0 on 2026-09-24 (Luka, ledger 17:24)",
    "demand:unknown_lane": "the planner sheet's Webinar row is not a planner lane",
    "fill:no_linkedin_url": "WPU10b: a pick with no LinkedIn URL is a routing stop, never an error",
    "fill:no_route": "a candidate whose lane has no budget or no live row today",
    "fill:no_slice": "a candidate with no slice for any lane with demand today",
    "fill:lane_mismatch": "a candidate whose slice lane has no demand today",
    "fill:no_lane_demand": "a candidate whose lane has no demand today",
    "fill:person_suppressed": "a suppressed person never fills",
    "route:no_live_row": "a pick whose level or persona matches no live row",
    "loop:cohort_done": "a cohort is one batch by definition (planner loop driver)",
}
# The 2026-10-05 planner (Share % allocator, contracts C3/C6 in
# context/process/15-process-upgrade-build.md): its fill stops by design.
# `route:segment_conflict` and `route:no_e_row` are no longer route stops
# (integration pass, 2026-10-05) and stay UNEXPECTED here.
PLANNER_2026_10 = {
    "fill:no_persona": "a banked person whose title maps to no target persona (C7)",
    "fill:held_planning": "people allotted to a Planning row's Share % stay banked (C6)",
    "fill:level_taken": "one person per level per account (Rules tab, C6)",
    "fill:no_row": "no Live/Planning row at the person's level and department (C6)",
    "fill:no_share": "every eligible row at the person's level has Share % 0 (C6)",
    "fill:over_daily_total": "the batch is trimmed to the channel's remaining daily total (C6)",
    "fill:contacted_recently": "contacted within 90 days with no reply (re-sweep rule)",
    "fill:lookup_failed": "an email lookup failed within 30 days (C6)",
}
# The engine's dry switch doing its job (convex/reasons.ts, select/send).
ENGINE_DRY = frozenset({
    "control:dry_run", "send:begin_refused", "select:not_due", "select:nothing_due",
})
ALLOWED = (ALLOWED_SPEC | WP8_BASELINE | frozenset(DAY_CONFIG) | frozenset(PLANNER_2026_10)
           | ENGINE_DRY)
# Allowed ONLY on the engine's background read and seat-health rows, never
# on an enrollment: the governor halting the poll's reads on a seat that is
# not live, BEFORE any Unipile call (the 09-19 constraint deviation's fix).
ENGINE_READ_GUARD = {
    "govern:seat_not_live": re.compile(r"\|poll_[a-z_]+$"),
    "sequence:seat_disconnected": re.compile(r"^seat_health:"),
}
FORBIDDEN_EXACT = frozenset({
    "send:api_429", "send:provider_429", "send:checkpoint", "send:rejected", "events:bad_signature",
})
# Any code carrying an api-error shape is forbidden, not an allowed variance.
FORBIDDEN_SHAPE = re.compile(
    r"(api_|provider_|http_|429|_5\d\d\b|timeout|unauthori[sz]ed|bad_signature|checkpoint"
    r"|rejected|error|failed|held_unknown)")

STAGE_ALIASES = {
    "planner": {"accounts": "accounts", "fill": "fill", "filled": "fill", "route": "route",
                "routed": "route", "demand": "demand", "research": "research"},
    "dispatch": {"batch": "dispatch", "dispatch": "dispatch", "queue": "dispatch",
                 "route": "route", "routed": "route", "pre-flight": "preflight",
                 "preflight": "preflight", "would": "push", "push": "push",
                 "ordered": "push", "orders": "push"},
    "engine": {"select": "select", "govern": "govern", "governed": "govern", "governor": "govern",
               "send": "send", "would-send": "send", "record": "record",
               "sequence": "sequence", "sweep": "sweep", "events": "events"},
}
TOOL_ALIASES = {"planner": "planner", "dispatch": "dispatch", "ingest": "dispatch",
                "engine": "engine", "linkedin": "engine"}
CORE_ROWS = (("planner", "accounts"), ("planner", "fill"), ("planner", "route"),
             ("dispatch", "preflight"), ("dispatch", "push"))


class Violation(Exception):
    """The first violation; its message is the evidence printed."""


@dataclass
class Report:
    rel: str      # repo-relative path
    data: dict

    @property
    def tool(self) -> str:
        return str(self.data.get("tool") or "")

    @property
    def label(self) -> str:
        return str(self.data.get("label") or "")

    @property
    def run_id(self) -> str:
        return str(self.data.get("run_id") or "")

    @property
    def body(self) -> dict:
        r = self.data.get("report")
        return r if isinstance(r, dict) else {}

    def stages(self) -> list[dict]:
        """`stages`, plus the engine roll-up's `report.otherStages`."""
        out = [s for s in self.data.get("stages") or [] if isinstance(s, dict)]
        if self.tool == "linkedin":
            out += [s for s in self.body.get("otherStages") or [] if isinstance(s, dict)]
        return out

    def stage(self, name: str) -> dict | None:
        return next((s for s in self.stages() if s.get("name") == name), None)

    def names(self) -> set[str]:
        return {s.get("name") for s in self.stages()}

    def order_key(self) -> tuple:
        return (str(self.data.get("ended") or self.data.get("started") or ""), self.rel)


# ─────────────────────────────────────────────────────────────── discovery

def _dated(rel_in_runs: str, date: str) -> bool:
    return any(part.startswith(f"{date}-") for part in rel_in_runs.split(os.sep))


def find_reports(root: str, date: str) -> tuple[list[Report], int]:
    """Every JSON under `tools/*/runs/` dated `date` that carries a `stages`
    list (a ledger report), and how many dated JSONs were not reports."""
    reports, others = [], 0
    tools_dir = os.path.join(root, "tools")
    for tool in sorted(os.listdir(tools_dir)) if os.path.isdir(tools_dir) else []:
        runs = os.path.join(tools_dir, tool, "runs")
        if not os.path.isdir(runs):
            continue
        for dirpath, _dirs, files in os.walk(runs):
            for fn in sorted(files):
                if not fn.endswith(".json"):
                    continue
                full = os.path.join(dirpath, fn)
                if not _dated(os.path.relpath(full, runs), date):
                    continue
                try:
                    with open(full) as f:
                        data = json.load(f)
                except (OSError, ValueError):
                    others += 1
                    continue
                if isinstance(data, dict) and isinstance(data.get("stages"), list):
                    reports.append(Report(os.path.relpath(full, root), data))
                else:
                    others += 1
    return reports, others


def daily_rel(date: str) -> str:
    return os.path.join("tools", "linkedin", "runs", f"{date}-daily.json")


def is_own(r: Report, date: str, label: str) -> bool:
    return (label in r.label or label in r.run_id or r.rel == daily_rel(date)
            or (r.tool == "ingest" and r.label.startswith("sweep-completed")))


def is_plan_report(r: Report) -> bool:
    return r.tool == "planner" and {"accounts", "route"} <= r.names()


def is_dispatch_report(r: Report) -> bool:
    n = r.names()
    return r.tool == "ingest" and ("push" in n or {"dispatch", "route"} <= n)


def is_chain(r: Report, date: str) -> bool:
    return (is_plan_report(r) or is_dispatch_report(r) or r.rel == daily_rel(date)
            or (r.tool == "planner" and {"batches", "lanes"} <= r.names()))


def latest(reports: list[Report]) -> Report | None:
    return max(reports, key=Report.order_key) if reports else None


# ───────────────────────────────────────────────────────────────── checks

def balance_problems(r: Report) -> list[str]:
    """Re-derived here, stage by stage — never the report's own flag."""
    problems = []
    for s in r.stages():
        name = s.get("name", "?")
        stopped = s.get("stopped")
        if not isinstance(stopped, list):
            problems.append(f"{r.rel}: stage '{name}' has no 'stopped' list")
            continue
        arrived, passed = s.get("arrived"), s.get("passed")
        if not isinstance(arrived, int) or not isinstance(passed, int):
            problems.append(f"{r.rel}: stage '{name}' arrived/passed not integers")
        elif arrived != passed + len(stopped):
            problems.append(f"{r.rel}: stage '{name}' arrived {arrived} != passed {passed} "
                            f"+ stopped {len(stopped)}")
    if not problems and r.data.get("balanced") is False:
        problems.append(f"{r.rel}: claims balanced=false while every stage re-derives balanced")
    if problems and r.data.get("balanced") is True:
        problems.append(f"{r.rel}: claims balanced=true (the report's own flag is wrong)")
    return problems


def classify(reason: str, stop_id: str) -> str:
    if reason in FORBIDDEN_EXACT or FORBIDDEN_SHAPE.search(reason.split(":", 1)[-1]):
        return "forbidden"
    guard = ENGINE_READ_GUARD.get(reason)
    if guard is not None:
        return "allowed" if guard.search(stop_id or "") else "unexpected"
    return "allowed" if reason in ALLOWED else "unexpected"


def _stops(r: Report):
    for s in r.stages():
        for x in s.get("stopped") or []:
            if isinstance(x, dict):
                yield s.get("name", "?"), str(x.get("reason", "")), str(x.get("id", ""))


def _load_json(path: str) -> dict | None:
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def plan_doc_for(root: str, plan: Report, date: str) -> dict | None:
    """`<date>-plan.json` beside the plan report, else the newest dated one."""
    here = os.path.join(root, os.path.dirname(plan.rel))
    candidates = [os.path.join(here, f"{date}-plan.json")]
    runs = os.path.join(root, "tools", "planner", "runs")
    found = []
    for dirpath, _d, files in os.walk(runs):
        for fn in files:
            if fn.endswith("-plan.json") and _dated(os.path.relpath(os.path.join(dirpath, fn), runs), date):
                found.append(os.path.join(dirpath, fn))
    candidates += sorted(found, key=lambda p: os.path.getmtime(p), reverse=True)
    for p in candidates:
        doc = _load_json(p)
        if doc and isinstance(doc.get("demand"), list):
            return doc
    return None


def read_cohort_ids(path: str) -> list[str]:
    from tools.planner.accounts import read_cohort
    return read_cohort(path)


def live_lanes_from_sheet() -> set[str]:
    """The Campaigns tab's live LinkedIn rows, through the planner's own
    reader (read-only `gsheets get`, as crm@naironai.com)."""
    from tools.planner import sheet
    rows = sheet.read_campaigns(sheet.GsheetsCLI(dry_run=True))
    return {r.approach for r in rows if r.channel == "LinkedIn" and r.live}


def _channel_of(entry: dict) -> str:
    from tools.planner.models import SHEET_CHANNEL_ROWS
    return entry.get("channel") or SHEET_CHANNEL_ROWS.get(entry.get("label") or "", "Email")


def _ok(msg: str) -> None:
    print(f"  ok  {msg}")


def band_pass(root: str, date: str, label: str, *, live_lanes=None) -> int:
    try:
        _band_pass(root, date, label, live_lanes)
    except Violation as v:
        print(f"FAIL test_dry_day {date}: {v}")
        return 1
    print(f"PASS test_dry_day {date}: every band and both reason lists hold")
    return 0


def _band_pass(root: str, date: str, label: str, live_lanes) -> None:
    reports, _others = find_reports(root, date)
    own = [r for r in reports if is_own(r, date, label)]
    print(f"test_dry_day {date} (label {label!r}): {len(own)} own report(s) of "
          f"{len(reports)} dated ledger report(s)")

    # 1. the chain is present
    plans = [r for r in own if is_plan_report(r)]
    dispatches = [r for r in own if is_dispatch_report(r)]
    daily = next((r for r in own if r.rel == daily_rel(date)), None)
    missing = [n for n, ok in (("a planner plan report", plans), ("a dispatch report", dispatches),
                               (daily_rel(date), daily)) if not ok]
    if missing:
        raise Violation("chain incomplete, missing " + ", ".join(missing)
                        + f" (own reports: {[r.rel for r in own] or 'none'})")
    plan, dispatch = latest(plans), latest(dispatches)
    _ok(f"chain present: plan {plan.rel}, dispatch {dispatch.rel}, roll-up {daily.rel}")

    # 2. every stage balanced
    for r in own:
        problems = balance_problems(r)
        if problems:
            raise Violation("unbalanced: " + "; ".join(problems))
    _ok(f"every stage of {len(own)} own report(s) balances (re-derived)")

    # 3. no real write
    for r in own:
        if r is daily:
            for name in ("send", "record"):
                st = r.stage(name) or {}
                if (st.get("passed") or 0) > 0:
                    raise Violation(f"{r.rel}: engine stage '{name}' passed {st.get('passed')} "
                                    f"(evidence of a real write)")
        elif r.data.get("applied") is not False:
            raise Violation(f"{r.rel}: applied={r.data.get('applied')!r} (a dry day never applies)")
    for r in dispatches:
        if (r.body.get("pushed") or 0) != 0 or (r.body.get("invitations_sent") or 0) != 0:
            raise Violation(f"{r.rel}: pushed={r.body.get('pushed')} invitations_sent="
                            f"{r.body.get('invitations_sent')} (dry pushes nothing)")
    _ok("no real write: applied false on every own report, dispatch pushed 0, "
        "engine send/record passed 0")

    # 4. forbidden reasons, anywhere in the own reports
    for r in own:
        for stage, reason, sid in _stops(r):
            if classify(reason, sid) == "forbidden":
                raise Violation(f"{r.rel}: FORBIDDEN stop {reason} at stage '{stage}' (id {sid})")
    _ok("no forbidden (api-error shaped) stop reason")

    # 5. unexpected reasons, in the chain reports
    seen: Counter = Counter()
    for r in own:
        if not is_chain(r, date):
            continue
        for stage, reason, sid in _stops(r):
            if classify(reason, sid) != "allowed":
                raise Violation(f"{r.rel}: UNEXPECTED stop {reason} at stage '{stage}' (id {sid}); "
                                f"not on this run's closed list")
            seen[reason] += 1
    _ok("every chain stop is on the closed list: "
        + (", ".join(f"{k} x{v}" for k, v in sorted(seen.items())) or "no stops"))

    # 6. accounts: the pinned cohort, 25 in, 25 through
    acc = plan.stage("accounts") or {}
    cohort_path = str(plan.body.get("cohort_path") or "")
    if not cohort_path.endswith(COHORT_REL):
        raise Violation(f"{plan.rel}: cohort_path {cohort_path!r} is not {COHORT_REL}")
    pinned = read_cohort_ids(os.path.join(root, COHORT_REL))
    if list(plan.body.get("cohort_ids") or []) != pinned:
        raise Violation(f"{plan.rel}: cohort_ids differ from {COHORT_REL}")
    if acc.get("arrived") != COHORT_SIZE or acc.get("passed") != COHORT_SIZE:
        raise Violation(f"{plan.rel}: accounts arrived {acc.get('arrived')} passed "
                        f"{acc.get('passed')}, band is {COHORT_SIZE}/{COHORT_SIZE}")
    _ok(f"accounts {COHORT_SIZE} arrived, {COHORT_SIZE} passed, from {COHORT_REL}")

    # 7. orders = sum of P over live LinkedIn lanes (hook-held counted as correct)
    doc = plan_doc_for(root, plan, date)
    if doc is None:
        raise Violation(f"no plan doc ({date}-plan.json with a demand list) beside {plan.rel}")
    li_p = {e.get("lane"): int(e.get("planned") or 0) for e in doc["demand"]
            if _channel_of(e) == "LinkedIn" and e.get("lane") and (e.get("planned") or 0) > 0}
    email_p = sum(int(e.get("planned") or 0) for e in doc["demand"] if _channel_of(e) != "LinkedIn")
    if live_lanes is None:
        try:
            live_lanes = live_lanes_from_sheet()
            source = "Campaigns tab"
        except Exception as e:  # noqa: BLE001 — named in the violation, never guessed
            raise Violation(f"cannot read the Campaigns tab ({str(e)[:120]}); "
                            f"pass --live-lanes") from None
    else:
        source = "--live-lanes"
    live = sorted(set(live_lanes))
    p_live = sum(p for lane, p in li_p.items() if lane in live_lanes)
    print(f"      LinkedIn P {li_p} (sum {sum(li_p.values())}); live rows ({source}): {live}; "
          f"band = {p_live}; email P {email_p}")
    body = dispatch.body
    total = body.get("enrollments_created")
    total = body.get("routed", 0) if total is None else total
    li_na = sum(int(e.get("pushed") or 0) for e in body.get("needs_activation") or []
                if isinstance(e, dict) and e.get("channel") == "LinkedIn")
    li_orders = total if email_p == 0 else li_na
    routing = _load_json(doc.get("routing_path") or "") or _load_json(
        os.path.join(root, os.path.dirname(plan.rel), f"{date}-routing.json")) or {}
    person_channel = routing.get("person_channel") if isinstance(routing.get("person_channel"), dict) else None
    pre = dispatch.stage("preflight") or {}
    held = [x for x in pre.get("stopped") or [] if x.get("reason") == "gate:hook_not_approved"]
    li_held = sum(1 for x in held if person_channel is None
                  or person_channel.get(x.get("id")) == "LinkedIn")
    print(f"      orders that would be placed {li_orders} "
          f"({'all would-orders, email P = 0' if email_p == 0 else 'needs_activation, LinkedIn'}); "
          f"LinkedIn held gate:hook_not_approved {li_held}; "
          f"picks not in queue {len(body.get('picks_not_in_queue') or [])}")
    if li_orders > p_live:
        raise Violation(f"orders {li_orders} exceed the sum of P over live LinkedIn lanes {p_live}")
    if li_orders + li_held != p_live:
        raise Violation(f"orders {li_orders} + hook-held {li_held} = {li_orders + li_held}, "
                        f"band is {p_live} (sum of P over live LinkedIn lanes {live})")
    _ok(f"orders {li_orders} + hook-held {li_held} = {p_live} = sum of P over live LinkedIn lanes")


# ─────────────────────────────────────────────────────────── the ledger pass

def ledger_pass(root: str, date: str, label: str) -> int:
    try:
        _ledger_pass(root, date, label)
    except Violation as v:
        print(f"FAIL test_dry_day --ledger {date}: {v}")
        return 1
    print(f"PASS test_dry_day --ledger {date}: every dated report balances; funnel table posted "
          f"and matching")
    return 0


def _section(text: str, date: str) -> str | None:
    lines = text.splitlines()
    starts = [i for i, ln in enumerate(lines)
              if ln.lstrip().startswith("#") and date in ln
              and re.search(r"wpu10b|dry day|dry-day", ln, re.I)]
    if not starts:
        return None
    i = starts[-1]
    level = len(lines[i].lstrip()) - len(lines[i].lstrip().lstrip("#"))
    end = len(lines)
    for j in range(i + 1, len(lines)):
        s = lines[j].lstrip()
        if s.startswith("#") and len(s) - len(s.lstrip("#")) <= level:
            end = j
            break
    return "\n".join(lines[i:end])


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def funnel_rows(section: str) -> list[dict]:
    """The first table whose header names Stage/Arrived/Passed/Stopped."""
    lines = section.splitlines()
    for i, ln in enumerate(lines):
        if not ln.strip().startswith("|"):
            continue
        head = [c.lower() for c in _cells(ln)]
        if not all(any(k in c for c in head) for k in ("stage", "arrived", "passed", "stopped")):
            continue
        col = {k: next(n for n, c in enumerate(head) if k in c)
               for k in ("stage", "arrived", "passed", "stopped")}
        rows = []
        for body in lines[i + 2:]:
            if not body.strip().startswith("|"):
                break
            cells = _cells(body)
            try:
                rows.append({"label": cells[col["stage"]].replace("**", ""),
                             **{k: int(re.sub(r"[^\d]", "", cells[col[k]]) or "x")
                                for k in ("arrived", "passed", "stopped")}})
            except (ValueError, IndexError):
                raise Violation(f"funnel row not numeric: {body.strip()}") from None
        return rows
    return []


def map_row(label: str) -> tuple[str, str] | None:
    parts = re.split(r"\s*[·•]\s*", label, maxsplit=1)
    if len(parts) != 2:
        return None
    tool = TOOL_ALIASES.get(parts[0].strip().lower())
    word = (re.findall(r"[a-z][a-z\-]*", parts[1].lower()) or [""])[0]
    stage = STAGE_ALIASES.get(tool or "", {}).get(word)
    return (tool, stage) if tool and stage else None


def _ledger_pass(root: str, date: str, label: str) -> None:
    reports, others = find_reports(root, date)
    if not reports:
        raise Violation(f"no ledger report dated {date} under tools/*/runs/")
    for r in reports:
        problems = [p for p in balance_problems(r) if "claims balanced=" not in p]
        if problems:
            raise Violation("unbalanced: " + "; ".join(problems))
    stages = sum(len(r.stages()) for r in reports)
    _ok(f"{len(reports)} dated report(s), {stages} stage(s), every one re-derived balanced "
        f"({others} dated non-report JSON skipped)")

    path = os.path.join(root, LEDGER_REL)
    try:
        with open(path) as f:
            text = f.read()
    except OSError:
        raise Violation(f"{LEDGER_REL} not readable") from None
    section = _section(text, date)
    if section is None:
        raise Violation(f"{LEDGER_REL}: no heading carrying {date} and 'WPU10b' or 'dry day' "
                        f"(the funnel entry)")
    rows = funnel_rows(section)
    if not rows:
        raise Violation(f"{LEDGER_REL}: the {date} entry has no Stage/Arrived/Passed/Stopped table")

    own = [r for r in reports if is_own(r, date, label)]
    source = {"planner": latest([r for r in own if is_plan_report(r)]),
              "dispatch": latest([r for r in own if is_dispatch_report(r)]),
              "engine": next((r for r in own if r.rel == daily_rel(date)), None)}
    checked, unmapped = set(), []
    for row in rows:
        key = map_row(row["label"])
        if key is None:
            unmapped.append(row["label"])
            continue
        rep = source.get(key[0])
        st = rep.stage(key[1]) if rep else None
        if st is None:
            raise Violation(f"funnel row '{row['label']}' names {key[0]}·{key[1]}, which no own "
                            f"report carries")
        want = (st.get("arrived"), st.get("passed"), len(st.get("stopped") or []))
        got = (row["arrived"], row["passed"], row["stopped"])
        if got != want:
            raise Violation(f"funnel row '{row['label']}' reads {got}, {rep.rel} stage "
                            f"'{key[1]}' is {want} (arrived, passed, stopped)")
        checked.add(key)
    missing = [f"{t} · {s}" for t, s in CORE_ROWS if (t, s) not in checked]
    if missing:
        raise Violation(f"funnel table lacks core row(s): {', '.join(missing)}")
    _ok(f"funnel table: {len(checked)} row(s) match their reports"
        + (f"; not checked (no stage): {unmapped}" if unmapped else ""))

    absent = [r.rel for r in own if r.rel not in section]
    if absent:
        raise Violation(f"the {date} entry does not name these own report path(s): {absent}")
    if not re.search(r"\bwf_[0-9a-z\-]+", section):
        raise Violation(f"the {date} entry names no workflow run id (wf_...)")
    if not re.search(r"reason[ -]list", section, re.I):
        raise Violation(f"the {date} entry does not state the reason-list check's result")
    _ok(f"entry names {len(own)} own report path(s), a workflow run id and the reason-list result")


# ───────────────────────────────────────────────────────────── self-test

SELF_DATE = "2026-09-24"
SELF_LABEL = "loop-linkedin-dry-day-b1"


def _stage(name: str, arrived: int, stops: list[tuple[str, str]], **extra) -> dict:
    return {"name": name, "arrived": arrived, "passed": arrived - len(stops),
            "stopped": [{"id": i, "reason": r, "detail": ""} for i, r in stops],
            "flags": [], "seconds": 0.0, **extra}


def _fixture(root: str) -> dict:
    """A green dry day: 25 accounts, podcast/mentorship/content live with P 2
    each (sales P 2, row not live), 4 content-and-podcast orders, 2
    mentorship leads held gate:hook_not_approved."""
    cohort = [f"acct-{i:02d}" for i in range(COHORT_SIZE)]
    os.makedirs(os.path.join(root, os.path.dirname(COHORT_REL)), exist_ok=True)
    with open(os.path.join(root, COHORT_REL), "w") as f:
        f.write("".join(f"{c}\tdomain{i}.com\tName {i}\n" for i, c in enumerate(cohort)))
    for d in ("planner", "ingest", "linkedin", "finder"):
        os.makedirs(os.path.join(root, "tools", d, "runs"), exist_ok=True)
    os.makedirs(os.path.join(root, os.path.dirname(LEDGER_REL)), exist_ok=True)
    d = SELF_DATE
    li = [f"p{i}" for i in range(8)]
    plan = {"tool": "planner", "run_id": f"{d}-{SELF_LABEL}", "label": SELF_LABEL,
            "started": f"{d}T10:00:00Z", "ended": f"{d}T10:05:00Z", "applied": False,
            "balanced": True, "unbalanced": [],
            "stages": [_stage("demand", 10, [("lane:Podcast", "demand:no_demand"),
                                             ("lane:Partnerships", "demand:lane_dropped"),
                                             ("lane:Webinar", "demand:unknown_lane")]),
                       _stage("accounts", 25, []),
                       _stage("fill", 40, [(f"c{i}", "fill:no_route") for i in range(32)]),
                       _stage("route", 8, [("p6", "route:no_live_row"), ("p7", "route:no_live_row")]),
                       _stage("research", 2, [("p2", "research:hook_pending"),
                                              ("p3", "research:hook_pending")])],
            "report": {"cohort_path": COHORT_REL, "cohort_ids": cohort}}
    demand = [{"lane": "podcast", "label": "Podcast LinkedIn", "planned": 2},
              {"lane": "mentorship", "label": "Mentorship LinkedIn", "planned": 2},
              {"lane": "sales", "label": "Sales LinkedIn", "planned": 2},
              {"lane": "content", "label": "Content LinkedIn", "planned": 2},
              {"lane": None, "label": "Podcast", "planned": 0, "stop": "demand:no_demand"}]
    routing = {"people": li[:6], "channels": {}, "person_channel": {p: "LinkedIn" for p in li}}
    dispatch = {"tool": "ingest", "run_id": f"{d}-{SELF_LABEL}-2", "label": SELF_LABEL,
                "started": f"{d}T10:06:00Z", "ended": f"{d}T10:07:00Z", "applied": False,
                "balanced": True, "unbalanced": [],
                "stages": [_stage("dispatch", 50, [(f"q{i}", "dispatch:not_in_batch") for i in range(44)]),
                           _stage("route", 6, []),
                           _stage("preflight", 6, [("p2", "gate:hook_not_approved"),
                                                   ("p3", "gate:hook_not_approved")]),
                           _stage("push", 4, [])],
                "report": {"routed": 4, "pushed": 0, "enrollments_created": 4, "invitations_sent": 0,
                           "picks_not_in_queue": [],
                           "needs_activation": [{"campaign_id": "li-podcast", "pushed": 2,
                                                 "channel": "LinkedIn"},
                                                {"campaign_id": "li-content", "pushed": 2,
                                                 "channel": "LinkedIn"}]}}
    daily = {"tool": "linkedin", "run_id": f"{d}-daily", "label": "daily", "applied": True,
             "balanced": True, "unbalanced": [],
             "stages": [_stage("select", 0, []),
                        _stage("govern", 3, [("seat-x|poll_invites", "govern:seat_not_live"),
                                             ("seat-x|poll_messages", "govern:seat_not_live"),
                                             ("seat-x|poll_relations", "govern:seat_not_live")]),
                        _stage("send", 0, []), _stage("record", 0, [])],
             "report": {"otherStages": [_stage("sequence", 1, [("seat_health:k1",
                                                                "sequence:seat_disconnected")])]}}
    finder = {"tool": "finder", "run_id": f"{d}-{SELF_LABEL}-acme-com", "label": f"{SELF_LABEL}-acme-com",
              "applied": False, "balanced": True, "stages": [_stage("rank", 3, [("x", "rank:below_cut")])]}
    files = {
        f"tools/planner/runs/{d}-{SELF_LABEL}.json": plan,
        f"tools/planner/runs/{d}-plan.json": {"date": d, "demand": demand, "picks": [],
                                              "routing_path": ""},
        f"tools/planner/runs/{d}-routing.json": routing,
        f"tools/ingest/runs/{d}-{SELF_LABEL}-2.json": dispatch,
        f"tools/linkedin/runs/{d}-daily.json": daily,
        f"tools/finder/runs/{d}-{SELF_LABEL}-acme-com.json": finder,
    }
    for rel, data in files.items():
        _write(root, rel, data)
    own = [f"tools/planner/runs/{d}-{SELF_LABEL}.json", f"tools/ingest/runs/{d}-{SELF_LABEL}-2.json",
           f"tools/linkedin/runs/{d}-daily.json", f"tools/finder/runs/{d}-{SELF_LABEL}-acme-com.json"]
    ledger = (f"# Loop ledger\n\n### {d} 19:00 · WPU10b whole-loop dry day\n\n"
              "| Stage | Arrived | Passed | Stopped | Top stop reasons |\n|---|---|---|---|---|\n"
              "| planner · accounts | 25 | 25 | 0 | — |\n"
              "| planner · fill (bench → picked) | 40 | 8 | 32 | fill:no_route |\n"
              "| planner · route | 8 | 6 | 2 | route:no_live_row |\n"
              "| dispatch · pre-flight | 6 | 4 | 2 | gate:hook_not_approved |\n"
              "| dispatch · would push (dry) | 4 | 4 | 0 | — |\n"
              "| engine · governed slots | 3 | 0 | 3 | govern:seat_not_live (poll reads) |\n"
              "| engine · fake accepts | 1 | 1 | 0 | — |\n\n"
              "Workflow wf_0123abcd-456; reason list: PASS. Reports: " + ", ".join(own) + "\n")
    with open(os.path.join(root, LEDGER_REL), "w") as f:
        f.write(ledger)
    return files


def _write(root: str, rel: str, data) -> None:
    with open(os.path.join(root, rel), "w") as f:
        json.dump(data, f)


def _mutate(root: str, rel: str, fn) -> None:
    with open(os.path.join(root, rel)) as f:
        data = json.load(f)
    fn(data)
    _write(root, rel, data)


LIVE = {"podcast", "mentorship", "content"}
P_REL = f"tools/planner/runs/{SELF_DATE}-{SELF_LABEL}.json"
D_REL = f"tools/ingest/runs/{SELF_DATE}-{SELF_LABEL}-2.json"
Y_REL = f"tools/linkedin/runs/{SELF_DATE}-daily.json"


def _run(mutation=None, *, ledger=False, ledger_text=None) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as root:
        _fixture(root)
        if mutation:
            mutation(root)
        if ledger_text is not None:
            with open(os.path.join(root, LEDGER_REL), "w") as f:
                f.write(ledger_text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = (ledger_pass(root, SELF_DATE, "linkedin-dry-day") if ledger
                  else band_pass(root, SELF_DATE, "linkedin-dry-day", live_lanes=LIVE))
        return rc, out.getvalue()


def _push_stop(reason: str, sid: str = "enr-1"):
    """Adds one stop to the roll-up's govern stage, kept balanced."""
    def fn(root):
        def m(d):
            g = d["stages"][1]
            g["arrived"] += 1
            g["stopped"].append({"id": sid, "reason": reason, "detail": ""})
        _mutate(root, Y_REL, m)
    return fn


def selftest() -> int:
    failures: list[str] = []
    cases = [
        ("green day passes", None, False, 0, "PASS"),
        ("unbalanced stage fails", lambda r: _mutate(r, D_REL, lambda d: d["stages"][3].update(passed=3)),
         False, 1, "unbalanced"),
        ("applied=true on dispatch fails", lambda r: _mutate(r, D_REL, lambda d: d.update(applied=True)),
         False, 1, "applied=True"),
        ("engine send passed fails", lambda r: _mutate(r, Y_REL, lambda d: d["stages"][2].update(
            arrived=1, passed=1)), False, 1, "real write"),
        ("forbidden send:api_429 fails", _push_stop("send:api_429"), False, 1, "FORBIDDEN"),
        ("unexpected route:no_campaign_id fails", lambda r: _mutate(r, P_REL, lambda d: d["stages"][3][
            "stopped"].__setitem__(0, {"id": "p6", "reason": "route:no_campaign_id"})), False, 1, "UNEXPECTED"),
        ("allocator fill:held_planning passes", lambda r: _mutate(r, P_REL, lambda d: d["stages"][2][
            "stopped"].__setitem__(0, {"id": "c0", "reason": "fill:held_planning"})), False, 0, "PASS"),
        ("retired route:segment_conflict fails", lambda r: _mutate(r, P_REL, lambda d: d["stages"][3][
            "stopped"].__setitem__(0, {"id": "p6", "reason": "route:segment_conflict"})), False, 1,
         "UNEXPECTED"),
        ("seat_not_live on an enrollment fails", _push_stop("govern:seat_not_live", "enr-9"),
         False, 1, "UNEXPECTED"),
        ("accounts 24 fails", lambda r: _mutate(r, P_REL, lambda d: d["stages"][1].update(
            arrived=24, passed=24)), False, 1, "accounts arrived 24"),
        ("orders over the band fails", lambda r: _mutate(r, D_REL, lambda d: d["report"].update(
            enrollments_created=7)), False, 1, "exceed"),
        ("orders short of the band fails", lambda r: _mutate(r, D_REL, lambda d: d["report"].update(
            enrollments_created=3)), False, 1, "band is 6"),
        ("ledger pass green", None, True, 0, "PASS"),
        ("ledger: unbalanced non-own report fails", lambda r: _write(
            r, f"tools/finder/runs/{SELF_DATE}-other.json",
            {"tool": "finder", "stages": [{"name": "x", "arrived": 2, "passed": 0, "stopped": []}]}),
         True, 1, "unbalanced"),
    ]
    for name, mutation, ledger, want_rc, want_text in cases:
        rc, out = _run(mutation, ledger=ledger)
        if rc != want_rc or want_text not in out:
            failures.append(f"{name}: rc {rc} (want {want_rc}), {want_text!r} not in output:\n{out}")
    ledger_cases = [
        ("ledger: number mismatch fails", lambda t: t.replace("| planner · route | 8 | 6 | 2",
                                                              "| planner · route | 8 | 7 | 1"), "reads"),
        ("ledger: missing core row fails", lambda t: t.replace("| dispatch · pre-flight | 6 | 4 | 2 "
                                                               "| gate:hook_not_approved |\n", ""),
         "core row"),
        ("ledger: missing report path fails", lambda t: t.replace(D_REL, "elsewhere.json"), "does not name"),
        ("ledger: no workflow id fails", lambda t: t.replace("wf_0123abcd-456", "run"), "workflow run id"),
        ("ledger: no entry fails", lambda t: t.replace("WPU10b whole-loop dry day", "other"), "no heading"),
    ]
    for name, edit, want_text in ledger_cases:
        with tempfile.TemporaryDirectory() as root:
            _fixture(root)
            with open(os.path.join(root, LEDGER_REL)) as f:
                base = f.read()
        rc, out = _run(ledger=True, ledger_text=edit(base))
        if rc != 1 or want_text not in out:
            failures.append(f"{name}: rc {rc} (want 1), {want_text!r} not in output:\n{out}")
    total = len(cases) + len(ledger_cases)
    if failures:
        print(f"FAIL: {len(failures)} of {total} check(s) failed in test_dry_day --selftest",
              file=sys.stderr)
        for f_ in failures:
            print(f"  - {f_}", file=sys.stderr)
        return 1
    print(f"PASS: {total} check(s) OK (tools/linkedin/test_dry_day.py --selftest)")
    return 0


# ────────────────────────────────────────────────────────────────── CLI

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m tools.linkedin.test_dry_day",
                                description="WPU10b dry-day acceptance: the bands (DATE) or the "
                                            "ledger pass (--ledger DATE).")
    p.add_argument("date", nargs="?", help="YYYY-MM-DD: the band pass")
    p.add_argument("--ledger", metavar="DATE", help="YYYY-MM-DD: the second, independent pass")
    p.add_argument("--label", default=DEFAULT_LABEL, help="the run label daily-loop.js used")
    p.add_argument("--live-lanes", dest="live_lanes", default=None,
                   help="comma list of live LinkedIn lanes (default: read the Campaigns tab)")
    p.add_argument("--root", default=REPO_ROOT, help=argparse.SUPPRESS)
    p.add_argument("--selftest", action="store_true", help="offline self-test, no network")
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.ledger:
        return ledger_pass(args.root, args.ledger, args.label)
    if not args.date:
        p.error("give DATE, --ledger DATE or --selftest")
    live = ({t.strip() for t in args.live_lanes.split(",") if t.strip()}
            if args.live_lanes is not None else None)
    return band_pass(args.root, args.date, args.label, live_lanes=live)


if __name__ == "__main__":
    sys.exit(main())
