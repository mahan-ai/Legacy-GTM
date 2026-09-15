"""
Pre-flight: is the campaign fit to send, is each person fit to receive.

Two halves, kept apart on purpose:

    judges    pure functions over the normalised `provider.Campaign` /
              `provider.Account`. No I/O, every rule has a test, and no
              judge ever learns which vendor is behind the campaign
              (WP10 \u00b7 context/process/10-smartlead-migration.md).
    fetchers  the few reads the judges need. They only fetch.

`dispatch.execute()` runs both gates on every call, dry run or apply: campaign
checks before any Attio read, lead checks after the routed people are loaded
and before anything is pushed. Refusal is per target. A campaign that fails a
check receives nobody (its segments stay queued). A lead that fails a check is
held in the queue and reported, except one already held by any campaign,
which is dequeued (nothing here could ever push it).

    python3 -m tools.ingest.preflight CAMPAIGN_ID [...]            # campaign checks
    python3 -m tools.ingest.preflight --routing routing.json       # campaign + lead checks

Every rule below came from a real send that went wrong. The delay rule is the
2026-09-07 bug ([0, 3, 5] sent steps 1 and 2 twenty minutes apart); the first
name rule is "Mitch Walters," opening a real email; the BCC rule is a campaign
whose sends never reached Attio.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime

from . import account_state
from . import instantly as instantly_mod
from . import provider as sending_provider
from .attio import Attio, AttioError
from .dispatch import (REQUIRED_BCC, Instantly, _email, _email_ok, lead_payload,
                       resolve_required, use_case_token)
from .provider import Account, Campaign, Step, Variant
from .qualify import load_icp, qualify
from .reasons import ACCOUNT_STATE_TO_GATE_CODE

EM_DASH = "\u2014"          # written as the escape so this file never contains one
HOOK_VAR = "outreach_hook"
COPY_PENDING = "COPY PENDING"
# `STATUS_NAME` is Instantly's own int -> Title map. Kept exactly as it was:
# instantly_setup.py still imports it and reads raw Instantly ints directly,
# and U1's provider coverage test compares it against instantly.STATUS_WORD.
STATUS_NAME = {0: "Draft", 1: "Active", 2: "Paused", 3: "Completed",
               4: "Running Subsequences", -99: "Account Suspended",
               -1: "Accounts Unhealthy", -2: "Bounce Protect"}
# Our own normalised words now (provider.Campaign.status), not Instantly's
# ints \u2014 the dict SHAPE is unchanged so both existing uses (`status not in
# SENDABLE_STATUS`, and a label lookup elsewhere) keep working unmodified.
SENDABLE_STATUS = {"active": "Active", "paused": "Paused"}
# Every word `provider.STATUSES` can carry, and the label a report shows for
# it. `judge_campaign` looks a campaign's status up here for `status_name`.
STATUS_LABEL = {"draft": "Draft", "active": "Active", "paused": "Paused",
               "completed": "Completed", "stopped": "Stopped",
               "unhealthy": "Accounts Unhealthy", "unknown": "Unknown"}
CHECKS = ("exists", "status", "delays", "bcc", "senders", "copy")
_VAR = re.compile(r"\{\{\s*([A-Za-z0-9_]+)")          # {{name}} and {{name|fallback}}
_BAD_FIRST = set(',;:/()"')

# \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 WP6b gate

# Bench re-verify window (decisions.md: "re-verify any benched email older
# than 30 days before dispatch"). Exactly 30 days passes; 31 fails.
STALE_VERIFICATION_DAYS = 30
# decisions.md 2026-09-14: "Instantly lead cap" \u2014 the workspace's own ceiling
# on leads held across every campaign, counted the way
# `instantly_leads_cleanup.py` already counts it (sum of `leads_count`).
WORKSPACE_LEAD_CAP = 25_000
HOOK_APPROVED = "approved"
# Instantly account `status`: no account in this workspace reads 1, but the
# API defines it as healthy alongside 3 (CLAUDE.md, "Instantly account
# status"). 2 is paused; every negative value is an error state.
HEALTHY_ACCOUNT_STATUS = (1, 3)


# ───────────────────────────────────────────────────────────────────── judges

def delays_ok(delays: list[int]) -> bool:
    """A step's delay is the days to wait AFTER that step (the Instantly MCP
    schema says "before"; it is wrong). So every step but the last needs a
    wait above 0 and the last must be 0. [3, 5, 0] is right; [0, 3, 5] sends
    the first two steps twenty minutes apart."""
    if not delays:
        return False
    return all(d > 0 for d in delays[:-1]) and delays[-1] == 0


def real_first_name(first: str | None) -> bool:
    """A single name token with at least one letter and no punctuation that
    only a full name or a scraper artefact would carry. "Mitch" yes;
    "Mitch Walters" and "Mitch," no; "Mary-Jane", "O'Neil", "J.R." yes."""
    if not first:
        return False
    s = first.strip()
    if not s or len(s.split()) != 1:
        return False
    if not any(ch.isalpha() for ch in s):
        return False
    return not any(ch in _BAD_FIRST for ch in s)


#           ── the WP10 compatibility shim (one wave, then deleted) ──
#
# `judge_campaign`, `copy_texts` and `copy_variables` are called by
# test_ingest.py and test_preflight.py with RAW Instantly dicts (those
# files are frozen for this package), and by real callers with the
# normalised `provider.Campaign`/`provider.Account`. `_as_campaign` and
# `_as_accounts` are the one place that duck-types between the two — exactly
# like the `instantly=` alias kept below. Every public judge calls the shim
# on entry; nothing else in this file ever touches a raw vendor dict except
# the one legacy read in `_legacy_delay_units`. WP11 updates the fakes in
# those test files and this shim goes away.

def _as_campaign(obj: "Campaign | dict | None") -> "Campaign | None":
    if obj is None:
        return None
    if isinstance(obj, Campaign):
        return obj
    return instantly_mod.to_campaign(obj)


def _as_accounts(obj):
    if obj is None:
        return None
    return {email: (acct if isinstance(acct, Account) else instantly_mod.to_account(acct))
            for email, acct in obj.items()}


def steps(campaign: "Campaign | dict | None") -> list[Step]:
    """Every step of the campaign's one sequence, in our normalised shape."""
    campaign = _as_campaign(campaign)
    return list(campaign.steps) if campaign is not None else []


def copy_texts(campaign: "Campaign | dict | None") -> list[tuple[int, int, str, str]]:
    """[(step_no, variant_no, "subject" | "body", text)] over enabled variants.
    Numbers are 1-based and count disabled variants too (a disabled variant's
    NUMBER is kept, its texts are skipped), so they match what a person sees
    in the sending platform's own editor — today's numbering must not move."""
    campaign = _as_campaign(campaign)
    out: list[tuple[int, int, str, str]] = []
    for step_no, step in enumerate(steps(campaign), 1):
        for variant_no, variant in enumerate(step.variants, 1):
            if variant.disabled:
                continue
            out.append((step_no, variant_no, "subject", variant.subject or ""))
            out.append((step_no, variant_no, "body", variant.body or ""))
    return out


def copy_variables(campaign: dict) -> set[str]:
    """Every {{variable}} the enabled copy references."""
    found: set[str] = set()
    for _, _, _, text in copy_texts(campaign):
        found.update(_VAR.findall(text))
    return found


# 2026-09-15 dry read of all 49 live campaigns (tools/ingest/CLAUDE.md,
# "Things that will bite you again"): {{accountSignature}} is Instantly's own
# sending-account signature and {{RANDOM | a | b}} is Instantly spintax —
# both are rendered by Instantly itself, never sent by us, and neither is a
# lead fact a Required-variables list should ever name.
NON_LEAD_COPY_TOKENS = {"accountSignature", "RANDOM"}


def copy_required_vars(campaign: dict) -> set[str]:
    """The subset of `copy_variables(campaign)` that are actual LEAD
    variables — everything the copy asks a lead's own facts to fill.

    Excludes `NON_LEAD_COPY_TOKENS` (rendered by Instantly itself) and any
    token that itself contains `|`: `_VAR` only ever captures the leading
    identifier up to the first non-word character, so today's regex can
    never actually return one, but a looser extraction (or a future
    campaign whose spintax has no `RANDOM` keyword, `{{Hi|Hey|Hello}}`)
    must not silently turn into a Required variable named after its first
    alternative.
    """
    return {v for v in copy_variables(campaign)
            if v not in NON_LEAD_COPY_TOKENS and "|" not in v}


def _blank(cid: str) -> dict:
    return {"name": None, "exists": False, "status": None, "status_name": None,
            "token": None, "has_bcc": False, "delays": [], "senders": 0,
            "uses_hook": False, "copy_required_vars": [],
            "checks": {k: False for k in CHECKS},
            "failures": [], "flags": [], "ok": False}


def _legacy_delay_units(campaign: "Campaign") -> list[str | None]:
    """The one legacy vendor-shaped read left in this module: `Step` carries
    no delay UNIT, only our own already-normalised `delay_after_days`, so
    the "delay_unit is hours, not days" flag can only be recovered by
    peeking at the raw dict the provider stashed on `campaign.raw`. A
    Smartlead-assembled `raw` has no `sequences` key at all, so this simply
    returns [] there and the flag never fires for a Smartlead campaign.
    WP11 removes this once `Step` carries its own unit guarantee."""
    raw = campaign.raw
    if not isinstance(raw, dict):
        return []
    seq = (raw.get("sequences") or [{}])[0].get("steps") or []
    return [s.get("delay_unit") for s in seq]


def judge_campaign(cid: str, campaign: "Campaign | dict | None",
                   accounts: "dict[str, Account] | dict[str, dict] | None") -> dict:
    """Is this campaign fit to receive anyone. `campaign` is the normalised
    `provider.Campaign` (None = not found); `accounts` is {email: Account},
    or None when they could not be fetched (sender names are then flagged as
    unchecked rather than failed). Judges the campaign in OUR OWN terms —
    this is the whole point of the provider interface: no judge here ever
    learns which vendor is behind the campaign it is looking at."""
    campaign = _as_campaign(campaign)
    accounts = _as_accounts(accounts)
    out = _blank(cid)
    if campaign is None:
        out["failures"] = ["campaign not found in Instantly"]
        return out

    name = campaign.name
    out.update({"name": name, "exists": True, "token": use_case_token(name)})
    out["checks"]["exists"] = True
    failures: dict[str, list[str]] = {k: [] for k in CHECKS}
    flags: list[str] = []

    out["status"] = campaign.status
    out["status_name"] = STATUS_LABEL.get(campaign.status, "Unknown")
    if campaign.status == "draft":
        # A campaign cloned by campaign_reconcile is born Draft and the
        # sending platform refuses to activate a campaign with no leads
        # assigned — so the only possible order is push leads into the
        # Draft, THEN activate it. Failing a never-sent Draft here made
        # that order impossible: dispatch would route around it forever,
        # waiting for an activation that itself waits on a push this check
        # refused. Draft is flagged, never failed (2026-09-15); Completed
        # and every other non-sendable status still fail exactly as before
        # — this branch only carves out draft.
        flags.append("preflight:draft_needs_activation")
    elif campaign.status not in SENDABLE_STATUS:
        # WP10 zero-behaviour-change: the pre-refactor message named
        # Instantly's raw status INT directly ("status is Completed (3);
        # must be Active (1) or Paused (2)"), and test_ingest.py's persisted-
        # report fixture asserts that exact string. `campaign.raw` still
        # carries that int for an Instantly-sourced campaign, so it is
        # reproduced from there; a provider with no such int (a future
        # Smartlead campaign, whose raw carries a status STRING) falls back
        # to the new, vendor-neutral wording — WP11 removes this branch once
        # nothing depends on the exact old text.
        raw_status = campaign.raw.get("status") if isinstance(campaign.raw, dict) else None
        if isinstance(raw_status, int) and raw_status in STATUS_NAME:
            failures["status"].append(
                f"status is {STATUS_NAME[raw_status]} ({raw_status}); "
                f"must be Active (1) or Paused (2)")
        else:
            failures["status"].append(
                f"status is {out['status_name']} ({campaign.status}); "
                f"must be Active or Paused")

    delays = [s.delay_after_days for s in campaign.steps]
    out["delays"] = delays
    if not delays_ok(delays):
        failures["delays"].append(
            f"step delays {delays}: every step but the last needs a wait above 0, "
            f"the last must be 0")
    units = _legacy_delay_units(campaign)
    for n, unit in enumerate(units[:-1], 1):
        if unit and unit != "days":
            flags.append(f"step {n} delay_unit is {unit}, not days")

    out["has_bcc"] = REQUIRED_BCC in campaign.bcc
    if not out["has_bcc"]:
        failures["bcc"].append(f"bcc_list lacks {REQUIRED_BCC}")

    senders = list(campaign.senders)
    out["senders"] = len(senders)
    if not senders:
        failures["senders"].append("email_list is empty: no sender accounts")
    elif accounts is None:
        flags.append("sender names not checked: accounts could not be fetched")
    else:
        for s in senders:
            acct = accounts.get(s.lower())
            if acct is None:
                failures["senders"].append(f"sender {s} not found in Instantly accounts")
            elif not acct.from_name:
                failures["senders"].append(
                    f"sender {s} has no first_name or last_name set in Instantly")

    for step_no, variant_no, kind, text in copy_texts(campaign):
        if step_no == 1 and kind == "subject" and not text.strip():
            failures["copy"].append(f"step 1 variant {variant_no} has an empty subject")
        if EM_DASH in text:
            failures["copy"].append(f"em dash in step {step_no} variant {variant_no} {kind}")
        if COPY_PENDING in text:
            # campaign_reconcile clones a content campaign with this
            # placeholder until its copy is approved; nobody may be pushed
            # into it (2026-09-15, all 35 tab rows live).
            failures["copy"].append(
                f"placeholder copy (COPY PENDING) in step {step_no} variant {variant_no} {kind}")

    out["uses_hook"] = HOOK_VAR in copy_variables(campaign)
    # The campaign's own required-from-copy facts, computed here (the raw
    # `campaign` object is already in hand — no second Instantly fetch)
    # so `dispatch.execute` can union it against the routing table's
    # `require` without re-deriving it or re-fetching the campaign.
    out["copy_required_vars"] = sorted(copy_required_vars(campaign))
    for k in CHECKS:
        if k != "exists":
            out["checks"][k] = not failures[k]
    out["failures"] = [f for k in CHECKS for f in failures[k]]
    out["flags"] = flags
    out["ok"] = not out["failures"]
    return out


@dataclass(frozen=True)
class Gates:
    """Run-level facts the WP6b lead checks need, which only the caller can
    know: which state each lead's account is in, whether the workspace lead
    cap has room, what "today" is (for aging a benched verification). A
    field left `None` means the fact was NOT FETCHED, so its check cannot
    run — never a convenience default that would make an unfetched fact
    silently pass. `check_leads` always builds one before judging a real
    batch; `gates=None` on `judge_lead`/`judge_batch` exists only so unit
    tests of the stand-alone, pre-WP6b rules keep working unchanged — see
    THE NON-BREAKING RULE at the top of this module."""
    today: date
    account_views: dict[str, "account_state.AccountView"] | None = None
    lead_cap: dict | None = None
    stale_days: int = STALE_VERIFICATION_DAYS
    # company id -> whether a CURRENTLY ACTIVE person at that account already
    # carries a Catch-all `email_verification` (decisions.md: catch-all is
    # "capped at one per account per cycle" — `judge_batch`'s own
    # `catch_all_kept` only ever sees leads from the SAME execute call, so it
    # cannot stop tomorrow's run from stacking a second Catch-all address
    # onto an account that already has one in flight). `None` means this was
    # NOT fetched, same convention as every other Gates field: the check
    # cannot run, never a silent pass. Populated by `fetch_account_views`'s
    # `catch_all_active_out` param off the same rows it already reads for
    # the account view itself — no extra request.
    catch_all_active: dict[str, bool] | None = None


def verification_age_days(person: dict, today: date) -> int | None:
    """Days since this person's `email_verification` value was set, or None
    when there is nothing to age. Reads the raw value entry's `active_from`
    directly — `Attio.value` only ever returns the option title, never the
    entry's metadata — and parses just the first 10 characters, the same
    tolerant ISO-prefix parse `account_state.as_date` uses."""
    entries = (person.get("values") or {}).get("email_verification") or []
    if not entries:
        return None
    active_from = entries[0].get("active_from")
    if not active_from:
        return None
    try:
        set_on = datetime.strptime(str(active_from)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (today - set_on).days


@dataclass
class Lead:
    """One person about to be pushed, with their company. `needs_hook` is
    true when the campaign copy references {{outreach_hook}}. `blocked` is
    set by the caller when it already knows this person will not go this run
    (`dispatch.cannot_go`: exhausted use cases, a missing Required variable);
    such a lead is judged like any other but never claims its company's
    one-per-company slot."""
    person: dict
    company: dict | None
    needs_hook: bool = False
    blocked: str | None = None

    @property
    def record_id(self) -> str:
        return Attio.record_id(self.person)

    @property
    def email(self) -> str | None:
        e = _email(self.person)
        return e.strip().lower() if e else None


def judge_lead(lead: Lead, *, icp: dict, in_campaigns: set[str],
               gates: Gates | None = None
               ) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(failures, flags) for one lead, each a list of (code, reason).
    The ICP rule is `qualify.qualify`, reused, never duplicated.

    `gates` carries the WP6b run-context facts (account state, bench
    freshness, hook review). Every check below is itself conditioned on
    `gates` (or one of its fields) being present, so calling this WITHOUT
    `gates` reproduces the exact pre-WP6b behaviour, byte for byte — the
    existing five checks above never change shape or order.
    """
    failures: list[tuple[str, str]] = []
    flags: list[tuple[str, str]] = []
    person = lead.person

    # The body Instantly would actually receive for this person. Built here
    # so every check below judges the SAME thing dispatch's push guard judges
    # (`dispatch.resolve_required`): one resolver, so a lead can never be
    # held here for a fact the guard thinks it has, or the reverse.
    payload = lead_payload(person, lead.company)

    # The rule is dispatch's `_email_ok`, reused: it is what decides who is
    # routable at all, so this only spells out which half failed.
    if not _email_ok(person):
        v = Attio.value(person, "email_verification")
        failures.append(("email", "no email address" if not lead.email
                         else f"email_verification is {v}, not Verified or Catch-all"))

    first = payload["first_name"]
    if not real_first_name(first):
        failures.append(("first_name", f"first_name {first!r} is not a single name"))

    if in_campaigns:
        failures.append(("in_campaign",
                         "already in a live campaign on this provider: "
                         + ", ".join(sorted(in_campaigns))))

    fails, icp_flags = qualify(lead.company, person, icp)
    failures.extend(("icp", f) for f in fails)
    flags.extend(("icp", f) for f in icp_flags)

    # `resolve_required`, not a second reading of the record: the push guard
    # answers "does this lead carry {{outreach_hook}}" the same way, so the
    # hook is a hold HERE or a `push:missing_variable` there, never both.
    hook = resolve_required(payload, HOOK_VAR)
    if lead.needs_hook and not hook:
        failures.append(("hook", "campaign copy uses {{outreach_hook}} and the person has none"))

    # ── WP6b: account state (account_state.py, via Gates.account_views) ──
    # Only runs when the caller actually fetched account views for this
    # batch and this lead has a company to look one up for — a companyless
    # lead has nothing here to check, same as the ICP rule above.
    if gates and gates.account_views is not None and lead.company is not None:
        company_id = Attio.record_id(lead.company)
        view = gates.account_views.get(company_id)
        if view is None:
            flags.append(("account_unknown",
                         f"account {company_id} was not in the fetched account views "
                         f"for this batch"))
        else:
            gate_code = ACCOUNT_STATE_TO_GATE_CODE.get(view.state)
            if gate_code:
                # 'In sequence', 'Exhausted' and 'Available' pass — the lead
                # in hand IS the emailable person an Exhausted account lacks.
                reason = f"account {view.state}: {view.reason}"
                if view.next_sweep is not None:
                    reason += f"; next sweep {view.next_sweep.isoformat()}"
                failures.append((gate_code, reason))
            else:
                # Review fix (2026-09-15): 'In sequence' (and 'Available'/
                # 'Exhausted') used to pass with no further check at all —
                # exactly the gap that let a run push a 5th active person
                # onto an account already at the 4-person cap, or a second
                # person into a slice already active there. `view.fillable`
                # is true for 'Available' and 'In sequence' alike (the two
                # states this branch can reach; Exhausted has nothing left
                # to cap or collide with). Mirrors `screen._account_codes`'s
                # already-fixed logic so the two gates cannot disagree about
                # what "room at this account" means.
                candidate_slice = Attio.value(person, "slice")
                if candidate_slice and view.slice_is_active(candidate_slice):
                    failures.append(("slice_active",
                                     f"slice {candidate_slice} already active at account "
                                     f"{company_id}"))
                elif view.at_cap:
                    failures.append(("account_cap",
                                     f"{len(view.active_person_ids)} already active at "
                                     f"account {company_id} (cap {account_state.ACCOUNT_CAP})"))
                elif (gates.catch_all_active and gates.catch_all_active.get(company_id)
                      and Attio.value(person, "email_verification") == "Catch-all"):
                    # Cross-run half of decisions.md's catch-all cap: a
                    # Catch-all person is ALREADY active at this account
                    # (from a previous run's push), so this run's Catch-all
                    # lead is the second in the same cycle — the thing
                    # `judge_batch`'s same-run-only `catch_all_kept` could
                    # never see.
                    failures.append(("catch_all_cap",
                                     f"a Catch-all address is already active at account "
                                     f"{company_id} this cycle (decisions.md: one per "
                                     f"account per cycle)"))

    # ── WP6b: stale bench verification (decisions.md: re-verify >30 days) ──
    # Only a benched person can go stale this way; someone not yet benched
    # hasn't been sitting on a verification result at all.
    if gates and Attio.value(person, "bench") is True:
        age = verification_age_days(person, gates.today)
        if age is None:
            flags.append(("verification_age_unknown",
                         "benched with no email_verification active_from to age"))
        elif age > gates.stale_days:
            failures.append(("stale_verification",
                             f"benched, email_verification set {age} days ago "
                             f"(limit {gates.stale_days}); re-verify before sending"))

    # ── WP6b: hook approval (decisions.md: hook review) ──
    # Only once the person actually HAS a hook — the `hook` check above
    # already owns the no-hook case and must keep firing first for that.
    if gates and lead.needs_hook and hook:
        status = Attio.value(person, "hook_status")
        if status != HOOK_APPROVED:
            failures.append(("hook_not_approved",
                             f"hook_status is {status!r}, must be 'approved' "
                             f"(decisions.md: hook review)"))

    return failures, flags


def judge_batch(leads: list[Lead], *, icp: dict,
                membership: dict[str, set[str]] | None,
                gates: Gates | None = None) -> dict:
    """Every lead judged, plus the batch-level rules: the workspace lead-cap
    guard, one person per company, and at most one Catch-all address per
    company. The first lead at a company that passes every other check and
    is not `blocked` by the caller is the one that goes; each later one is
    held. `membership` is {email: {campaign ids}} from Instantly, or None
    when it was not fetched (no key), in which case nobody is judged
    already-in-Instantly.

    `gates.lead_cap["over"]` refuses the WHOLE batch before any per-lead
    judging — the literal reading of decisions.md's workspace cap: a run
    that would push the workspace over 25,000 held leads is refused outright,
    never silently trimmed down to whatever headroom is left.

    WP10 note: no `Campaign` ever reaches this function or `judge_lead` — a
    lead is judged against ICP, account state and campaign membership, never
    against the campaign it would be pushed into, so there is nothing here
    for the provider refactor to change.
    """
    out = {"checked": len(leads), "failures": [], "flags": [],
           "membership_checked": membership is not None,
           "lead_cap": gates.lead_cap if gates else None,
           "gates_checked": gates is not None}

    if gates and gates.lead_cap and gates.lead_cap.get("over"):
        cap = gates.lead_cap
        reason = (f"batch refused: {cap['held']} leads held + {cap['incoming']} incoming "
                 f"would exceed the {cap['limit']} workspace cap ({cap['free']} free)")
        for lead in leads:
            out["failures"].append({"record_id": lead.record_id, "email": lead.email,
                                    "code": "lead_cap", "reason": reason})
        return out

    # company id -> Leads already admitted for that company THIS batch. Not a
    # single "first" slot any more (decisions.md 2026-09-14/2026-09-15: up to
    # `account_state.ACCOUNT_CAP` people per account, each a distinct slice)
    # — a company can now admit several leads in one run, so this has to
    # remember all of them, both to count room left and to check the next
    # arrival's slice against every one already kept.
    kept: dict[str, list[Lead]] = {}
    # Same shape as `kept` before it grew a list: a company's Catch-all slot
    # is a different limit (decisions.md: sent, capped at one per account per
    # cycle, tracked as its own state) — a company keeping several Verified
    # leads and a Catch-all lead in the same run is the Catch-all one
    # claiming its own slot, not the general account-cap slot.
    catch_all_kept: dict[str, Lead] = {}
    for lead in leads:
        in_campaigns = membership.get(lead.email, set()) if membership else set()
        failures, flags = judge_lead(lead, icp=icp, in_campaigns=in_campaigns, gates=gates)
        if lead.company is not None:
            company_id = Attio.record_id(lead.company)
            admitted = kept.setdefault(company_id, [])
            company_name = Attio.value(lead.company, "name") or company_id
            candidate_slice = Attio.value(lead.person, "slice")
            # A blank slice never collides with anything, including another
            # blank slice (`account_state.slices_collide`'s own rule) — an
            # unclassified person is never assumed to duplicate another
            # unclassified person just because neither has a slice yet.
            colliding = next(
                (a for a in admitted
                 if account_state.slices_collide(candidate_slice, Attio.value(a.person, "slice"))),
                None)
            active_here = 0
            if gates and gates.account_views is not None:
                view = gates.account_views.get(company_id)
                if view is not None:
                    active_here = len(view.active_person_ids)
            room = account_state.ACCOUNT_CAP - active_here - len(admitted)
            if colliding is not None:
                failures.append(("slice_collision",
                                 f"slice {candidate_slice!r} already kept at {company_name} "
                                 f"in this batch (kept {colliding.email})"))
            elif room <= 0:
                # Bare code `batch_account_cap`, never `account_cap` — that
                # bare code is already `judge_lead`'s own gate check against
                # CURRENTLY ACTIVE people (`gate:account_cap`), a different
                # question from this batch's own bookkeeping. `PREFLIGHT_CODE`
                # maps this one to `preflight:account_cap`.
                failures.append(("batch_account_cap",
                                 f"{active_here} already active + {len(admitted)} kept this "
                                 f"batch at {company_name} would exceed the account cap "
                                 f"({account_state.ACCOUNT_CAP})"))
            elif not failures and not lead.blocked:
                admitted.append(lead)

            if Attio.value(lead.person, "email_verification") == "Catch-all":
                ca_first = catch_all_kept.get(company_id)
                if ca_first is not None:
                    company_name = Attio.value(lead.company, "name") or company_id
                    failures.append(("catch_all_cap",
                                     f"second Catch-all address at {company_name} this run "
                                     f"(kept {ca_first.email})"))
                elif not failures and not lead.blocked:
                    catch_all_kept[company_id] = lead
        for bucket, items in (("failures", failures), ("flags", flags)):
            for code, reason in items:
                out[bucket].append({"record_id": lead.record_id, "email": lead.email,
                                    "code": code, "reason": reason})
    return out


# ─────────────────────────────────────────────────────────────────── fetchers

# `provider=` is the real parameter; `instantly=` is kept as a deprecated
# alias for one wave so every existing positional call (`fetch_campaigns(inst,
# cids)`, ...) keeps working unmodified while call sites migrate.

def fetch_campaigns(provider=None, cids: list[str] | None = None, *,
                    instantly=None) -> dict[str, "Campaign | None"]:
    provider = provider if provider is not None else instantly
    return {cid: _as_campaign(provider.campaign(cid)) for cid in dict.fromkeys(cids or [])}


def fetch_accounts(provider=None, *, instantly=None) -> "dict[str, Account] | None":
    provider = provider if provider is not None else instantly
    try:
        return _as_accounts(provider.accounts())
    except RuntimeError:
        return None


def fetch_membership(provider=None, emails: list[str] | None = None, *,
                     instantly=None) -> dict[str, set[str]]:
    # Prefer the Protocol name (`campaigns_holding`); fall back to
    # `leads_by_email` for the pre-WP10 test fakes (and InstantlyProvider,
    # which defines both). WP15 real bug fix: SmartleadProvider defines
    # `campaigns_holding` and has NO `leads_by_email` alias, so calling
    # `leads_by_email` unconditionally raised AttributeError on the very
    # first Smartlead dispatch.
    provider = provider if provider is not None else instantly
    fn = getattr(provider, "campaigns_holding", None) or getattr(provider, "leads_by_email", None)
    if fn is None:
        raise TypeError(
            f"{provider!r} exposes neither campaigns_holding nor leads_by_email")
    return fn(emails)


def _ref_ids(record: dict, slug: str) -> list[str]:
    """Every `target_record_id` a reference attribute points at. Same shape
    as `account_state._ref_ids` — copied, not imported, because that helper
    is private to a module this one already imports for its public API."""
    entries = (record.get("values") or {}).get(slug) or []
    return [e.get("target_record_id") for e in entries if e.get("target_record_id")]


def fetch_account_views(attio, companies: dict[str, dict], *,
                        today: date | None = None,
                        catch_all_active_out: dict[str, bool] | None = None) -> dict:
    """company record id -> `account_state.AccountView`, in TWO batched reads
    for the whole batch (`attio.referencing('people'|'campaign_enrollments',
    'company', ids, target_object='companies')`), then grouped by the
    company each row references and handed to `account_state.account_view`.

    Sized by the batch's companies, never by the CRM — two requests (each
    itself `$or`-batched by `attio.referencing`) cover every company in
    `companies`, however many people or enrollments they carry. Pure read:
    nothing here writes, and a company with no matching rows still gets an
    `AccountView` (Available or Exhausted, from an empty people/enrollment
    list) rather than being left out.

    `catch_all_active_out`, when given, is filled IN PLACE with company id
    -> whether a currently active person at that account already carries a
    Catch-all `email_verification` — the cross-run half of the catch-all
    cap `judge_lead` checks (see `Gates.catch_all_active`), read off the
    same `people_rows` this function already fetched, at no extra request.
    """
    today = today or date.today()
    ids = list(companies.keys())
    if not ids:
        return {}
    people_rows = attio.referencing("people", "company", ids, target_object="companies")
    enrollment_rows = attio.referencing("campaign_enrollments", "company", ids,
                                        target_object="companies")
    people_by_company: dict[str, list[dict]] = {cid: [] for cid in ids}
    for p in people_rows:
        for cid in _ref_ids(p, "company"):
            bucket = people_by_company.get(cid)
            if bucket is not None:
                bucket.append(p)
    enr_by_company: dict[str, list[dict]] = {cid: [] for cid in ids}
    for e in enrollment_rows:
        for cid in _ref_ids(e, "company"):
            bucket = enr_by_company.get(cid)
            if bucket is not None:
                bucket.append(e)
    views: dict[str, "account_state.AccountView"] = {}
    for cid, company in companies.items():
        people = people_by_company.get(cid, [])
        view = account_state.account_view(company, people, enr_by_company.get(cid, []),
                                          today=today)
        views[cid] = view
        if catch_all_active_out is not None:
            active_ids = set(view.active_person_ids)
            catch_all_active_out[cid] = any(
                Attio.record_id(p) in active_ids
                and Attio.value(p, "email_verification") == "Catch-all"
                for p in people
            )
    return views


def _legacy_lead_cap_shape(result: dict, incoming: int) -> dict:
    """Translates a pre-WP15 `provider.lead_cap()` result
    (`{limit, used, incoming, would_exceed}`, `InstantlyProvider`'s shape)
    into the current one (`{held, incoming, limit, free, would_be, over}`,
    `SmartleadProvider`'s shape and the one `judge_batch` reads). Called
    only when the result has no `over` key, so a provider already returning
    the current shape passes through untouched. `limit` of `None` (an
    unlimited-plan provider that still returned a dict instead of a clean
    `None`, if one ever did) leaves `free`/`over` as `None`/`False` rather
    than raising, matching this module's own "uncounted cap" posture
    elsewhere."""
    limit = result.get("limit")
    held = result.get("used", 0)
    inc = result.get("incoming", incoming)
    would_be = held + inc
    over = result.get("would_exceed")
    if over is None:
        over = would_be > limit if limit is not None else False
    return {"held": held, "incoming": inc, "limit": limit,
           "free": None if limit is None else max(limit - held, 0),
           "would_be": would_be, "over": over}


def fetch_lead_cap(provider=None, incoming: int = 0, *,
                   limit: int = WORKSPACE_LEAD_CAP, instantly=None) -> dict | None:
    """The workspace's lead-cap gate, provider-aware since WP15.

    Prefers `provider.lead_cap(incoming)` — the provider's OWN plan limit
    (Smartlead: `SMARTLEAD_LEAD_CAP`, `<= 0` meaning unlimited, design §1.4
    row 29) — when the provider exposes that method. A dict comes back
    verbatim plus a `"source"` key. A CLEAN `None` from that call is itself
    the answer ("this provider's plan has no ceiling") and is returned
    as-is, never treated as a cue to fall back to a different provider's
    cap (review fix, 2026-09-16: this used to fall through to the analytics
    path below on ANY non-dict result, including a genuine "no cap" answer
    — an unlimited-plan provider would silently get judged against
    Instantly's unrelated `WORKSPACE_LEAD_CAP` instead of going uncapped).
    Only a provider with NO `lead_cap` method at all, or one whose call
    raises `RuntimeError` (a transient read failure), falls through to
    today's pre-WP15 behaviour: workspace leads currently held by
    campaigns, counted the way `instantly_leads_cleanup.py` already counts
    them, summed against `WORKSPACE_LEAD_CAP` (Instantly's own 25,000,
    meaningless for a different provider's plan) — that fallback dict
    carries `"source": "analytics"`.

    Returns None when there is no API key, when neither path is available
    (a test double built before this check existed, say), when a provider
    with no `lead_cap` method also has no analytics method, or when every
    available read fails — the caller (`check_leads`) decides what an
    uncounted cap means; this function only ever reports what it could
    actually verify, and never raises out of a live `dispatch.execute()`
    (review fix, 2026-09-15: this read used to be unguarded, so a transient
    Instantly failure crashed the whole run before a report could be
    written — same posture `fetch_accounts` already takes for the same
    reason)."""
    provider = provider if provider is not None else instantly
    if not provider.api_key:
        return None

    lead_cap_fn = getattr(provider, "lead_cap", None)
    if lead_cap_fn is not None:
        try:
            result = lead_cap_fn(incoming)
        except RuntimeError:
            result = None
        else:
            if isinstance(result, dict):
                if "over" not in result:
                    # Review fix, 2026-09-16: `InstantlyProvider.lead_cap`
                    # still returns its pre-WP15 shape
                    # (`limit`/`used`/`incoming`/`would_exceed`) — the one
                    # this function itself computes below under
                    # `"source": "analytics"` — rather than the
                    # `held`/`incoming`/`limit`/`free`/`would_be`/`over`
                    # shape `judge_batch` actually reads. `instantly.py` is
                    # outside this package's file list, so the fix lives
                    # here, at the one seam every provider's `lead_cap`
                    # result already passes through: a legacy-shaped dict
                    # (no `over` key) is translated into the current shape
                    # before anything downstream sees it, instead of the
                    # cap gate silently reading `None` for `over` (batch
                    # admitted regardless of the workspace cap) and, on the
                    # rare run where it DID fire, `judge_batch`'s refusal
                    # string raising `KeyError` on the missing `held`/`free`.
                    result = _legacy_lead_cap_shape(result, incoming)
                return {**result, "source": "provider.lead_cap"}
            # A clean call that returned None means THIS PROVIDER says its
            # plan has no ceiling (Smartlead: `SMARTLEAD_LEAD_CAP <= 0`,
            # "Unlimited Smart", design §1.4 row 29) — that IS the answer,
            # never a cue to go measure against a different provider's cap
            # (review fix, 2026-09-16: this used to fall through to the
            # analytics path below, which sums THIS provider's own
            # `leads_count` against Instantly's 25,000 `WORKSPACE_LEAD_CAP`
            # — an unrelated ceiling for an unlimited plan).
            return None
        # Only a RuntimeError (a transient read failure) reaches here, and
        # falls through to the analytics path as a best-effort fallback.

    # `campaign_analytics` first (today's fakes and the live Instantly
    # client), then `analytics` (the provider.SendingProvider Protocol name)
    # — so either shape of client works with no call-site change.
    fetch = getattr(provider, "campaign_analytics", None) or getattr(provider, "analytics", None)
    if fetch is None:
        return None
    try:
        analytics = fetch()
    except RuntimeError:
        return None
    held = sum((c.get("leads_count") or 0) for c in analytics)
    would_be = held + incoming
    return {"held": held, "incoming": incoming, "limit": limit,
           "free": max(limit - held, 0), "would_be": would_be,
           "over": would_be > limit, "campaigns": len(analytics),
           "source": "analytics"}


def fleet_capacity(accounts) -> dict:
    """REPORTED, NEVER ENFORCED (decisions.md 2026-09-14: dispatch is
    independent of capacity; Instantly schedules and rolls over). Nothing
    here may ever produce a failure code — this is a read for the report,
    not a gate. `accounts` is `fetch_accounts`'s result: None means the
    fleet could not be read at all, reported as `checked: False` rather than
    guessed at as empty.

    Accepts EITHER shape (test_preflight.py still hand-builds raw dicts):
    a `provider.Account` reads `a.healthy`/`a.daily_limit` directly, with
    the paused/errored split taken from `a.raw.get('status')` (WP11 gives
    `Account` a normalised state of its own; until then this is the one
    other legacy read in the module, same spirit as `_legacy_delay_units`).
    A raw dict keeps today's code path byte for byte.

    Returns {checked, inboxes, healthy, paused, errored, daily_send_capacity}.
    """
    if accounts is None:
        return {"checked": False, "inboxes": 0, "healthy": 0, "paused": 0,
               "errored": 0, "daily_send_capacity": 0}
    healthy = paused = errored = 0
    daily_send_capacity = 0
    for acct in accounts.values():
        if isinstance(acct, Account):
            raw_status = acct.raw.get("status") if isinstance(acct.raw, dict) else None
            if acct.healthy:
                healthy += 1
                daily_send_capacity += acct.daily_limit or 0
            elif raw_status == 2:
                paused += 1
            else:
                errored += 1
        else:
            status = acct.get("status")
            if status in HEALTHY_ACCOUNT_STATUS:
                healthy += 1
                daily_send_capacity += acct.get("daily_limit") or 0
            elif status == 2:
                paused += 1
            else:
                errored += 1
    return {"checked": True, "inboxes": len(accounts), "healthy": healthy,
           "paused": paused, "errored": errored,
           "daily_send_capacity": daily_send_capacity}


# ─────────────────────────────────────────────────────────────────── assembly

def check_campaigns(provider=None, cids: list[str] | None = None, *, strict: bool,
                    instantly=None) -> dict[str, dict]:
    """Judge every campaign id once. Without an API key nothing can be
    verified: a dry run (strict=False) passes them through unverified, exactly
    as before; an apply run (strict=True) fails them all, because writing
    enrollment rows for a push that can never happen is the worse outcome."""
    provider = provider if provider is not None else instantly
    cids = list(dict.fromkeys(c for c in (cids or []) if c))
    if not provider.api_key:
        out = {}
        for cid in cids:
            j = _blank(cid)
            j["skipped"] = "INSTANTLY_API_KEY not set"
            if strict:
                j["failures"] = ["INSTANTLY_API_KEY not set: cannot verify the campaign"]
            j["ok"] = not strict
            out[cid] = j
        return out
    raw = fetch_campaigns(provider, cids)
    accounts = fetch_accounts(provider) if any(c is not None for c in raw.values()) else None
    return {cid: judge_campaign(cid, raw[cid], accounts) for cid in cids}


def check_leads(provider=None, leads: list[Lead] | None = None, *, icp: dict,
                gates: Gates | None = None, strict: bool = False, instantly=None) -> dict:
    """One membership fetch for the whole batch, then the judges.

    Builds a `Gates` when none is given, and fetches `lead_cap` from the
    provider when the given (or built) `Gates` doesn't already carry one.
    `strict` mirrors `check_campaigns`: when the cap could not be counted at
    all (no API key), every lead fails rather than passing through
    unweighed — writing enrollment rows for a push that cannot be verified
    is the worse outcome, the same posture `check_campaigns(strict=True)`
    already takes for a campaign it cannot verify.
    """
    provider = provider if provider is not None else instantly
    leads = leads or []
    if gates is None:
        gates = Gates(today=date.today())
    if gates.lead_cap is None and provider.api_key:
        gates = Gates(today=gates.today, account_views=gates.account_views,
                      lead_cap=fetch_lead_cap(provider, incoming=len(leads)),
                      stale_days=gates.stale_days,
                      catch_all_active=gates.catch_all_active)
    if not leads:
        return judge_batch([], icp=icp, membership=None, gates=gates)
    if strict and gates.lead_cap is None and not provider.api_key:
        reason = "INSTANTLY_API_KEY not set: cannot count workspace leads"
        out = {"checked": len(leads), "failures": [], "flags": [],
              "membership_checked": False, "lead_cap": None, "gates_checked": True}
        for lead in leads:
            out["failures"].append({"record_id": lead.record_id, "email": lead.email,
                                    "code": "lead_cap", "reason": reason})
        return out
    membership = None
    if provider.api_key:
        membership = fetch_membership(provider, [l.email for l in leads if l.email])
    return judge_batch(leads, icp=icp, membership=membership, gates=gates)


def report(campaigns: dict[str, dict], leads: dict | None, *,
          capacity: dict | None = None) -> dict:
    if leads is None:
        leads = {"checked": 0, "skipped": "no routing given, lead checks skipped",
                 "failures": [], "flags": [], "membership_checked": False,
                 "lead_cap": None, "gates_checked": False}
    ok = all(c["ok"] for c in campaigns.values()) and not leads["failures"]
    return {"ok": ok, "campaigns": campaigns, "leads": leads,
           "lead_cap": leads.get("lead_cap"), "capacity": capacity}


# ──────────────────────────────────────────────────────────────────────── cli

def main(argv: list[str] | None = None) -> int:
    """
        python3 -m tools.ingest.preflight CAMPAIGN_ID [...]
        python3 -m tools.ingest.preflight --routing routing.json [CAMPAIGN_ID ...]

    Read-only by construction. With --routing, a dry-run execute IS the lead
    pre-flight, so that is what runs; stdout is pure JSON, progress goes to
    stderr. Exit 0 when everything passes, 1 on any failure, 2 when it could
    not run.
    """
    import argparse
    p = argparse.ArgumentParser(prog="preflight", description=main.__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("campaign_ids", nargs="*", help="Instantly campaign ids to check")
    p.add_argument("--routing", help="routing JSON: also check the people it would push")
    args = p.parse_args(argv)
    if not args.campaign_ids and not args.routing:
        p.error("give at least one CAMPAIGN_ID or --routing")

    # This on-demand CLI must obey `SENDING_PROVIDER` exactly like `dispatch
    # execute` does, since its job is to answer "is this campaign fit to
    # send" for whatever platform is actually configured to send it. The
    # default ("instantly") case still constructs through this module's own
    # `Instantly` name rather than the factory, because that name is the
    # seam every existing `_swap(preflight, Instantly=...)` test double
    # patches (test_ingest.py); any OTHER resolved name goes through the
    # shared factory, so a real switch is never silently ignored — see
    # `provider.resolved_name`'s docstring for why the split exists.
    _chosen = sending_provider.resolved_name()
    inst = (Instantly(dry_run=True) if _chosen == "instantly"
           else sending_provider.get(dry_run=True, name=_chosen))
    if not inst.api_key:
        missing = "INSTANTLY_API_KEY" if inst.name == "instantly" else f"{inst.name.upper()}_API_KEY"
        print(json.dumps({"ok": False, "error": f"{missing} not set"}))
        return 2

    if args.routing:
        from .dispatch import Dispatcher
        with open(args.routing) as f:
            routing = json.load(f)
        try:
            attio = Attio(dry_run=True)
        except AttioError as e:          # no ATTIO_API_KEY: same shape as the Instantly case
            print(json.dumps({"ok": False, "error": str(e)}))
            return 2
        d = Dispatcher(attio, inst)
        rep = d.execute(routing, progress=lambda m: print(f"  [{m}]", file=sys.stderr))["preflight"]
        extra = [c for c in args.campaign_ids if c not in rep["campaigns"]]
        rep["campaigns"].update(check_campaigns(inst, extra, strict=True))
        rep = report(rep["campaigns"], rep["leads"])
    else:
        rep = report(check_campaigns(inst, list(dict.fromkeys(args.campaign_ids)), strict=True),
                     None)
    print(json.dumps(rep, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
