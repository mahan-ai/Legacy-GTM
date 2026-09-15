"""
Pre-flight: is the campaign fit to send, is each person fit to receive.

Two halves, kept apart on purpose:

    judges    pure functions over Attio-shaped and Instantly-shaped dicts.
              No I/O, every rule has a test.
    fetchers  the few reads the judges need. They only fetch.

`dispatch.execute()` runs both gates on every call, dry run or apply: campaign
checks before any Attio read, lead checks after the routed people are loaded
and before anything is pushed. Refusal is per target. A campaign that fails a
check receives nobody (its segments stay queued). A lead that fails a check is
held in the queue and reported, except one Instantly already holds in any
campaign, which is dequeued (nothing here could ever push it).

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
from .attio import Attio, AttioError
from .dispatch import (REQUIRED_BCC, Instantly, _email, _email_ok, lead_payload,
                       resolve_required, use_case_token)
from .qualify import load_icp, qualify
from .reasons import ACCOUNT_STATE_TO_GATE_CODE

EM_DASH = "\u2014"          # written as the escape so this file never contains one
HOOK_VAR = "outreach_hook"
COPY_PENDING = "COPY PENDING"
SENDABLE_STATUS = {1: "Active", 2: "Paused"}
STATUS_NAME = {0: "Draft", 1: "Active", 2: "Paused", 3: "Completed",
               4: "Running Subsequences", -99: "Account Suspended",
               -1: "Accounts Unhealthy", -2: "Bounce Protect"}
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


def steps(campaign: dict) -> list[dict]:
    """Instantly sends sequences[0] only."""
    return (campaign.get("sequences") or [{}])[0].get("steps") or []


def copy_texts(campaign: dict) -> list[tuple[int, int, str, str]]:
    """[(step_no, variant_no, "subject" | "body", text)] over enabled variants.
    Numbers are 1-based and count disabled variants too, so they match what a
    person sees in the Instantly editor."""
    out: list[tuple[int, int, str, str]] = []
    for step_no, step in enumerate(steps(campaign), 1):
        for variant_no, variant in enumerate(step.get("variants") or [], 1):
            if variant.get("v_disabled"):
                continue
            out.append((step_no, variant_no, "subject", variant.get("subject") or ""))
            out.append((step_no, variant_no, "body", variant.get("body") or ""))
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


def judge_campaign(cid: str, campaign: dict | None,
                   accounts: dict[str, dict] | None) -> dict:
    """Is this campaign fit to receive anyone. `campaign` is the Instantly
    campaign object (None = not found); `accounts` is {email: account} from
    Instantly, or None when they could not be fetched (sender names are then
    flagged as unchecked rather than failed)."""
    out = _blank(cid)
    if campaign is None:
        out["failures"] = ["campaign not found in Instantly"]
        return out

    name = campaign.get("name")
    out.update({"name": name, "exists": True, "token": use_case_token(name)})
    out["checks"]["exists"] = True
    failures: dict[str, list[str]] = {k: [] for k in CHECKS}
    flags: list[str] = []

    status = campaign.get("status")
    out["status"] = status
    out["status_name"] = STATUS_NAME.get(status)
    if status == 0:
        # A campaign cloned by campaign_reconcile is born Draft and Instantly
        # refuses to activate a campaign with no leads assigned ("The
        # campaign must have leads and email accounts assigned") — so the
        # only possible order is push leads into the Draft, THEN activate
        # it. Failing a never-sent Draft here made that order impossible:
        # dispatch would route around it forever, waiting for an activation
        # that itself waits on a push this check refused. Draft is flagged,
        # never failed (2026-09-15); Completed (3) and every other
        # non-sendable status still fail exactly as before — this branch
        # only carves out status 0.
        flags.append("preflight:draft_needs_activation")
    elif status not in SENDABLE_STATUS:
        failures["status"].append(
            f"status is {STATUS_NAME.get(status, 'unknown')} ({status}); "
            f"must be Active (1) or Paused (2)")

    seq = steps(campaign)
    delays = [int(s.get("delay") or 0) for s in seq]
    out["delays"] = delays
    if not delays_ok(delays):
        failures["delays"].append(
            f"step delays {delays}: every step but the last needs a wait above 0, "
            f"the last must be 0")
    for n, s in enumerate(seq[:-1], 1):
        unit = s.get("delay_unit")
        if unit and unit != "days":
            flags.append(f"step {n} delay_unit is {unit}, not days")

    out["has_bcc"] = REQUIRED_BCC in (campaign.get("bcc_list") or [])
    if not out["has_bcc"]:
        failures["bcc"].append(f"bcc_list lacks {REQUIRED_BCC}")

    senders = [s for s in (campaign.get("email_list") or []) if s]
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
            elif not (acct.get("first_name") and acct.get("last_name")):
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
        failures.append(("in_instantly",
                         "already in Instantly campaign(s): " + ", ".join(sorted(in_campaigns))))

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

def fetch_campaigns(instantly: Instantly, cids: list[str]) -> dict[str, dict | None]:
    return {cid: instantly.campaign(cid) for cid in dict.fromkeys(cids)}


def fetch_accounts(instantly: Instantly) -> dict[str, dict] | None:
    try:
        return instantly.accounts()
    except RuntimeError:
        return None


def fetch_membership(instantly: Instantly, emails: list[str]) -> dict[str, set[str]]:
    return instantly.leads_by_email(emails)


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


def fetch_lead_cap(instantly: Instantly, incoming: int, *,
                   limit: int = WORKSPACE_LEAD_CAP) -> dict | None:
    """Workspace leads currently held by campaigns, counted the way
    `instantly_leads_cleanup.py` already counts them: sum of `leads_count`
    over `Instantly.campaign_analytics()` (a bare, unpaginated JSON list).

    Returns None when there is no API key, when the given client has no
    `campaign_analytics` at all (a test double built before this check
    existed, say), or when the read itself fails (an Instantly outage) — the
    caller (`check_leads`) decides what an uncounted cap means; this
    function only ever reports what it could actually verify, and never
    raises out of a live `dispatch.execute()` (review fix, 2026-09-15: this
    read used to be unguarded, so a transient Instantly failure crashed the
    whole run before a report could be written — same posture
    `fetch_accounts` already takes for the same reason).
    Returns {held, incoming, limit, free, would_be, over, campaigns} otherwise."""
    if not instantly.api_key:
        return None
    fetch = getattr(instantly, "campaign_analytics", None)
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
           "over": would_be > limit, "campaigns": len(analytics)}


def fleet_capacity(accounts: dict[str, dict] | None) -> dict:
    """REPORTED, NEVER ENFORCED (decisions.md 2026-09-14: dispatch is
    independent of capacity; Instantly schedules and rolls over). Nothing
    here may ever produce a failure code — this is a read for the report,
    not a gate. `accounts` is `fetch_accounts`'s result: None means the
    fleet could not be read at all, reported as `checked: False` rather than
    guessed at as empty.

    Returns {checked, inboxes, healthy, paused, errored, daily_send_capacity}.
    """
    if accounts is None:
        return {"checked": False, "inboxes": 0, "healthy": 0, "paused": 0,
               "errored": 0, "daily_send_capacity": 0}
    healthy = paused = errored = 0
    daily_send_capacity = 0
    for acct in accounts.values():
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

def check_campaigns(instantly: Instantly, cids: list[str], *, strict: bool) -> dict[str, dict]:
    """Judge every campaign id once. Without an Instantly key nothing can be
    verified: a dry run (strict=False) passes them through unverified, exactly
    as before; an apply run (strict=True) fails them all, because writing
    enrollment rows for a push that can never happen is the worse outcome."""
    cids = list(dict.fromkeys(c for c in cids if c))
    if not instantly.api_key:
        out = {}
        for cid in cids:
            j = _blank(cid)
            j["skipped"] = "INSTANTLY_API_KEY not set"
            if strict:
                j["failures"] = ["INSTANTLY_API_KEY not set: cannot verify the campaign"]
            j["ok"] = not strict
            out[cid] = j
        return out
    raw = fetch_campaigns(instantly, cids)
    accounts = fetch_accounts(instantly) if any(c is not None for c in raw.values()) else None
    return {cid: judge_campaign(cid, raw[cid], accounts) for cid in cids}


def check_leads(instantly: Instantly, leads: list[Lead], *, icp: dict,
                gates: Gates | None = None, strict: bool = False) -> dict:
    """One membership fetch for the whole batch, then the judges.

    Builds a `Gates` when none is given, and fetches `lead_cap` from
    Instantly when the given (or built) `Gates` doesn't already carry one.
    `strict` mirrors `check_campaigns`: when the cap could not be counted at
    all (no API key), every lead fails rather than passing through
    unweighed — writing enrollment rows for a push that cannot be verified
    is the worse outcome, the same posture `check_campaigns(strict=True)`
    already takes for a campaign it cannot verify.
    """
    if gates is None:
        gates = Gates(today=date.today())
    if gates.lead_cap is None and instantly.api_key:
        gates = Gates(today=gates.today, account_views=gates.account_views,
                      lead_cap=fetch_lead_cap(instantly, incoming=len(leads)),
                      stale_days=gates.stale_days,
                      catch_all_active=gates.catch_all_active)
    if not leads:
        return judge_batch([], icp=icp, membership=None, gates=gates)
    if strict and gates.lead_cap is None and not instantly.api_key:
        reason = "INSTANTLY_API_KEY not set: cannot count workspace leads"
        out = {"checked": len(leads), "failures": [], "flags": [],
              "membership_checked": False, "lead_cap": None, "gates_checked": True}
        for lead in leads:
            out["failures"].append({"record_id": lead.record_id, "email": lead.email,
                                    "code": "lead_cap", "reason": reason})
        return out
    membership = None
    if instantly.api_key:
        membership = fetch_membership(instantly, [l.email for l in leads if l.email])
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

    inst = Instantly(dry_run=True)
    if not inst.api_key:
        print(json.dumps({"ok": False, "error": "INSTANTLY_API_KEY not set"}))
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
