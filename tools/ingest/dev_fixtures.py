"""
Dev fixture overlay for fast reply (2026-10-08): dev never touches Attio.

With `DEV_FIXTURES=1` (set only on the `-dev` Lambdas by
`deploy/deploy-dev.sh`), the webhook path resolves people from
`fixtures/dev_reply_leads.json` instead of Attio, and the reply agent reads
the same file for its CRM context. The test leads are our own InboxKit
mailboxes, which are not in Attio.

`DevFixtureAttio` is duck-typed like `attio.Attio` for exactly the calls
`events.EventSink` makes. It holds no key and has no network code at all,
so nothing it does can reach Attio:

- a person resolves only when their email is in the fixture: an exact
  address first (so a `+tag` can be its own persona, the 2026-10-12
  pointer-ask personas), else the base address (case-insensitive, a
  Gmail-style `+tag` ignored, so `lukaeric+t2@naironapp.com` is the
  `lukaeric@naironapp.com` persona); any other email is unknown, with no
  Attio call;
- every write (person, enrollment and company merges, tasks) is a no-op
  recorded in `writes`, which the Lambda returns in the webhook result.

Adding a test lead is one entry in the JSON file.
"""
from __future__ import annotations

import json
import os

FIXTURE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "fixtures", "dev_reply_leads.json")


def enabled() -> bool:
    return os.environ.get("DEV_FIXTURES", "").strip() == "1"


def base_address(email: str | None) -> str:
    """Lowercased, whitespace-trimmed, `+tag` removed from the local part."""
    value = str(email or "").strip().lower()
    local, at, domain = value.partition("@")
    if not at:
        return value
    return f"{local.split('+', 1)[0]}@{domain}"


def load(path: str | None = None) -> list[dict]:
    with open(path or FIXTURE_PATH) as f:
        return list(json.load(f).get("leads") or [])


def match(email: str | None, leads: list[dict]) -> tuple[int, dict] | None:
    """`(index, lead)` for this email: the exact address first, else the
    base address; None when neither is in the fixture."""
    exact = str(email or "").strip().lower()
    wanted = base_address(email)
    if not wanted:
        return None
    for index, lead in enumerate(leads):
        if str(lead.get("email") or "").strip().lower() == exact:
            return index, lead
    for index, lead in enumerate(leads):
        if base_address(lead.get("email")) == wanted:
            return index, lead
    return None


def lookup(email: str | None, *, path: str | None = None,
           leads: list[dict] | None = None) -> dict | None:
    """The fixture lead for this email (exact address, else base), or None."""
    found = match(email, leads if leads is not None else load(path))
    return found[1] if found else None


def _text(value) -> list[dict]:
    return [{"value": value}] if value not in (None, "") else []


def _option(value) -> list[dict]:
    return [{"option": {"title": value}}] if value not in (None, "") else []


def attio_records(lead: dict, index: int, email: str | None = None) -> dict:
    """The person, company and enrollment as Attio-shaped records, so the
    real `EventSink` code reads them exactly like live ones."""
    person_id, company_id, enrollment_id = (f"dev-person-{index}", f"dev-company-{index}",
                                            f"dev-enrollment-{index}")
    company = lead.get("company") or {}
    enrollment = lead.get("enrollment") or {}
    ref = [{"target_object": "companies", "target_record_id": company_id}]
    person = {"id": {"record_id": person_id}, "values": {
        "name": [{"full_name": lead.get("name")}] if lead.get("name") else [],
        "email_addresses": [{"email_address": (email or lead.get("email") or "").lower()}],
        "job_title": _text(lead.get("job_title")),
        "target_level": _option(lead.get("target_level")),
        "company": ref,
    }}
    company_record = {"id": {"record_id": company_id}, "values": {
        "name": _text(company.get("name")),
        "domains": [{"domain": company["domain"]}] if company.get("domain") else [],
    }}
    enrollment_record = {"id": {"record_id": enrollment_id}, "values": {
        "outcome": _option(enrollment.get("outcome") or "Active"),
        "campaign_name": _text(enrollment.get("campaign_name")),
        "company": ref,
        "person": [{"target_object": "people", "target_record_id": person_id}],
    }}
    return {"person": person, "company": company_record, "enrollment": enrollment_record}


class DevFixtureAttio:
    """No network, no key. `dry_run` is False so the event path runs its
    real write branches, which land in `writes` instead of Attio."""

    def __init__(self, leads: list[dict] | None = None, path: str | None = None) -> None:
        self.dry_run = False
        self.writes_skipped = 0
        self.writes: list[dict] = []
        self._leads = list(leads) if leads is not None else load(path)
        self._people: dict[str, dict] = {}
        self._companies: dict[str, dict] = {}
        self._enrollments: dict[str, list[dict]] = {}

    def _records_for(self, email: str) -> dict | None:
        found = match(email, self._leads)
        if not found:
            return None
        index, lead = found
        records = attio_records(lead, index, email)
        pid = records["person"]["id"]["record_id"]
        self._people[pid] = records["person"]
        self._companies[records["company"]["id"]["record_id"]] = records["company"]
        self._enrollments[pid] = [records["enrollment"]]
        return records

    # reads -------------------------------------------------------------

    def resolve_by(self, obj: str, attribute: str, value: str):
        if obj != "people" or attribute != "email_addresses":
            return None
        records = self._records_for(value)
        return records["person"] if records else None

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        filter = filter or {}
        if obj == "campaign_enrollments":
            pid = (filter.get("person") or {}).get("target_record_id")
            return list(self._enrollments.get(pid, []))
        if obj == "companies":
            cid = (filter.get("record_id") or {}).get("$eq")
            return [self._companies[cid]] if cid in self._companies else []
        if obj == "people" and "email_addresses" in filter:
            records = self._records_for(filter["email_addresses"])
            return [records["person"]] if records else []
        return []

    def by_ids(self, obj: str, ids) -> dict[str, dict]:
        source = {"companies": self._companies, "people": self._people}.get(obj, {})
        return {i: source[i] for i in ids if i in source}

    # writes: recorded, never sent ----------------------------------------

    def merge(self, obj: str, record_id: str, values: dict):
        if values:
            self.writes.append({"op": "merge", "object": obj, "record_id": record_id,
                                "values": values})
        return None

    def append_multiselect(self, obj: str, record_id: str, values: dict):
        if values:
            self.writes.append({"op": "append", "object": obj, "record_id": record_id,
                                "values": values})
        return None

    def create(self, obj: str, values: dict):
        self.writes.append({"op": "create", "object": obj, "values": values})
        return None

    def _request(self, method: str, path: str, body=None, retries: int = 5):
        if method == "GET" and path.startswith("/tasks?"):
            return {"data": []}
        if method == "POST" and path == "/tasks":
            data = (body or {}).get("data") or {}
            self.writes.append({"op": "task", "linked": data.get("linked_records"),
                                "deadline_at": data.get("deadline_at")})
            return {"data": {"id": {"task_id": f"dev-task-{len(self.writes)}"}}}
        self.writes.append({"op": "refused", "method": method, "path": path})
        return {"data": []}
