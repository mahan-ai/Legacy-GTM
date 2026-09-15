"""
Instantly setup — bring the ten PM-lane campaigns to a known-good sending
configuration and assign one shared mailbox pool, without ever changing a
campaign's status.

Three stages, each a ledger (`context/process/e2e-tests.md` §4):

    pool       every sender account -> the shared pool (or an exclusion reason)
    discover   every workspace campaign -> the ten PM campaigns, cross-checked
               two ways (a hardcoded id dict and a name-prefix rule) so the two
               sources can never quietly disagree
    configure  the ten -> known-good, or stopped with a reason; "already
               conforms" is a pass with changed: [], never a stop. `--apply`
               refetches after every PATCH and verifies the WHOLE patch
               against it (`_verify_patch`) — a field Instantly 2xx'd but
               silently never applied stops the campaign rather than
               passing on the strength of the HTTP status alone

**PM_CAMPAIGNS is the authority** for *which* ten campaigns this script acts
on — the id is what every PATCH targets. The prefix rule
(`PM_PREFIXES`) is a cross-check only: it audits the whole workspace for a
campaign that looks like a PM lane but isn't in the dict (a new one, or a
renamed one), and reports the disagreement (`setup:tab_drift`) rather than
silently preferring either source.

**The never-activate invariant lives in `InstantlyProvider.update_campaign`**
(`dispatch.py`), not here — this script never builds a patch containing
`status`, `name`, or `id`, and the client would refuse it anyway.

    python3 -m tools.ingest.instantly_setup             # dry run (default)
    python3 -m tools.ingest.instantly_setup --apply      # the only thing that writes
    python3 -m tools.ingest.instantly_setup --selftest   # fixtures only, no network
    python3 -m tools.ingest.instantly_setup --apply --label retry-2  # own run report, no clobber

Run report: `runs/<today>-<label>[-apply].json` (`--label`, default
"instantly-setup"). Re-running the same day with the same label overwrites
that file — pass a distinct `--label` to keep an earlier run's record.
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from .dispatch import REQUIRED_BCC
from .instantly import InstantlyProvider
from .preflight import STATUS_NAME

try:
    from .ledger import Ledger  # type: ignore
except ImportError:
    class _Stage:
        """Fallback stand-in for the real `ledger.Stage`: same four methods
        (arrive, pass_on, stop, balance), rows are plain id strings."""

        def __init__(self, name: str, allowed: frozenset | None) -> None:
            self.name = name
            self.allowed = allowed
            self._arrived: dict[str, None] = {}
            self._passed: dict[str, None] = {}
            self._stopped: list[dict] = []
            self._stopped_ids: dict[str, None] = {}

        def arrive(self, rows) -> None:
            items = (rows,) if isinstance(rows, str) else rows
            for rid in items:
                self._arrived[rid] = None

        def pass_on(self, row) -> None:
            self._passed[row] = None

        def stop(self, row, reason: str, detail: str = "") -> None:
            if not reason or (self.allowed is not None and reason not in self.allowed):
                raise ValueError(f"{self.name}: '{reason}' is not in the closed reason list")
            self._stopped.append({"id": row, "reason": reason, "detail": detail})
            self._stopped_ids[row] = None

        def balance(self) -> None:
            if len(self._arrived) != len(self._passed) + len(self._stopped_ids):
                raise ValueError(f"{self.name}: arrived != passed + stopped")

        def to_dict(self) -> dict:
            return {"name": self.name, "arrived": len(self._arrived),
                    "passed": len(self._passed), "stopped": self._stopped}

    class Ledger:
        """Local fallback — WP1 owns the real `ledger.py` and may not exist
        yet in this wave. Mirrors its shape (`Ledger(tool, vocabulary).stage
        (name)` returns a `Stage` with the four methods from
        `context/process/e2e-tests.md` §4) so call sites never have to know
        which one loaded."""

        def __init__(self, tool: str, vocabulary: dict[str, frozenset] | None = None,
                    flag_vocabulary: dict[str, frozenset] | None = None) -> None:
            self.tool = tool
            self._vocabulary = vocabulary
            self._stages: dict[str, _Stage] = {}

        def stage(self, name: str, input: str | None = None) -> _Stage:
            if name not in self._stages:
                allowed = self._vocabulary.get(name) if self._vocabulary is not None else None
                self._stages[name] = _Stage(name, allowed)
            return self._stages[name]

        def balanced(self) -> bool:
            try:
                for s in self._stages.values():
                    s.balance()
                return True
            except ValueError:
                return False

        def to_dict(self) -> list[dict]:
            return [s.to_dict() for s in self._stages.values()]


# The closed reason vocabulary for this tool's three stages, kept local to
# instantly_setup.py (reasons.py is tools/ingest's ingest/dispatch station
# vocabulary — a different tool's stages, out of this unit's scope).
VOCABULARY: dict[str, frozenset] = {
    "pool": frozenset({
        "pool:connection_error", "pool:paused", "pool:warmup_incomplete",
        "pool:setup_pending", "pool:no_sender_name",
    }),
    "discover": frozenset({"setup:not_pm_lane", "setup:tab_drift"}),
    "configure": frozenset({
        "setup:not_found", "setup:patch_failed", "setup:no_active_senders",
        # One reason covering a readback verification failure on ANY patched
        # field, not just `sequences` — a PATCH can 2xx and still silently
        # not take (see `06-instantly-dispatch.md`'s bcc_list precedent).
        "setup:patch_not_applied",
    }),
}


# ─────────────────────────────────────────────────────────────────── targets

# VERIFIED live 2026-09-14. The authority for *which* campaigns this script
# touches — the prefix rule below only audits it, never overrides it.
PM_CAMPAIGNS: dict[str, str] = {
    "f82b0b6c-949b-41e0-ae1f-52d7dcf40da8": "Ops/l3/ops-leader/11-250/owner-reporting",
    "e291b272-b702-4d7d-aea0-65c7402bd079": "Ops/l3/ops-leader/11-250/triage-escalation",
    "63578018-9440-4990-8a2b-2dc9c0257c34": "Leasing/l2/manager/11-250/dom-owner-report",
    "605e5bfd-260c-4c71-89c2-f1be08fb03a7": "Leasing/l2/manager/11-250/speed-to-lead",
    "214f94eb-f26a-4e87-a3a1-e99ab68e5af2": "Leasing/l2/manager/11-250/applicant-screening",
    "c40f9808-dc8e-4353-9221-34dc782d2908": "Maintenance/l2/supervisor/11-250/omnichannel-triage",
    "430b8fd6-a128-448b-b911-d4b03cb2dfb4": "Maintenance/l2/supervisor/11-250/vendor-follow-up",
    "1eb321b2-6b74-4762-93ff-4e6ee4331b74": "Maintenance/l2/supervisor/11-250/invoice-intake",
    "67ddb0cb-0c08-4829-a05d-6a653f47fe83": "PM/2026-09/podcast-invite",
    "98fdb0d1-7236-499d-9efd-561041d30ee0": "PM/2026-09/advisor-invite",
}

# Cross-check rule, run over `provider.campaigns_raw()` (this module is
# Instantly-only and works on the raw dicts), never the authority for
# which ids get configured. The first four are the pre-tab spellings the ten
# original campaigns wore; the last four are the tab convention every
# campaign carries since the 2026-09-15 reconcile.
PM_PREFIXES = ("Ops/", "Leasing/", "Maintenance/", "PM/",
               "sales/", "podcast/", "mentorship/", "content/")


def pm_campaigns() -> dict[str, str]:
    """`{id: name}` of every campaign this script owns. Since 2026-09-15 the
    Campaigns tab is the authority (35 rows = 35 campaigns, ids in column
    B); the hardcoded PM_CAMPAIGNS dict is the offline fallback, kept so
    `--selftest` and a sheet outage never leave this script with nothing to
    act on. Which source answered is printed, so a run report never hides a
    fallback."""
    try:
        from .campaign_reconcile import read_tab, tab_rows, tab_campaign_ids  # noqa: PLC0415
        rows, _blank = tab_rows(read_tab())
        ids = tab_campaign_ids(rows)
    except Exception as e:  # sheet unreachable, helper missing, parse error
        print(f"pm_campaigns: Campaigns tab unavailable ({type(e).__name__}); "
              f"falling back to the hardcoded {len(PM_CAMPAIGNS)}", file=sys.stderr)
        return dict(PM_CAMPAIGNS)
    if not ids:
        print("pm_campaigns: Campaigns tab carried no ids; falling back to the hardcoded dict",
              file=sys.stderr)
        return dict(PM_CAMPAIGNS)
    print(f"pm_campaigns: {len(ids)} campaigns from the Campaigns tab")
    return ids

DESIRED_SCALARS = {
    "text_only": True,
    "insert_unsubscribe_header": True,
    "link_tracking": False,
    "open_tracking": False,
}


# ────────────────────────────────────────────────────────────────────── pool

def active_pool(accounts: list[dict]) -> tuple[list[str], list[dict]]:
    """The shared sending pool: every account IN the pool, and every one
    excluded with a closed reason, checked in this order (a box that is
    both connection-broken and nameless is `pool:connection_error`, not
    `pool:no_sender_name` — the first true reason wins, always)."""
    emails: list[str] = []
    exclusions: list[dict] = []
    for acct in accounts:
        email = (acct.get("email") or "").strip().lower()
        status = acct.get("status")
        reason = None
        if status is not None and status < 0:
            reason = "pool:connection_error"
        elif status == 2:
            reason = "pool:paused"
        elif acct.get("warmup_status") != 1:
            reason = "pool:warmup_incomplete"
        elif acct.get("setup_pending") is True:
            reason = "pool:setup_pending"
        elif not (acct.get("first_name") and acct.get("last_name")):
            reason = "pool:no_sender_name"
        if reason:
            exclusions.append({"email": email, "reason": reason})
        else:
            emails.append(email)
    return sorted(set(emails)), exclusions


def pool_stage(stage, accounts: list[dict]) -> tuple[list[str], list[dict]]:
    """Runs the `pool` ledger stage over every sender account. Rows are the
    account emails themselves — the ledger's `row_id` only understands bare
    strings or Attio-shaped records, and an Instantly account is neither;
    the full account dict lives in `exclusions`/the report, not in the
    ledger's own bookkeeping."""
    ids = [(a.get("email") or "").strip().lower() for a in accounts]
    stage.arrive(ids)
    emails, exclusions = active_pool(accounts)
    reason_by_email = {e["email"]: e["reason"] for e in exclusions}
    for email in ids:
        reason = reason_by_email.get(email)
        stage.stop(email, reason) if reason else stage.pass_on(email)
    return emails, exclusions


# ─────────────────────────────────────────────────────────────────── delays

def target_delays(n: int) -> list[int]:
    """The last step is always 0 (send now); every earlier step waits days
    AFTER it fires — this is `preflight.delays_ok`'s rule, inverted into a
    target instead of a validator. n==1 -> [0]; n==2 -> [3, 0];
    n==3 -> [3, 5, 0]; n>3 repeats 5 in the middle."""
    if n <= 0:
        return []
    if n == 1:
        return [0]
    return [3] + [5] * (n - 2) + [0]


def _replace_delays(sequences: list[dict], target: list[int]) -> list[dict]:
    """Read-modify-write of the whole `sequences` object: deep-copy it, set
    only the integer at `steps[i]['delay']` in `sequences[0]`. Every other
    key — variants, v_disabled, subject, body, type, delay_unit, and any
    later sequence entries — must survive byte-identical."""
    new_sequences = copy.deepcopy(sequences)
    steps = new_sequences[0].get("steps") or []
    for step, delay in zip(steps, target):
        step["delay"] = delay
    return new_sequences


def _sequences_match_except_delay(before, after) -> bool:
    """True when `after` is identical to `before` apart from the integer at
    `['steps'][i]['delay']` in `sequences[0]`. Used by `_verify_patch` — a
    PATCH that moved anything else in `sequences` (a subject, a variant, a
    later step) fails verification just like any other unapplied field."""
    def strip(seqs):
        s = copy.deepcopy(seqs) or []
        if s:
            for step in s[0].get("steps") or []:
                step.pop("delay", None)
        return s
    return strip(before) == strip(after)


def _verify_patch(patch: dict, before: dict, after: dict | None) -> list[str]:
    """Which keys in `patch` did NOT actually take, per a fresh refetch —
    covers the WHOLE patch (email_list, bcc_list, campaign_schedule, the
    tracking/format scalars, sequences), not just `sequences`. Instantly
    accepting a PATCH with 2xx is not proof any given field moved: the
    campaign object's own `bcc` key is the standing precedent for a write
    that 200s and is silently never applied.

    `after is None` (the refetch itself failed) means nothing could be
    verified, so every patched field is reported unverified rather than
    assumed to have landed."""
    if after is None:
        return list(patch)
    unverified: list[str] = []
    for field, desired in patch.items():
        if field == "sequences":
            after_seq = after.get("sequences")
            after_delays = [int(s.get("delay") or 0)
                            for s in (after_seq or [{}])[0].get("steps") or []]
            target_delays = [int(s.get("delay") or 0)
                              for s in (desired or [{}])[0].get("steps") or []]
            if (not _sequences_match_except_delay(before.get("sequences"), after_seq)
                    or after_delays != target_delays):
                unverified.append(field)
        elif field in ("email_list", "bcc_list"):
            want = sorted({(e or "").strip().lower() for e in (desired or [])})
            got = sorted({(e or "").strip().lower() for e in (after.get(field) or [])})
            if want != got:
                unverified.append(field)
        elif after.get(field) != desired:
            unverified.append(field)
    return unverified


# ────────────────────────────────────────────────────────────────── schedule

def _desired_schedule(existing: dict | None) -> dict:
    schedules = (existing or {}).get("schedules") or [{}]
    name = schedules[0].get("name") or "New schedule"
    return {
        "schedules": [{
            "name": name,
            "timing": {"from": "09:00", "to": "18:00"},
            "days": {str(d): True for d in range(7)},
            "timezone": "America/Detroit",
        }]
    }


# ───────────────────────────────────────────────────────────────────── diff

def build_patch(campaign: dict, pool_emails: list[str]) -> tuple[dict, list[dict]]:
    """The desired-state diff for one campaign. `patch` is exactly the PATCH
    body (empty means already conforming — 'no change needed' is a pass,
    never a stop); `changed` is the same diff in report shape,
    `{field, before, after}`. Never includes status, name, or id."""
    patch: dict = {}
    changed: list[dict] = []

    current_emails = sorted({(e or "").strip().lower()
                             for e in (campaign.get("email_list") or [])})
    if current_emails != list(pool_emails):
        patch["email_list"] = list(pool_emails)
        changed.append({"field": "email_list",
                        "before": campaign.get("email_list") or [], "after": list(pool_emails)})

    bcc = list(campaign.get("bcc_list") or [])
    if REQUIRED_BCC not in bcc:
        new_bcc = bcc + [REQUIRED_BCC]
        patch["bcc_list"] = new_bcc
        changed.append({"field": "bcc_list", "before": bcc, "after": new_bcc})

    desired_schedule = _desired_schedule(campaign.get("campaign_schedule"))
    if campaign.get("campaign_schedule") != desired_schedule:
        patch["campaign_schedule"] = desired_schedule
        changed.append({"field": "campaign_schedule",
                        "before": campaign.get("campaign_schedule"), "after": desired_schedule})

    for field, desired in DESIRED_SCALARS.items():
        if campaign.get(field) != desired:
            patch[field] = desired
            changed.append({"field": field, "before": campaign.get(field), "after": desired})

    seq_before = campaign.get("sequences")
    step_list = (seq_before or [{}])[0].get("steps") or []
    current_delays = [int(s.get("delay") or 0) for s in step_list]
    target = target_delays(len(step_list))
    if step_list and current_delays != target:
        patch["sequences"] = _replace_delays(seq_before, target)
        changed.append({"field": "sequences", "before": current_delays, "after": target})

    return patch, changed


# ────────────────────────────────────────────────────────────────── discover

def discover(stage, all_campaigns: list[dict], pm_campaigns: dict[str, str]) -> None:
    """Every workspace campaign, cross-checked two ways: is this id in
    PM_CAMPAIGNS, and does this name start with a PM prefix. Agreement on
    both -> one of the ten. Agreement on neither -> not a PM lane campaign.
    Disagreement either way -> `setup:tab_drift`, reported, never resolved
    by silently preferring one source over the other."""
    live = [c for c in all_campaigns if c.get("id")]
    stage.arrive([c["id"] for c in live])
    for c in live:
        cid = c["id"]
        in_dict = cid in pm_campaigns
        prefixed = (c.get("name") or "").startswith(PM_PREFIXES)
        if in_dict and prefixed:
            stage.pass_on(cid)
        elif in_dict or prefixed:
            stage.stop(cid, "setup:tab_drift")
        else:
            stage.stop(cid, "setup:not_pm_lane")


# ───────────────────────────────────────────────────────────────── configure

def configure(provider: InstantlyProvider, pm_campaigns: dict[str, str], by_id: dict[str, dict],
              pool_emails: list[str], stage, *, apply: bool,
              instantly: InstantlyProvider | None = None) -> dict[str, dict]:
    """The ten -> known-good, or stopped with a reason. HARD GUARD: an empty
    pool stops every campaign with `setup:no_active_senders` and issues zero
    PATCHes — never blanks a campaign's email_list.

    `instantly=` is a deprecated alias for `provider=`, kept for one wave
    (WP10 §2.9) so a caller that hasn't moved to the new keyword yet still
    works."""
    provider = provider if provider is not None else instantly
    stage.arrive(list(pm_campaigns))
    report: dict[str, dict] = {}

    if not pool_emails:
        for cid, name in pm_campaigns.items():
            stage.stop(cid, "setup:no_active_senders")
            report[cid] = {"name": name, "status_name": None, "changed": []}
        return report

    for cid, name in pm_campaigns.items():
        campaign = by_id.get(cid)
        if campaign is None:
            stage.stop(cid, "setup:not_found")
            report[cid] = {"name": name, "status_name": None, "changed": []}
            continue

        status_name = STATUS_NAME.get(campaign.get("status"))
        display_name = campaign.get("name") or name
        patch, changed = build_patch(campaign, pool_emails)

        if not patch:
            stage.pass_on(cid)
            report[cid] = {"name": display_name, "status_name": status_name, "changed": []}
            continue

        try:
            provider.update_campaign(cid, patch)
        except RuntimeError:
            stage.stop(cid, "setup:patch_failed")
            report[cid] = {"name": display_name, "status_name": status_name, "changed": changed}
            continue

        if apply:
            # RAW read: `_verify_patch` below indexes the refetch with
            # `.get(field)` field by field (email_list, bcc_list, the
            # tracking scalars, the whole `sequences` block) — it needs the
            # vendor dict, not the normalised `Campaign` dataclass.
            refetched = provider.campaign_raw(cid)
            unverified = _verify_patch(patch, campaign, refetched)
            if unverified:
                print(json.dumps({"patch_not_applied": cid, "fields": unverified,
                                  "before": {f: campaign.get(f) for f in patch},
                                  "after": {f: (refetched or {}).get(f) for f in patch}},
                                 indent=1), file=sys.stderr)
                stage.stop(cid, "setup:patch_not_applied")
                report[cid] = {"name": display_name, "status_name": status_name,
                               "changed": changed, "unverified_fields": unverified}
                continue

        stage.pass_on(cid)
        report[cid] = {"name": display_name, "status_name": status_name, "changed": changed}

    return report


# ──────────────────────────────────────────────────────────────────── report

def _stage_report(stage) -> dict:
    """§5's minimal shape, read off whichever `Stage.to_dict()` ran (the real
    one carries a couple of extra fields — detail, flags, seconds — this
    trims to exactly what the report contract promises)."""
    d = stage.to_dict()
    return {
        "name": d["name"],
        "arrived": d["arrived"],
        "passed": d["passed"],
        "stopped": [{"id": s["id"], "reason": s["reason"]} for s in d["stopped"]],
    }


def _run_stem(apply: bool, label: str) -> str:
    """`<today>-<label>` (`instantly_leads_cleanup.py` already does this for
    its own run report). A hardcoded date meant every future run wrote the
    same two filenames regardless of when it actually ran, and a same-day
    re-run silently clobbered the previous run's report — which is exactly
    how the actual 14:44Z apply's report got overwritten by a no-op run at
    14:54Z the same day. `--label` lets an operator running twice in one day
    (a retry, a second wave) choose a distinct name instead of clobbering."""
    return f"{date.today().isoformat()}-{label}" + ("-apply" if apply else "")


def _run_path(apply: bool, label: str = "instantly-setup") -> Path:
    return Path(__file__).resolve().parent / "runs" / f"{_run_stem(apply, label)}.json"


def _print_report(report: dict) -> None:
    print(f"pool: {report['pool']['size']} active senders "
          f"({len(report['pool']['exclusions'])} excluded)")
    for cid, c in report["campaigns"].items():
        print(f"\n{c['name']}  [{c['status_name'] or 'unknown'}]  ({cid})")
        if not c["changed"]:
            print("  no change needed")
            continue
        for ch in c["changed"]:
            print(f"  {ch['field']}: {ch['before']!r} -> {ch['after']!r}")
    for stage in report["stages"]:
        if stage["stopped"]:
            print(f"\n{stage['name']} stops:")
            for s in stage["stopped"]:
                print(f"  {s['id']}: {s['reason']}")
    print(f"\nbalanced: {report['balanced']}")


# ─────────────────────────────────────────────────────────────────── selftest

def selftest() -> bool:
    """Fixtures only, no network: one row per closed stop reason, run through
    every judge and stage. `--selftest` runs this and nothing else."""
    ok = True

    def check(name, actual, expected) -> None:
        nonlocal ok
        if actual != expected:
            ok = False
            print(f"FAIL {name}: {actual!r} != {expected!r}", file=sys.stderr)
        else:
            print(f"ok   {name}")

    # ---- run report naming: derived from today's date + a label, never a
    # hardcoded date string that goes stale and lets a same-day re-run
    # silently clobber the previous run's report.
    print("run report naming")
    today = date.today().isoformat()
    check("_run_stem: today's date, not a hardcoded one",
          _run_stem(False, "instantly-setup"), f"{today}-instantly-setup")
    check("_run_stem: --apply is appended", _run_stem(True, "instantly-setup"),
          f"{today}-instantly-setup-apply")
    check("_run_stem: a custom label replaces the default, so two same-day "
          "runs can each keep their own report",
          _run_stem(True, "retry-2"), f"{today}-retry-2-apply")
    check("_run_path: matches _run_stem exactly",
          _run_path(True, "retry-2").name, f"{today}-retry-2-apply.json")

    check("delays n=1", target_delays(1), [0])
    check("delays n=2", target_delays(2), [3, 0])
    check("delays n=3", target_delays(3), [3, 5, 0])
    check("delays n=4", target_delays(4), [3, 5, 5, 0])
    check("delays n=5", target_delays(5), [3, 5, 5, 5, 0])

    accounts = [
        {"email": "a@x.com", "status": -1, "warmup_status": 1, "setup_pending": False,
         "first_name": "A", "last_name": "One"},
        {"email": "b@x.com", "status": 2, "warmup_status": 1, "setup_pending": False,
         "first_name": "B", "last_name": "Two"},
        {"email": "c@x.com", "status": 3, "warmup_status": 0, "setup_pending": False,
         "first_name": "C", "last_name": "Three"},
        {"email": "d@x.com", "status": 3, "warmup_status": 1, "setup_pending": True,
         "first_name": "D", "last_name": "Four"},
        {"email": "e@x.com", "status": 3, "warmup_status": 1, "setup_pending": False,
         "first_name": "", "last_name": ""},
        {"email": "f@x.com", "status": 3, "warmup_status": 1, "setup_pending": False,
         "first_name": "F", "last_name": "Six"},
        {"email": "g@x.com", "status": -1, "warmup_status": 1, "setup_pending": False,
         "first_name": "", "last_name": ""},
    ]
    emails, exclusions = active_pool(accounts)
    reasons = {e["email"]: e["reason"] for e in exclusions}
    check("pool members", emails, ["f@x.com"])
    check("connection_error", reasons["a@x.com"], "pool:connection_error")
    check("paused", reasons["b@x.com"], "pool:paused")
    check("warmup_incomplete", reasons["c@x.com"], "pool:warmup_incomplete")
    check("setup_pending", reasons["d@x.com"], "pool:setup_pending")
    check("no_sender_name", reasons["e@x.com"], "pool:no_sender_name")
    check("precedence: connection_error beats no_sender_name",
          reasons["g@x.com"], "pool:connection_error")

    # one account per pool-exclusion reason, isolating each field so no two
    # reasons could be firing for the same wrong cause
    h_last_blank = {"email": "h@x.com", "status": 3, "warmup_status": 1,
                     "setup_pending": False, "first_name": "H", "last_name": ""}
    h_emails, h_exclusions = active_pool([h_last_blank])
    h_reasons = {e["email"]: e["reason"] for e in h_exclusions}
    check("no_sender_name fires on a blank last_name alone (first_name present)",
          h_reasons.get("h@x.com"), "pool:no_sender_name")
    check("a fully-healthy account (status 3, both names) is in the pool, excluded nowhere",
          ("f@x.com" in emails, "f@x.com" in reasons), (True, False))

    pool_ledger = Ledger("selftest-pool", vocabulary=VOCABULARY)
    pool_stg = pool_ledger.stage("pool")
    pool_emails, _ = pool_stage(pool_stg, accounts)
    check("pool stage balances", pool_ledger.balanced(), True)
    pd = pool_stg.to_dict()
    check("pool stage arrived/passed/stopped",
          (pd["arrived"], pd["passed"], len(pd["stopped"])), (7, 1, 6))

    inst = InstantlyProvider(api_key="k", dry_run=True)
    raised = False
    try:
        inst.update_campaign("cid", {"status": 1})
    except ValueError:
        raised = True
    check("update_campaign refuses a status key", raised, True)
    check("update_campaign dry run makes no request",
          inst.update_campaign("cid", {"text_only": True}),
          {"dry_run": True, "id": "cid", "patch": {"text_only": True}})

    # dry_run=False this time, so if the status guard did not fire before
    # _request the fixture would actually try to build a real HTTPS call —
    # monkeypatching _request lets us prove zero requests were issued rather
    # than just that the raise happened.
    inst_live = InstantlyProvider(api_key="k", dry_run=False)
    live_calls: list = []
    inst_live._request = lambda *a, **k: (live_calls.append((a, k)), {})[1]
    raised_live = False
    try:
        inst_live.update_campaign("cid", {"status": 1, "text_only": True})
    except ValueError:
        raised_live = True
    check("update_campaign(status=...) raises ValueError even off dry-run",
          raised_live, True)
    check("update_campaign(status=...) issues zero requests", live_calls, [])

    seq = [{"steps": [
        {"delay": 0, "delay_unit": "days", "type": "email",
         "variants": [{"subject": "hi", "body": "b1", "v_disabled": False}]},
        {"delay": 3, "delay_unit": "days", "type": "email",
         "variants": [{"subject": "hi2", "body": "b2", "v_disabled": False}]},
    ]}]
    new_seq = _replace_delays(seq, [3, 0])
    check("sequence rewrite: only the delays move",
          [s["delay"] for s in new_seq[0]["steps"]], [3, 0])
    check("sequence rewrite: everything else survives byte-identical",
          _sequences_match_except_delay(seq, new_seq), True)
    drifted = copy.deepcopy(new_seq)
    drifted[0]["steps"][0]["variants"][0]["subject"] = "changed"
    check("sequence drift detector catches a real change",
          _sequences_match_except_delay(seq, drifted), False)

    good = {
        "name": "Ops/l3/ops-leader/11-250/owner-reporting", "status": 0,
        "email_list": ["f@x.com"], "bcc_list": [REQUIRED_BCC],
        "campaign_schedule": {"schedules": [{
            "name": "New schedule", "timing": {"from": "09:00", "to": "18:00"},
            "days": {str(d): True for d in range(7)}, "timezone": "America/Detroit"}]},
        "text_only": True, "insert_unsubscribe_header": True,
        "link_tracking": False, "open_tracking": False,
        "sequences": [{"steps": [{"delay": 0}]}],
    }
    patch, changed = build_patch(good, ["f@x.com"])
    check("build_patch: already conforming needs nothing", (patch, changed), ({}, []))

    bad = dict(good, email_list=["stale@x.com"], bcc_list=[], text_only=False,
               sequences=[{"steps": [{"delay": 3}, {"delay": 5}, {"delay": 3}]}])
    patch, changed = build_patch(bad, ["f@x.com"])
    check("build_patch never touches status/name/id", set(patch) & {"status", "name", "id"}, set())
    check("build_patch finds every real diff",
          {c["field"] for c in changed},
          {"email_list", "bcc_list", "text_only", "sequences"})

    kept_bcc, _ = build_patch(dict(good, bcc_list=["other@x.com"]), ["f@x.com"])
    check("build_patch appends bcc without clobbering an existing one",
          kept_bcc.get("bcc_list"), ["other@x.com", REQUIRED_BCC])

    # bcc: empty list gets the required address; an existing extra BCC is
    # never clobbered when it's already in the list too (no-op, not just
    # "not overwritten")
    empty_bcc_patch, _ = build_patch(dict(good, bcc_list=[]), ["f@x.com"])
    check("bcc_list [] -> ['crm@naironai.com']",
          empty_bcc_patch.get("bcc_list"), [REQUIRED_BCC])
    two_bcc_patch, _ = build_patch(
        dict(good, bcc_list=[REQUIRED_BCC, "ops@x.com"]), ["f@x.com"])
    check("bcc_list already carrying crm@ plus an extra -> no bcc change",
          "bcc_list" in two_bcc_patch, False)

    # schedule: every field wrong at once -> the whole desired block, never a
    # partial patch of just the changed sub-keys
    ny_schedule = {"schedules": [{
        "name": "NY hours", "timing": {"from": "08:00", "to": "17:00"},
        "days": {"0": False, "1": True, "2": True, "3": True, "4": True,
                 "5": True, "6": False},
        "timezone": "America/New_York"}]}
    sched_patch, sched_changed = build_patch(
        dict(good, campaign_schedule=ny_schedule), ["f@x.com"])
    check("schedule: wrong hours/tz/days -> full desired block",
          sched_patch.get("campaign_schedule"), {
              "schedules": [{"name": "NY hours",
                             "timing": {"from": "09:00", "to": "18:00"},
                             "days": {str(d): True for d in range(7)},
                             "timezone": "America/Detroit"}]})
    check("schedule change reported once, under 'campaign_schedule'",
          [c["field"] for c in sched_changed if c["field"] == "campaign_schedule"],
          ["campaign_schedule"])

    # tracking/format scalars: both directions of both pairs, all four in
    # one patch when all four are wrong
    scalar_bad = dict(good, text_only=False, insert_unsubscribe_header=False,
                       link_tracking=True, open_tracking=True)
    scalar_patch, _ = build_patch(scalar_bad, ["f@x.com"])
    check("text_only False -> True", scalar_patch.get("text_only"), True)
    check("insert_unsubscribe_header False -> True",
          scalar_patch.get("insert_unsubscribe_header"), True)
    check("link_tracking True -> False", scalar_patch.get("link_tracking"), False)
    check("open_tracking True -> False", scalar_patch.get("open_tracking"), False)

    # email_list: a stale single-address list is fully replaced, and the
    # never-activate invariant holds even when every other field changes too
    dead_campaign = dict(good, email_list=["dead@x.com"])
    dead_patch, dead_changed = build_patch(dead_campaign, ["f@x.com", "g@x.com"])
    check("email_list ['dead@x.com'] with a real pool -> replaced with the pool",
          dead_patch.get("email_list"), ["f@x.com", "g@x.com"])
    check("assembled PATCH body never carries a 'status' key",
          "status" in dead_patch, False)

    # delays: build_patch on the literal shapes from the unit spec, each
    # isolated so exactly one diff (sequences) is found
    def _seq(delays):
        return [{"steps": [{"delay": d} for d in delays]}]

    for label, before_delays, want_target in (
        ("3-step [0,3,5] -> [3,5,0]", [0, 3, 5], [3, 5, 0]),
        ("3-step already [3,5,0] -> unchanged", [3, 5, 0], [3, 5, 0]),
        ("1-step [1] (real shape of the 8 sales drafts) -> [0]", [1], [0]),
        ("2-step [0,0] -> [3,0]", [0, 0], [3, 0]),
        ("4-step [0,0,0,0] -> [3,5,5,0]", [0, 0, 0, 0], [3, 5, 5, 0]),
    ):
        campaign = dict(good, sequences=_seq(before_delays))
        patch, changed = build_patch(campaign, ["f@x.com"])
        seq_changes = [c for c in changed if c["field"] == "sequences"]
        if before_delays == want_target:
            check(f"delays: {label} -> zero planned changes, pass unchanged",
                  ("sequences" in patch, seq_changes), (False, []))
        else:
            check(f"delays: {label} -> exactly one planned change, on sequences",
                  (set(patch), len(seq_changes), seq_changes[0]["before"],
                   seq_changes[0]["after"]),
                  ({"sequences"}, 1, before_delays, want_target))

    # sequence rewrite must survive a disabled variant and an unknown key
    # byte-identical apart from the delay ints
    rich_seq = [{"steps": [
        {"delay": 0, "delay_unit": "days", "type": "email",
         "variants": [{"subject": "hi", "body": "b1", "v_disabled": True,
                       "some_future_field": {"nested": [1, 2, 3]}}]},
        {"delay": 3, "delay_unit": "days", "type": "email",
         "variants": [{"subject": "hi2", "body": "b2", "v_disabled": False}]},
    ]}]
    rich_new = _replace_delays(rich_seq, [3, 0])
    rich_after_strip = copy.deepcopy(rich_new)
    for step in rich_after_strip[0]["steps"]:
        step.pop("delay", None)
    rich_before_strip = copy.deepcopy(rich_seq)
    for step in rich_before_strip[0]["steps"]:
        step.pop("delay", None)
    check("v_disabled + an unknown extra key survive the delay rewrite byte-identical",
          rich_after_strip, rich_before_strip)
    check("(same, via the drift detector)",
          _sequences_match_except_delay(rich_seq, rich_new), True)

    inst2 = InstantlyProvider(api_key="k", dry_run=True)
    calls: list = []
    inst2._request = lambda *a, **k: calls.append(a) or {}
    guard_ledger = Ledger("selftest-guard", vocabulary=VOCABULARY)
    guard_stg = guard_ledger.stage("configure")
    configure(inst2, {"cid-1": "Ops/x"}, {"cid-1": good}, [], guard_stg, apply=False)
    check("hard guard: zero patches issued on an empty pool", calls, [])
    check("hard guard: every campaign stopped with the one reason",
          [s["reason"] for s in guard_stg.to_dict()["stopped"]], ["setup:no_active_senders"])
    check("hard guard balances", guard_ledger.balanced(), True)

    pm = {"cid-1": "Ops/a", "cid-2": "Leasing/b"}
    live = [
        {"id": "cid-1", "name": "Ops/a"},
        {"id": "cid-2", "name": "renamed-away"},
        {"id": "cid-3", "name": "PM/new-thing"},
        {"id": "cid-4", "name": "Solar/old-niche"},
        {"id": "cid-5", "name": "Solar Company list"},
        {"id": "cid-6", "name": "PM list all in one"},
        {"id": "cid-7", "name": "Leasing/l2/manager/11-250/new-thing"},
    ]
    discover_ledger = Ledger("selftest-discover", vocabulary=VOCABULARY)
    d_stg = discover_ledger.stage("discover")
    discover(d_stg, live, pm)
    dd = d_stg.to_dict()
    got = {s["id"]: s["reason"] for s in dd["stopped"]}
    check("discover: hardcoded id renamed away from its prefix drifts",
          got["cid-2"], "setup:tab_drift")
    check("discover: a new PM-prefixed campaign not in the dict drifts",
          got["cid-3"], "setup:tab_drift")
    check("discover: a non-PM campaign is just not a PM lane",
          got["cid-4"], "setup:not_pm_lane")
    check("discover: 'Solar Company list' -> setup:not_pm_lane",
          got["cid-5"], "setup:not_pm_lane")
    check("discover: 'PM list all in one' has no slash -> setup:not_pm_lane",
          got["cid-6"], "setup:not_pm_lane")
    check("discover: a new PM-shaped name absent from PM_CAMPAIGNS -> setup:tab_drift",
          got["cid-7"], "setup:tab_drift")
    check("discover: agreement on both sources passes (cid-1 only)", dd["passed"], 1)
    check("discover balances", discover_ledger.balanced(), True)

    # configure(): a PM_CAMPAIGNS id whose fetch (by_id.get) came back None —
    # a 404 from Instantly — stops with setup:not_found, never a KeyError
    inst3 = InstantlyProvider(api_key="k", dry_run=True)
    not_found_ledger = Ledger("selftest-not-found", vocabulary=VOCABULARY)
    nf_stg = not_found_ledger.stage("configure")
    nf_report = configure(inst3, {"cid-missing": "Ops/missing"}, {}, ["f@x.com"],
                          nf_stg, apply=False)
    nf_dict = nf_stg.to_dict()
    check("configure: a PM id with no fetched campaign -> setup:not_found",
          [s["reason"] for s in nf_dict["stopped"]], ["setup:not_found"])
    check("configure: not_found still reports the campaign by its known name",
          nf_report["cid-missing"]["name"], "Ops/missing")
    check("configure not_found balances", not_found_ledger.balanced(), True)

    # configure(): a campaign already at known-good on every field (the
    # literal 3-step [3,5,0] shape from the unit spec) goes through pass_on,
    # never stop — "no change needed" is a PASS with changed: [], not a
    # bucket of its own, and issues zero PATCH calls.
    inst4 = InstantlyProvider(api_key="k", dry_run=True)
    conforming_calls: list = []
    inst4._request = lambda *a, **k: conforming_calls.append(a) or {}
    conforming = dict(good, sequences=_seq([3, 5, 0]))
    conforming_ledger = Ledger("selftest-conforming", vocabulary=VOCABULARY)
    conf_stg = conforming_ledger.stage("configure")
    conf_report = configure(inst4, {"cid-good": "Ops/good"}, {"cid-good": conforming},
                            ["f@x.com"], conf_stg, apply=False)
    conf_dict = conf_stg.to_dict()
    check("configure: 3-step campaign already [3,5,0] -> zero planned changes",
          conf_report["cid-good"]["changed"], [])
    check("configure: already-conforming campaign is a PASS, not a stop",
          (conf_dict["passed"], len(conf_dict["stopped"])), (1, 0))
    check("configure: already-conforming campaign issues zero PATCH calls",
          conforming_calls, [])
    check("configure conforming balances", conforming_ledger.balanced(), True)

    # configure(): a campaign that DOES need a real patch is passed with the
    # patch actually sent to update_campaign — the happy path the guard and
    # not_found tests above don't exercise.
    inst5 = InstantlyProvider(api_key="k", dry_run=True)
    patch_calls: list = []
    inst5.update_campaign = lambda cid, patch: (
        patch_calls.append((cid, patch)),
        {"dry_run": True, "id": cid, "patch": patch})[1]
    needs_patch = dict(good, bcc_list=[])
    needs_patch_ledger = Ledger("selftest-needs-patch", vocabulary=VOCABULARY)
    np_stg = needs_patch_ledger.stage("configure")
    np_report = configure(inst5, {"cid-needs": "Ops/needs"}, {"cid-needs": needs_patch},
                          ["f@x.com"], np_stg, apply=False)
    np_dict = np_stg.to_dict()
    check("configure: a campaign needing a bcc fix is a PASS with the change reported",
          (np_dict["passed"], len(np_dict["stopped"]), np_report["cid-needs"]["changed"][0]["field"]),
          (1, 0, "bcc_list"))
    check("configure: the patch actually sent to update_campaign matches build_patch's diff",
          patch_calls, [("cid-needs", {"bcc_list": [REQUIRED_BCC]})])

    # ---- _verify_patch: a unit check that its comparisons are field-aware
    # (case/whitespace-insensitive for email fields, delay-lenient for
    # sequences, strict equality for everything else) before configure()
    # is trusted to lean on it.
    check("_verify_patch: an email field that verifies case/whitespace-insensitively",
          _verify_patch({"email_list": ["F@X.com"]}, {}, {"email_list": [" f@x.com "]}), [])
    check("_verify_patch: an email field that genuinely differs is reported",
          _verify_patch({"bcc_list": [REQUIRED_BCC]}, {}, {"bcc_list": []}), ["bcc_list"])
    check("_verify_patch: a scalar that matches verifies clean",
          _verify_patch({"text_only": True}, {}, {"text_only": True}), [])
    check("_verify_patch: a scalar that silently didn't move is reported",
          _verify_patch({"text_only": True}, {}, {"text_only": False}), ["text_only"])
    check("_verify_patch: a failed refetch (None) marks every patched field unverified",
          sorted(_verify_patch({"text_only": True, "bcc_list": [REQUIRED_BCC]}, {}, None)),
          ["bcc_list", "text_only"])

    # ---- configure(apply=True): the readback verifies the WHOLE patch, not
    # only `sequences` — a field that 2xx'd but silently never moved must be
    # caught, exactly the failure mode already burned into the codebase by
    # Instantly's legacy `bcc` key (06-instantly-dispatch.md invariant 2).
    print("configure --apply verification")

    def _stub_client(refetch_by_cid: dict[str, dict | None]) -> InstantlyProvider:
        inst = InstantlyProvider(api_key="k", dry_run=True)
        inst.update_campaign = lambda cid, patch: {"dry_run": True}
        # configure() now refetches via campaign_raw() (see the comment at
        # its call site) — the stub monkeypatches the same method.
        inst.campaign_raw = lambda cid: refetch_by_cid.get(cid)
        return inst

    before_silent = dict(good, email_list=["stale@x.com"])
    after_silent = dict(good, email_list=["stale@x.com"])  # unmoved despite the "successful" PATCH
    silent_client = _stub_client({"cid-silent": after_silent})
    silent_ledger = Ledger("selftest-silent-patch", vocabulary=VOCABULARY)
    silent_stg = silent_ledger.stage("configure")
    silent_report = configure(silent_client, {"cid-silent": "Ops/silent"},
                              {"cid-silent": before_silent}, ["f@x.com"], silent_stg, apply=True)
    silent_dict = silent_stg.to_dict()
    check("configure --apply: a field that 2xx'd but never moved -> setup:patch_not_applied "
          "(the pre-fix code only ever re-checked 'sequences' and would have passed this clean)",
          [s["reason"] for s in silent_dict["stopped"]], ["setup:patch_not_applied"])
    check("configure --apply: the unverified field is named in the report",
          silent_report["cid-silent"]["unverified_fields"], ["email_list"])

    before_ok = dict(good, email_list=["stale@x.com"])
    after_ok = dict(good, email_list=["f@x.com"])
    ok_client = _stub_client({"cid-ok": after_ok})
    ok_ledger = Ledger("selftest-verified-patch", vocabulary=VOCABULARY)
    ok_stg = ok_ledger.stage("configure")
    ok_report = configure(ok_client, {"cid-ok": "Ops/ok"}, {"cid-ok": before_ok},
                          ["f@x.com"], ok_stg, apply=True)
    ok_dict = ok_stg.to_dict()
    check("configure --apply: a field that genuinely moved -> pass, not stopped",
          (ok_dict["passed"], len(ok_dict["stopped"])), (1, 0))
    check("configure --apply: a clean pass carries no 'unverified_fields' key",
          "unverified_fields" in ok_report["cid-ok"], False)

    before_missing = dict(good, email_list=["stale@x.com"])
    missing_client = _stub_client({})  # cid absent -> .get returns None: refetch "failed"
    missing_ledger = Ledger("selftest-refetch-failed", vocabulary=VOCABULARY)
    missing_stg = missing_ledger.stage("configure")
    missing_report = configure(missing_client, {"cid-missing-refetch": "Ops/x"},
                               {"cid-missing-refetch": before_missing}, ["f@x.com"],
                               missing_stg, apply=True)
    check("configure --apply: a failed refetch marks the whole patch unverified, never assumed",
          missing_report["cid-missing-refetch"]["unverified_fields"], ["email_list"])

    law_ledger = Ledger("selftest-law", vocabulary={"x": frozenset({"r"})})
    L = law_ledger.stage("x")
    L.arrive(["1", "2", "3"])
    L.pass_on("1")
    L.stop("2", "r")
    check("ledger law: unbalanced while a row is unaccounted for", law_ledger.balanced(), False)
    L.pass_on("3")
    check("ledger law: balances once every row lands somewhere", law_ledger.balanced(), True)

    from .ledger import LedgerError
    L.arrive("4")
    reason_rejected = False
    try:
        L.stop("4", "not-a-real-reason")
    except LedgerError:
        reason_rejected = True
    check("ledger law: a stop reason outside the closed list is refused, not recorded",
          reason_rejected, True)
    check("ledger law: the refused row is still unaccounted, not silently stopped",
          law_ledger.balanced(), False)

    return ok


# ──────────────────────────────────────────────────────────────────────── cli

def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="instantly_setup", description=main.__doc__ or __doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    p.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    p.add_argument("--label", default="instantly-setup",
                    help="run report filename is <today>-<label>[-apply].json "
                         "(default: instantly-setup) — pick a distinct label for a "
                         "same-day re-run so it doesn't overwrite the previous report")
    args = p.parse_args(argv)

    if args.selftest:
        ok = selftest()
        print("\nSELFTEST " + ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1

    # This tool is Instantly-only by design (10-smartlead-migration.md §1.5):
    # it works on raw Instantly dicts (build_patch, the sequence rewrite),
    # so it constructs InstantlyProvider directly rather than going through
    # provider.get(), which could hand back a different vendor's client.
    provider = InstantlyProvider(dry_run=not args.apply)
    if not provider.api_key:
        print("INSTANTLY_API_KEY not set (set -a && . ./.env && set +a)", file=sys.stderr)
        return 2

    started = datetime.now(timezone.utc).isoformat()

    ledger = Ledger("instantly_setup", vocabulary=VOCABULARY)
    pool_ledger_stage = ledger.stage("pool")
    discover_stage = ledger.stage("discover")
    configure_stage = ledger.stage("configure")

    account_list = list(provider.accounts_raw().values())
    pool_emails, exclusions = pool_stage(pool_ledger_stage, account_list)

    all_campaigns = provider.campaigns_raw()
    by_id = {c.get("id"): c for c in all_campaigns if c.get("id")}
    owned = pm_campaigns()
    discover(discover_stage, all_campaigns, owned)

    campaigns_report = configure(
        provider, owned, by_id, pool_emails, configure_stage, apply=args.apply)

    ended = datetime.now(timezone.utc).isoformat()
    stages = [pool_ledger_stage, discover_stage, configure_stage]
    balanced = ledger.balanced()

    run_id = _run_stem(args.apply, args.label)
    report = {
        "tool": "instantly_setup",
        "run_id": run_id,
        "started": started,
        "ended": ended,
        "stages": [_stage_report(s) for s in stages],
        "pool": {"size": len(pool_emails), "emails": pool_emails, "exclusions": exclusions},
        "campaigns": campaigns_report,
        "balanced": balanced,
    }

    _print_report(report)

    if not balanced:
        print("\nLEDGER DID NOT BALANCE — refusing to write a report", file=sys.stderr)
        return 1

    out_path = _run_path(args.apply, args.label)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        print(f"\nWARNING: overwriting an existing run report at {out_path} — "
              f"its record of what an earlier run actually changed is gone once this "
              f"write lands. Pass --label to give a same-day re-run its own file.",
              file=sys.stderr)
    with open(out_path, "w") as f:
        json.dump(report, f, indent=1)
    print(f"\nwrote {out_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
