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

from .attio import Attio, AttioError
from .dispatch import REQUIRED_BCC, Instantly, _email, _email_ok, _names, use_case_token
from .qualify import load_icp, qualify

EM_DASH = "\u2014"          # written as the escape so this file never contains one
HOOK_VAR = "outreach_hook"
SENDABLE_STATUS = {1: "Active", 2: "Paused"}
STATUS_NAME = {0: "Draft", 1: "Active", 2: "Paused", 3: "Completed",
               4: "Running Subsequences", -99: "Account Suspended",
               -1: "Accounts Unhealthy", -2: "Bounce Protect"}
CHECKS = ("exists", "status", "delays", "bcc", "senders", "copy")
_VAR = re.compile(r"\{\{\s*([A-Za-z0-9_]+)")          # {{name}} and {{name|fallback}}
_BAD_FIRST = set(',;:/()"')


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


def _blank(cid: str) -> dict:
    return {"name": None, "exists": False, "status": None, "status_name": None,
            "token": None, "has_bcc": False, "delays": [], "senders": 0,
            "uses_hook": False, "checks": {k: False for k in CHECKS},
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
    if status not in SENDABLE_STATUS:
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

    out["uses_hook"] = HOOK_VAR in copy_variables(campaign)
    for k in CHECKS:
        if k != "exists":
            out["checks"][k] = not failures[k]
    out["failures"] = [f for k in CHECKS for f in failures[k]]
    out["flags"] = flags
    out["ok"] = not out["failures"]
    return out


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


def judge_lead(lead: Lead, *, icp: dict, in_campaigns: set[str]
               ) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(failures, flags) for one lead, each a list of (code, reason).
    The ICP rule is `qualify.qualify`, reused, never duplicated."""
    failures: list[tuple[str, str]] = []
    flags: list[tuple[str, str]] = []
    person = lead.person

    # The rule is dispatch's `_email_ok`, reused: it is what decides who is
    # routable at all, so this only spells out which half failed.
    if not _email_ok(person):
        v = Attio.value(person, "email_verification")
        failures.append(("email", "no email address" if not lead.email
                         else f"email_verification is {v}, not Verified"))

    first, _ = _names(person)
    if not real_first_name(first):
        failures.append(("first_name", f"first_name {first!r} is not a single name"))

    if in_campaigns:
        failures.append(("in_instantly",
                         "already in Instantly campaign(s): " + ", ".join(sorted(in_campaigns))))

    fails, icp_flags = qualify(lead.company, person, icp)
    failures.extend(("icp", f) for f in fails)
    flags.extend(("icp", f) for f in icp_flags)

    if lead.needs_hook and not Attio.value(person, HOOK_VAR):
        failures.append(("hook", "campaign copy uses {{outreach_hook}} and the person has none"))
    return failures, flags


def judge_batch(leads: list[Lead], *, icp: dict,
                membership: dict[str, set[str]] | None) -> dict:
    """Every lead judged, plus the one batch-level rule: one person per
    company. The first lead at a company that passes every other check and is
    not `blocked` by the caller is the one that goes; each later one is held.
    `membership` is {email: {campaign ids}} from Instantly, or None when it
    was not fetched (no key), in which case nobody is judged
    already-in-Instantly."""
    out = {"checked": len(leads), "failures": [], "flags": [],
           "membership_checked": membership is not None}
    kept: dict[str, Lead] = {}
    for lead in leads:
        in_campaigns = membership.get(lead.email, set()) if membership else set()
        failures, flags = judge_lead(lead, icp=icp, in_campaigns=in_campaigns)
        if lead.company is not None:
            company_id = Attio.record_id(lead.company)
            first = kept.get(company_id)
            if first is not None:
                company_name = Attio.value(lead.company, "name") or company_id
                failures.append(("one_per_company",
                                 f"second person at {company_name} in this batch "
                                 f"(kept {first.email})"))
            elif not failures and not lead.blocked:
                kept[company_id] = lead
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


def check_leads(instantly: Instantly, leads: list[Lead], *, icp: dict) -> dict:
    """One membership fetch for the whole batch, then the judges."""
    if not leads:
        return judge_batch([], icp=icp, membership=None)
    membership = None
    if instantly.api_key:
        membership = fetch_membership(instantly, [l.email for l in leads if l.email])
    return judge_batch(leads, icp=icp, membership=membership)


def report(campaigns: dict[str, dict], leads: dict | None) -> dict:
    if leads is None:
        leads = {"checked": 0, "skipped": "no routing given, lead checks skipped",
                 "failures": [], "flags": [], "membership_checked": False}
    ok = all(c["ok"] for c in campaigns.values()) and not leads["failures"]
    return {"ok": ok, "campaigns": campaigns, "leads": leads}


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
