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
from . import provider as _provider_mod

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
        # Smartlead-only (WP13): a mailbox without luka+crm@riverwelldata.com. A
        # campaign's BCC is the INTERSECTION of its senders', so one such
        # mailbox breaks every campaign it joins.
        "pool:no_bcc",
        # Smartlead-only (WP13, review fix 2026-09-15): a mailbox with no
        # `signature` set. WP12 stripped `{{accountSignature}}` from every
        # campaign's copy on the promise that a real one is set on the
        # mailbox here — see `fleet.smartlead_pool`'s docstring.
        "pool:no_signature",
        # Smartlead-only (2026-10-09, Luka: "keep microsoft out
        # completely"): a mailbox whose platform (`fleet.platform_of`) is
        # not in `fleet_config.json`'s `pool.platforms_allowed`. It keeps
        # warming; it never joins a campaign.
        "pool:platform_not_allowed",
    }),
    "discover": frozenset({
        "setup:not_pm_lane", "setup:tab_drift",
        # Smartlead-only (WP13): a tab row whose column K is empty.
        "setup:no_smartlead_id",
        # Smartlead-only (WP13, review fix 2026-09-15): two tab rows
        # carrying the SAME column-K id — `campaign_reconcile` has its own
        # `check:shared_id` for exactly this state, and it is a known real
        # one, not hypothetical. Caught here, at discover, rather than
        # letting both survive to `configure_stg.arrive([...])`, which
        # raised an uncaught `LedgerError` on the repeat (two arrivals of
        # the same id) before this fix.
        "setup:shared_smartlead_id",
        # Smartlead-only (2026-09-30): the row's Status is Archived. It is
        # never configured (no pool assignment, no schedule write).
        "setup:archived",
    }),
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
    Campaigns tab is the authority (ids in the `Instantly id` column, found
    by header text through `campaign_reconcile.tab_rows`); only Live and
    Planning rows count, an Archived row is skipped (2026-09-30). The
    hardcoded PM_CAMPAIGNS dict is the offline fallback, used only when the
    tab cannot be read (or reads back empty), so `--selftest` and a sheet
    outage never leave this script with nothing to act on. A tab that reads
    fine but whose rows are all Archived configures nothing: falling back
    there would configure the very campaigns Luka archived. Which source
    answered is printed, so a run report never hides a fallback."""
    try:
        from .campaign_reconcile import (  # noqa: PLC0415
            STATUS_ARCHIVED, read_tab, tab_campaign_ids, tab_rows)
        rows, _blank = tab_rows(read_tab())
    except Exception as e:  # sheet unreachable, helper missing, header missing
        print(f"pm_campaigns: Campaigns tab unavailable ({type(e).__name__}: {e}); "
              f"falling back to the hardcoded {len(PM_CAMPAIGNS)}", file=sys.stderr)
        return dict(PM_CAMPAIGNS)
    if not rows:
        print("pm_campaigns: Campaigns tab carried no rows; falling back to the hardcoded dict",
              file=sys.stderr)
        return dict(PM_CAMPAIGNS)
    active = [r for r in rows if r.status != STATUS_ARCHIVED]
    ids = tab_campaign_ids(active)
    print(f"pm_campaigns: {len(ids)} campaigns from the Campaigns tab "
          f"({len(rows) - len(active)} Archived rows skipped)")
    return ids

# ────────────────────────────────────────────────── the tab, the Smartlead id

# Where the `Smartlead id` column sat in the WP13 fixture layout (K, 0-based
# 10; the live tab has it in L since the 2026-09-30 Approach column). Reads
# never use this: `smartlead_tab_split` finds the column by its header text.
# Kept only for the selftest's grid builders, whose headers put it at 10.
SMARTLEAD_ID_COL = 10

# What the Smartlead path needs from the header row.
SMARTLEAD_TAB_FIELDS = ("name", "status", "smartlead_id")


def smartlead_tab_split(grid: list[list[str]]
                        ) -> tuple[list[tuple[int, str, str]], list[tuple[int, str, str]]]:
    """`(active, archived)`, each `[(row_number, tab name, smartlead id)]` in
    tab order. Columns come from the header row by text
    (`campaign_reconcile.resolve_layout`: name, Status, Smartlead id — a
    missing one raises `TabHeaderError`), never by position. `active` is
    every Live or Planning row (a blank or unknown Status reads Planning);
    `archived` is every Archived row, which this tool never configures.
    Lane separators (nothing but, at most, a Status value) are skipped: they
    are not rows. A short row is a normal row — the Sheets API truncates
    trailing empty cells."""
    from .campaign_reconcile import (  # noqa: PLC0415 - circular at import time
        STATUS_ARCHIVED, is_blank_row, normalise_status, resolve_layout)
    layout = resolve_layout(grid[0] if grid else [], required=SMARTLEAD_TAB_FIELDS)
    active: list[tuple[int, str, str]] = []
    archived: list[tuple[int, str, str]] = []
    for index, cells in enumerate(grid, start=1):
        if index == 1:
            continue  # the header
        if is_blank_row(cells, layout):
            continue  # a lane-separator row: never arrives anywhere
        entry = (index, layout.cell(cells, "name"), layout.cell(cells, "smartlead_id"))
        status, _known = normalise_status(layout.cell(cells, "status"))
        (archived if status == STATUS_ARCHIVED else active).append(entry)
    return active, archived


def smartlead_tab_ids(grid: list[list[str]]) -> list[tuple[int, str, str]]:
    """The Live and Planning rows of `smartlead_tab_split`: the campaigns
    this tool configures. Archived rows are left out."""
    return smartlead_tab_split(grid)[0]


DESIRED_SCALARS = {
    "text_only": True,
    "insert_unsubscribe_header": True,
    "link_tracking": False,
    "open_tracking": False,
}


# ────────────────────────────────────────────────────────────────────── pool

def active_pool(accounts, *, provider_name: str = "instantly",
                warmup: dict[str, dict] | None = None,
                config: dict | None = None,
                require_signature: bool = True) -> tuple[list[str], list[dict]]:
    """The shared sending pool: every account IN the pool, and every one
    excluded with a closed reason, checked in this order (a box that is
    both connection-broken and nameless is `pool:connection_error`, not
    `pool:no_sender_name` — the first true reason wins, always).

    `provider_name == "instantly"` (default) is today's code, completely
    unchanged, called positionally exactly as before: `accounts` is a list
    of raw Instantly dicts.

    `provider_name == "smartlead"` — `accounts` is
    `dict[str, provider.Account]` (what `SmartleadProvider.accounts()`
    returns) and `warmup` is `{email: warmup_stats}`, built by the caller
    from `Account.raw["warmup_stats"]` (never a second round of per-account
    calls). This branch DELEGATES, it never re-implements: the
    `days_in_warmup >= 14 AND good reputation` rule lives in exactly one
    place, `fleet.smartlead_pool` — this file only routes to it, per
    `10-smartlead-migration.md` §4.2."""
    if provider_name == "smartlead":
        from .fleet import smartlead_pool  # noqa: PLC0415 - avoids a hard
        # import-time dependency on WP13 U2's module for callers that only
        # ever use the Instantly path.
        pool_cfg = (config or {}).get("pool", {})
        return smartlead_pool(
            accounts, warmup or {},
            min_days=pool_cfg.get("min_days_in_warmup", 14),
            good_reputation=tuple(pool_cfg.get("good_reputation", ("good", "excellent"))),
            min_reputation_percent=float(pool_cfg.get("min_reputation_percent", 90)),
            required_bcc=REQUIRED_BCC,
            platforms=(config or {}).get("platforms", {}),
            require_signature=require_signature,
            # Luka 2026-10-09: only these platforms ever join a campaign
            # (fleet_config.json pool.platforms_allowed, ["google"]).
            platforms_allowed=pool_cfg.get("platforms_allowed"),
        )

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


def stagger_start_hour(index: int, *, base: str = "09:00",
                       offset_minutes: int = 5, slots: int = 36) -> str:
    """PURE: 'HH:MM'. base + (index % slots) * offset_minutes. 35 campaigns
    on a shared mailbox pool must not share a start time - identical
    schedules cause concurrent trigger conflicts, a documented cause of
    account disconnection (design §4.3). Defaults give 36 distinct slots
    from 09:00 to 11:55, so all 35 differ and the shortest sending window is
    still over six hours against an 18:00 end.

    `index` MUST be the campaign's position among SURVIVING campaigns
    (`enumerate(surviving)` in `smartlead_run`), never the raw Campaigns-tab
    row number — the tab is sparse (blank lane-separator rows between
    sections), so two rows `slots` apart on the SHEET can be adjacent among
    campaigns that actually reach `configure`, and keying on the row number
    wraps `% slots` and collides (measured live 2026-09-15: rows 2 and 38
    both landed on 09:10 with `slots=36`)."""
    base_h, base_m = (int(x) for x in base.split(":"))
    total = base_h * 60 + base_m + (index % slots) * offset_minutes
    h, m = divmod(total, 60)
    return f"{h:02d}:{m:02d}"


def desired_schedule_smartlead(position: int, *, config: dict) -> dict:
    """The flat SCHEDULE_FIELDS body POST /campaigns/{id}/schedule takes:
    {'timezone': ..., 'start_hour': stagger_start_hour(...), 'end_hour': ...}.
    `position` is the campaign's index among SURVIVING campaigns, not a
    sheet row — see `stagger_start_hour`'s docstring.

    IT DELIBERATELY OMITS 'days_of_the_week'. WP11's smoke (runs/
    2026-09-15-smartlead-smoke-9.json, q5) proved only that [1] round-trips;
    it did NOT settle 0=Sunday vs 1=Monday (design §7 Q5 is still open).
    `SmartleadProvider._post_full_schedule` merges this patch onto the
    campaign's CURRENT schedule, so omitting the key preserves whatever
    WP12 set at creation. Never guess the numbering here.

    Every field but `start_hour` itself comes straight off
    `config['schedule']` (`fleet_config.json`, via `fleet.load_config()`) —
    `base_start`/`offset_minutes`/`slots` feed `stagger_start_hour` and
    `timezone`/`end_hour` are used directly, so tuning the file actually
    changes the write; it used to be silently discarded here."""
    schedule_cfg = (config or {}).get("schedule") or {}
    return {
        "timezone": schedule_cfg.get("timezone", "America/Detroit"),
        "start_hour": stagger_start_hour(
            position,
            base=schedule_cfg.get("base_start", "09:00"),
            offset_minutes=schedule_cfg.get("offset_minutes", 5),
            slots=schedule_cfg.get("slots", 36),
        ),
        "end_hour": schedule_cfg.get("end_hour", "18:00"),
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


# ────────────────────────────────────────────────────────── smartlead: discover

def _smartlead_discover_ids(stage, tab_ids: list[tuple[int, str, str]],
                            live_ids: set[str], *,
                            archived: list[tuple[int, str, str]] = ()
                            ) -> list[tuple[int, str, str]]:
    """The `discover` half of `smartlead_run`, split out so it can be tested
    with no `SmartleadProvider` and no pool at all: every non-blank tab row
    arrives as `row<n>:<name>`. A blank column K stops `setup:no_smartlead_id`.
    A column-K id absent from the workspace's live campaign ids stops
    `setup:tab_drift` — the tab and Smartlead disagree, never silently
    resolved in either direction. A column-K id ALREADY CLAIMED by an
    earlier row this run stops `setup:shared_smartlead_id` — two tab rows
    sharing one Smartlead id is a known real state (`campaign_reconcile`
    has its own `check:shared_id` for it), and letting both survive used to
    mean `smartlead_run`'s `configure_stg.arrive([sid for ... in
    surviving])` saw the same id arrive twice, an uncaught `LedgerError`
    that killed the whole run before any report was written; it also meant
    `campaigns_report[sid]` would have silently overwritten the first row's
    entry with the second's. Returns the surviving `(row, name, id)`
    triples, in tab order, each with a DISTINCT id.

    `archived` (`smartlead_tab_split`'s second list) arrives too and every
    one stops `setup:archived`, before and apart from the id checks: an
    Archived row is never configured, and its id is never claimed."""
    stage.arrive([f"row{row}:{name}" for row, name, _sid in tab_ids])
    stage.arrive([f"row{row}:{name}" for row, name, _sid in archived])
    for row, name, sid in archived:
        stage.stop(f"row{row}:{name}", "setup:archived",
                   detail=f"campaign {sid} left untouched" if sid else "")
    surviving: list[tuple[int, str, str]] = []
    claimed: dict[str, int] = {}
    for row, name, sid in tab_ids:
        rid = f"row{row}:{name}"
        if not sid:
            stage.stop(rid, "setup:no_smartlead_id")
            continue
        if sid not in live_ids:
            stage.stop(rid, "setup:tab_drift")
            continue
        if sid in claimed:
            stage.stop(rid, "setup:shared_smartlead_id",
                      detail=f"{sid} already claimed by row {claimed[sid]}")
            continue
        claimed[sid] = row
        stage.pass_on(rid)
        surviving.append((row, name, sid))
    return surviving


# ───────────────────────────────────────────────────────── smartlead: the run

def copy_needs_signature(names: list[str], specs: dict, errors: dict) -> tuple[bool, str]:
    """(required, why). A mailbox signature is needed only when the copy of
    a Live or Planning row carried a signature token (`copy_doc.CampaignSpec.
    signature_stripped`: the token is stripped from the campaign on the
    promise that the mailbox supplies it). A row whose copy section is
    missing or broken cannot be judged, so the rule stays on (fail safe)."""
    unknown = [n for n in names if n not in specs or n in errors]
    if unknown:
        return True, f"no readable copy section for {len(unknown)} row(s), e.g. {unknown[0]}"
    using = [n for n in names if specs[n].signature_stripped]
    if using:
        return True, f"{len(using)} row(s) use a signature token, e.g. {using[0]}"
    return False, f"none of the {len(names)} Live/Planning rows' copy uses a signature token"


def smartlead_run(provider, ledger, tab_grid: list[list[str]], *,
                  config: dict, apply: bool, require_signature: bool = True) -> dict:
    """The Smartlead sibling of the Instantly `main()` body — same three
    stage names (`pool`, `discover`, `configure`) so the report shape is
    unchanged, built on top of `provider.assign_accounts`/`update_campaign`
    (`smartlead.py`) instead of raw-dict PATCHes, and the tab's
    `Smartlead id` column (`smartlead_tab_split`, found by header text)
    instead of `PM_CAMPAIGNS`. Only Live and Planning rows are configured;
    Archived rows stop `setup:archived` at `discover`.

    `provider` is a `SmartleadProvider` (or a stand-in exposing the same
    surface — every selftest here uses one). Never calls `provider.activate()`
    — `update_campaign` already refuses a `status` key, so no assembled body
    here ever carries one either."""
    pool_stg = ledger.stage("pool")
    discover_stg = ledger.stage("discover")
    configure_stg = ledger.stage("configure")

    # ---- pool: pool_stage-equivalent over provider.accounts(warmup_stats=True)
    accounts = provider.accounts(warmup_stats=True)
    warmup = {email: (getattr(acct, "raw", None) or {}).get("warmup_stats") or {}
              for email, acct in accounts.items()}
    pool_emails, exclusions = active_pool(
        accounts, provider_name="smartlead", warmup=warmup, config=config,
        require_signature=require_signature)
    excluded_by_email = {e["email"]: e["reason"] for e in exclusions}
    pool_stg.arrive(list(accounts))
    for email in accounts:
        reason = excluded_by_email.get(email)
        pool_stg.stop(email, reason) if reason else pool_stg.pass_on(email)

    # ---- discover: every non-blank tab row -> one of Smartlead's own ids.
    # Archived rows arrive and stop `setup:archived`; only Live and
    # Planning rows can survive to `configure`.
    tab_ids, archived = smartlead_tab_split(tab_grid)
    live_ids = {str(c.id) for c in provider.campaigns()}
    surviving = _smartlead_discover_ids(discover_stg, tab_ids, live_ids, archived=archived)

    # ---- configure: the empty-pool hard guard comes first and is absolute.
    # Zero writes of ANY kind when the pool itself is empty — no pool
    # assignment and no schedule write. Today's live outcome (Smartlead
    # holds 0 mailboxes) is exactly this branch, not a failure.
    configure_stg.arrive([sid for _row, _name, sid in surviving])
    campaigns_report: dict[str, dict] = {}

    if not pool_emails:
        for _row, name, sid in surviving:
            configure_stg.stop(sid, "setup:no_active_senders")
            campaigns_report[sid] = {"name": name, "changed": []}
        return {"pool": {"size": len(pool_emails), "emails": pool_emails,
                          "exclusions": exclusions},
                "campaigns": campaigns_report}

    for position, (row, name, sid) in enumerate(surviving):
        # Stagger key is POSITION among surviving campaigns, never the raw
        # sheet row number: the Campaigns tab is sparse (blank lane
        # separators between rows), so two rows that are `slots` apart on
        # the tab but adjacent among surviving campaigns would otherwise
        # collide on the same start_hour (e.g. rows 2 and 38 both landing
        # on offset 0 mod 36) — exactly the concurrent-trigger conflict the
        # stagger exists to prevent (design §4.3).
        schedule_patch = desired_schedule_smartlead(position, config=config)
        try:
            provider.assign_accounts(sid, pool_emails)
            provider.update_campaign(sid, schedule_patch)
        except Exception as e:  # ValueError (unresolved email) or SmartleadError
            configure_stg.stop(sid, "setup:patch_failed", str(e))
            campaigns_report[sid] = {"name": name, "changed": [], "error": str(e)}
            continue

        if apply:
            # Re-read and verify both writes ourselves — never trust a 2xx
            # alone (the standing `_verify_patch` posture, §10-smartlead-
            # migration.md #37). Minute-granularity start_hour values are
            # unverified against the live API, so this check is the only
            # proof the write actually landed, not a formality.
            refreshed = provider.campaign(sid)
            unverified: list[str] = []
            senders = set((refreshed.senders if refreshed else ()) or ())
            if not set(pool_emails).issubset(senders):
                unverified.append("senders")
            actual_start = (refreshed.schedule.start
                            if refreshed and refreshed.schedule else None)
            if actual_start != schedule_patch["start_hour"]:
                unverified.append("schedule.start")
            if unverified:
                configure_stg.stop(sid, "setup:patch_not_applied")
                campaigns_report[sid] = {"name": name, "changed": [schedule_patch],
                                         "unverified_fields": unverified}
                continue

        configure_stg.pass_on(sid)
        campaigns_report[sid] = {"name": name, "changed": [schedule_patch]}

    return {"pool": {"size": len(pool_emails), "emails": pool_emails,
                      "exclusions": exclusions},
            "campaigns": campaigns_report}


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
        # Smartlead's campaign entries carry no `status_name` (this tool
        # never reads a campaign's status on that path) — fall back to
        # "unknown" rather than KeyError.
        print(f"\n{c['name']}  [{c.get('status_name') or 'unknown'}]  ({cid})")
        if not c["changed"]:
            print("  no change needed")
            continue
        for ch in c["changed"]:
            if "field" in ch:
                # Instantly's shape: one field/before/after triple per change.
                print(f"  {ch['field']}: {ch['before']!r} -> {ch['after']!r}")
            else:
                # Smartlead's shape: `changed` holds the flat schedule-patch
                # body itself (`smartlead_run`), not a field/before/after
                # triple — there is no "before" to show, so print the whole
                # desired patch on one line instead of KeyError-ing on
                # `ch['field']`.
                fields = ", ".join(f"{k}={v!r}" for k, v in ch.items())
                print(f"  schedule -> {fields}")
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
    check("bcc_list [] -> ['luka+crm@riverwelldata.com']",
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

    # ═══════════════════════════════════ WP13: provider-aware pool + Smartlead

    print("\nWP13: active_pool positional Instantly-path regression")
    pos_emails, pos_exclusions = active_pool(accounts)
    check("active_pool(accounts) positional still returns exactly today's result",
          (pos_emails, {e['email']: e['reason'] for e in pos_exclusions}),
          (emails, reasons))

    print("\nWP13: stagger_start_hour")
    check("stagger_start_hour(0) == 09:00", stagger_start_hour(0), "09:00")
    stagger_values = [stagger_start_hour(i) for i in range(35)]
    check("35 consecutive indices -> 35 DISTINCT start times",
          len(set(stagger_values)), 35)
    check("index 36 wraps back to 09:00", stagger_start_hour(36), "09:00")
    end_hour = "18:00"
    for v in stagger_values:
        h, m = v.split(":")
        ok_format = len(h) == 2 and len(m) == 2 and h.isdigit() and m.isdigit()
        check(f"stagger value {v!r} parses as HH:MM and precedes {end_hour}",
              (ok_format, v < end_hour), (True, True))

    print("\nWP13: desired_schedule_smartlead")
    sched1 = desired_schedule_smartlead(0, config={})
    check("desired_schedule_smartlead never carries days_of_the_week",
          "days_of_the_week" in sched1, False)
    check("desired_schedule_smartlead always carries timezone",
          "timezone" in sched1, True)
    check("desired_schedule_smartlead(0) start_hour matches stagger_start_hour(0)",
          sched1["start_hour"], "09:00")
    sched2 = desired_schedule_smartlead(1, config={"schedule": {"timezone": "America/New_York",
                                                                "end_hour": "19:00"}})
    check("desired_schedule_smartlead reads timezone/end_hour from config",
          (sched2["timezone"], sched2["end_hour"]), ("America/New_York", "19:00"))
    check("desired_schedule_smartlead(1) still omits days_of_the_week with a config override",
          "days_of_the_week" in sched2, False)

    print("\nWP13: smartlead_tab_ids")
    from .campaign_reconcile import read_fixture as _read_fixture  # noqa: PLC0415
    wp13_grid = _read_fixture(Path(__file__).resolve().parent / "fixtures" / "wp13-campaigns-tab.csv")
    wp13_tab_ids = smartlead_tab_ids(wp13_grid)
    check("smartlead_tab_ids: exactly 5 non-blank rows (the fully-blank row never arrives)",
          len(wp13_tab_ids), 5)
    check("smartlead_tab_ids: three rows carry the clean ids, in tab order",
          [sid for _r, _n, sid in wp13_tab_ids[:3]], ["4001", "4002", "4003"])
    check("smartlead_tab_ids: one blank-K row (a short row, never `cells[10]`)",
          sum(1 for _r, _n, sid in wp13_tab_ids if sid == ""), 1)
    check("smartlead_tab_ids: the drift row's id is carried through untouched",
          [sid for _r, _n, sid in wp13_tab_ids if sid == "9999"], ["9999"])

    print("\nWP13: discover over the column-K grid")
    wp13_live_ids = {"4001", "4002", "4003"}
    discover_sl_ledger = Ledger("selftest-smartlead-discover", vocabulary=VOCABULARY)
    discover_sl_stg = discover_sl_ledger.stage("discover")
    wp13_surviving = _smartlead_discover_ids(discover_sl_stg, wp13_tab_ids, wp13_live_ids)
    dsl = discover_sl_stg.to_dict()
    dsl_reasons = [s["reason"] for s in dsl["stopped"]]
    check("discover(smartlead): three passes", dsl["passed"], 3)
    check("discover(smartlead): setup:no_smartlead_id exactly once",
          dsl_reasons.count("setup:no_smartlead_id"), 1)
    check("discover(smartlead): setup:tab_drift exactly once",
          dsl_reasons.count("setup:tab_drift"), 1)
    check("discover(smartlead) balances", discover_sl_ledger.balanced(), True)
    check("discover(smartlead): the three surviving ids are the three real ones",
          sorted(sid for _r, _n, sid in wp13_surviving), ["4001", "4002", "4003"])

    print("\nWP13: a shared column-K id no longer crashes discover (review fix)")
    # Two tab rows carrying the SAME Smartlead id — `campaign_reconcile`
    # already has a dedicated `check:shared_id` for exactly this state, and
    # `_smartlead_discover_ids` used to pass BOTH rows through (each one
    # individually present in `live_ids`), which then hit an uncaught
    # `LedgerError` the moment `smartlead_run`'s `configure_stg.arrive([sid
    # for ...])` saw the same id arrive twice.
    shared_tab_ids = [
        (2, "sales/a", "9001"),
        (3, "sales/b", "9001"),   # same id as row 2 — the shared-id row
        (4, "sales/c", "9002"),
    ]
    shared_live_ids = {"9001", "9002"}
    shared_ledger = Ledger("selftest-smartlead-shared-id", vocabulary=VOCABULARY)
    shared_stg = shared_ledger.stage("discover")
    shared_surviving = _smartlead_discover_ids(shared_stg, shared_tab_ids, shared_live_ids)
    shared_dict = shared_stg.to_dict()
    check("shared-id: no crash — a report-shaped dict comes back", bool(shared_dict), True)
    check("shared-id: exactly one setup:shared_smartlead_id stop",
          [s["reason"] for s in shared_dict["stopped"]], ["setup:shared_smartlead_id"])
    check("shared-id: the FIRST row claiming an id survives, the repeat does not",
          sorted(sid for _r, _n, sid in shared_surviving), ["9001", "9002"])
    check("shared-id: surviving ids are never duplicated — configure_stg.arrive is now safe",
          len(shared_surviving), len({sid for _r, _n, sid in shared_surviving}))
    check("shared-id discover balances", shared_ledger.balanced(), True)

    # ---- The remaining WP13 checks delegate to `fleet.smartlead_pool`
    # (WP13 U2's module, built in parallel in this same wave). If it isn't
    # present yet in this working tree, these checks cannot be verified —
    # reported plainly as a failure, per this file's rule against
    # re-implementing the rule locally, rather than silently skipped.
    try:
        from . import fleet as _fleet_probe  # noqa: F401,PLC0415
        _fleet_ready = True
    except ImportError as e:
        _fleet_ready = False
        ok = False
        print(f"FAIL WP13: tools.ingest.fleet not importable yet ({e}) — "
              f"the smartlead pool/configure checks below cannot run until "
              f"WP13 U2 lands fleet.py. Not re-implemented here on purpose "
              f"(the unit spec: 'exactly ONE place').", file=sys.stderr)

    if _fleet_ready:
        from .smartlead import to_account as _to_account  # noqa: PLC0415

        print("\nWP13: Smartlead pool (fixtures/wp13-accounts.json + wp13-warmup-stats.json)")
        fx_dir = Path(__file__).resolve().parent / "fixtures"
        wp13_raw_accounts = json.loads((fx_dir / "wp13-accounts.json").read_text())
        wp13_warmup = json.loads((fx_dir / "wp13-warmup-stats.json").read_text())
        wp13_accounts = {a["from_email"].strip().lower(): _to_account(a) for a in wp13_raw_accounts}
        wp13_pool_emails, wp13_pool_exclusions = active_pool(
            wp13_accounts, provider_name="smartlead", warmup=wp13_warmup, config={})
        wp13_pool_reasons = {e["email"]: e["reason"] for e in wp13_pool_exclusions}
        check("smartlead pool: exactly one admitted account (101)",
              wp13_pool_emails, ["pool-ok@nairon-pm.com"])
        check("smartlead pool: 102 suspended -> pool:connection_error",
              wp13_pool_reasons.get("suspended@nairon-pm.com"), "pool:connection_error")
        check("smartlead pool: 103 too few days -> pool:warmup_incomplete",
              wp13_pool_reasons.get("young@nairon-pm.com"), "pool:warmup_incomplete")
        check("smartlead pool: 104 bad reputation -> pool:warmup_incomplete",
              wp13_pool_reasons.get("badrep@nairon-pm.com"), "pool:warmup_incomplete")
        check("smartlead pool: 105 no sender name -> pool:no_sender_name",
              wp13_pool_reasons.get("noname@nairon-pm.com"), "pool:no_sender_name")
        check("smartlead pool: 106 no crm@ bcc -> pool:no_bcc",
              wp13_pool_reasons.get("nobcc@nairon-pm.com"), "pool:no_bcc")
        check("smartlead pool: 107 suspended beats nameless -> pool:connection_error",
              wp13_pool_reasons.get("suspended-noname@nairon-pm.com"), "pool:connection_error")
        check("smartlead pool: 108 warmup-stats fetch error -> pool:warmup_incomplete",
              wp13_pool_reasons.get("statserror@nairon-pm.com"), "pool:warmup_incomplete")
        # 2026-10-06: the signature rule follows the copy (Luka-delegated call).
        class _Spec:
            def __init__(self, stripped): self.signature_stripped = stripped
        check("copy_needs_signature: no token in any Live/Planning row -> not required",
              copy_needs_signature(["a", "b"], {"a": _Spec(False), "b": _Spec(False)}, {})[0], False)
        check("copy_needs_signature: one row with a token -> required",
              copy_needs_signature(["a", "b"], {"a": _Spec(False), "b": _Spec(True)}, {})[0], True)
        check("copy_needs_signature: a row with no readable section -> required (fail safe)",
              copy_needs_signature(["a", "c"], {"a": _Spec(False)}, {})[0], True)
        check("smartlead pool: 109 no signature -> pool:no_signature",
              wp13_pool_reasons.get("nosig@nairon-pm.com"), "pool:no_signature")
        check("smartlead pool: all 9 rows accounted for (1 admitted + 8 excluded)",
              len(wp13_pool_emails) + len(wp13_pool_exclusions), 9)
        # Luka 2026-10-09 ("keep microsoft out completely"): the config's
        # pool.platforms_allowed reaches fleet.smartlead_pool through here.
        # An OUTLOOK twin of the one admitted mailbox, identical otherwise.
        ok_raw = next(a for a in wp13_raw_accounts if a["from_email"] == "pool-ok@nairon-pm.com")
        ms_raw = dict(ok_raw, id=9101, from_email="pool-ok-ms@nairon-pm.com", type="OUTLOOK",
                      smtp_host="smtp.office365.com")
        g_raw = dict(ok_raw, type="GMAIL")   # the fixture carries no platform of its own
        both = dict(wp13_accounts, **{"pool-ok@nairon-pm.com": _to_account(g_raw),
                                      "pool-ok-ms@nairon-pm.com": _to_account(ms_raw)})
        both_warmup = dict(wp13_warmup, **{"pool-ok-ms@nairon-pm.com":
                                           wp13_warmup.get("pool-ok@nairon-pm.com")})
        g_only, g_excl = active_pool(both, provider_name="smartlead", warmup=both_warmup,
                                     config={"pool": {"platforms_allowed": ["google"]}})
        check("smartlead pool, platforms_allowed ['google']: the OUTLOOK twin is "
              "pool:platform_not_allowed, the Google one admitted",
              (g_only, {e["email"]: e["reason"] for e in g_excl}.get("pool-ok-ms@nairon-pm.com")),
              (["pool-ok@nairon-pm.com"], "pool:platform_not_allowed"))
        any_plat, _ = active_pool(both, provider_name="smartlead", warmup=both_warmup, config={})
        check("smartlead pool, no allow-list: the OUTLOOK twin is admitted (old behaviour)",
              any_plat, ["pool-ok-ms@nairon-pm.com", "pool-ok@nairon-pm.com"])
        from .fleet import load_config as _load_fleet_config  # noqa: PLC0415
        check("fleet_config.json: pool.platforms_allowed is exactly ['google']",
              _load_fleet_config().get("pool", {}).get("platforms_allowed"), ["google"])

        # ---- a minimal stand-in for SmartleadProvider exposing exactly the
        # surface `smartlead_run` calls, recording every write so the
        # empty-pool guard and the never-activate invariant are provable.
        class _FakeCampaign:
            def __init__(self, cid, senders=(), start=None):
                self.id = cid
                self.senders = tuple(senders)
                self.schedule = type("S", (), {"start": start})()

        class _FakeSmartlead:
            def __init__(self, accounts_map, campaign_ids, *, assign_ok=True,
                        readback_start=None):
                self._accounts = accounts_map
                self._campaign_ids = campaign_ids
                self._assign_ok = assign_ok
                self._readback_start = readback_start
                self.calls: list = []
                self.activate_calls = 0
                self.update_bodies: list[dict] = []
                self._assigned: dict[str, tuple] = {}

            def accounts(self, *, warmup_stats=True):
                self.calls.append(("accounts", warmup_stats))
                return self._accounts

            def campaigns(self):
                self.calls.append(("campaigns",))
                return [_FakeCampaign(cid) for cid in self._campaign_ids]

            def assign_accounts(self, cid, emails):
                self.calls.append(("assign_accounts", cid, tuple(emails)))
                if not self._assign_ok:
                    raise ValueError(f"assign_accounts: unresolved email(s) for {cid}")
                self._assigned[cid] = tuple(emails)

            def update_campaign(self, cid, patch):
                self.calls.append(("update_campaign", cid, dict(patch)))
                self.update_bodies.append(dict(patch))
                if "status" in patch:
                    raise ValueError("update_campaign refuses a 'status' key")
                return {"id": cid, "applied": patch, "unverified": []}

            def campaign(self, cid):
                self.calls.append(("campaign", cid))
                start = (self._readback_start if self._readback_start is not None
                        else self._campaign_ids.get(cid, {}).get("start"))
                return _FakeCampaign(cid, senders=self._assigned.get(cid, ()),
                                    start=start)

            def activate(self, cid, apply_change=None):
                self.activate_calls += 1

        print("\nWP13: empty-pool hard guard (Smartlead)")
        empty_accounts = {"a@x.com": _to_account({
            "id": 1, "from_email": "a@x.com", "is_suspended": True,
            "max_email_per_day": 12, "bcc": "luka+crm@riverwelldata.com"})}
        empty_provider = _FakeSmartlead(empty_accounts, {"4001": {}, "4002": {}, "4003": {}})
        empty_ledger = Ledger("selftest-smartlead-empty-pool", vocabulary=VOCABULARY)
        empty_result = smartlead_run(empty_provider, empty_ledger, wp13_grid,
                                     config={}, apply=False)
        empty_configure = empty_ledger.stage("configure").to_dict()
        check("empty-pool guard: zero assign_accounts/update_campaign calls",
              [c for c in empty_provider.calls if c[0] in ("assign_accounts", "update_campaign")],
              [])
        check("empty-pool guard: 3 x setup:no_active_senders",
              [s["reason"] for s in empty_configure["stopped"]],
              ["setup:no_active_senders"] * 3)
        check("empty-pool guard balances", empty_ledger.balanced(), True)

        print("\nWP13: happy path, a two-email pool")
        happy_raw = [
            {"id": 201, "from_email": "one@nairon-pm.com", "first_name": "One", "last_name": "Sender",
             "is_suspended": False, "max_email_per_day": 12, "warmup_status": "ACTIVE",
             "bcc": "luka+crm@riverwelldata.com", "signature": "One Sender"},
            {"id": 202, "from_email": "two@nairon-pm.com", "first_name": "Two", "last_name": "Sender",
             "is_suspended": False, "max_email_per_day": 12, "warmup_status": "ACTIVE",
             "bcc": "luka+crm@riverwelldata.com", "signature": "Two Sender"},
        ]
        happy_warmup = {"one@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 30},
                        "two@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 30}}
        # active_pool needs the warmup map built the way smartlead_run itself
        # builds it (from Account.raw["warmup_stats"]) — construct the
        # accounts here WITH warmup already folded in, matching what
        # `SmartleadProvider.accounts(warmup_stats=True)` would return.
        happy_accounts_with_warmup = {
            a["from_email"]: _to_account(a, happy_warmup.get(a["from_email"]))
            for a in happy_raw
        }
        happy_provider = _FakeSmartlead(happy_accounts_with_warmup,
                                        {"4001": {}, "4002": {}, "4003": {}})

        def _happy_campaign(cid):
            happy_provider.calls.append(("campaign", cid))
            # Position among SURVIVING campaigns (0,1,2), not the sheet row
            # number (2,3,4) - see the stagger-collision fix below.
            position = {"4001": 0, "4002": 1, "4003": 2}[cid]
            return _FakeCampaign(cid, senders=happy_provider._assigned.get(cid, ()),
                                 start=stagger_start_hour(position))
        happy_provider.campaign = _happy_campaign

        happy_ledger = Ledger("selftest-smartlead-happy", vocabulary=VOCABULARY)
        happy_result = smartlead_run(happy_provider, happy_ledger, wp13_grid,
                                     config={}, apply=False)
        happy_configure = happy_ledger.stage("configure").to_dict()
        assign_calls = [c for c in happy_provider.calls if c[0] == "assign_accounts"]
        check("happy path: assign_accounts called once per surviving campaign, full pool",
              sorted((cid, sorted(emails)) for _n, cid, emails in assign_calls),
              [("4001", ["one@nairon-pm.com", "two@nairon-pm.com"]),
               ("4002", ["one@nairon-pm.com", "two@nairon-pm.com"]),
               ("4003", ["one@nairon-pm.com", "two@nairon-pm.com"])])
        update_starts = {cid: patch["start_hour"] for _n, cid, patch in
                         [c for c in happy_provider.calls if c[0] == "update_campaign"]}
        # Keyed on POSITION among surviving campaigns (0,1,2 for
        # 4001/4002/4003 in tab order), not the raw sheet row (2,3,4) - see
        # the stagger-collision fix below.
        check("happy path: the schedule body carries the staggered start_hour per position",
              update_starts, {"4001": stagger_start_hour(0), "4002": stagger_start_hour(1),
                              "4003": stagger_start_hour(2)})
        check("happy path: all three campaigns pass", happy_configure["passed"], 3)
        check("happy path balances", happy_ledger.balanced(), True)

        print("\nWP13: read-back mismatch on --apply")
        mismatch_provider = _FakeSmartlead(happy_accounts_with_warmup,
                                           {"4001": {}, "4002": {}, "4003": {}})
        mismatch_provider.campaign = lambda cid: _FakeCampaign(
            cid, senders=mismatch_provider._assigned.get(cid, ()), start="23:59")
        mismatch_ledger = Ledger("selftest-smartlead-mismatch", vocabulary=VOCABULARY)
        mismatch_result = smartlead_run(mismatch_provider, mismatch_ledger, wp13_grid,
                                        config={}, apply=True)
        mismatch_configure = mismatch_ledger.stage("configure").to_dict()
        check("read-back mismatch: every campaign stops setup:patch_not_applied",
              [s["reason"] for s in mismatch_configure["stopped"]],
              ["setup:patch_not_applied"] * 3)
        check("read-back mismatch: the mismatched field is named in the report",
              mismatch_result["campaigns"]["4001"]["unverified_fields"], ["schedule.start"])
        check("read-back mismatch balances", mismatch_ledger.balanced(), True)

        print("\nWP13: a shared column-K id survives a full smartlead_run (review fix)")
        # End-to-end regression, one level up from the `_smartlead_discover_
        # ids` unit test above: two tab rows sharing a Smartlead id used to
        # survive `discover` (each individually present in `live_ids`) and
        # then crash `configure_stg.arrive([sid for ... in surviving])` with
        # an uncaught `LedgerError` — killing the run before any report was
        # written, AFTER the pool/schedule writes for earlier rows had
        # already landed. `campaigns_report[sid]` would also have silently
        # overwritten the first row's entry with the second's had the crash
        # not happened first.
        dup_header = ["name", "Status", "Instantly id", "niche", "sub-niche", "target_level",
                      "persona", "Employee_range", "use-case", "required vars",
                      "Smartlead id"]
        dup_rows = [
            ["sales/dup-a", "Planning"] + [""] * 8 + ["4001"],
            ["sales/dup-b", "Planning"] + [""] * 8 + ["4001"],  # same id as the row above
        ]
        dup_grid = [dup_header] + dup_rows
        dup_provider = _FakeSmartlead(happy_accounts_with_warmup, {"4001": {}})

        def _dup_campaign(cid):
            return _FakeCampaign(cid, senders=dup_provider._assigned.get(cid, ()),
                                 start=stagger_start_hour(0))
        dup_provider.campaign = _dup_campaign

        dup_ledger = Ledger("selftest-smartlead-shared-id-e2e", vocabulary=VOCABULARY)
        dup_result = smartlead_run(dup_provider, dup_ledger, dup_grid, config={}, apply=False)
        check("shared-id e2e: no crash — a result dict comes back", bool(dup_result), True)
        dup_discover = dup_ledger.stage("discover").to_dict()
        dup_configure = dup_ledger.stage("configure").to_dict()
        check("shared-id e2e: discover stops exactly the repeat row",
              [s["reason"] for s in dup_discover["stopped"]], ["setup:shared_smartlead_id"])
        check("shared-id e2e: configure only ever sees the id ONCE",
              dup_configure["arrived"], 1)
        check("shared-id e2e: the one surviving campaign is configured",
              dup_configure["passed"], 1)
        check("shared-id e2e: exactly one campaign in the report, never overwritten twice",
              list(dup_result["campaigns"].keys()), ["4001"])
        check("shared-id e2e balances", dup_ledger.balanced(), True)

        print("\nWP13: never-activate, across every smartlead_run path exercised above")
        total_activate_calls = (empty_provider.activate_calls + happy_provider.activate_calls
                                + mismatch_provider.activate_calls)
        check("provider.activate() was called zero times across every path",
              total_activate_calls, 0)
        all_bodies = (empty_provider.update_bodies + happy_provider.update_bodies
                     + mismatch_provider.update_bodies)
        check("no assembled update_campaign body ever carries a 'status' key",
              any("status" in b for b in all_bodies), False)

        print("\nWP13: _print_report survives a smartlead-shaped report")
        import contextlib  # noqa: PLC0415
        import io  # noqa: PLC0415
        smartlead_report = {
            "tool": "instantly_setup",
            "provider": "smartlead",
            "run_id": "selftest-print-report",
            "started": "2026-09-15T00:00:00+00:00",
            "ended": "2026-09-15T00:00:01+00:00",
            "stages": [_stage_report(happy_ledger.stage(n))
                      for n in ("pool", "discover", "configure")],
            "pool": happy_result["pool"],
            "campaigns": happy_result["campaigns"],
            "balanced": True,
        }
        printed_ok = True
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                _print_report(smartlead_report)
        except KeyError as e:
            printed_ok = False
            print(f"FAIL WP13: _print_report raised KeyError({e}) on a "
                  f"smartlead-shaped report", file=sys.stderr)
            ok = False
        check("_print_report does not KeyError on smartlead's flat schedule-patch "
              "'changed' shape", printed_ok, True)
        if printed_ok:
            check("_print_report renders the schedule patch instead of crashing",
                  "start_hour" in buf.getvalue(), True)

        print("\nWP13: stagger is keyed on position, never the raw sheet row "
              "(regression for the 33-distinct-starts-for-35-campaigns collision)")
        # Mirrors the real Campaigns tab: sparse rows 2..39 with blank lane
        # separators at three positions, so surviving campaigns are NOT at
        # consecutive sheet rows. Keying the stagger on the raw row number
        # (the pre-fix behaviour) wraps `% 36` and collides; keying on
        # position among survivors (the fix) never does, for any row span.
        sparse_header = ["name", "Status", "niche", "sub-niche", "target_level", "persona",
                         "Employee_range", "use-case", "required vars",
                         "note", "smartlead_id"]
        blank_rows = {26, 31, 36}
        sparse_ids = iter(range(7001, 7036))
        sparse_data_rows = []
        sparse_live_ids = set()
        for r in range(2, 40):  # rows 2..39: 38 rows, 3 blank -> 35 campaigns
            if r in blank_rows:
                blank_row = [""] * 11
                blank_row[1] = "Archieved"   # the live tab's separators carry a Status
                sparse_data_rows.append(blank_row)
            else:
                cid = str(next(sparse_ids))
                sparse_live_ids.add(cid)
                row = [""] * 11
                row[0] = f"row{r}"
                row[1] = "Planning"
                row[SMARTLEAD_ID_COL] = cid
                sparse_data_rows.append(row)
        sparse_grid = [sparse_header] + sparse_data_rows
        check("sparse fixture: exactly 35 campaign ids built", len(sparse_live_ids), 35)

        sparse_provider = _FakeSmartlead(happy_accounts_with_warmup,
                                         {cid: {} for cid in sparse_live_ids})
        sparse_ledger = Ledger("selftest-smartlead-sparse-stagger", vocabulary=VOCABULARY)
        sparse_result = smartlead_run(sparse_provider, sparse_ledger, sparse_grid,
                                      config={}, apply=False)
        sparse_starts = [c["changed"][0]["start_hour"]
                         for c in sparse_result["campaigns"].values()
                         if c["changed"]]
        check("35 surviving campaigns all get a schedule write",
              len(sparse_starts), 35)
        check("every one of the 35 staggered start times is distinct "
              "(no two campaigns share a start time on the shared pool)",
              len(set(sparse_starts)), 35)

        print("\nStatus (2026-09-30): Archived rows are never configured")
        from .campaign_reconcile import CURRENT_HEADER, resolve_layout  # noqa: PLC0415
        status_header = list(CURRENT_HEADER)
        st_layout = resolve_layout(status_header)
        st_name, st_status, st_sid = (st_layout.col("name"), st_layout.col("status"),
                                      st_layout.col("smartlead_id"))

        def _st_row(name, status, sid):
            cells = [""] * len(status_header)
            cells[st_name], cells[st_status], cells[st_sid] = name, status, sid
            return cells

        separator = [""] * len(status_header)
        separator[st_status] = "Archieved"
        status_grid = [
            status_header,
            _st_row("sales/old-a", "Archieved", "5001"),     # 2
            _st_row("sales/old-b", "archived", "5002"),      # 3
            separator,                                        # 4: lane separator
            _st_row("sales/live-a", "Live", "5003"),          # 5
            _st_row("sales/plan-a", "Planning", "5004"),      # 6
            _st_row("sales/blank-status", "", "5005"),        # 7: reads Planning
            _st_row("sales/plan-no-id", "Planning", ""),      # 8
            _st_row("li/podcast/L4/Owner/no-note", "Archieved", ""),   # 9
        ]
        active, archived_rows = smartlead_tab_split(status_grid)
        check("smartlead_tab_split: Live, Planning and blank-status rows are active",
              [(r, sid) for r, _n, sid in active],
              [(5, "5003"), (6, "5004"), (7, "5005"), (8, "")])
        check("smartlead_tab_split: 'Archieved'/'archived' rows are archived; the "
              "Status-only separator is not a row",
              [(r, sid) for r, _n, sid in archived_rows], [(2, "5001"), (3, "5002"), (9, "")])
        check("smartlead_tab_ids is the active list only",
              smartlead_tab_ids(status_grid), active)

        status_provider = _FakeSmartlead(
            happy_accounts_with_warmup, {cid: {} for cid in ("5001", "5002", "5003", "5004",
                                                             "5005")})
        status_ledger = Ledger("selftest-smartlead-status", vocabulary=VOCABULARY)
        status_result = smartlead_run(status_provider, status_ledger, status_grid,
                                      config={}, apply=False)
        status_discover = status_ledger.stage("discover").to_dict()
        check("discover stops every Archived row setup:archived",
              sorted(s["id"] for s in status_discover["stopped"]
                     if s["reason"] == "setup:archived"),
              ["row2:sales/old-a", "row3:sales/old-b", "row9:li/podcast/L4/Owner/no-note"])
        check("no pool assignment or schedule write ever names an archived campaign",
              [c for c in status_provider.calls
               if c[0] in ("assign_accounts", "update_campaign") and c[1] in ("5001", "5002")],
              [])
        check("Live and Planning campaigns (5003/5004/5005) are configured",
              sorted(status_result["campaigns"]), ["5003", "5004", "5005"])
        check("status run balances", status_ledger.balanced(), True)

        reordered = [list(reversed(r + [""] * (len(status_header) - len(r))))
                     for r in status_grid]
        check("a reversed-column grid splits identically (columns by header text)",
              smartlead_tab_split(reordered), (active, archived_rows))
        try:
            smartlead_tab_split([[h for h in status_header if h != "Status"]])
            check("a grid with no Status header raises", "no exception", "TabHeaderError")
        except ValueError as e:
            check("a grid with no Status header raises, naming it", "'Status'" in str(e), True)

        print("\nStatus: pm_campaigns (Instantly path) skips Archived rows and never "
              "falls back to the hardcoded dict because every row is archived")
        from unittest import mock  # noqa: PLC0415
        from . import campaign_reconcile as _cr  # noqa: PLC0415
        inst_grid = [status_header]
        for name, status, inst_id in (("sales/Ops/L3/Head/11-250/a", "Archieved", "i-arch"),
                                      ("sales/Ops/L3/Head/11-250/b", "Live", "i-live"),
                                      ("sales/Ops/L3/Head/11-250/c", "Planning", "i-plan")):
            cells = [""] * len(status_header)
            cells[st_name], cells[st_status] = name, status
            cells[st_layout.col("instantly_id")] = inst_id
            cells[st_layout.col("channel")] = "Email"
            inst_grid.append(cells)
        with mock.patch.object(_cr, "read_tab", lambda *a, **k: inst_grid):
            got = pm_campaigns()
        check("pm_campaigns: the Live and Planning Instantly ids only",
              got, {"i-live": "sales/Ops/L3/Head/11-250/b",
                    "i-plan": "sales/Ops/L3/Head/11-250/c"})
        all_archived = [inst_grid[0], inst_grid[1]]
        with mock.patch.object(_cr, "read_tab", lambda *a, **k: all_archived):
            got_none = pm_campaigns()
        check("pm_campaigns: an all-Archived tab configures nothing (no fallback)",
              got_none, {})

    return ok


# ──────────────────────────────────────────────────────────────── cli, Smartlead

def _main_smartlead(args) -> int:
    """The Smartlead branch of `main()`. Constructs `SmartleadProvider`
    directly from `.smartlead` (`provider._REGISTRY` gains its 'smartlead'
    entry in WP15), reads the `Smartlead id` column (by header text) off the
    live Campaigns tab, and delegates
    the whole run to `smartlead_run`."""
    from .smartlead import SmartleadProvider  # noqa: PLC0415

    sl_provider = SmartleadProvider(dry_run=not args.apply)
    if not sl_provider.api_key:
        print("SMARTLEAD_API_KEY not set (set -a && . ./.env && set +a)", file=sys.stderr)
        return 2

    try:
        from . import fleet  # noqa: PLC0415 - WP13 U2's module
    except ImportError as e:
        print(f"smartlead: tools.ingest.fleet is not available yet ({e}) — "
              f"WP13 U2 (fleet.py) has not landed in this working tree", file=sys.stderr)
        return 2

    try:
        config = fleet.load_config()
    except Exception as e:
        print(f"smartlead: fleet.load_config() failed ({type(e).__name__}: {e})", file=sys.stderr)
        return 2

    try:
        from .campaign_reconcile import read_tab  # noqa: PLC0415
        tab_grid = read_tab()
    except Exception as e:
        print(f"smartlead: could not read the Campaigns tab ({type(e).__name__}: {e})",
              file=sys.stderr)
        return 2

    started = datetime.now(timezone.utc).isoformat()
    ledger = Ledger("instantly_setup", vocabulary=VOCABULARY)

    try:
        # Columns by header text; a missing name/Status/Smartlead id header
        # refuses the run before any pool or schedule write.
        tab_ids, archived = smartlead_tab_split(tab_grid)
    except ValueError as e:
        print(f"smartlead: refusing to run: {e}", file=sys.stderr)
        return 2
    zero_ids = not any(sid for _row, _name, sid in tab_ids)
    print(f"smartlead: {len(tab_ids)} Live/Planning rows, {len(archived)} Archived rows "
          f"skipped")

    from . import copy_doc  # noqa: PLC0415
    args.copy_doc = args.copy_doc or copy_doc.COPY_DOC
    try:
        specs, copy_errors = copy_doc.parse_lenient(args.copy_doc)
    except Exception as e:  # unreadable doc: keep the signature rule on
        specs, copy_errors = {}, {"*": f"{type(e).__name__}: {e}"}
    require_signature, why = copy_needs_signature([n for _r, n, _s in tab_ids], specs, copy_errors)
    print(f"smartlead: mailbox signature {'required' if require_signature else 'not required'}"
          f" ({why}; copy {args.copy_doc})")

    result = smartlead_run(sl_provider, ledger, tab_grid, config=config, apply=args.apply,
                           require_signature=require_signature)
    result["require_signature"] = {"required": require_signature, "why": why,
                                   "copy_doc": args.copy_doc}

    ended = datetime.now(timezone.utc).isoformat()
    balanced = ledger.balanced()
    run_id = _run_stem(args.apply, args.label)
    report = {
        "tool": "instantly_setup",
        "provider": "smartlead",
        "run_id": run_id,
        "started": started,
        "ended": ended,
        "stages": [_stage_report(ledger.stage(n)) for n in ("pool", "discover", "configure")],
        "pool": result["pool"],
        "campaigns": result["campaigns"],
        "balanced": balanced,
    }

    if zero_ids:
        print("smartlead: no Live or Planning row carries a Smartlead id yet - "
              "campaign_reconcile has not written them; zero campaigns configured")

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
    # The zero-ids case is a correct, expected outcome (WP12's apply hasn't
    # landed yet), not a failure — exit 0 stays reserved for the ledger
    # balancing, which it does here.
    return 0


# ──────────────────────────────────────────────────────────────────────── cli

def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="instantly_setup", description=main.__doc__ or __doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    p.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    p.add_argument("--provider", choices=("instantly", "smartlead"), default=None,
                    help="which sending provider to configure (default: "
                         "SENDING_PROVIDER in .env, else instantly)")
    p.add_argument("--copy-doc", default=None,
                   help="the copy doc the Live/Planning rows were built from; decides "
                        "whether mailboxes need a signature (default: copy_doc.COPY_DOC)")
    p.add_argument("--label", default="instantly-setup",
                    help="run report filename is <today>-<label>[-apply].json "
                         "(default: instantly-setup) — pick a distinct label for a "
                         "same-day re-run so it doesn't overwrite the previous report")
    args = p.parse_args(argv)

    if args.selftest:
        ok = selftest()
        print("\nSELFTEST " + ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1

    chosen_provider = args.provider or _provider_mod.resolved_name()

    if chosen_provider == "smartlead":
        return _main_smartlead(args)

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
