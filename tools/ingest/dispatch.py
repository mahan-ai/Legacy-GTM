"""
Dispatch — the Campaign queue goes out.

Two halves, called as two jobs by a Hive agent (no agent code lives here):

    prepare()   sweep the queue, group into segments, hand the payload over
    execute()   take back `segment key -> [instantly campaign ids]`, enroll, push

**Nothing here knows what an ICP is.** The Hive agent reads Notion itself for
campaign context — that structure changes weekly, and encoding it here would
mean a deploy every time a campaign is added. The only contract between the
agent and this module is an **Instantly campaign id**: stable, and it belongs
to the system we actually push to.

**The queue is the input, not a live eligibility query.** Ingest fills the
`campaign_queue` list from whatever sources arrive (5–10 of them). Dispatch
drains it. "Who is worth contacting" stays in ingest, where the evidence is.

**Overflow is fine.** Everything routed is pushed; Instantly's own limits pace
the sending out over days or weeks. No capacity arithmetic here on purpose —
a second pacer would only disagree with Instantly's.

**Even split is the tie-break.** When the agent hands several campaign ids for
one segment, people are spread evenly across them — an A/B test, not an
ambiguity. One deterministic rule rides on top: **nobody re-enters a use case
they have already been through.** The campaign name's last token is the use
case (`Ops/l3/ops-leader/11-250/triage-escalation` -> `triage-escalation`), so
the person's enrollment history *is* the memory; no agent state needed.

v1 is email-only: people with no verified email wait in the queue and are
counted in the report as waiting for HeyReach.
"""
from __future__ import annotations

import collections
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date

from .attio import Attio, AttioError
from .ledger import Ledger, LedgerError
from .qualify import load_icp
from .queue import LIST_NAME, LIST_SLUG
from .reasons import FLAGS, PREFLIGHT_CODE, PREFLIGHT_FLAG_CODE, PREFLIGHT_PRECEDENCE, REASONS
from .report import build_report, now_iso, write_report
from .segment import flatten, key_and_facts
from .write import SENDABLE_VERIFICATION

PEOPLE = "people"
ENROLLMENTS = "campaign_enrollments"

# Every campaign must BCC the CRM funnel or its sends never reach Attio's
# email sync (the counters still move via webhooks, so the gap is invisible).
# Field is `bcc_list` — the legacy `bcc` key is always null. Dispatch refuses
# to push into a campaign missing this; the segment stays queued instead.
REQUIRED_BCC = "crm@naironai.com"


# ─────────────────────────────────────────────────────────────────── instantly

class Instantly:
    """The few Instantly calls dispatch needs. Same dry-run posture as Attio:
    no key or dry run and every push is counted, not sent."""

    def __init__(self, api_key: str | None = None, dry_run: bool = True,
                logger=None) -> None:
        self.api_key = api_key or os.environ.get("INSTANTLY_API_KEY")
        self.dry_run = dry_run
        self.pushes_skipped = 0
        # How many times `update_campaign`/`rename_campaign` had to repair
        # Instantly's own pause-on-any-PATCH behaviour by re-activating a
        # campaign that was Active before the PATCH (`_patch_and_recover`).
        # A run report reads this off the client instance when it's done —
        # the counter the first step of outreach-platforms-2026-09-16.md
        # asked for, so whether this is actually costing anything is a
        # number, not a feeling.
        self.reactivations = 0
        # Optional callable(message) for the re-activation warning; a bare
        # `print` to stderr when none is given, so a caller with real
        # logging can wire it up without this module knowing what logging
        # framework that is.
        self.logger = logger

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"https://api.instantly.ai/api/v2{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json",
                     # Cloudflare in front of api.instantly.ai bans the default
                     # `Python-urllib/3.x` UA outright (error 1010). Any real
                     # product string passes; absence of this header fails.
                     "User-Agent": "gtm-hub-dispatch/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise RuntimeError(
                f"instantly {method} {path} -> {e.code}: {e.read()[:300].decode()}"
            ) from None

    def campaign(self, campaign_id: str) -> dict | None:
        """The full campaign object, or None if the id doesn't exist. This is
        only the fetch: `preflight.judge_campaign` decides whether the campaign
        is fit to receive (status, delays, BCC, senders, copy). Which campaigns
        *should* receive is still the agent's call, made from Notion."""
        try:
            return self._request("GET", f"/campaigns/{campaign_id}")
        except RuntimeError as e:
            if "-> 404" in str(e):
                return None
            raise

    def accounts(self) -> dict[str, dict]:
        """Every sender account, keyed by lowercased email. Pre-flight checks
        that each sender has a first and last name set, because without them
        the recipient sees the raw address. Reads run in dry run too."""
        if not self.api_key:
            return {}
        out: dict[str, dict] = {}
        cursor, seen = None, set()
        while True:
            path = "/accounts?limit=100"
            if cursor:
                # The cursor carries '&' and '@'; quote it or the query splits.
                path += "&starting_after=" + urllib.parse.quote(cursor, safe="")
            page = self._request("GET", path)
            items = page.get("items") or []
            for acct in items:
                email = (acct.get("email") or "").strip().lower()
                if email:
                    out[email] = acct
            cursor = page.get("next_starting_after")
            if not cursor or not items or cursor in seen:
                return out
            seen.add(cursor)

    def leads_by_email(self, emails: list[str]) -> dict[str, set[str]]:
        """{email: {campaign ids}} for every given email Instantly already
        holds in a campaign. This is the cross-lane exclusion: one question
        to the system that actually sends, no date logic on our side."""
        if not self.api_key:
            return {}
        out: dict[str, set[str]] = collections.defaultdict(set)
        unique = list(dict.fromkeys(e.strip().lower() for e in emails if e and e.strip()))
        for i in range(0, len(unique), 100):
            body = {"contacts": unique[i:i + 100], "in_campaign": True, "limit": 100}
            seen = set()
            while True:
                page = self._request("POST", "/leads/list", body)
                items = page.get("items") or []
                for row in items:
                    # One row per membership; list-only rows have no campaign.
                    if row.get("campaign") and row.get("email"):
                        out[row["email"].strip().lower()].add(row["campaign"])
                # Instantly returns `next_starting_after` on every non-empty
                # page, full or not, so the cursor alone would cost a second,
                # empty request per chunk. A short page is the last page.
                if len(items) < body["limit"] or not page.get("next_starting_after"):
                    break
                cursor = items[-1].get("id")
                if not cursor or cursor in seen:
                    break
                seen.add(cursor)
                body = {**body, "starting_after": cursor}
        return dict(out)

    def add_lead(self, campaign_id: str, lead: dict) -> bool:
        if self.dry_run or not self.api_key:
            self.pushes_skipped += 1
            return True
        self._request("POST", "/leads", {"campaign": campaign_id, **lead})
        return True

    def campaigns(self) -> list[dict]:
        """Every campaign in the workspace, full objects. Paginated exactly
        like `accounts()` — same cursor, same quoting, same stop condition —
        because `instantly_setup` cross-checks its hardcoded PM_CAMPAIGNS
        dict against this list and the two pagers must never drift apart."""
        if not self.api_key:
            return []
        out: list[dict] = []
        cursor, seen = None, set()
        while True:
            path = "/campaigns?limit=100"
            if cursor:
                # Same cursor hazard as accounts(): it carries '&' and '@'.
                path += "&starting_after=" + urllib.parse.quote(cursor, safe="")
            page = self._request("GET", path)
            items = page.get("items") or []
            out.extend(items)
            cursor = page.get("next_starting_after")
            if not cursor or not items or cursor in seen:
                return out
            seen.add(cursor)

    def campaign_analytics(self) -> list[dict]:
        """Per-campaign lead and contact counts. VERIFIED: a bare JSON list
        ({campaign_id, campaign_name, leads_count, contacted_count, ...}) —
        unlike every other list endpoint here, this one is not paginated."""
        if not self.api_key:
            return []
        return self._request("GET", "/campaigns/analytics")

    def update_campaign(self, campaign_id: str, patch: dict) -> dict:
        """PATCH the campaign (VERIFIED route: POST and PUT both 404 on
        this endpoint). The never-activate-a-campaign-that-wasn't-already-
        Active invariant lives here, in the client, first line, non-
        negotiable — so no caller, present or future, can PATCH a status
        through this method.

        Instantly pauses ANY active campaign on ANY PATCH — a bare rename
        included (tools/ingest/CLAUDE.md, seen twice on 2026-09-14/15) —
        so this method absorbs that side effect itself rather than leaving
        every caller to remember to check and fix it: see
        `_patch_and_recover`, which reads the campaign's status before the
        PATCH and re-activates only if it was Active and came back
        something else. `reactivated: True` rides in the returned dict
        when that happened; `self.reactivations` counts it across the
        client's lifetime so a run report can carry the number.
        """
        if "status" in patch:
            raise ValueError("update_campaign refuses a 'status' key: "
                             "campaigns are never activated or paused from here")
        if self.dry_run or not self.api_key:
            return {"dry_run": True, "id": campaign_id, "patch": patch}
        return self._patch_and_recover(campaign_id, patch)

    def rename_campaign(self, campaign_id: str, name: str) -> dict:
        """The one sanctioned name write in the repo (campaign_reconcile.py's
        renames). `update_campaign` by convention never carries a `name` key
        — renaming is not configuring — so this is the dedicated route for
        it, through the SAME pause-recovery path (`_patch_and_recover`) as
        `update_campaign`. Nothing outside this class needs `_request` for a
        rename any more.
        """
        if self.dry_run or not self.api_key:
            return {"dry_run": True, "id": campaign_id, "patch": {"name": name}}
        return self._patch_and_recover(campaign_id, {"name": name})

    def _patch_and_recover(self, campaign_id: str, patch: dict) -> dict:
        """PATCH `campaign_id`, then repair Instantly's own pause-on-any-
        PATCH behaviour: read the campaign's status BEFORE the PATCH, and
        if it was Active (1) and comes back anything else afterward, POST
        `/campaigns/{id}/activate` and read back once more. A campaign
        that was NOT Active before this PATCH is never activated here,
        whatever status it lands on — this is recovery from a side effect
        Instantly itself causes, never a way to turn on a Draft or Paused
        campaign.

        Only reached from a live client: `update_campaign` and
        `rename_campaign` both return before this point for a dry run or a
        missing key, so a dry-run client never PATCHes and therefore never
        needs to recover from one either.
        """
        before = self.campaign(campaign_id) or {}
        was_active = before.get("status") == 1
        self._request("PATCH", f"/campaigns/{campaign_id}", patch)
        after = self.campaign(campaign_id) or {}
        result = dict(after)
        if was_active and after.get("status") != 1:
            self._warn(f"instantly campaign {campaign_id} was paused by its "
                      f"own PATCH; re-activating")
            self._request("POST", f"/campaigns/{campaign_id}/activate", {})
            after = self.campaign(campaign_id) or {}
            result = dict(after)
            result["reactivated"] = True
            self.reactivations += 1
        return result

    def _warn(self, message: str) -> None:
        if callable(self.logger):
            self.logger(message)
        else:
            print(f"[instantly] {message}", file=sys.stderr)


# ──────────────────────────────────────────────────────────────────── sweeping

@dataclass
class Queued:
    """One person waiting in the queue, with their company and list entry."""
    person: dict
    company: dict | None
    entry_id: str | None = None

    @property
    def record_id(self) -> str:
        return Attio.record_id(self.person)


@dataclass
class Segment:
    """A group of queued people that route together.

    Segment, never person. Routing per person is unauditable — you cannot
    explain why one lead went one way and an identical one went another — and
    it turns ~30 agent decisions into 2,000.
    """
    key: str
    facts: dict
    people: list[Queued] = field(default_factory=list)

    @property
    def size(self) -> int:
        return len(self.people)


def segment_key(person: dict | None, company: dict | None) -> tuple[str, dict]:
    """The routing key and its facts — see `segment.key_and_facts`.

    Kept as a thin alias because dispatch used to own its own copy, and the two
    definitions had already drifted apart.
    """
    return key_and_facts(person, company)


# The one RESERVED top-level key in a routing.json: the batch allowlist the
# planner writes (`tools.planner.route.with_people`), never a segment key. A
# real segment key is always six " / "-joined parts (`segment.key_and_facts`),
# so this name can never collide with one.
PEOPLE_KEY = "people"


def normalize_routing(routing: dict) -> dict[str, dict]:
    """Accept both routing shapes the agent may send.

        {"<segment>": ["cid", ...]}                          plain
        {"<segment>": {"campaigns": [...], "require": [...]}} with required vars

    `require` carries the campaign's **Required variables** from Notion. The
    agent copies them across; nothing here reads Notion.

    A `"people": [record id, ...]` entry alongside the segments is the
    planner's batch allowlist and is NOT a segment: it is skipped here and
    read separately by `routing_people()`. Accepting a routing dict with or
    without it is the backward-compatible half of the 25-account rule — a
    hand-written routing keeps working untouched.
    """
    out: dict[str, dict] = {}
    for key, value in (routing or {}).items():
        if key == PEOPLE_KEY:
            continue
        if isinstance(value, dict):
            out[key] = {
                "campaigns": [c for c in (value.get("campaigns") or []) if isinstance(c, str)],
                "require": [v for v in (value.get("require") or []) if isinstance(v, str)],
            }
        else:
            out[key] = {"campaigns": [c for c in (value or []) if isinstance(c, str)],
                        "require": []}
    return out


def routing_people(routing: dict) -> set[str] | None:
    """The batch allowlist, or None when the routing carries no `people` key.

    None means "unbounded", the pre-2026-09-15 behaviour: every queue entry
    whose segment is in the table is routed. A set — even an empty one —
    means the planner bounded this run to exactly those Attio person record
    ids, and everyone else in the queue stops `dispatch:not_in_batch`.

    None and `[]` are deliberately different answers, so "the planner picked
    nobody" can never be read as "route the whole queue".
    """
    if not isinstance(routing, dict) or PEOPLE_KEY not in routing:
        return None
    value = routing.get(PEOPLE_KEY)
    if value is None:
        return None
    return {r for r in (value or []) if isinstance(r, str) and r}


def _email(person: dict) -> str | None:
    entries = (person.get("values") or {}).get("email_addresses") or []
    return entries[0].get("email_address") if entries else None


def _names(person: dict) -> tuple[str, str]:
    entries = (person.get("values") or {}).get("name") or []
    first = (entries[0].get("first_name") or "") if entries else ""
    last = (entries[0].get("last_name") or "") if entries else ""
    return first, last


def _email_ok(person: dict) -> bool:
    # decisions.md + write.SENDABLE_VERIFICATION: Verified AND Catch-all are
    # both sendable (Catch-all capped at one per account per cycle — see
    # `preflight.judge_batch`'s `catch_all_kept`). A literal-"Verified"-only
    # check here made `gate:catch_all_cap` unreachable: every Catch-all
    # person was dropped right here, before routing, and failed
    # `preflight:email` a second time if reached directly (WP6b review).
    return (Attio.value(person, "email_verification") in SENDABLE_VERIFICATION
            and bool(_email(person)))


# ──────────────────────────────────────────────── what the copy actually sees

# Instantly renders four lead fields under names of its OWN; everything else
# in an email is a custom variable, matched on the exact spelling the copy
# uses. `segment.flatten` speaks Attio slugs (`name`, `company_name`), which
# is a different vocabulary — and the missing-variable guard used to check
# the Campaigns tab's Required names against it. On 2026-09-15 that held 21
# of 21 leads on `firstName, companyName`, two variables dispatch had been
# sending all along as built-in fields, while a copy writing {{location}}
# would have rendered a hole with the guard perfectly satisfied. Both halves
# now resolve against the PAYLOAD, which is the only thing Instantly sees.
BUILTIN_VARS = {
    "firstName": "first_name",
    "lastName": "last_name",
    "companyName": "company_name",
    "email": "email",
}


def lead_payload(person: dict, company: dict | None,
                 variables: dict[str, str] | None = None) -> dict:
    """The exact body `Instantly.add_lead` posts for this person.

    Built first and judged second, so the guard can never disagree with the
    push about what this lead carries. `variables` overrides the flattened
    custom variables (a caller that already computed them); it is never a
    way to send a different set than the guard read.
    """
    first, last = _names(person)
    return {
        "email": _email(person) or "",
        "first_name": first,
        "last_name": last,
        "company_name": (Attio.value(company, "name") if company else None) or "",
        "custom_variables": flatten(person, company) if variables is None else variables,
    }


def resolve_required(payload: dict, name: str) -> str:
    """What Instantly will render for `{{name}}` given this payload.

    A built-in lead field under Instantly's own name (`firstName` ->
    `first_name`), otherwise the custom variable spelled exactly that way.
    Empty string means the copy would show a hole — the ONE definition of
    "missing", shared by dispatch's push guard and `preflight`'s hook check
    so a lead is never held twice for the same absent fact.
    """
    builtin = BUILTIN_VARS.get(name)
    value = (payload.get(builtin) if builtin
             else (payload.get("custom_variables") or {}).get(name))
    return str(value).strip() if value is not None else ""


def missing_required(payload: dict, required) -> list[str]:
    """The required variables this payload cannot fill, in the order asked."""
    return [v for v in (required or []) if not resolve_required(payload, v)]


# Enrollments written before the 2026-09-15 rename still carry the old
# campaign names; their last token must mean the same use case as the tab's,
# or a person who sat in `PM/2026-09/podcast-invite` would be offered the
# podcast lane again as if new.
LEGACY_USE_CASE = {
    "podcast-invite": "podcast",
    "advisor-invite": "mentorship",
    "dom-owner-report": "owner-report",
}


def use_case_token(campaign_name: str | None) -> str | None:
    """`Ops/l3/ops-leader/11-250/triage-escalation` -> `triage-escalation`.
    Close-era names ("PM list all in one") have no slash and yield None —
    history from before the naming convention can't block anything. Legacy
    lane names map through LEGACY_USE_CASE."""
    if not campaign_name or "/" not in campaign_name:
        return None
    token = campaign_name.rstrip("/").rsplit("/", 1)[-1].strip().lower() or None
    return LEGACY_USE_CASE.get(token, token) if token else None


def required_for(entry: dict, cid: str, campaigns: dict) -> list[str]:
    """The full Required set for ONE segment-entry's use of `cid`: that
    entry's own tab `require` union what `cid`'s own copy references
    (`preflight.copy_required_vars`, already computed when the campaign was
    judged — `campaigns[cid]["copy_required_vars"]`, no second fetch).

    Computed per (segment, campaign) pair, never aggregated across every
    segment that happens to route to the same campaign id: a campaign's
    Required set is a property of its OWN copy and the ONE routing row
    asking for it, not of every other row that reuses the id (two routing
    entries can legitimately declare different `require` lists for the same
    campaign — a fixture reusing one campaign id across segments is the
    common case in tests, and each segment's own declared facts must stay
    its own).
    """
    copy_vars = set(campaigns.get(cid, {}).get("copy_required_vars") or [])
    return sorted(set(entry.get("require") or []) | copy_vars)


def cannot_go(person: dict, company: dict | None, tried: set[str],
              options: list[tuple[str, str]],
              required_by_cid: dict[str, list[str]]) -> str | None:
    """Why execute will drop this person before the push, known before the
    lead gate runs: every option's use case already tried (`assign` would
    return None), or every live option is missing a Required variable.
    Pre-flight's one-per-company rule must not let such a person claim the
    company slot, or the colleague behind them is held for someone who never
    goes, run after run.

    `required_by_cid` maps each option's campaign id to ITS OWN required
    set — the routing table's `require` union what that campaign's copy
    actually uses (`execute`'s own `required_by_cid`, the same union the
    push guard judges below). A person short of a fact only ONE option's
    copy needs can still go via another option, so this only calls someone
    blocked when EVERY live option would hold them — the same verdict the
    guard would reach whichever option `assign` eventually picks.
    """
    if all(token and token in tried for _, token in options):
        return "exhausted"
    payload = lead_payload(person, company)
    if options and all(missing_required(payload, required_by_cid.get(cid, []))
                       for cid, _ in options):
        return "missing_variables"
    return None


def assign(people_tried: list[set[str]], options: list[tuple[str, str]]) -> list[str | None]:
    """Even split with the re-touch rule, as a pure function so it's testable.

    people_tried: per person, the use-case tokens they've already been through.
    options: (campaign_id, use_case_token) pairs the agent chose for the segment.
    Returns a campaign id per person, or None when every option is exhausted.
    Balances by picking the least-loaded eligible option, so the split stays
    even even when some people are barred from some options.
    """
    load: dict[str, int] = {cid: 0 for cid, _ in options}
    out: list[str | None] = []
    for tried in people_tried:
        allowed = [cid for cid, token in options if not token or token not in tried]
        if not allowed:
            out.append(None)
            continue
        pick = min(allowed, key=lambda cid: load[cid])
        load[pick] += 1
        out.append(pick)
    return out


# ──────────────────────────────────────────────────────────────────── the work

class Dispatcher:
    def __init__(self, attio: Attio, instantly: Instantly | None = None,
                 icp: dict | None = None) -> None:
        self.attio = attio
        self.instantly = instantly or Instantly(dry_run=attio.dry_run)
        # The ICP the lead gate judges against. None means `icp.json` is read
        # at execute time (the "ICP changed" lever); tests inject their own.
        self.icp = icp
        self._list_id: str | None = None

    # ---------------------------------------------------------------- reading

    def _queue_list_id(self) -> str | None:
        if self._list_id:
            return self._list_id
        for lst in self.attio._request("GET", "/lists")["data"]:
            if lst.get("api_slug") == LIST_SLUG:
                self._list_id = lst["id"]["list_id"]
                return self._list_id
        return None

    def sweep(self, progress=None, ledger=None) -> list[Queued]:
        """Everyone currently on the Campaign queue list.

        Returns empty rather than raising when the list doesn't exist — that is
        the state of a workspace where ingest has never staged anyone, and it
        is a report, not a crash.

        `ledger` is the `dispatch` ledger stage, optional so `prepare()` and
        every other caller stays untouched. When given, every queue entry
        *arrives* here — a queue entry is the unit that can vanish, not the
        person — and an entry pointing at a deleted record is decided right
        here (`dispatch:ghost_entry`), since nothing downstream ever sees it.
        `execute()` decides everyone who does come back.
        """
        say = progress or (lambda m: None)
        list_id = self._queue_list_id()
        if not list_id:
            return []

        entries, offset = [], 0
        while True:
            page = self.attio._request(
                "POST", f"/lists/{list_id}/entries/query",
                {"limit": 500, "offset": offset},
            )["data"]
            entries.extend(page)
            if len(page) < 500:
                break
            offset += len(page)
        say(f"queue has {len(entries)} entries")

        # Read the queued people and their companies by id, in batches. The
        # reads scale with the queue, never with the CRM (a full walk over
        # 38k people to pick out 3k was ~10 minutes of rate-limited paging).
        entry_by_person = {e["parent_record_id"]: e["id"]["entry_id"]
                           for e in entries if e.get("parent_record_id")}
        if ledger is not None:
            ledger.arrive(list(entry_by_person.keys()))
        say(f"loading {len(entry_by_person)} queued people")
        people = self.attio.by_ids(PEOPLE, entry_by_person)
        company_ids = set()
        for p in people.values():
            ref = (p.get("values") or {}).get("company") or []
            if ref:
                company_ids.add(ref[0].get("target_record_id"))
        say(f"loading {len(company_ids)} companies")
        companies = self.attio.by_ids("companies", company_ids)

        out = []
        for pid, entry_id in entry_by_person.items():
            person = people.get(pid)
            if person is None:
                if ledger is not None:
                    ledger.stop(pid, "dispatch:ghost_entry")
                continue          # entry points at a deleted record
            ref = (person.get("values") or {}).get("company") or []
            company = companies.get(ref[0].get("target_record_id")) if ref else None
            out.append(Queued(person=person, company=company, entry_id=entry_id))
        return out

    def _history(self, wanted: set[str], progress=None) -> dict[str, dict]:
        """Enrollment history for the queued people: per person, the use-case
        tokens tried and the exact campaign ids entered. This is the re-touch
        memory — the CRM already holds it, so the agent doesn't have to."""
        say = progress or (lambda m: None)
        out: dict[str, dict] = {pid: {"tokens": set(), "campaign_ids": set()}
                                for pid in wanted}
        if not wanted:
            # Nobody to annotate, nothing to read: the empty case returns
            # in milliseconds, not after a needless request.
            return out
        # Filtered server-side on the person reference, batched by id, so the
        # read is sized by the routed people (not the 37k rows in the object).
        say(f"reading enrollment history for {len(wanted)} people")
        for row in self.attio.referencing(ENROLLMENTS, "person", wanted):
            ref = (row.get("values") or {}).get("person") or []
            pid = ref[0].get("target_record_id") if ref else None
            if pid not in out:
                continue
            token = use_case_token(Attio.value(row, "campaign_name"))
            if token:
                out[pid]["tokens"].add(token)
            cid = Attio.value(row, "instantly_campaign_id")
            if cid:
                out[pid]["campaign_ids"].add(cid)
        return out

    # ---------------------------------------------------------------- prepare

    def prepare(self, progress=None) -> dict:
        """The payload the Hive agent receives. Facts and counts, never a
        recommendation. ~2,000 queued people collapse to a few dozen segment
        cards — the agent routes segments, it never reads leads."""
        queued = self.sweep(progress)
        groups: dict[str, Segment] = {}
        waiting_linkedin = unreachable = 0

        for q in queued:
            if not _email_ok(q.person):
                # v1 is email-only. LinkedIn-only people are not failures —
                # they wait for the HeyReach channel and are counted so the
                # report shows what that channel would unlock.
                if Attio.value(q.person, "linkedin"):
                    waiting_linkedin += 1
                else:
                    unreachable += 1
                continue
            key, facts = segment_key(q.person, q.company)
            seg = groups.get(key)
            if seg is None:
                seg = groups[key] = Segment(key=key, facts=facts)
            seg.people.append(q)

        segments = sorted(groups.values(), key=lambda s: -s.size)
        return {
            "queue_list": LIST_NAME,
            "queued": len(queued),
            "routable_email": sum(s.size for s in segments),
            "waiting_for_heyreach": waiting_linkedin,
            "unreachable_no_channel": unreachable,
            "segments": [
                {"key": s.key, "count": s.size, **s.facts,
                 "sample_titles": _sample_titles(s),
                 "variable_coverage": _coverage(s)}
                for s in segments
            ],
        }

    # ---------------------------------------------------------------- execute

    def execute(self, routing: dict[str, list[str]], progress=None, *,
                label: str = "dispatch", write_run_report: bool = True,
                report_dir: str | None = None,
                planner_run: str | None = None) -> dict:
        """Take the agent's routing table and make it real.

        Order per person is load-bearing: enrollment row FIRST, then the
        Instantly push, then the queue entry removal. A push with no enrollment
        row is invisible to screening — the person gets contacted again by the
        next batch. A row with no push errs the safe way and shows in the
        report. A surviving queue entry self-heals: tomorrow's execute sees the
        enrollment and just completes the removal.

        Pre-flight runs first, dry run and apply alike (`preflight.py`): a
        campaign that fails a check receives nobody, a lead that fails is held.
        Dry run differs from apply only in the writes.

        Four ledger stages, in the order a person moves through them:
        `dispatch` (every queue entry) -> `route` (segment has a live
        campaign or not) -> `preflight` (the per-lead judge) -> `push` (the
        actual enroll-and-send). This is a second, itemised view of the exact
        same decisions the counters above already make — nothing here changes
        who goes, only what gets written down about it. `execute` never
        raises `LedgerError`: a Lambda calls this, and a bug in the
        bookkeeping must never take down a real push. Every ledger call is
        routed through `_ledger_safe`, which swallows `LedgerError` and lets
        the resulting imbalance show up in the report instead of a traceback.

        **The batch allowlist** (`routing["people"]`, 2026-09-15). Routing is
        by SEGMENT, but the population is the whole Campaign queue, so a
        25-account batch routed every queued person who happened to share a
        segment key with one of its picks — 791 people on the day this was
        found, against decisions.md's "batches of 25 accounts, no more". When
        the routing carries `people`, this run is bounded to exactly those
        Attio person record ids: everyone else in the queue still ARRIVES at
        the `dispatch` stage and stops `dispatch:not_in_batch`, so the ledger
        balances and the report says how many were left for later batches.
        Nobody is ever enqueued here — a pick on the allowlist that is not in
        the queue is reported under `picks_not_in_queue` (the dispatch-side
        truth behind the planner's own `fill:not_in_queue` flag), never
        added. Without `people` nothing changes: a hand-written routing
        table sweeps the queue exactly as before.

        `planner_run`, when given, calls `planner_writeback` once execute has
        finished — see that function's docstring. It never changes anything
        about the push itself; it is purely what happens to the numbers
        afterward.
        """
        from . import preflight          # preflight imports this module; no cycle at load
        say = progress or (lambda m: None)
        started = now_iso()
        led = Ledger("ingest", vocabulary=REASONS, flag_vocabulary=FLAGS)
        dispatch_stage = led.stage("dispatch")
        route_stage = led.stage("route", input="dispatch")

        def _ledger_safe(fn, *a, **kw) -> None:
            try:
                fn(*a, **kw)
            except LedgerError as e:
                say(f"ledger bookkeeping bug (never fatal): {e}")

        def _finish(rep: dict) -> dict:
            # THE FIX (2026-09-16): the ledger — `stages` (and `ledger`, the
            # older name test_ingest.py already reads — same list, same
            # shape, `Stage.to_dict()`), `balanced`, `unbalanced`,
            # `ledger_rendered` — is attached to `rep` FIRST, before
            # `planner_writeback` is ever called. Before this fix, the call
            # order was reversed: `planner_writeback(planner_run, rep, ...)`
            # ran, and only afterward did `rep['ledger']` (and friends) get
            # set. `pushed`/`by_campaign`/`needs_activation`/
            # `picks_not_in_queue` were already on `rep` by the time
            # `_finish` runs either way — those are set earlier in
            # `execute` — but the per-stage id detail was not, so on the
            # live `--apply --planner-run` hot path the planner's own
            # `tools.planner.writeback.went_ids` always got a report with NO
            # `stages` key at all: only the top-level counters, never a
            # positive, itemised account of who actually reached `push`.
            # `went_ids` now defends itself against that shape regardless
            # (`tools/planner/CLAUDE.md`), but dispatch should hand over the
            # finished report, not force the planner to guess around a
            # half-built one.
            #
            # These are computed straight off `led` (the same object
            # `build_report`/`write_report` will read again just below) —
            # not by calling `build_report` here — because `build_report`
            # needs `extra`, and `extra` itself needs to carry this call's
            # own `planner_writeback` result. Computing it twice is
            # redundant but not wrong: nothing about `led` mutates between
            # the two reads, so both computations agree.
            stages = led.to_dict()
            ledger_unbalanced: list[str] = []
            for stg in led._stages.values():
                try:
                    stg.balance()
                except LedgerError as e:
                    ledger_unbalanced.append(str(e))
            rep["ledger"] = stages
            rep["stages"] = stages
            rep["balanced"] = not ledger_unbalanced
            rep["unbalanced"] = ledger_unbalanced
            rep["ledger_rendered"] = led.render()

            # Planner write-back happens here, immediately before the report
            # is persisted, so the file on disk and the dict this returns
            # always agree on what was called — and the planner now sees the
            # complete, finished report (ledger included), never a
            # half-built one. The early "no campaign passed pre-flight"
            # return never reaches this at all — its own literal
            # {"called": False, ...} is set at the return site instead.
            if "planner_writeback" in rep:
                pass          # the early short-circuit already set its own literal
            elif planner_run:
                rep["planner_writeback"] = planner_writeback(
                    planner_run, rep, attio=self.attio, apply=not self.attio.dry_run)
            else:
                rep["planner_writeback"] = None
            ended = now_iso()
            cost = {"instantly_pushes": rep.get("pushed", 0)}
            pf = rep.get("preflight") or {}
            extra = {
                "routed": rep.get("routed", 0), "pushed": rep.get("pushed", 0),
                "exhausted_use_cases": rep.get("exhausted_use_cases", 0),
                "already_enrolled": rep.get("already_enrolled", 0),
                "unrouted_people": rep.get("unrouted_people", 0),
                "held_missing_variables": rep.get("held_missing_variables", 0),
                "held_preflight": rep.get("held_preflight", 0),
                "already_in_instantly": rep.get("already_in_instantly", 0),
                # The 25-account rule's three numbers, on disk for the same
                # reason `preflight` and `needs_activation` are: "how much of
                # the queue did this batch leave alone, and which of its own
                # picks never made it to the queue" must be answerable from
                # tools/ingest/runs/<date>-<label>.json, not from scrollback.
                "batch_people": rep.get("batch_people"),
                "not_in_batch": rep.get("not_in_batch", 0),
                "picks_not_in_queue": rep.get("picks_not_in_queue", []),
                "lead_cap": pf.get("lead_cap"),
                "capacity": pf.get("capacity"),
                # The whole pre-flight verdict, campaigns included, rides into
                # the persisted file (2026-09-15): the printed report carried
                # `preflight.campaigns` but the file on disk only ever kept
                # `lead_cap`/`capacity`, so "which campaign failed and why"
                # died with the terminal scrollback and the only way to answer
                # it later was a three-minute re-run. `lead_cap`/`capacity`
                # stay where they are — anything already reading them keeps
                # working.
                "preflight": pf,
                "planner_writeback": rep.get("planner_writeback"),
                # Same reasoning as `preflight` just above: without this the
                # go step's activation list would only ever exist in
                # terminal scrollback, never survive to
                # `tools/ingest/runs/<date>-<label>.json`.
                "needs_activation": rep.get("needs_activation", []),
            }
            kwargs = dict(tool="ingest", label=label, ledger=led, started=started,
                         ended=ended, cost=cost, applied=not self.attio.dry_run,
                         extra=extra)
            if write_run_report:
                path, built = write_report(directory=report_dir, **kwargs)
            else:
                path, built = None, build_report(**kwargs)
            # `built` recomputes the identical ledger facts already attached
            # to `rep` above (same `led`, nothing mutates it in between) —
            # reassigning from `built` here keeps the persisted file and the
            # returned dict provably in agreement rather than trusting two
            # independent computations to have matched.
            rep["ledger"] = built["stages"]
            rep["stages"] = built["stages"]
            rep["balanced"] = built["balanced"]
            rep["unbalanced"] = built["unbalanced"]
            rep["run_report"] = path
            rep["ledger_rendered"] = led.render()
            return rep

        plan = normalize_routing(routing)
        # None = unbounded (legacy hand-written routing); a set = this run is
        # the planner's batch and nothing outside it moves. See the docstring.
        allowlist = routing_people(routing)
        if allowlist is not None:
            say(f"batch allowlist: {len(allowlist)} people from the plan's picks")

        # Campaign gate: every id judged against Instantly once, up front, and
        # before any Attio read. The judge carries name/exists/token/has_bcc
        # for the rest of execute; `ok` is the strict superset of the old
        # exists-and-has-bcc test (status, delays, senders, copy on top).
        cids_all = list(dict.fromkeys(c for e in plan.values() for c in e["campaigns"] if c))
        campaigns = preflight.check_campaigns(self.instantly, cids_all,
                                              strict=not self.attio.dry_run)

        # THE DEFECT FIX (2026-09-15, campaign-copy-review-2026-09-15.md): a
        # campaign's real Required set is its OWN routing entry's declared
        # `require` UNION whatever its copy references (`required_for`,
        # from `preflight.copy_required_vars` — already computed above when
        # the campaign was judged, no second Instantly fetch). A campaign
        # whose copy uses {{location}} while the tab names only `firstName`
        # used to satisfy the push guard perfectly while rendering a hole;
        # the copy is now the source of truth for what a lead needs. That
        # per-segment union is applied at the two places that judge a lead
        # against it (`cannot_go` below, and the push guard further down) —
        # `required_for` is what computes it, called fresh for each segment
        # so a campaign reused by several routing rows never inherits a
        # variable another row declared for itself.
        #
        # `required_from_copy`, written back onto each campaign's judged
        # dict (and therefore riding into `report.preflight.campaigns`), is
        # a REPORTING fact only — every copy variable that at least one
        # referencing routing row does not already declare — so the tab can
        # be corrected later without re-deriving it from a run report.
        required_from_copy_by_cid: dict[str, set[str]] = collections.defaultdict(set)
        for entry in plan.values():
            entry_require = set(entry["require"])
            for cid in entry["campaigns"]:
                copy_vars = set(campaigns.get(cid, {}).get("copy_required_vars") or [])
                required_from_copy_by_cid[cid].update(copy_vars - entry_require)
        for cid, camp in campaigns.items():
            camp["required_from_copy"] = sorted(required_from_copy_by_cid.get(cid, set()))

        unknown = sorted(cid for cid, c in campaigns.items() if not c["exists"])
        if unknown and self.instantly.api_key:
            say(f"{len(unknown)} campaign ids not found in Instantly — their segments stay queued")
        missing_bcc = sorted(cid for cid, c in campaigns.items()
                             if c["exists"] and not c["has_bcc"])
        if missing_bcc and self.instantly.api_key:
            say(f"{len(missing_bcc)} campaigns missing the {REQUIRED_BCC} BCC — refusing to push into them")
        live_plan = {key: [c for c in e["campaigns"] if c in campaigns and campaigns[c]["ok"]]
                     for key, e in plan.items()}
        bad = [c for c in cids_all if not campaigns[c]["ok"]]
        if bad and self.instantly.api_key:
            say(f"{len(bad)} campaigns failed pre-flight: their segments stay queued")

        # Fleet capacity is a read, not a gate (decisions.md 2026-09-14):
        # computed once here so both the short-circuit report below and the
        # real one further down carry the same number.
        capacity = preflight.fleet_capacity(preflight.fetch_accounts(self.instantly))

        report = {
            "applied": not self.attio.dry_run,
            "routed": 0, "pushed": 0, "exhausted_use_cases": 0,
            "already_enrolled": 0, "unrouted_people": 0,
            "by_campaign": {}, "unrouted_segments": [], "unknown_campaign_ids": unknown,
            "campaigns_missing_bcc": missing_bcc,
            "missing_variables": {}, "held_missing_variables": 0,
            "held_preflight": 0, "already_in_instantly": 0,
            # The batch allowlist's two numbers. `batch_people` is None when
            # the routing carried no `people` key (unbounded, legacy);
            # `not_in_batch` counts the queue entries left for a later batch;
            # `picks_not_in_queue` names the allowlisted picks the sweep never
            # saw — dispatch enqueues nobody, so this is a report, not a fix.
            "batch_people": None if allowlist is None else len(allowlist),
            "not_in_batch": 0,
            "picks_not_in_queue": [],
            "preflight": preflight.report(campaigns, None, capacity=capacity),
            "failures": [],
            # Every Draft (status 0) campaign that received (or, in a dry
            # run, would have received) at least one lead THIS run — the go
            # step's punch list for which campaigns to activate now that
            # they have leads. Empty here; the real loop below fills it in
            # right before `report["pushed"]` is computed.
            "needs_activation": [],
        }
        if not any(live_plan.values()):
            # Nothing can receive, so the queue is not worth reading — the
            # size-aware read this module is built around. Nobody is swept,
            # so nobody arrives at `dispatch` or `route` either: 0 = 0 + 0,
            # both stages balance with nothing in them. There is no id to
            # stop a `route:campaign_failed_preflight` against without paying
            # for the read this branch exists to avoid.
            report["note"] = "no campaign passed pre-flight; queue not read"
            report["preflight"]["leads"]["skipped"] = report["note"]
            # The planner has nothing to write back either — no campaign
            # means nobody went — and this branch never reaches the real
            # write-back call further down `_finish`, so its own literal
            # takes the place `_finish` would otherwise fill in.
            report["planner_writeback"] = {"called": False,
                                           "reason": "no campaign passed pre-flight"}
            return _finish(report)

        queued = self.sweep(say, ledger=dispatch_stage)

        def in_batch(q: Queued) -> bool:
            return allowlist is None or q.record_id in allowlist

        if allowlist is not None:
            # Purely a report line: the allowlisted picks the sweep never
            # returned. Measured against what came back, so a ghost entry
            # (queued, but the person record is deleted) counts here too —
            # dispatch could not act on it either way. Never enqueued.
            report["picks_not_in_queue"] = sorted(
                allowlist - {q.record_id for q in queued})
            if report["picks_not_in_queue"]:
                say(f"{len(report['picks_not_in_queue'])} pick(s) on the allowlist "
                    f"are not in the queue; reported, never enqueued")

        # Stage 1, `dispatch`: everyone `sweep` returned already arrived and
        # had its ghosts stopped; decide the rest of the swept people here —
        # the same filter `segments` below applies, now recorded per person.
        # Batch membership is decided FIRST: it is the coarser fact (this
        # person belongs to a later batch, whatever else is true of them),
        # and it is the 25-account rule, so it owns the whole stop.
        for q in queued:
            if not in_batch(q):
                report["not_in_batch"] += 1
                _ledger_safe(dispatch_stage.stop, q.record_id, "dispatch:not_in_batch")
            elif not _email_ok(q.person):
                if Attio.value(q.person, "linkedin"):
                    _ledger_safe(dispatch_stage.stop, q.record_id,
                                "dispatch:waiting_for_heyreach")
                else:
                    _ledger_safe(dispatch_stage.stop, q.record_id, "dispatch:no_channel")
            else:
                _ledger_safe(dispatch_stage.pass_on, q.record_id)
        if allowlist is not None:
            say(f"{report['not_in_batch']} queue entr(ies) left for a later batch")

        segments: dict[str, Segment] = {}
        for q in queued:
            if not in_batch(q) or not _email_ok(q.person):
                continue
            key, facts = segment_key(q.person, q.company)
            segments.setdefault(key, Segment(key=key, facts=facts)).people.append(q)

        # Stage 2, `route`: everyone who passed `dispatch` arrives here —
        # segments, not people, are what fail this stage, so every member of
        # a dead segment stops under the same code together.
        _ledger_safe(route_stage.arrive,
                    [q.record_id for seg in segments.values() for q in seg.people])

        # Only the people a live campaign can actually receive are looked at
        # from here on: history and pre-flight both scale with the routing,
        # not with the queue.
        batch = [(key, q) for key, seg in segments.items() if live_plan.get(key)
                 for q in seg.people]
        history = self._history({q.record_id for _, q in batch}, say)

        # Lead gate: one batch, one membership question to Instantly. A lead
        # that fails stays queued and is reported; a lead Instantly already
        # holds in any campaign is dequeued, since nothing here could ever
        # push it (the same self-heal the enrollment check below does).
        # `blocked` tells the one-per-company rule which people the loop
        # below will drop anyway, so they never claim a company slot.
        # Per-segment Required sets, once per live segment key rather than
        # once per person: `required_for` is the tab's own `require` for
        # THIS routing row union what each live campaign's copy references
        # — see the comment above `required_from_copy_by_cid` for why this
        # must stay per (segment, campaign), never a global per-cid table.
        required_by_cid_by_key = {
            key: {cid: required_for(plan[key], cid, campaigns) for cid in cids}
            for key, cids in live_plan.items() if cids
        }

        leads = []
        for key, q in batch:
            cids = live_plan[key]
            options = [(cid, campaigns[cid]["token"]) for cid in cids]
            leads.append(preflight.Lead(
                person=q.person, company=q.company,
                needs_hook=any(campaigns[c]["uses_hook"] for c in cids),
                blocked=cannot_go(q.person, q.company, history[q.record_id]["tokens"],
                                  options, required_by_cid_by_key[key])))

        # WP6b gate context: account state (already-loaded companies, two
        # batched Attio reads — see `preflight.fetch_account_views`) and the
        # workspace lead cap (one Instantly analytics read). `strict` mirrors
        # the campaign gate above: an apply run that cannot count the cap
        # refuses every lead rather than pushing unverified.
        companies_by_id = {Attio.record_id(q.company): q.company
                           for _, q in batch if q.company is not None}
        # Review fix (2026-09-15): this read used to be unguarded — an
        # Attio outage mid-`referencing()` call raised straight out of
        # `execute()`, aborting the whole run before `_finish` ever wrote a
        # report, even though the sweep and campaign gate above had already
        # done real work worth recording. `account_views=None` is the exact
        # "not fetched" state `Gates`/`judge_lead` already know how to treat
        # as "this check cannot run" — degrade, never crash.
        catch_all_active: dict[str, bool] = {}
        try:
            account_views = preflight.fetch_account_views(
                self.attio, companies_by_id, catch_all_active_out=catch_all_active)
        except AttioError as e:
            say(f"account views could not be fetched, account-state gate skipped "
                f"this run (never fatal): {e}")
            account_views = None
            catch_all_active = None
        gates = preflight.Gates(
            today=date.today(), account_views=account_views,
            lead_cap=preflight.fetch_lead_cap(self.instantly, incoming=len(leads)),
            catch_all_active=catch_all_active)
        icp = self.icp if self.icp is not None else load_icp()
        verdict = preflight.check_leads(self.instantly, leads, icp=icp, gates=gates,
                                        strict=not self.attio.dry_run)
        report["preflight"] = preflight.report(campaigns, verdict, capacity=capacity)
        dequeue = {f["record_id"] for f in verdict["failures"] if f["code"] == "in_instantly"}
        held = {f["record_id"] for f in verdict["failures"]} - dequeue
        say(f"pre-flight: {verdict['checked']} leads checked, {len(held)} held, "
            f"{len(dequeue)} already in Instantly")

        # Stage 3, `preflight`: arrives every id in `batch`. A lead failing
        # several checks stops under the FIRST by `PREFLIGHT_PRECEDENCE`, so
        # it lands in exactly one bucket; the rest of the story rides in
        # `detail`. `preflight:email` never fires on this path — stage 1's
        # `_email_ok` filter already removed anyone it would catch; the code
        # exists because `preflight.judge_lead` emits it and the standalone
        # `preflight` CLI (no upstream dispatch filter) reaches it, which
        # `test_ledger_preflight_email_code` proves with its own fixture.
        preflight_stage = led.stage("preflight", input="route")
        _ledger_safe(preflight_stage.arrive, [q.record_id for _, q in batch])
        fails_by_person: dict[str, list[dict]] = {}
        for f in verdict["failures"]:
            fails_by_person.setdefault(f["record_id"], []).append(f)
        precedence = {code: i for i, code in enumerate(PREFLIGHT_PRECEDENCE)}
        for rid, fails in fails_by_person.items():
            fails = sorted(fails, key=lambda f: precedence.get(f["code"], len(PREFLIGHT_PRECEDENCE)))
            first, rest = fails[0], [f["code"] for f in fails[1:]]
            detail = first["reason"]
            if rest:
                detail += "; also failed: " + ", ".join(rest)
            # An unmapped bare code falls back to the old `preflight:` guess
            # and, if that isn't a real reasons.py code either, raises
            # LedgerError inside `_ledger_safe` — fail closed, never a
            # silent bucket a new WP6b code could slip into unnoticed.
            code = PREFLIGHT_CODE.get(first["code"]) or f"preflight:{first['code']}"
            _ledger_safe(preflight_stage.stop, rid, code, detail)
        for fl in verdict["flags"]:
            flag_code = PREFLIGHT_FLAG_CODE.get(fl["code"], "preflight:icp_flag")
            _ledger_safe(preflight_stage.flag, fl["record_id"], flag_code, fl["reason"])
        for _, q in batch:
            if q.record_id not in fails_by_person:
                _ledger_safe(preflight_stage.pass_on, q.record_id)

        # Stage 4, `push`: arrives everyone who passed `preflight`. People in
        # `dequeue`/`held` were already decided at stage 3 — this loop's own
        # `continue` for them means they are never arrived here, so nothing
        # below may touch them again.
        push_stage = led.stage("push", input="preflight")

        for key, seg in sorted(segments.items(), key=lambda kv: -kv[1].size):
            entry = plan.get(key) or {"campaigns": [], "require": []}
            cids = live_plan.get(key) or []
            if not cids:
                report["unrouted_people"] += seg.size
                report["unrouted_segments"].append({"key": key, "count": seg.size})
                if key not in plan:
                    for q in seg.people:
                        _ledger_safe(route_stage.stop, q.record_id, "route:unrouted_segment")
                else:
                    detail = ", ".join(sorted(entry["campaigns"]))
                    for q in seg.people:
                        _ledger_safe(route_stage.stop, q.record_id,
                                    "route:campaign_failed_preflight", detail)
                continue
            for q in seg.people:
                _ledger_safe(route_stage.pass_on, q.record_id)

            people = []
            for q in seg.people:
                if q.record_id in dequeue:
                    report["already_in_instantly"] += 1
                    self._remove_entry(q)
                    continue
                if q.record_id in held:
                    report["held_preflight"] += 1
                    continue
                people.append(q)
            _ledger_safe(push_stage.arrive, [q.record_id for q in people])
            options = [(cid, campaigns[cid]["token"]) for cid in cids]
            # THIS segment's own routing row union each live campaign's copy
            # — see `required_for`'s docstring for why this is never a
            # global per-cid table.
            required_by_cid = {cid: required_for(entry, cid, campaigns) for cid in cids}
            tried = [history[q.record_id]["tokens"] for q in people]
            picks = assign(tried, options)     # even split over who actually goes

            for q, pick in zip(people, picks):
                if pick is None:
                    report["exhausted_use_cases"] += 1
                    _ledger_safe(push_stage.stop, q.record_id, "push:exhausted_use_cases")
                    continue
                # The missing-variable guard. A campaign's Required set is the
                # tab's declared names UNION whatever `pick`'s own copy
                # actually references (`required_by_cid` just above, from
                # `preflight.copy_required_vars`) — the tab alone used to
                # under-declare a copy that wrote {{location}} on its own. A
                # lead short of one would receive copy with a hole in it, so
                # it is held — counted, still queued, routed the day the fact
                # lands. The payload is built FIRST and judged second: the
                # names the tab and the copy use are Instantly's rendering
                # names, not Attio slugs, so only the thing actually pushed
                # can answer whether a variable is there (`resolve_required`).
                payload = lead_payload(q.person, q.company)
                missing = missing_required(payload, required_by_cid.get(pick, []))
                if missing:
                    report["held_missing_variables"] += 1
                    for v in missing:
                        report["missing_variables"][v] = \
                            report["missing_variables"].get(v, 0) + 1
                    _ledger_safe(push_stage.stop, q.record_id, "push:missing_variable",
                                ", ".join(missing))
                    continue
                if pick in history[q.record_id]["campaign_ids"]:
                    # Enrolled in this exact campaign already — a survivor of a
                    # half-finished run. Finish the removal, never re-push.
                    report["already_enrolled"] += 1
                    self._remove_entry(q)
                    _ledger_safe(push_stage.stop, q.record_id, "push:already_enrolled")
                    continue
                try:
                    self._enroll_and_push(q, pick, campaigns[pick]["name"], payload)
                except Exception as e:
                    detail = str(e)[:160]
                    report["failures"].append(f"{q.record_id}: {detail}")
                    _ledger_safe(push_stage.stop, q.record_id, "push:failed", detail)
                    continue
                report["routed"] += 1
                stats = report["by_campaign"].setdefault(
                    pick, {"name": campaigns[pick]["name"], "routed": 0})
                stats["routed"] += 1
                _ledger_safe(push_stage.pass_on, q.record_id)
            say(f"routed segment: {key} ({seg.size})")

        report["pushed"] = report["routed"] - self.instantly.pushes_skipped \
            if not self.instantly.dry_run else 0

        # A Draft campaign is never failed by pre-flight (`preflight.
        # judge_campaign`: `preflight:draft_needs_activation`), so `live_plan`
        # can and does route leads into one — Instantly holds them but never
        # sends until the campaign is activated, and Instantly itself
        # refuses to activate a campaign with no leads. This is the list
        # that closes the loop: exactly the Draft campaigns THIS run pushed
        # at least one lead into (dry run counts too — `stats["routed"]` is
        # every successful `_enroll_and_push` call, apply or dry), so the go
        # step knows precisely which ids to activate next. Activation itself
        # is never done here — see `Instantly.update_campaign`'s own
        # never-activate guard and tools/ingest/CLAUDE.md.
        report["needs_activation"] = [
            {"campaign_id": cid, "name": stats["name"], "pushed": stats["routed"]}
            for cid, stats in report["by_campaign"].items()
            if campaigns.get(cid, {}).get("status") == 0 and stats["routed"] > 0
        ]
        return _finish(report)

    def _enroll_and_push(self, q: Queued, campaign_id: str,
                         campaign_name: str | None,
                         payload: dict | None = None) -> None:
        # The SAME payload the push guard judged, passed through rather than
        # rebuilt — a second build could differ from the one that was checked.
        payload = lead_payload(q.person, q.company) if payload is None else payload
        first, last = payload["first_name"], payload["last_name"]
        self.attio.create(ENROLLMENTS, {
            "name": f"{(first + ' ' + last).strip() or 'Unknown'} — {campaign_name or campaign_id}",
            "person": [{"target_object": "people", "target_record_id": q.record_id}],
            **({"company": [{"target_object": "companies",
                             "target_record_id": Attio.record_id(q.company)}]}
               if q.company else {}),
            "campaign_name": campaign_name or campaign_id,
            "instantly_campaign_id": campaign_id,
            "enrolled_date": date.today().isoformat(),
            "outcome": "Active",
            "channel": "Email",
        })
        # Every fact we hold rides along as a custom variable. Code never
        # learns which ones matter — copy references what it needs, so a new
        # personalization idea is an Attio write plus a line of copy, never a
        # deploy. Instantly takes scalars only; `flatten` guarantees that.
        self.instantly.add_lead(campaign_id, payload)
        self._remove_entry(q)

    def _remove_entry(self, q: Queued) -> None:
        if not q.entry_id:
            return
        if self.attio.dry_run:
            self.attio.writes_skipped += 1
            return
        list_id = self._queue_list_id()
        self.attio._request("DELETE", f"/lists/{list_id}/entries/{q.entry_id}")


def planner_writeback(planner_run: str, report: dict, *, attio=None, apply: bool = False) -> dict:
    """tools/planner is built in parallel (WP5). Import it ONLY inside a
    try/except and tolerate the signature: a mismatch must be a line in
    the run report, never a crash on the dispatch hot path.

    CONTRACT asked of WP5:
        tools.planner.writeback(report: dict, *, planner_run: str,
                                attio=None, apply: bool = False) -> dict

    `writeback` may be a function on the package or a submodule exposing
    one; both are accepted. Unsupported kwargs are dropped via
    inspect.signature, and a bare fn(report) is the last fallback.

    Returns {"called": bool, "reason": str, "result": ...} and never raises:
    every way this can go wrong (the package doesn't exist yet, it exists
    but has no writeback, the signature doesn't match, the call itself
    raises) is a line in the returned dict, not an exception out of
    `execute`.
    """
    import importlib
    try:
        planner_pkg = importlib.import_module("tools.planner")
    except ImportError as e:
        return {"called": False, "reason": f"tools.planner not importable: {e}", "result": None}

    fn = getattr(planner_pkg, "writeback", None)
    if fn is not None and not callable(fn):
        # `writeback` resolved to a submodule (tools/planner/writeback.py)
        # rather than a function on the package itself — look one level in.
        fn = getattr(fn, "writeback", None)
    if not callable(fn):
        return {"called": False, "reason": "tools.planner exposes no callable writeback()",
               "result": None}

    import inspect
    offered = {"planner_run": planner_run, "attio": attio, "apply": apply}
    try:
        params = inspect.signature(fn).parameters
        accepted = {k: v for k, v in offered.items() if k in params}
    except (TypeError, ValueError):
        accepted = {}          # a signature inspect can't read: fall back to fn(report)

    try:
        result = fn(report, **accepted) if accepted else fn(report)
    except Exception as e:          # noqa: BLE001 — any failure here is a report line, not a crash
        return {"called": False, "reason": f"tools.planner.writeback raised: {e}", "result": None}
    return {"called": True, "reason": "ok", "result": result}


def _coverage(seg: Segment) -> dict[str, int]:
    """Which variables only *some* of this segment has.

    Universal variables are omitted — the agent needs the gaps, not a wall of
    100%s. This is what lets it see "only 12 of 143 have
    `company_leasing_response_days`" *before* routing them into copy that
    depends on it, instead of discovering it in the report afterwards.
    """
    counts: dict[str, int] = collections.Counter()
    for q in seg.people:
        for name in flatten(q.person, q.company):
            counts[name] += 1
    return {k: v for k, v in sorted(counts.items()) if v < seg.size}


def _sample_titles(seg: Segment, n: int = 5) -> list[str]:
    """Real titles from the segment. The key is coarse by design, so the agent
    needs a look at the raw material to judge which pain actually lands."""
    seen: list[str] = []
    for q in seg.people:
        title = Attio.value(q.person, "job_title")
        if title and title not in seen:
            seen.append(title)
        if len(seen) >= n:
            break
    return seen


# ───────────────────────────────────────────────────────────────────────── cli

def verdict(report: dict) -> tuple[int, list[str]]:
    """The CLI's exit code for one finished `execute` report, plus the lines
    it should write to stderr. Pure: no printing, no I/O, so the rule itself
    has fixture tests (`test_ingest.test_dispatch_exit_codes`).

    THE RULE (2026-09-15). `execute` already routes AROUND a failed campaign:
    the leads bound only for it stop with `route:campaign_failed_preflight`
    and everything else is pushed. Exiting 1 on that made the day's batch loop
    hard-stop over a campaign nobody was waiting on. So exit 1 only when:

      * the run is UNBALANCED — the ledger law, never negotiable; or
      * pre-flight failed AND nothing could be routed at all, which is
        either every routed campaign failing (nobody has anywhere to go) or
        lead failures with zero pushes (dry pushes count — a dry run routes
        into `routed`, `pushed` stays 0 by construction).

    Anything else balanced is a partial day, which is a normal day: exit 0,
    and say on stderr which campaigns were routed around so the problem is
    still loud. The CHECKS THEMSELVES ARE UNCHANGED — this only decides what
    the exit code means; who gets pushed was already decided upstream.
    """
    lines: list[str] = []
    unbalanced = not report.get("balanced", True)
    if unbalanced:
        rendered = report.get("ledger_rendered", "")
        if rendered:
            lines.append(rendered)
        lines.append("UNBALANCED: " + "; ".join(report.get("unbalanced", [])))

    pf = report.get("preflight") or {}
    campaigns = pf.get("campaigns") or {}
    lead_failures = (pf.get("leads") or {}).get("failures") or []
    failed = [(cid, c) for cid, c in campaigns.items() if c.get("failures")]
    n_campaign = sum(len(c.get("failures") or []) for c in campaigns.values())
    # A dry run never pushes (`pushed` is 0 by construction), so `routed` —
    # the count of people enroll-and-pushed, dry or not — is what "something
    # got through" means on both paths.
    moved = (report.get("routed") or 0) or (report.get("pushed") or 0)
    every_campaign_failed = bool(campaigns) and not any(c.get("ok") for c in campaigns.values())
    hard_stop = every_campaign_failed or (bool(lead_failures) and not moved)

    def _detail(cid: str, c: dict) -> str:
        return f"  - {c.get('name') or cid} ({cid}): " + "; ".join(c.get("failures") or [])

    if hard_stop:
        lines.append(f"PRE-FLIGHT FAILED: {n_campaign} campaign problem(s), "
                     f"{len(lead_failures)} lead failure(s); see report.preflight")
        lines.extend(_detail(cid, c) for cid, c in failed)
    else:
        if failed:
            names = ", ".join(f"{c.get('name') or cid}" for cid, c in failed)
            lines.append(f"PRE-FLIGHT: {n_campaign} campaign problem(s) routed around: {names}")
            lines.extend(_detail(cid, c) for cid, c in failed)
        if lead_failures:
            lines.append(f"PRE-FLIGHT: {len(lead_failures)} lead(s) held, "
                         f"{moved} routed; see report.preflight")
    return (1 if unbalanced or hard_stop else 0), lines


def main(argv: list[str] | None = None) -> int:
    """Local mirror of the two Lambda routes, for testing without a deploy.

        python3 -m tools.ingest.dispatch prepare
        python3 -m tools.ingest.dispatch execute routing.json          # dry run
        python3 -m tools.ingest.dispatch execute routing.json --apply
    """
    import argparse
    p = argparse.ArgumentParser(prog="dispatch", description=main.__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare")
    ex = sub.add_parser("execute")
    ex.add_argument("routing", help="JSON file: {segment key: [instantly campaign ids]}")
    ex.add_argument("--apply", action="store_true",
                    help="actually enroll, push, and dequeue (default: dry run)")
    ex.add_argument("--label", default="dispatch",
                    help="run report label (default: dispatch)")
    ex.add_argument("--planner-run", dest="planner_run", default=None,
                    help="planner run id; calls tools.planner.writeback after a successful execute")
    args = p.parse_args(argv)

    apply = getattr(args, "apply", False)
    d = Dispatcher(Attio(dry_run=not apply),
                   Instantly(dry_run=not apply))
    if args.cmd == "prepare":
        print(json.dumps(d.prepare(progress=lambda m: print(f"  [{m}]", flush=True)),
                         indent=1))
    else:
        with open(args.routing) as f:
            routing = json.load(f)
        execute_kwargs = {"progress": lambda m: print(f"  [{m}]", flush=True),
                          "label": getattr(args, "label", "dispatch")}
        # Omitted entirely, not passed as None, when --planner-run wasn't
        # given — keeps `execute()` callable exactly as before for anyone
        # (including a test double) built before this flag existed.
        planner_run = getattr(args, "planner_run", None)
        if planner_run:
            execute_kwargs["planner_run"] = planner_run
        report = d.execute(routing, **execute_kwargs)
        print(json.dumps(report, indent=1))
        if not apply:
            print(f"\nDRY RUN — {d.attio.writes_skipped} Attio writes and "
                  f"{d.instantly.pushes_skipped} Instantly pushes suppressed. "
                  f"Re-run with --apply to commit.")
        code, lines = verdict(report)
        for line in lines:
            print(line, file=sys.stderr)
        return code
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
