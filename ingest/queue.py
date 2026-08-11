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

LIST_SLUG = "campaign_queue"
LIST_NAME = "Campaign queue"


@dataclass
class QueueStats:
    queued: int = 0
    already_present: int = 0
    suppressed: int = 0
    list_created: bool = False
    failures: list[str] = field(default_factory=list)
    by_segment: dict[str, int] = field(default_factory=dict)


def segment_of(person: dict | None, company: dict | None) -> str:
    """The routing key an agent will choose a campaign from. Kept coarse on
    purpose — campaigns are picked per segment, never per person."""
    niche = "|".join(sorted(Attio.options(company, "niche"))) if company else ""
    sub = "|".join(sorted(Attio.options(company, "sub_niche"))) if company else ""
    seniority = Attio.value(person, "seniority") if person else None
    role = Attio.value(person, "role_type") if person else None
    return " / ".join(x for x in (niche or "no-niche", sub or "no-sub",
                                  seniority or "no-seniority", role or "no-role") if x)


class Queue:
    def __init__(self, attio: Attio) -> None:
        self.attio = attio
        self.stats = QueueStats()
        self._list_id: str | None = None
        self._existing: set[str] | None = None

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
        if self._existing is None:
            list_id = self._ensure_list()
            if not list_id:
                self._existing = set()
            else:
                entries = self.attio._request(
                    "POST", f"/lists/{list_id}/entries/query", {"limit": 500}
                )["data"]
                self._existing = {
                    e["parent_record_id"] for e in entries if e.get("parent_record_id")
                }
        return self._existing

    def add(self, person: dict | None, company: dict | None, verdict) -> bool:
        """Queue an eligible person. Returns True if newly queued."""
        if not verdict.eligible:
            self.stats.suppressed += 1
            return False
        if person is None:
            # A brand-new person has no record id until Station 5 writes it; in a
            # dry run there is nothing to queue, which is expected.
            self.stats.queued += 1
            self.stats.by_segment[segment_of(person, company)] = (
                self.stats.by_segment.get(segment_of(person, company), 0) + 1
            )
            return True

        pid = Attio.record_id(person)
        if pid in self._already_queued():
            self.stats.already_present += 1
            return False

        segment = segment_of(person, company)
        self.stats.by_segment[segment] = self.stats.by_segment.get(segment, 0) + 1

        if self.attio.dry_run:
            self.stats.queued += 1
            return True

        list_id = self._ensure_list()
        try:
            self.attio._request("POST", f"/lists/{list_id}/entries", {"data": {
                "parent_record_id": pid,
                "parent_object": "people",
                "entry_values": {},
            }})
            self._already_queued().add(pid)
            self.stats.queued += 1
            return True
        except Exception as e:
            self.stats.failures.append(f"{pid}: {e}")
            return False
