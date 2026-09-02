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
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date

from .attio import Attio
from .queue import LIST_NAME, LIST_SLUG
from .segment import flatten, key_and_facts

PEOPLE = "people"
ENROLLMENTS = "campaign_enrollments"


# ─────────────────────────────────────────────────────────────────── instantly

class Instantly:
    """The few Instantly calls dispatch needs. Same dry-run posture as Attio:
    no key or dry run and every push is counted, not sent."""

    def __init__(self, api_key: str | None = None, dry_run: bool = True) -> None:
        self.api_key = api_key or os.environ.get("INSTANTLY_API_KEY")
        self.dry_run = dry_run
        self.pushes_skipped = 0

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
        """Name and status, or None if the id doesn't exist. Existence is the
        only validation dispatch does — which campaigns *should* receive is the
        agent's call, made from Notion."""
        try:
            return self._request("GET", f"/campaigns/{campaign_id}")
        except RuntimeError as e:
            if "-> 404" in str(e):
                return None
            raise

    def add_lead(self, campaign_id: str, lead: dict) -> bool:
        if self.dry_run or not self.api_key:
            self.pushes_skipped += 1
            return True
        self._request("POST", "/leads", {"campaign": campaign_id, **lead})
        return True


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


def normalize_routing(routing: dict) -> dict[str, dict]:
    """Accept both routing shapes the agent may send.

        {"<segment>": ["cid", ...]}                          plain
        {"<segment>": {"campaigns": [...], "require": [...]}} with required vars

    `require` carries the campaign's **Required variables** from Notion. The
    agent copies them across; nothing here reads Notion.
    """
    out: dict[str, dict] = {}
    for key, value in (routing or {}).items():
        if isinstance(value, dict):
            out[key] = {
                "campaigns": [c for c in (value.get("campaigns") or []) if isinstance(c, str)],
                "require": [v for v in (value.get("require") or []) if isinstance(v, str)],
            }
        else:
            out[key] = {"campaigns": [c for c in (value or []) if isinstance(c, str)],
                        "require": []}
    return out


def _email(person: dict) -> str | None:
    entries = (person.get("values") or {}).get("email_addresses") or []
    return entries[0].get("email_address") if entries else None


def _names(person: dict) -> tuple[str, str]:
    entries = (person.get("values") or {}).get("name") or []
    first = (entries[0].get("first_name") or "") if entries else ""
    last = (entries[0].get("last_name") or "") if entries else ""
    return first, last


def _email_ok(person: dict) -> bool:
    return Attio.value(person, "email_verification") == "Verified" and bool(_email(person))


def use_case_token(campaign_name: str | None) -> str | None:
    """`Ops/l3/ops-leader/11-250/triage-escalation` -> `triage-escalation`.
    Close-era names ("PM list all in one") have no slash and yield None —
    history from before the naming convention can't block anything."""
    if not campaign_name or "/" not in campaign_name:
        return None
    return campaign_name.rstrip("/").rsplit("/", 1)[-1].strip().lower() or None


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
    def __init__(self, attio: Attio, instantly: Instantly | None = None) -> None:
        self.attio = attio
        self.instantly = instantly or Instantly(dry_run=attio.dry_run)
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

    def sweep(self, progress=None) -> list[Queued]:
        """Everyone currently on the Campaign queue list.

        Returns empty rather than raising when the list doesn't exist — that is
        the state of a workspace where ingest has never staged anyone, and it
        is a report, not a crash.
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

        # One pass over people and companies beats a lookup per entry — the
        # queue is thousands of rows and Attio reads are rate limited.
        entry_by_person = {e["parent_record_id"]: e["id"]["entry_id"]
                           for e in entries if e.get("parent_record_id")}
        say("indexing people")
        people = {Attio.record_id(p): p for p in self.attio.query(PEOPLE)
                  if Attio.record_id(p) in entry_by_person}
        company_ids = set()
        for p in people.values():
            ref = (p.get("values") or {}).get("company") or []
            if ref:
                company_ids.add(ref[0].get("target_record_id"))
        say("indexing companies")
        companies = {Attio.record_id(c): c for c in self.attio.query("companies")
                     if Attio.record_id(c) in company_ids}

        out = []
        for pid, entry_id in entry_by_person.items():
            person = people.get(pid)
            if person is None:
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
            # Paging 37k enrollment rows to annotate nobody is four minutes of
            # nothing — the empty-queue case must return in seconds.
            return out
        say("indexing enrollment history")
        for row in self.attio.query(ENROLLMENTS):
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

    def execute(self, routing: dict[str, list[str]], progress=None) -> dict:
        """Take the agent's routing table and make it real.

        Order per person is load-bearing: enrollment row FIRST, then the
        Instantly push, then the queue entry removal. A push with no enrollment
        row is invisible to screening — the person gets contacted again by the
        next batch. A row with no push errs the safe way and shows in the
        report. A surviving queue entry self-heals: tomorrow's execute sees the
        enrollment and just completes the removal.
        """
        say = progress or (lambda m: None)
        plan = normalize_routing(routing)

        # Validate every campaign id against Instantly once, up front. The
        # name also carries the use-case token the re-touch rule needs.
        campaigns: dict[str, dict] = {}
        for entry in plan.values():
            for cid in entry["campaigns"]:
                if cid in campaigns:
                    continue
                found = self.instantly.campaign(cid) if self.instantly.api_key else None
                campaigns[cid] = {
                    "name": (found or {}).get("name"),
                    "exists": found is not None,
                    "token": use_case_token((found or {}).get("name")),
                }
        unknown = sorted(cid for cid, c in campaigns.items() if not c["exists"])
        if unknown and self.instantly.api_key:
            say(f"{len(unknown)} campaign ids not found in Instantly — their segments stay queued")

        queued = self.sweep(say)
        history = self._history({q.record_id for q in queued}, say)

        segments: dict[str, Segment] = {}
        for q in queued:
            if not _email_ok(q.person):
                continue
            key, facts = segment_key(q.person, q.company)
            segments.setdefault(key, Segment(key=key, facts=facts)).people.append(q)

        report = {
            "applied": not self.attio.dry_run,
            "routed": 0, "pushed": 0, "exhausted_use_cases": 0,
            "already_enrolled": 0, "unrouted_people": 0,
            "by_campaign": {}, "unrouted_segments": [], "unknown_campaign_ids": unknown,
            "missing_variables": {}, "held_missing_variables": 0,
            "failures": [],
        }

        for key, seg in sorted(segments.items(), key=lambda kv: -kv[1].size):
            entry = plan.get(key) or {"campaigns": [], "require": []}
            required = entry["require"]
            cids = [c for c in entry["campaigns"]
                    if campaigns[c]["exists"] or not self.instantly.api_key]
            if not cids:
                report["unrouted_people"] += seg.size
                report["unrouted_segments"].append({"key": key, "count": seg.size})
                continue

            options = [(cid, campaigns[cid]["token"]) for cid in cids]
            tried = [history[q.record_id]["tokens"] for q in seg.people]
            picks = assign(tried, options)

            for q, pick in zip(seg.people, picks):
                if pick is None:
                    report["exhausted_use_cases"] += 1
                    continue
                # The missing-variable guard. A campaign declares its Required
                # variables in Notion; the agent carries them here. A lead
                # short of one would receive copy with a hole in it, so it is
                # held — counted, still queued, routed the day the fact lands.
                variables = flatten(q.person, q.company)
                missing = [v for v in required if not variables.get(v)]
                if missing:
                    report["held_missing_variables"] += 1
                    for v in missing:
                        report["missing_variables"][v] = \
                            report["missing_variables"].get(v, 0) + 1
                    continue
                if pick in history[q.record_id]["campaign_ids"]:
                    # Enrolled in this exact campaign already — a survivor of a
                    # half-finished run. Finish the removal, never re-push.
                    report["already_enrolled"] += 1
                    self._remove_entry(q)
                    continue
                try:
                    self._enroll_and_push(q, pick, campaigns[pick]["name"], variables)
                except Exception as e:
                    report["failures"].append(f"{q.record_id}: {str(e)[:160]}")
                    continue
                report["routed"] += 1
                stats = report["by_campaign"].setdefault(
                    pick, {"name": campaigns[pick]["name"], "routed": 0})
                stats["routed"] += 1
            say(f"routed segment: {key} ({seg.size})")

        report["pushed"] = report["routed"] - self.instantly.pushes_skipped \
            if not self.instantly.dry_run else 0
        return report

    def _enroll_and_push(self, q: Queued, campaign_id: str,
                         campaign_name: str | None,
                         variables: dict[str, str] | None = None) -> None:
        first, last = _names(q.person)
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
        self.instantly.add_lead(campaign_id, {
            "email": _email(q.person),
            "first_name": first, "last_name": last,
            "company_name": (Attio.value(q.company, "name") if q.company else None) or "",
            "custom_variables": variables if variables is not None
                                else flatten(q.person, q.company),
        })
        self._remove_entry(q)

    def _remove_entry(self, q: Queued) -> None:
        if not q.entry_id:
            return
        if self.attio.dry_run:
            self.attio.writes_skipped += 1
            return
        list_id = self._queue_list_id()
        self.attio._request("DELETE", f"/lists/{list_id}/entries/{q.entry_id}")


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
        report = d.execute(routing, progress=lambda m: print(f"  [{m}]", flush=True))
        print(json.dumps(report, indent=1))
        if not apply:
            print(f"\nDRY RUN — {d.attio.writes_skipped} Attio writes and "
                  f"{d.instantly.pushes_skipped} Instantly pushes suppressed. "
                  f"Re-run with --apply to commit.")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
