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

import inspect
import json
import re
import sys
from dataclasses import dataclass, field, replace
from datetime import date, datetime

from . import account_state
from . import instantly as instantly_mod
from . import sales_send
from . import provider as sending_provider
from . import render_linkedin
from .attio import Attio, AttioError
from .dispatch import (REQUIRED_BCC, Instantly, _email, _email_ok, lead_payload,
                       resolve_required, use_case_token)
from .normalize import not_a_person
from .provider import Account, Campaign, Step, Variant
from .qualify import load_icp, qualify
from .reasons import ACCOUNT_STATE_TO_GATE_CODE

# tools.linkedin is a sibling top-level package (tools/linkedin/), not a
# submodule of tools.ingest — an ABSOLUTE import, never a relative `.`. No
# cycle risk: timezones.py is pure data plus two small functions with zero
# imports from tools.ingest.
from tools.linkedin import timezones as li_timezones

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
# {{name}} and {{name|fallback}} — the syntax of every channel's copy: the
# email copy, and the LinkedIn engine's copy doc
# (copy_doc.LINKEDIN_COPY_DOC, context/strategy/linkedin-copy-2026-10.md, rendered by
# `render_linkedin._VAR_RE`).
_VAR = re.compile(r"\{\{\s*([A-Za-z0-9_]+)")
_BAD_FIRST = set(',;:/()"')
# decisions.md 2026-09-16: 2 people per account per 14 days on LinkedIn
# (Email keeps `account_state.ACCOUNT_CAP`, 4). `judge_batch`'s own
# same-run bookkeeping reads this per lead.channel; `judge_lead`'s gate
# check against CURRENTLY ACTIVE people (account_state.AccountView) is
# unchanged and channel-blind, per 11-linkedin-heyreach.md's own "account
# state gates ... run unchanged" instruction.
CHANNEL_ACCOUNT_CAP = {"Email": account_state.ACCOUNT_CAP, "LinkedIn": 2}
# decisions.md 2026-09-16: the same 2-per-account rule is stated as "per 14
# days" for LinkedIn (Email's own window is `account_state.REPLY_WINDOW_DAYS`
# plus its cooldown, computed by `account_state.account_view` itself — a
# LinkedIn enrollment has no such view yet, so `fetch_account_views`'
# `linkedin_active_out` counts inside this fixed window directly).
LINKEDIN_ACCOUNT_WINDOW_DAYS = 14

# \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 WP6b gate

# Bench re-verify window (decisions.md: "re-verify any benched email older
# than 30 days before dispatch"). Exactly 30 days passes; 31 fails.
STALE_VERIFICATION_DAYS = 30
# decisions.md 2026-09-14: "Instantly lead cap" \u2014 the workspace's own ceiling
# on leads held across every campaign, counted the way
# `instantly_leads_cleanup.py` already counts it (sum of `leads_count`).
WORKSPACE_LEAD_CAP = 25_000
HOOK_APPROVED = "approved"
# The human-readable reason for each bare code `Lead.campaign_codes` can
# carry — `judge_campaign`'s own docstring names the two codes; the text
# here is what a run report actually prints for the held person.
CAMPAIGN_CODE_REASON = {
    "no_seat": "the campaign has no connected sender seat assigned",
    "sequence_missing": "the campaign's sequence is shorter than a "
                        "connection request plus one message",
    # WPU9: the governor's own peek (raw['seatCapacity']['canPace']) found
    # the seat structurally unable to send another order today. The
    # dynamic vendor reason (whatever `seatCapacity['reason']` actually
    # says) rides in the campaign's own judged dict (`out['flags']`,
    # `out['seat_capacity']`) for reporting — this fixed sentence is what a
    # held PERSON's row reports, mirroring `no_seat`/`sequence_missing`'s
    # own fixed-text precedent exactly.
    "seat_cannot_pace": "the seat cannot possibly pace another send today "
                       "(governor peek: seatCapacity.canPace is false)",
}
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


def real_first_name(first: str | None, full_name: str | None = None) -> bool:
    """A single name token with at least one letter and no punctuation that
    only a full name or a scraper artefact would carry. "Mitch" yes;
    "Mitch Walters" and "Mitch," no; "Mary-Jane", "O'Neil", "J.R." yes.
    Template text ("undefined", "null", "none") no. Initials of 2-3 capitals
    are held only when another given name follows them in `full_name`:
    "WL" of "WL Bill Sisson" no (the email opened "Hi WL"), "AJ" of
    "AJ Smith" yes. A `full_name` that is not one person ("John Doe",
    "Circle Point Homes", two people) no (bug sweep 2026-10-09 #11)."""
    if not first:
        return False
    s = first.strip()
    if not s or len(s.split()) != 1:
        return False
    if not any(ch.isalpha() for ch in s):
        return False
    if s.lower() in ("undefined", "null", "none") or not_a_person(full_name):
        return False
    tokens = (full_name or "").split()
    if (2 <= len(s) <= 3 and s.isalpha() and s.isupper()
            and len(tokens) >= 3 and tokens[0] == s):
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


def copy_variables(campaign: dict, *, channel: str = "Email") -> set[str]:
    """Every variable the enabled copy references, in `{{name}}` syntax —
    the one syntax every channel's copy is written in (Smartlead's
    doubled-brace convention, and the LinkedIn engine's copy doc, rendered
    by `render_linkedin`). `channel` is kept for signature stability; it no
    longer changes the pattern. Every caller (`judge_campaign`,
    `copy_required_vars`) reads the same syntax through here."""
    found: set[str] = set()
    for _, _, _, text in copy_texts(campaign):
        found.update(_VAR.findall(text))
    return found


# 2026-09-15 dry read of all 49 live campaigns (tools/ingest/CLAUDE.md,
# "Things that will bite you again"): {{accountSignature}} is Instantly's own
# sending-account signature and {{RANDOM | a | b}} is Instantly spintax —
# both are rendered by Instantly itself, never sent by us, and neither is a
# lead fact a Required-variables list should ever name.
# `sender_first_name` joined 2026-09-16: the LinkedIn copy's sender variable
# (the approved LinkedIn copy, copy_doc.LINKEDIN_COPY_DOC,
# uses it to have each seat sign as itself; the engine order renders it from
# the campaign's assigned seat, `judge_campaign`'s `sender_first_name`) —
# never a lead fact, so without this every LinkedIn lead would be held
# `push:missing_variable` for something dispatch never reads off the person.
NON_LEAD_COPY_TOKENS = {"accountSignature", "RANDOM", "sender_first_name"}


def copy_required_vars(campaign: dict, *, channel: str = "Email") -> set[str]:
    """The subset of `copy_variables(campaign, channel=channel)` that are
    actual LEAD variables — everything the copy asks a lead's own facts to
    fill.

    Excludes `NON_LEAD_COPY_TOKENS` (rendered by the sending platform
    itself, never a lead fact) and any token that itself contains `|`:
    `_VAR` only ever captures the leading identifier up to the first
    non-word character, so today's regex can never actually return one, but
    a looser extraction (or a future campaign whose spintax has no `RANDOM`
    keyword, `{{Hi|Hey|Hello}}`) must not silently turn into a Required
    variable named after its first alternative.
    """
    return {v for v in copy_variables(campaign, channel=channel)
            if v not in NON_LEAD_COPY_TOKENS and "|" not in v}


def _blank(cid: str) -> dict:
    return {"name": None, "exists": False, "status": None, "status_name": None,
            "token": None, "has_bcc": False, "delays": [], "senders": 0,
            "uses_hook": False, "copy_required_vars": [],
            # Sales hook x magnet: the copy carries the per-lead variables
            # ({{subject_1}}, {{email_1}}, ...), so dispatch sends the
            # approved review_email (`dispatch.lead_payload(per_lead=True)`).
            "per_lead_copy": False,
            "checks": {k: False for k in CHECKS},
            "failures": [], "flags": [], "ok": False,
            "channel": "Email", "blocking_codes": [],
            # WPU9: JSON-safe facts a LinkedIn campaign carries for the
            # Unipile engine order — never the raw dataclass (this dict
            # rides straight into `report.preflight.campaigns`, which
            # `json.dumps` would choke on). See `judge_campaign`'s own
            # comment where these are set.
            "sender_ids": [], "sender_first_name": None,
            "steps": [], "seat_capacity": None, "schedule": None}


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
                   accounts: "dict[str, Account] | dict[str, dict] | None", *,
                   channel: str = "Email") -> dict:
    """Is this campaign fit to receive anyone. `campaign` is the normalised
    `provider.Campaign` (None = not found); `accounts` is {email: Account},
    or None when they could not be fetched (sender names are then flagged as
    unchecked rather than failed). Judges the campaign in OUR OWN terms —
    this is the whole point of the provider interface: no judge here ever
    learns which vendor is behind the campaign it is looking at.

    `channel` selects which checks apply (11-linkedin-heyreach.md §1). For
    `channel == "LinkedIn"`: the bcc check, `delays_ok`, the step-1-empty-
    subject check and the legacy delay-unit flag are all SKIPPED — a
    LinkedIn message has no subject (`Variant.subject` always reads '' for
    a LinkedIn campaign, so the empty-subject check would fail every one of
    them), LinkedIn has no BCC concept, and the step cadence belongs to the
    LinkedIn engine (context/process/12-linkedin-engine-prd.md), never to
    this module's after-semantics `delays_ok`. The em-dash and
    `COPY PENDING` copy checks, and the not-found / non-sendable-status
    failures, are kept UNCHANGED for both channels.

    Seats and sequence length are LinkedIn-only facts with nowhere to fail
    quietly: they are recorded in `blocking_codes` (bare codes), NEVER in
    `failures`, and never flip `ok` to False — the exact precedent
    `preflight:draft_needs_activation` already set for Draft. Why: a
    campaign that fails pre-flight outright is dropped from `live_plan` and
    every person it would have held dies anonymously at the `route` stage,
    with no row anywhere naming them. Recording `no_seat`/`sequence_missing`
    as `blocking_codes` instead keeps the campaign routable — every one of
    its leads still reaches `preflight`, where `Lead.campaign_codes` (the
    caller's job to compute) turns each into its own
    `preflight:no_seat`/`preflight:sequence_missing` row naming the actual
    person held. Nothing is ever pushed either way; only the reason a held
    person's row gives changes from "vanished before dispatch" to "named,
    with a real cause."
    """
    campaign = _as_campaign(campaign)
    accounts = _as_accounts(accounts)
    out = _blank(cid)
    out["channel"] = channel
    is_linkedin = channel == "LinkedIn"
    blocking_codes: list[str] = []
    if campaign is None:
        out["failures"] = ["campaign not found in Instantly"]
        out["blocking_codes"] = blocking_codes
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
    if not is_linkedin:
        if not delays_ok(delays):
            failures["delays"].append(
                f"step delays {delays}: every step but the last needs a wait above 0, "
                f"the last must be 0")
        units = _legacy_delay_units(campaign)
        for n, unit in enumerate(units[:-1], 1):
            if unit and unit != "days":
                flags.append(f"step {n} delay_unit is {unit}, not days")
    # `sequence_missing`: a connection request plus at least one message —
    # the LinkedIn campaign's steps must number two or more.
    if is_linkedin and len(campaign.steps) < 2:
        blocking_codes.append("sequence_missing")

    out["has_bcc"] = REQUIRED_BCC in campaign.bcc
    if not is_linkedin and not out["has_bcc"]:
        failures["bcc"].append(f"bcc_list lacks {REQUIRED_BCC}")

    senders = list(campaign.senders)
    out["senders"] = len(senders)
    if is_linkedin:
        # `no_seat`: no assigned seat at all, or (when `accounts` was
        # actually fetched AND came back non-empty) not one of the
        # assigned seats resolves to a healthy `Account`. Neither
        # `accounts is None` (not fetched) NOR `accounts == {}` (fetched,
        # answered zero) fires this on its own — same "unchecked, not
        # failed" posture the Email sender-name check already takes just
        # below. An empty seat read is never treated as "confirmed no
        # healthy seat" — doing so once turned a vendor read quirk into
        # `no_seat` on every LinkedIn campaign, every run, blocking every
        # LinkedIn push (2026-09-17 fix).
        no_seat = not senders
        if senders and accounts:
            no_seat = not any(
                (acct := accounts.get(s.lower())) is not None and acct.healthy
                for s in senders
            )
        elif senders and not accounts:
            flags.append("seat health not checked: accounts could not be fetched")
        if no_seat:
            blocking_codes.append("no_seat")
    elif not senders:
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

    # WPU9: JSON-safe campaign facts for the Unipile engine order — the
    # sender pool's own ids/first-name and the flattened step/variant
    # bodies, all straight off the already-fetched `campaign` object, so
    # `dispatch.py` never needs a second live fetch to build an order.
    out["sender_ids"] = list(senders)
    if campaign.schedule is not None:
        # `days`/`source` joined `start`/`end`/`timezone` here (WPU9 review
        # fix) — `dispatch.engine_order_facts` builds the Unipile order's
        # `campaignWindow` straight off this dict, and `orderValidator`/
        # `parseCampaignWindow` (tools/linkedin/convex/http.ts, orders.ts)
        # require ALL FOUR of `startLocal`/`endLocal`/`days`/`source`, never
        # just the two this dict used to carry. `campaign.schedule.raw` is
        # the engine's own untouched `sendWindow` (`to_campaign`'s own
        # docstring: the engine always resolves a blank window before this
        # function ever sees it, PRD F5/G1), so `days`/`source` are read off
        # it rather than invented here.
        out["schedule"] = {"start": campaign.schedule.start, "end": campaign.schedule.end,
                           "timezone": campaign.schedule.timezone,
                           "days": list(campaign.schedule.days),
                           "source": (campaign.schedule.raw or {}).get("source")}
    if is_linkedin and senders and accounts:
        for s in senders:
            acct = accounts.get(s.lower())
            if acct is not None and acct.healthy and acct.from_name:
                out["sender_first_name"] = acct.from_name.strip().split()[0]
                break
    out["steps"] = [
        {"delay_after_days": s.delay_after_days,
         "variants": [{"subject": v.subject, "body": v.body, "disabled": v.disabled}
                      for v in s.variants]}
        for s in campaign.steps
    ]

    # `preflight:seat_cannot_pace` (WPU9, PRD §10.2 WPU9): a CAMPAIGN-level
    # blocking fact, the exact precedent `no_seat`/`sequence_missing`
    # already set two sections up — the governor's own peek
    # (`raw['seatCapacity']['canPace']`) said this seat cannot possibly
    # pace another send today. `blocking_codes`, never `failures`: the
    # campaign stays routable so its people still reach `preflight` and
    # can be named (`judge_campaign`'s own docstring, above, explains the
    # full "no_seat" precedent this mirrors). The vendor's own reason text
    # rides in `out['flags']`/`out['seat_capacity']` for the report; the
    # FIXED sentence a held person's row actually gets is
    # `CAMPAIGN_CODE_REASON['seat_cannot_pace']`, same posture as the two
    # codes it mirrors.
    if is_linkedin:
        raw = campaign.raw if isinstance(campaign.raw, dict) else {}
        seat_capacity = raw.get("seatCapacity")
        if isinstance(seat_capacity, dict):
            out["seat_capacity"] = seat_capacity
            if seat_capacity.get("canPace") is False:
                blocking_codes.append("seat_cannot_pace")
                flags.append(f"seat_cannot_pace: {seat_capacity.get('reason') or 'seat cannot pace today'}")

    for step_no, variant_no, kind, text in copy_texts(campaign):
        if not is_linkedin and step_no == 1 and kind == "subject" and not text.strip():
            failures["copy"].append(f"step 1 variant {variant_no} has an empty subject")
        if EM_DASH in text:
            failures["copy"].append(f"em dash in step {step_no} variant {variant_no} {kind}")
        if COPY_PENDING in text:
            # campaign_reconcile clones a content campaign with this
            # placeholder until its copy is approved; nobody may be pushed
            # into it (2026-09-15, all 35 tab rows live).
            failures["copy"].append(
                f"placeholder copy (COPY PENDING) in step {step_no} variant {variant_no} {kind}")

    out["uses_hook"] = HOOK_VAR in copy_variables(campaign, channel=channel)
    # The campaign's own required-from-copy facts, computed here (the raw
    # `campaign` object is already in hand — no second Instantly fetch)
    # so `dispatch.execute` can union it against the routing table's
    # `require` without re-deriving it or re-fetching the campaign.
    out["copy_required_vars"] = sorted(copy_required_vars(campaign, channel=channel))
    out["per_lead_copy"] = (not is_linkedin
                            and sales_send.uses_per_lead_copy(out["copy_required_vars"]))
    for k in CHECKS:
        if k != "exists":
            out["checks"][k] = not failures[k]
    out["failures"] = [f for k in CHECKS for f in failures[k]]
    out["flags"] = flags
    out["blocking_codes"] = blocking_codes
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
    # company id -> number of currently active LinkedIn people at that
    # account, inside `LINKEDIN_ACCOUNT_WINDOW_DAYS` (decisions.md
    # 2026-09-16: 2 per account per 14 days on LinkedIn). Same `None`
    # convention as every other field here: not fetched, so the LinkedIn
    # half of `judge_batch`'s per-(company, channel) cap cannot count
    # already-active people and treats `active_here` as 0 for that lead —
    # never a silent pass, since the batch's OWN admissions still count
    # against `CHANNEL_ACCOUNT_CAP["LinkedIn"]`. Populated by
    # `fetch_account_views`'s `linkedin_active_out` param off the same
    # `enrollment_rows` that function already reads — no extra request.
    linkedin_active: dict[str, int] | None = None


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


def linkedin_key(url: str | None) -> str | None:
    """Normalises a LinkedIn profile URL for MEMBERSHIP MATCHING ONLY — never
    for what actually gets pushed. `01-crm-schema.md` requires the `www.` to
    survive a push byte-for-byte, so this never touches the value that gets
    sent, only a lookup key derived from it. Strip, lowercase, strip ONE trailing '/'.
    Nothing more — no scheme rewrite, no further canonicalisation — so it
    cannot silently fold two genuinely different profiles together."""
    if not url:
        return None
    key = url.strip().lower()
    if key.endswith("/"):
        key = key[:-1]
    return key or None


def _recipient_state_country(person: dict, company: dict | None) -> tuple[str | None, str | None]:
    """The recipient's US state and country for the LinkedIn timezone gate
    (PRD §2.3/§7.5), read off `primary_location` — the person's own record
    first, then their company's, mirroring `segment.location`'s identical
    person-first-else-company order (a regional rep is where THEY are, not
    where the head office is). Reads the `region`/`country_code` fields
    straight off the raw location entry — copied, not imported, the same
    "small private helper, never a cross-module import for one field"
    posture `dispatch.py`'s and `events.py`'s own private `_ref_ids`
    helpers already take.

    `country` defaults to `'US'` when the field is simply ABSENT — the
    overwhelmingly common case for a PM record enriched before this gate
    ever existed, and the same default `timezones.zone_for_state`'s own
    signature carries. This system's whole ICP is US property management;
    treating "nobody ever populated a country field" as "unknown, therefore
    refuse" would refuse nearly every LinkedIn lead in the CRM for a fact
    that was never the ICP gate's business to populate. A genuinely
    non-US `country_code` on file still refuses, exactly as designed.
    """
    state = country = None
    for record in (person, company):
        if not record:
            continue
        for entry in (record.get("values") or {}).get("primary_location") or []:
            if state is None:
                region = entry.get("region")
                if isinstance(region, str) and region.strip():
                    state = region.strip()
            if country is None:
                raw_country = entry.get("country_code") or entry.get("country")
                if isinstance(raw_country, str) and raw_country.strip():
                    country = raw_country.strip()
        if state is not None and country is not None:
            break
    return state, (country or "US")


@dataclass(frozen=True)
class _RenderMsg:
    """Duck-typed to `render_linkedin.render_campaign`'s own reading of a
    spec's messages (`msg.index`, `msg.body`, `getattr(msg, "bodies", ())`)
    — never `copy_doc.LinkedInSpec`'s shape, which this module has no
    business importing (`copy_doc` owns that parser and stays untouched by
    any of this)."""
    index: int
    body: str
    bodies: tuple[str, ...] = ()


@dataclass(frozen=True)
class _RenderSpec:
    messages: tuple[_RenderMsg, ...]
    approved: bool = True
    approval_note: str | None = None


def spec_from_campaign_steps(steps: list[dict] | None) -> "_RenderSpec | None":
    """Adapts a judged LinkedIn campaign's own `steps`
    (`judge_campaign`'s JSON-safe output, above — delay/variant facts read
    straight off the engine's own campaign object) into the tiny shape
    `render_linkedin.render_campaign` actually reads: `.messages` (each
    carrying `.index`/`.body`/`.bodies`) plus `.approved`/`.approval_note`.

    `approved` is always `True`: by the time a campaign exists on the
    engine at all, its copy already cleared whatever approval gate put it
    there — this module never re-litigates that decision, it only renders
    words that are already live.

    Returns `None` for no steps at all — nothing to render, so the gate
    this feeds (`judge_lead`) simply does not run rather than crashing on
    a spec that was never built.
    """
    if not steps:
        return None
    messages = tuple(
        _RenderMsg(
            index=i,
            body=(step.get("variants") or [{}])[0].get("body", ""),
            bodies=tuple(v.get("body", "") for v in (step.get("variants") or [])),
        )
        for i, step in enumerate(steps)
    )
    return _RenderSpec(messages=messages)


@dataclass
class Lead:
    """One person about to be pushed, with their company. `needs_hook` is
    true when the campaign copy references {{outreach_hook}}. `blocked` is
    set by the caller when it already knows this person will not go this run
    (`dispatch.cannot_go`: exhausted use cases, a missing Required variable);
    such a lead is judged like any other but never claims its company's
    one-per-company slot.

    `channel` (WPL2, 2026-09-16) selects which identity/verification rules
    `judge_lead` applies — 'Email' (the default, reproducing today's
    behaviour byte for byte) or 'LinkedIn'. `campaign_codes` are the bare
    blocking codes EVERY campaign option this lead could route to shares
    (the caller computes this — typically `no_seat`/`sequence_missing` from
    `judge_campaign`'s own `blocking_codes`); `judge_lead` turns each into
    its own failure so a person held for a campaign-level fact is named,
    never silently dropped."""
    person: dict
    company: dict | None
    needs_hook: bool = False
    blocked: str | None = None
    channel: str = "Email"
    campaign_codes: tuple[str, ...] = ()
    # WPU9 — populated by the CALLER (`dispatch.py`'s leads-building loop)
    # before `judge_lead` runs, for every LinkedIn lead (the LinkedIn
    # engine is the only LinkedIn provider).
    # `render_candidates` is a tuple of `(cid, render_spec, campaign_name,
    # sender_first_name)` — ONE ENTRY PER LIVE CAMPAIGN this lead's own
    # channel could route to for THIS segment (`dispatch.py`'s `cids`,
    # never assumed to be a single id: a segment's routing row can legally
    # name more than one live LinkedIn campaign at once — different lanes,
    # or a note/no-note split — and the push loop's own `assign()` is what
    # actually picks one, per person, for load balancing, AFTER pre-flight
    # has already run). Review fix (WPU9): the previous single-candidate
    # fields (`render_spec`/`render_campaign_name`/`render_sender_first_
    # name`) rendered ONLY the first live cid and stored the result under
    # one unqualified `rendered_steps`, so a lead whose push-time `pick`
    # (assign()'s eventual choice) landed on a DIFFERENT cid than the one
    # pre-flight rendered would ship that other campaign's seat name and
    # invitation copy under its own `campaignId`/`seatId`. `judge_lead`
    # below renders EVERY candidate and keeps a result per cid
    # (`rendered_steps_by_cid`) so the push loop can pull the one that
    # matches whatever `pick` actually is — mirroring the exact "only when
    # EVERY option would hold them" rule `dispatch.cannot_go` already uses
    # for the generic missing-variable case.
    render_candidates: tuple = ()
    # WPU9 — populated BY `judge_lead` itself (the country gate, and the
    # no-brace/note-length gate), for `execute`'s push loop to carry
    # straight onto the LinkedIn engine order without re-deriving any of it
    # (PRD §2.3: "derived once, at pre-flight").
    recipient_timezone: str | None = None
    recipient_tz_source: str | None = None
    recipient_state: str | None = None
    # `rendered_steps` is a convenience default — the FIRST candidate that
    # rendered clean — kept for any single-candidate caller that never
    # looks at `rendered_steps_by_cid` (the whole pre-WPU9-fix surface, and
    # every fixture with exactly one live cid, where the two can never
    # disagree). The push loop, which knows the real `pick`, reads
    # `rendered_steps_by_cid[pick]` instead whenever more than one
    # candidate exists.
    rendered_steps: tuple = ()
    rendered_steps_by_cid: dict = field(default_factory=dict)

    @property
    def record_id(self) -> str:
        return Attio.record_id(self.person)

    @property
    def email(self) -> str | None:
        e = _email(self.person)
        return e.strip().lower() if e else None

    @property
    def identity(self) -> str | None:
        """The membership-lookup key for this lead's channel: the lowercased
        email for Email, `linkedin_key` of the person's `linkedin` value for
        LinkedIn. `judge_batch`'s `membership.get(lead.identity)` reads this
        instead of `lead.email` directly, so a LinkedIn lookup can never
        accidentally key off an email address (or the reverse)."""
        if self.channel == "LinkedIn":
            return linkedin_key(Attio.value(self.person, "linkedin"))
        return self.email


def is_canary_lead(lead: Lead) -> bool:
    """A canary (F22, `canary.is_canary`: an e2e address AND the company
    `Nairon E2E Canary`). Lazy import; a missing helper means no canary
    (fail closed: no exemption)."""
    try:
        from .canary import is_canary
    except ImportError:
        return False
    company_name = Attio.value(lead.company, "name") if lead.company is not None else None
    try:
        return bool(is_canary(lead.email, company_name))
    except Exception:       # noqa: BLE001 - a broken helper exempts nobody
        return False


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

    # WPL2: do_not_contact runs FIRST, on BOTH channels. `screen.py` already
    # suppresses these upstream (`screen:do_not_contact`); this is defence
    # in depth for whatever still reaches pre-flight (a stale queue entry, a
    # record flipped after screening ran) and it must be able to name itself
    # rather than borrow another code's name for a person who may otherwise
    # look perfectly sendable.
    if Attio.value(person, "do_not_contact") is True:
        failures.append(("do_not_contact", "person is do_not_contact"))

    if lead.channel == "LinkedIn":
        # LinkedIn's identity/verification fact is a profile URL, not an
        # email — `_email_ok` (Instantly's Verified/Catch-all rule) never
        # runs against a LinkedIn lead.
        if not Attio.value(person, "linkedin"):
            failures.append(("no_profile_url", "no linkedin value"))

        # WPU9's three gates (country, no-brace, note-length) run for every
        # LinkedIn lead whenever `gates` is given — the LinkedIn engine is
        # the only LinkedIn provider, and `dispatch.execute` always passes
        # `gates`. `gates is None` reproduces pre-WPU9 behaviour exactly
        # (THE NON-BREAKING RULE, this module's own standing rule): none of
        # these gates run.
        if gates is not None:
            # a. THE COUNTRY GATE (PRD §2.3/§7.5). Derived ONCE, here, at
            # pre-flight — never re-derived at dispatch or send time.
            # Carried onto the lead so `execute`'s push loop can hand it
            # straight to the engine order.
            state, country = _recipient_state_country(person, lead.company)
            try:
                zone, tz_source = li_timezones.zone_for_state(state, country)
            except li_timezones.TimezoneRefused as e:
                failures.append(("recipient_country", str(e)))
            else:
                lead.recipient_timezone = zone
                lead.recipient_tz_source = tz_source
                lead.recipient_state = li_timezones.normalize_state(state)
                if tz_source == "default":
                    flags.append((
                        "recipient_tz_default",
                        f"no mappable US state on file (raw={state!r}); "
                        f"defaulted to {zone}",
                    ))

            # b. THE NO-BRACE GATE and THE NOTE-LENGTH GATE.
            # render_linkedin already owns both (rules 3 and 6 of its own
            # docstring) — this is only the wiring the five folded codes
            # exist for, never a re-implementation. `lead.render_candidates`
            # is empty when the caller has no campaign steps to render
            # against yet (an as-yet-unrouted lead); nothing to render, so
            # this simply does not run rather than crashing on a spec that
            # was never built.
            #
            # Review fix (WPU9): this used to render ONLY
            # `lead.render_spec` — the first live cid the caller happened
            # to pass — and store the one result on an unqualified
            # `lead.rendered_steps`. When a segment's routing row names
            # more than one live campaign for this channel (the whole
            # reason `dispatch.assign()`/`_cids_for()` return LISTS), the
            # push loop's own `assign()` can land on a DIFFERENT cid than
            # the one rendered here, shipping that other campaign's seat
            # name and copy under this pick's `campaignId`/`seatId`. Every
            # candidate is rendered now; a lead is held here only when
            # EVERY candidate fails — the same "only when every option
            # would hold them" rule `dispatch.cannot_go` already uses for
            # the plain missing-variable case — and every candidate that
            # renders clean is kept, keyed by its own cid, so the push loop
            # can pull whichever one `assign()` actually picked.
            if lead.render_candidates:
                first_failure: tuple[str, str] | None = None
                successes: dict[str, tuple] = {}
                success_flags: list[tuple[str, str]] = []
                for cid, render_spec, campaign_name, sender_first_name in lead.render_candidates:
                    render_input = render_linkedin.RenderInput(
                        person_id=lead.record_id,
                        campaign_name=campaign_name or "",
                        first_name=payload.get("first_name"),
                        company_name=payload.get("company_name"),
                        sender_first_name=sender_first_name,
                        outreach_hook=resolve_required(payload, HOOK_VAR) or None,
                    )
                    try:
                        render_result = render_linkedin.render_campaign(
                            render_spec, render_input, at="preflight")
                    except Exception as e:      # noqa: BLE001 — a render bug
                        # holds this ONE candidate; it must never crash the
                        # batch, and a sibling candidate may still succeed.
                        if first_failure is None:
                            first_failure = (
                                "unrendered_variable", f"render_campaign raised: {e}")
                        continue
                    if not render_result.ok:
                        if first_failure is None:
                            stop = render_result.stop_reason or "preflight:unrendered_variable"
                            bare = stop.split(":", 1)[-1]
                            first_failure = (bare, render_result.stop_detail)
                        continue
                    # A message step (m1/m2/m3) is never legitimately
                    # blank the way the invite's own no-note variant
                    # (index 0, PRD §7.1) is — an empty body here means
                    # the copy doc has no entry for this campaign at
                    # all (`unipile_provider._attach_copy` degrades to
                    # `()` variants when `_linkedin_copy_specs()`
                    # itself came back empty) or no entry for this
                    # step. `render_linkedin.render_text("")` raises
                    # nothing and returns `""` unchanged — no brace to
                    # trip the hard gate, nothing to capitalise — so
                    # `render_campaign` reports `ok=True` here with an
                    # empty message body and nothing to show for it.
                    # Caught here rather than inside `render_linkedin`
                    # itself (out of this unit's file list) by scanning
                    # the already-rendered steps for exactly that shape
                    # before they are ever carried onto the lead
                    # (review finding, WPU9: an order used to ship
                    # four steps, one or more with an empty message
                    # body, through a pre-flight that reported no stop
                    # and no flag).
                    blank_step = next(
                        (s for s in render_result.steps
                         if s.step_id != "invite" and not (s.text or "").strip()),
                        None,
                    )
                    if blank_step is not None:
                        if first_failure is None:
                            first_failure = (
                                "missing_variable",
                                f"{blank_step.step_id} message body is empty "
                                "(no matched copy)",
                            )
                        continue
                    successes[cid] = render_result.steps
                    if not success_flags:
                        for code, detail in render_result.flags:
                            bare_flag = code.split(":", 1)[-1] if ":" in code else code
                            success_flags.append((bare_flag, detail))
                if successes:
                    lead.rendered_steps_by_cid = successes
                    lead.rendered_steps = next(iter(successes.values()))
                    flags.extend(success_flags)
                elif first_failure is not None:
                    failures.append(first_failure)
    else:
        # The rule is dispatch's `_email_ok`, reused: it is what decides who
        # is routable at all, so this only spells out which half failed.
        if not _email_ok(person):
            v = Attio.value(person, "email_verification")
            failures.append(("email", "no email address" if not lead.email
                             else f"email_verification is {v}, not Verified or Catch-all"))

    first = payload["first_name"]
    if not first:
        # `greeting_first_name` found nothing to greet ("J", "J Smith"):
        # held, never "Hi J," (2026-10-12).
        failures.append(("no_first_name",
                         f"no usable first name in {Attio.value(person, 'name')!r}"))
    elif not real_first_name(first, Attio.value(person, "name")):
        failures.append(("first_name", f"first_name {first!r} is not a single name"))

    if in_campaigns:
        failures.append(("in_campaign",
                         "already in a live campaign on this provider: "
                         + ", ".join(sorted(in_campaigns))))

    # Campaign-level blocking facts (`judge_campaign`'s own `blocking_codes`
    # — a missing seat, a too-short sequence) carried onto this lead by the
    # caller, one failure per code, so a person held for a campaign-level
    # reason is named at `preflight` instead of dying anonymously at
    # `route` (see `judge_campaign`'s docstring for the full rationale).
    for code in lead.campaign_codes:
        failures.append((code, CAMPAIGN_CODE_REASON.get(code, code)))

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
        # F22.8: a canary skips only the account-level rules (account_state,
        # slice_active, account_cap here; slice_collision and
        # batch_account_cap in judge_batch). Every person rule stays.
        canary = is_canary_lead(lead)
        if view is None:
            flags.append(("account_unknown",
                         f"account {company_id} was not in the fetched account views "
                         f"for this batch"))
        else:
            gate_code = None if canary else ACCOUNT_STATE_TO_GATE_CODE.get(view.state)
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
                if not canary and candidate_slice and view.slice_is_active(candidate_slice):
                    failures.append(("slice_active",
                                     f"slice {candidate_slice} already active at account "
                                     f"{company_id}"))
                elif not canary and view.at_cap:
                    failures.append(("account_cap",
                                     f"{len(view.active_person_ids)} already active at "
                                     f"account {company_id} (cap {account_state.ACCOUNT_CAP})"))
                elif (lead.channel == "Email"
                      and gates.catch_all_active and gates.catch_all_active.get(company_id)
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
    # hasn't been sitting on a verification result at all. Email-only
    # (WPL2, 2026-09-16): a LinkedIn lead has no bench email to age.
    if gates and lead.channel == "Email" and Attio.value(person, "bench") is True:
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
    guard, up to `CHANNEL_ACCOUNT_CAP[channel]` people per (company,
    channel), and at most one Catch-all address per company (Email only).
    The first lead at a company that passes every other check and is not
    `blocked` by the caller is the one that goes; each later one is held.
    `membership` is {identity: {campaign ids}}, or None when it was not
    fetched (no key), in which case nobody is judged already-in-a-campaign.

    `gates.lead_cap["over"]` refuses EMAIL leads only, before any per-lead
    judging for them — the literal reading of decisions.md's workspace cap,
    which is Instantly/Smartlead's own plan ceiling. A LinkedIn lead is
    never refused by it: the LinkedIn engine has no workspace lead cap
    (`UnipileProvider.lead_cap` is always None), so `lead_cap` has nothing
    to say about it and it is judged normally, alongside whatever Email
    leads remain under the cap.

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
        remaining: list[Lead] = []
        for lead in leads:
            # `getattr(..., "Email")`, not `lead.channel`: `test_ingest.py`'s
            # CAP-5 fixture (frozen, out of this unit's file list) judges a
            # bare duck-typed stand-in with no `channel` attribute at all —
            # THE NON-BREAKING RULE means it must still read as Email, byte
            # for byte, exactly as it did before this channel ever existed.
            if getattr(lead, "channel", "Email") == "Email":
                out["failures"].append({"record_id": lead.record_id, "email": lead.email,
                                        "code": "lead_cap", "reason": reason})
            else:
                remaining.append(lead)
        leads = remaining
        if not leads:
            return out

    # company id -> Leads already admitted for that company THIS batch,
    # ACROSS BOTH CHANNELS (slice collision stays channel-blind: one slice
    # per account whatever the channel — decisions.md 2026-09-16). Not a
    # single "first" slot any more (decisions.md 2026-09-14/2026-09-15: up
    # to `CHANNEL_ACCOUNT_CAP[channel]` people per account, each a distinct
    # slice) — a company can now admit several leads in one run, so this has
    # to remember all of them, both to count room left (per channel — see
    # `same_channel_admitted` below) and to check the next arrival's slice
    # against every one already kept, of either channel.
    kept: dict[str, list[Lead]] = {}
    # Same shape as `kept` before it grew a list: a company's Catch-all slot
    # is a different limit (decisions.md: sent, capped at one per account per
    # cycle, tracked as its own state) — a company keeping several Verified
    # leads and a Catch-all lead in the same run is the Catch-all one
    # claiming its own slot, not the general account-cap slot. Email-only
    # (WPL2): a LinkedIn lead's `email_verification` is never Catch-all.
    catch_all_kept: dict[str, Lead] = {}
    for lead in leads:
        in_campaigns = membership.get(lead.identity, set()) if membership else set()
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
            # Channel-blind on purpose: `admitted` mixes both channels.
            colliding = next(
                (a for a in admitted
                 if account_state.slices_collide(candidate_slice, Attio.value(a.person, "slice"))),
                None)
            # Per-(company, channel) bookkeeping (WPL2, 2026-09-16): the CAP
            # and the count of already-kept leads are scoped to this lead's
            # own channel — an Email admission at this account never eats
            # into the LinkedIn cap, or the reverse.
            same_channel_admitted = [a for a in admitted if a.channel == lead.channel]
            cap = CHANNEL_ACCOUNT_CAP.get(lead.channel, account_state.ACCOUNT_CAP)
            active_here = 0
            if lead.channel == "LinkedIn":
                if gates and gates.linkedin_active is not None:
                    active_here = gates.linkedin_active.get(company_id, 0)
            elif gates and gates.account_views is not None:
                view = gates.account_views.get(company_id)
                if view is not None:
                    active_here = len(view.active_person_ids)
            room = cap - active_here - len(same_channel_admitted)
            if is_canary_lead(lead):
                # F22.8: a canary is never held by the batch's own account
                # bookkeeping (slice_collision, batch_account_cap).
                colliding, room = None, 1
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
                                 f"{active_here} already active + {len(same_channel_admitted)} "
                                 f"kept this batch at {company_name} would exceed the account "
                                 f"cap ({cap})"))
            elif not failures and not lead.blocked:
                admitted.append(lead)

            if (lead.channel == "Email"
                    and Attio.value(lead.person, "email_verification") == "Catch-all"):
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
    """The pre-flight reads only each sender's health and name, both on the
    account row, so Smartlead's per-mailbox warm-up stats are skipped: one
    list read instead of one call per mailbox (143), any one of which timing
    out killed the whole dispatch three times on 2026-10-12. A read that
    still fails, network errors included, is "not checked" (None), never a
    crash."""
    provider = provider if provider is not None else instantly
    try:
        if "warmup_stats" in inspect.signature(provider.accounts).parameters:
            return _as_accounts(provider.accounts(warmup_stats=False))
        return _as_accounts(provider.accounts())
    except (RuntimeError, OSError):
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


def _enrollment_activity(enrollment: dict) -> date | None:
    """The most recent date this enrollment shows any life at all. Same
    shape as `account_state._activity` — copied, not imported, same reason
    `_ref_ids` above is: that helper is private to a module this one
    already imports for its public API."""
    candidates = (
        account_state.as_date(Attio.value(enrollment, "last_contacted")),
        account_state.as_date(Attio.value(enrollment, "first_sent")),
        account_state.as_date(Attio.value(enrollment, "replied_date")),
        account_state.as_date(Attio.value(enrollment, "enrolled_date")),
    )
    present = [d for d in candidates if d is not None]
    return max(present) if present else None


def fetch_account_views(attio, companies: dict[str, dict], *,
                        today: date | None = None,
                        catch_all_active_out: dict[str, bool] | None = None,
                        linkedin_active_out: dict[str, int] | None = None) -> dict:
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

    `linkedin_active_out`, when given, is filled IN PLACE with company id ->
    the count of DISTINCT people at that account holding a LinkedIn
    enrollment whose most recent activity falls inside
    `LINKEDIN_ACCOUNT_WINDOW_DAYS` and whose `outcome` is not
    `account_state.NEVER_SENT_OUTCOME` (a push that died before the vendor
    insert never sent a request; it must count for nothing here, same
    posture `account_state.account_view` already takes for the Email side)
    — the cross-run half of the LinkedIn account cap `judge_batch` checks
    (see `Gates.linkedin_active`), read off the same `enrollment_rows` this
    function already fetched, at no extra request.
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
    if linkedin_active_out is not None:
        for cid in ids:
            active_people: set[str] = set()
            for e in enr_by_company.get(cid, []):
                if Attio.value(e, "outcome") == account_state.NEVER_SENT_OUTCOME:
                    continue
                if Attio.value(e, "channel") != "LinkedIn":
                    continue
                act = _enrollment_activity(e)
                if act is None or (today - act).days > LINKEDIN_ACCOUNT_WINDOW_DAYS:
                    continue
                active_people.update(_ref_ids(e, "person"))
            linkedin_active_out[cid] = len(active_people)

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


def fetch_live_senders(provider=None, *, instantly=None) -> set[str] | None:
    """Every mailbox (lowercased) attached to at least one LIVE campaign
    (`status == "active"`) on the email provider: the mailboxes that send.
    One `campaigns()` read, then `campaign(cid)` for each live campaign
    whose list row carries no senders (Smartlead's list never does; its
    `campaign()` is cached per instance, so a campaign this run already
    judged costs nothing). Feeds `fleet_capacity`, a report only: None
    when it cannot be read, never raises."""
    provider = provider if provider is not None else instantly
    try:
        senders: set[str] = set()
        for camp in provider.campaigns():
            camp = _as_campaign(camp)
            if camp is None or camp.status != "active":
                continue
            emails = camp.senders or (_as_campaign(provider.campaign(camp.id)) or camp).senders
            senders.update(str(e).strip().lower() for e in emails if e)
        return senders
    except Exception:      # noqa: BLE001 — informational read, never fatal
        return None


def fleet_capacity(accounts, live_senders: set[str] | None = None) -> dict:
    """REPORTED, NEVER ENFORCED (decisions.md 2026-09-14: dispatch is
    independent of capacity; Instantly schedules and rolls over). Nothing
    here may ever produce a failure code — this is a read for the report,
    not a gate. `accounts` is `fetch_accounts`'s result: None means the
    fleet could not be read at all, reported as `checked: False` rather than
    guessed at as empty.

    `daily_send_capacity` sums only the healthy mailboxes attached to at
    least one live campaign (`live_senders`, from `fetch_live_senders`): a
    warming mailbox in no campaign sends nothing (2026-10-12; the old sum
    of every healthy inbox overstated it). None when `live_senders` is
    None (not read). `all_healthy_capacity` keeps the old every-healthy-
    inbox sum; `healthy_in_live_campaigns` counts the mailboxes summed.

    Accepts EITHER shape (test_preflight.py still hand-builds raw dicts):
    a `provider.Account` reads `a.healthy`/`a.daily_limit` directly, with
    the paused/errored split taken from `a.raw.get('status')` (WP11 gives
    `Account` a normalised state of its own; until then this is the one
    other legacy read in the module, same spirit as `_legacy_delay_units`).
    A raw dict keeps today's code path byte for byte.

    Returns {checked, inboxes, healthy, paused, errored, daily_send_capacity,
    all_healthy_capacity, healthy_in_live_campaigns}.
    """
    if accounts is None:
        return {"checked": False, "inboxes": 0, "healthy": 0, "paused": 0,
               "errored": 0, "daily_send_capacity": 0, "all_healthy_capacity": 0,
               "healthy_in_live_campaigns": 0}
    live = None if live_senders is None else {str(e).strip().lower() for e in live_senders}
    healthy = paused = errored = 0
    all_healthy_capacity = live_capacity = in_live = 0
    for email, acct in accounts.items():
        if isinstance(acct, Account):
            raw_status = acct.raw.get("status") if isinstance(acct.raw, dict) else None
            is_healthy, limit = acct.healthy, acct.daily_limit or 0
            is_paused = raw_status == 2
        else:
            status = acct.get("status")
            is_healthy, limit = status in HEALTHY_ACCOUNT_STATUS, acct.get("daily_limit") or 0
            is_paused = status == 2
        if is_healthy:
            healthy += 1
            all_healthy_capacity += limit
            if live is not None and str(email).strip().lower() in live:
                in_live += 1
                live_capacity += limit
        elif is_paused:
            paused += 1
        else:
            errored += 1
    return {"checked": True, "inboxes": len(accounts), "healthy": healthy,
           "paused": paused, "errored": errored,
           "daily_send_capacity": None if live is None else live_capacity,
           "all_healthy_capacity": all_healthy_capacity,
           "healthy_in_live_campaigns": None if live is None else in_live}


# ─────────────────────────────────────────────────────────────────── assembly

def check_campaigns(provider=None, cids: list[str] | None = None, *, strict: bool,
                    instantly=None, channel: str = "Email") -> dict[str, dict]:
    """Judge every campaign id once, for ONE provider's ids (callers judge
    each channel's own ids through their own call — a LinkedIn engine id
    and a Smartlead id are never mixed in one `cids` list). Without an API key
    nothing can be verified: a dry run (strict=False) passes them through
    unverified, exactly as before; an apply run (strict=True) fails them
    all, because writing enrollment rows for a push that can never happen
    is the worse outcome."""
    provider = provider if provider is not None else instantly
    cids = list(dict.fromkeys(c for c in (cids or []) if c))
    if not provider.api_key:
        out = {}
        for cid in cids:
            j = _blank(cid)
            j["channel"] = channel
            j["skipped"] = "INSTANTLY_API_KEY not set"
            if strict:
                j["failures"] = [
                    f"INSTANTLY_API_KEY not set: cannot verify the {channel} campaign"]
            j["ok"] = not strict
            out[cid] = j
        return out
    raw = fetch_campaigns(provider, cids)
    accounts = fetch_accounts(provider) if any(c is not None for c in raw.values()) else None
    return {cid: judge_campaign(cid, raw[cid], accounts, channel=channel) for cid in cids}


def seat_report(provider) -> dict:
    """`{'checked': bool, 'seats': int, 'connected': int, 'error': str | None}`
    from `provider.accounts()` (`Account.healthy` is the connected flag).
    Vendor-neutral: it reads whatever LinkedIn provider it is handed. Never
    raises: a seat read that answers zero is `checked: True, seats: 0`, the
    real, reportable answer, never `checked: False` (which means "the
    question could not even be asked"). A raised exception from the
    provider IS "could not be asked", so that — and only that — is what
    flips `checked` to False."""
    try:
        accounts = provider.accounts()
    except Exception as e:      # noqa: BLE001 — a seat report must never crash a run
        return {"checked": False, "seats": 0, "connected": 0, "error": str(e)}
    accounts = _as_accounts(accounts) or {}
    connected = sum(1 for a in accounts.values() if a.healthy)
    return {"checked": True, "seats": len(accounts), "connected": connected, "error": None}


def check_leads(provider=None, leads: list[Lead] | None = None, *, icp: dict,
                gates: Gates | None = None, strict: bool = False, instantly=None,
                linkedin_provider=None) -> dict:
    """One membership fetch per channel, merged into ONE map, then the
    judges over the whole batch (cross-channel bookkeeping — the
    per-account cap — must stay one pass; see `judge_batch`).

    Builds a `Gates` when none is given, and fetches `lead_cap` (the EMAIL
    workspace cap; the LinkedIn engine has none) from `provider` when the given
    (or built) `Gates` doesn't already carry one — `incoming` counts only
    the batch's Email leads, since a LinkedIn lead is never weighed against
    it. `strict` mirrors `check_campaigns`: when the cap could not be
    counted at all (no API key), every EMAIL lead fails rather than passing
    through unweighed — writing enrollment rows for a push that cannot be
    verified is the worse outcome, the same posture
    `check_campaigns(strict=True)` already takes for a campaign it cannot
    verify. A LinkedIn lead is NEVER failed by this (2026-09-17 fix): the
    missing key belongs to `provider`, always the Email provider, and this
    cap has nothing to say about the LinkedIn channel, which has none — it
    falls through to normal judging exactly as it would with a working
    Email key.

    `linkedin_provider`, when given, is the LinkedIn engine client
    (`UnipileProvider`): leads with `channel == 'LinkedIn'` have their
    membership fetched from it (by profile-key identity, `Lead.identity`),
    the Email leads from `provider` exactly as today (by lowercased email).
    The two membership maps are merged into one dict keyed by identity,
    normalising EVERY key — on both sides — through `linkedin_key`, so it
    cannot matter what spelling the LinkedIn provider's
    `campaigns_holding` happens to echo back; `judge_batch`'s own
    `membership.get(lead.identity)` lookup already normalises its half by
    construction (`Lead.identity`).
    """
    provider = provider if provider is not None else instantly
    leads = leads or []
    if gates is None:
        gates = Gates(today=date.today())
    if gates.lead_cap is None and provider.api_key:
        # `dataclasses.replace`, never a bare `Gates(...)`: a fresh
        # constructor call here would have to name every field by hand,
        # and any field it forgot would silently reset to its dataclass
        # default (found 2026-09-19, when a forgotten field disarmed every
        # WPU9 LinkedIn gate for the rest of the call; see
        # test_check_leads_rebuild_preserves_caller_gates).
        # `replace` carries every field the caller set forward untouched
        # and changes only the one field this branch exists to fill in.
        incoming_email = sum(1 for l in leads if l.channel == "Email")
        gates = replace(gates, lead_cap=fetch_lead_cap(provider, incoming=incoming_email))
    if not leads:
        return judge_batch([], icp=icp, membership=None, gates=gates)
    cap_failures: list[dict] = []
    if strict and gates.lead_cap is None and not provider.api_key:
        # `provider` here is always the EMAIL provider, and this ceiling
        # (`fetch_lead_cap`'s own docstring) is an EMAIL-workspace-specific
        # gate — the LinkedIn engine has no such cap, so a missing Email API key
        # says nothing about whether a LinkedIn lead can be pushed. Refuse
        # only the batch's Email leads here; a LinkedIn lead falls through
        # to normal judging below, matching `judge_batch`'s own `over`
        # branch (`getattr(lead, "channel", "Email") == "Email"`,
        # 2026-09-17 fix — this used to write `lead_cap` failures for the
        # WHOLE batch, LinkedIn leads included).
        reason = "INSTANTLY_API_KEY not set: cannot count workspace leads"
        checked_total = len(leads)
        remaining: list[Lead] = []
        for lead in leads:
            if getattr(lead, "channel", "Email") == "Email":
                cap_failures.append({"record_id": lead.record_id, "email": lead.email,
                                     "code": "lead_cap", "reason": reason})
            else:
                remaining.append(lead)
        if not remaining:
            return {"checked": checked_total, "failures": cap_failures, "flags": [],
                    "membership_checked": False, "lead_cap": None, "gates_checked": True}
        leads = remaining

    email_leads = [l for l in leads if l.channel != "LinkedIn"]
    linkedin_leads = [l for l in leads if l.channel == "LinkedIn"]
    membership: dict[str, set[str]] = {}
    membership_checked = False
    if provider.api_key and email_leads:
        for addr, cids in fetch_membership(
                provider, [l.email for l in email_leads if l.email]).items():
            membership[addr] = membership.get(addr, set()) | set(cids)
        membership_checked = True
    if linkedin_provider is not None and getattr(linkedin_provider, "api_key", None) \
            and linkedin_leads:
        li_keys = [l.identity for l in linkedin_leads if l.identity]
        for addr, cids in fetch_membership(linkedin_provider, li_keys).items():
            key = linkedin_key(addr)
            if key:
                membership[key] = membership.get(key, set()) | set(cids)
        membership_checked = True

    result = judge_batch(leads, icp=icp,
                         membership=membership if membership_checked else None,
                         gates=gates)
    if cap_failures:
        # The Email leads refused above (no API key to count the workspace
        # cap against) never reached `judge_batch` at all — fold them back
        # in so the caller sees the WHOLE batch's outcome, not just the
        # LinkedIn remainder that got judged normally.
        result = {**result, "checked": result["checked"] + len(cap_failures),
                 "failures": cap_failures + result["failures"]}
    return result


def report(campaigns: dict[str, dict], leads: dict | None, *,
          capacity: dict | None = None, seats: dict | None = None) -> dict:
    if leads is None:
        leads = {"checked": 0, "skipped": "no routing given, lead checks skipped",
                 "failures": [], "flags": [], "membership_checked": False,
                 "lead_cap": None, "gates_checked": False}
    ok = all(c["ok"] for c in campaigns.values()) and not leads["failures"]
    return {"ok": ok, "campaigns": campaigns, "leads": leads,
           "lead_cap": leads.get("lead_cap"), "capacity": capacity, "seats": seats}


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
