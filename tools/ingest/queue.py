"""
Station 6 — Queue.

Eligible people land on the **Campaign queue** list. Nothing is sent from here:
Luka eyeballs the queue, then an agent picks a campaign at *segment* level
(niche / sub_niche / signal / role_type / seniority) — never row by row.

The list does not exist in the workspace yet, so it is created on first use and
only under `--apply`. Creating it in a dry run would be a schema change from a
command that promises to change nothing.

**The enrollment row is written before the send, not after.** That ordering is
the whole reason Screen can be trusted: a send with no enrollment row is
invisible to screening, and the person gets contacted again by the next batch.
Sending is out of scope here — this station just assembles the reviewed queue.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .attio import Attio
from .segment import key_and_facts
from .write import bench_decision

LIST_SLUG = "campaign_queue"
LIST_NAME = "Campaign queue"


@dataclass
class QueueStats:
    queued: int = 0
    already_present: int = 0
    suppressed: int = 0
    benched: int = 0
    list_created: bool = False
    failures: list[str] = field(default_factory=list)
    by_segment: dict[str, int] = field(default_factory=dict)


def segment_of(person: dict | None, company: dict | None, row=None) -> str:
    """The routing key an agent will choose a campaign from.

    Delegates to `segment.key_and_facts` so Station 6's preview and dispatch's
    sweep can never disagree again — they did, and the queue preview was the
    one missing `employee_range`.
    """
    return key_and_facts(person, company, row)[0]


class Queue:
    def __init__(self, attio: Attio) -> None:
        self.attio = attio
        self.stats = QueueStats()
        self._list_id: str | None = None
        self._existing: set[str] | None = None
        # Set by every `enqueue` call: None on success, the error text on
        # 'failed', so a caller (the contact step) can ledger the reason.
        self.last_error: str | None = None

    def _ensure_list(self) -> str | None:
        if self._list_id:
            return self._list_id
        for lst in self.attio._request("GET", "/lists")["data"]:
            if lst.get("api_slug") == LIST_SLUG:
                self._list_id = lst["id"]["list_id"]
                return self._list_id
        if self.attio.dry_run:
            return None
        created = self.attio._request("POST", "/lists", {"data": {
            "name": LIST_NAME,
            "api_slug": LIST_SLUG,
            "parent_object": "people",
            "workspace_access": "full-access",
            "workspace_member_access": [],
        }})
        self.stats.list_created = True
        self._list_id = created["data"]["id"]["list_id"]
        return self._list_id

    def _already_queued(self) -> set[str]:
        """Every person on the list. Paged like dispatch's sweep: reading only
        the first 500 entries made a person queued past entry 500 look absent."""
        if self._existing is None:
            list_id = self._ensure_list()
            self._existing = set()
            offset = 0
            while list_id:
                page = self.attio._request(
                    "POST", f"/lists/{list_id}/entries/query",
                    {"limit": 500, "offset": offset},
                )["data"]
                self._existing.update(
                    e["parent_record_id"] for e in page if e.get("parent_record_id"))
                if len(page) < 500:
                    break
                offset += len(page)
        return self._existing

    def enqueue(self, record_id: str) -> str:
        """Put one person on the Campaign queue. Returns exactly one of
        'queued' | 'already_present' | 'failed', and keeps `stats` and
        `last_error` in step. The one write path for ingest and for the
        contact step (tools/finder/contact.py), so they count alike.

        Dry run reads membership but never POSTs; 'queued' then means intent.
        """
        self.last_error = None
        if record_id in self._already_queued():
            self.stats.already_present += 1
            return "already_present"
        if self.attio.dry_run:
            self.stats.queued += 1
            return "queued"
        try:
            list_id = self._ensure_list()
            self.attio._request("POST", f"/lists/{list_id}/entries", {"data": {
                "parent_record_id": record_id,
                "parent_object": "people",
                "entry_values": {},
            }})
        except Exception as e:
            self.stats.failures.append(f"{record_id}: {e}")
            self.last_error = str(e)[:160]
            return "failed"
        self._already_queued().add(record_id)
        self.stats.queued += 1
        return "queued"

    def add_outcome(self, person: dict | None, company: dict | None, verdict,
                     row=None) -> str:
        """Queue an eligible person. Returns the outcome —
        `'suppressed' | 'bench_no_verified_email' | 'no_person_record' |
        'already_present' | 'queued' | 'failed'`
        — so the ledger can account for exactly what happened instead of
        re-deriving it from `add`'s bool.

        `row` carries the classified seniority/role so a DRY RUN can still show
        real segments: a brand-new person has no Attio record yet, and reading
        the segment off `None` reported every row as no-seniority/no-role.

        Design change from `03-ingest-people.md` station 7: people without a
        verified email are now WRITTEN and BENCHED rather than dropped, so
        the sweep has a pool to draw from — they are simply never queued for
        dispatch today.
        """
        if not verdict.eligible:
            self.stats.suppressed += 1
            return "suppressed"
        # A bank row held for review was never written, so there is no
        # person to queue or bench; the ledger names it, no counter moves.
        if (person is None and row is not None and getattr(row, "name_match", False)
                and getattr(row, "review_reason", None)):
            return "no_person_record"
        # Only the no-verified-email case can reach here: a row blocked by
        # the account/slice/cap rules already failed `verdict.eligible` and
        # returned 'suppressed' one line above — `bench_decision`'s other
        # reason (`row.bench_reason`) is screen.py's own account/slice/cap
        # code, which always makes `verdict.eligible` False first.
        bench, why = bench_decision(row) if row is not None else (False, "")
        if bench and why == "no_verified_email":
            self.stats.benched += 1
            return "bench_no_verified_email"
        if person is None:
            # A brand-new person has no record id until Station 5 writes it; in a
            # dry run there is nothing to queue, which is expected. The counter
            # keeps its dry-run meaning — the ledger is what tells the truth
            # about a row with no person record.
            self.stats.queued += 1
            seg = segment_of(person, company, row)
            self.stats.by_segment[seg] = self.stats.by_segment.get(seg, 0) + 1
            return "no_person_record"

        pid = Attio.record_id(person)
        if pid in self._already_queued():
            self.stats.already_present += 1
            return "already_present"

        segment = segment_of(person, company, row)
        self.stats.by_segment[segment] = self.stats.by_segment.get(segment, 0) + 1
        return self.enqueue(pid)

    def add(self, person: dict | None, company: dict | None, verdict, row=None) -> bool:
        """Queue an eligible person. Returns True if newly queued."""
        return self.add_outcome(person, company, verdict, row) == "queued"
