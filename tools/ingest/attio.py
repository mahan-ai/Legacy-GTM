"""
Attio client. The only place in the ingest that talks to the CRM.

Attio has three write calls that look interchangeable and are not. We have lost
data to this twice, so the difference is encoded here as three named functions
rather than left to the caller to remember:

    PUT  /records?matching_attribute=   upserts, and CLEARS every field you omit
    PUT  /records/{id}                  touches only fields sent; OVERWRITES multiselect
    PATCH /records/{id}                 touches only fields sent; APPENDS to multiselect

The append behaviour is the nastier one: a wrong value added to a multiselect by
PATCH cannot be removed by another PATCH, only by a PUT that rewrites the whole
list. So `merge()` — the default for ingest writes — deliberately uses PUT by
record id, and `resolve_by()` exists purely to *find* records, never to write.

Schema writes (attributes and their options) are a fourth, separate write
family, further down in a block of their own: create-only, no update path at
all, because an Attio option title can only be archived by a human in the UI.
"""
from __future__ import annotations

import email.utils
import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import timezone
from typing import Any

BASE = "https://api.attio.com/v2"

# Attio allows 100 reads/sec and 25 writes/sec. Round-trip latency caps real
# throughput well below that, but the limiter keeps a burst from tripping 429s.
_READ_QPS = 50.0
_WRITE_QPS = 15.0

# Ids per `$or` filter when reading a known set of records. Verified
# 2026-09-08: 200 `$or` clauses return fine, while `record_id $in` is rejected
# at 200 ("too many constraint values"), so the batch reads use `$or`.
_OR_BATCH = 100


class AttioError(RuntimeError):
    pass


class AttioCreateUnconfirmed(AttioError):
    """A record create got a 5xx or no answer at all (timeout, dropped
    connection). Attio may have made the record anyway, so the create is
    never sent again: a second POST can make a second record (a duplicate
    campaign enrollment). Re-read before trying again. Still an AttioError,
    so every existing `except AttioError` handles it as before."""


# `POST /objects/{obj}/records` makes a record. Every other POST we send is
# a read (`.../records/query`, `.../entries/query`) or a create of something
# else, which keeps today's retries.
_RECORD_CREATE = re.compile(r"^/objects/[^/]+/records/?$")


def _retry_after_seconds(header, now: float | None = None) -> float | None:
    """A Retry-After header as seconds from now, or None when absent or
    unreadable. HTTP allows two forms: delay-seconds (`"5"`) and an
    HTTP-date (`"Wed, 21 Oct 2026 07:28:00 GMT"`); Attio's docs don't say
    which it sends and a test can't provoke one, so both are read. A date
    in the past is 0."""
    if header is None:
        return None
    text = str(header).strip()
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:   # an HTTP-date is always GMT
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, when.timestamp() - (time.time() if now is None else now))


def _backoff_seconds(attempt: int, retry_after: float | None) -> float:
    """Seconds to sleep before the next retry.

    10-13: several batches hit Attio 429s at once and all backed off on the
    same clock, so they kept colliding on the retry too. A 429's Retry-After
    header is Attio telling us the shortest wait; on top of it each process
    adds up to a quarter more (and at least up to a second) so parallel
    batches don't all come back on the same tick, capped at 60s so a huge
    value can't stall a batch. With no header (5xx, network blips), full
    jitter on an exponential base spreads the retries apart instead of
    lockstepping them.
    """
    if retry_after is not None:
        return min(retry_after + random.uniform(0.0, 1.0 + retry_after / 4), 60.0)
    return min(30, 2 ** attempt) * random.uniform(0.5, 1.5)


def _env_number(name: str, default, cast):
    """A positive number from the environment, else the default (a bad value never crashes a caller)."""
    try:
        v = cast(os.environ.get(name) or default)
    except ValueError:
        return default
    return v if v > 0 else default


class _Limiter:
    """Minimum-interval throttle. Cheap, and enough for a batch job."""

    def __init__(self, qps: float) -> None:
        self._interval = 1.0 / qps
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            if now < self._next:
                time.sleep(self._next - now)
                now = time.monotonic()
            self._next = now + self._interval


class Attio:
    def __init__(self, api_key: str | None = None, dry_run: bool = True) -> None:
        key = api_key or os.environ.get("ATTIO_API_KEY")
        if not key:
            raise AttioError("ATTIO_API_KEY is not set")
        self._key = key
        # Dry run defaults to True on purpose. A caller that forgets to pass it
        # gets a no-op, not a surprise mutation of 20,000 records.
        self.dry_run = dry_run
        self.writes_skipped = 0
        self._read = _Limiter(_READ_QPS)
        self._write = _Limiter(_WRITE_QPS)
        # How patient a 429/5xx makes one call. The default keeps the old bound
        # (5 attempts, about 30 s of sleep) for the Lambdas: a webhook wants a
        # fast 200, and the reply agent has 300 s for several calls plus an LLM.
        # The batch CLIs opt in to more through the environment (10-13: four
        # parallel batches on one workspace; batch-cursor's batch.env() sets
        # ATTIO_RETRIES=8, ATTIO_MAX_WAIT_S=150).
        self._retries = _env_number("ATTIO_RETRIES", 5, int)
        self._max_wait = _env_number("ATTIO_MAX_WAIT_S", 30.0, float)
        # 429s answered by a retry, for the run report's `throttled`
        # (C2, 2026-10-16): a canary proves "no hidden throttling" with it.
        self.throttled = 0
        self._count = threading.Lock()

    # ---------------------------------------------------------------- transport

    def _request(self, method: str, path: str, body: Any = None, retries: int | None = None):
        (self._write if method in ("POST", "PUT", "PATCH", "DELETE") else self._read).wait()
        data = json.dumps(body).encode() if body is not None else None
        retries = retries or self._retries
        # A record create is sent again only after a 429 (Attio refused it, so
        # nothing was made). After a 5xx or no answer Attio may have made it,
        # and a second POST makes a second record: fail loudly instead.
        create = method == "POST" and bool(_RECORD_CREATE.match(path))
        last = ""
        waited = 0.0

        def backoff(attempt: int, retry_after: float | None) -> bool:
            """Sleep before the next attempt, inside the total wait budget;
            False when the budget is spent (stop retrying)."""
            nonlocal waited
            left = self._max_wait - waited
            if left <= 0:
                return False
            t = min(_backoff_seconds(attempt, retry_after), left)
            time.sleep(t)
            waited += t
            return True

        for attempt in range(retries):
            req = urllib.request.Request(
                f"{BASE}{path}",
                method=method,
                headers={
                    "Authorization": f"Bearer {self._key}",
                    "Content-Type": "application/json",
                },
                data=data,
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    return json.load(resp)
            except urllib.error.HTTPError as e:
                detail = e.read().decode()[:300]
                if e.code >= 500 and create:
                    raise AttioCreateUnconfirmed(
                        f"{method} {path} -> {e.code}: {detail} (create not retried: "
                        f"Attio may have made the record; re-read before trying again)") from None
                # 429 and 5xx are worth retrying; 4xx means we sent something wrong
                # and retrying just sends it wrong again.
                if e.code == 429 or e.code >= 500:
                    last = f"{e.code}: {detail}"
                    if attempt < retries - 1:
                        retry_after = None
                        if e.code == 429:
                            retry_after = _retry_after_seconds(
                                e.headers.get("Retry-After") if e.headers else None)
                        if not backoff(attempt, retry_after):
                            break
                        if e.code == 429:
                            with self._count:
                                self.throttled += 1
                    continue
                raise AttioError(f"{method} {path} -> {e.code}: {detail}") from None
            except Exception as e:  # network blip
                if create:
                    raise AttioCreateUnconfirmed(
                        f"{method} {path} got no answer ({e}) (create not retried: "
                        f"Attio may have made the record; re-read before trying again)") from None
                last = str(e)
                if attempt < retries - 1 and not backoff(attempt, None):
                    break
        raise AttioError(f"{method} {path} failed after {attempt + 1} attempts: {last}")

    # -------------------------------------------------------------------- reads

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        """All records matching a filter, paged out, each record once.

        Pages are by offset in no fixed order, so records another process
        creates mid-read shift rows across pages and one can come back twice
        (2026-10-13: four batches banking at once; the planner then raised
        "fill: row ... arrived twice"). A repeat is dropped here."""
        out, offset, seen = [], 0, set()
        while True:
            body: dict[str, Any] = {"limit": limit, "offset": offset}
            if filter:
                body["filter"] = filter
            page = self._request("POST", f"/objects/{obj}/records/query", body)["data"]
            for rec in page:
                rid = (rec.get("id") or {}).get("record_id")
                if rid is not None and rid in seen:
                    continue
                if rid is not None:
                    seen.add(rid)
                out.append(rec)
            if len(page) < limit:
                return out
            offset += limit

    def resolve_by(self, obj: str, attribute: str, value: str) -> dict | None:
        """Find one record by an exact attribute match. Read-only.

        Deliberately not implemented with the `matching_attribute` upsert: that
        call would CREATE the record when it doesn't exist, which is the exact
        opposite of what a resolver wants.
        """
        if not value:
            return None
        found = self.query(obj, {attribute: value}, limit=2)
        return found[0] if found else None

    def by_ids(self, obj: str, ids) -> dict[str, dict]:
        """The records with these ids, keyed by id. Read-only.

        Reads scale with the ids asked for, not with the object: a queue of
        3,000 people is 30 requests, not a walk over all 38,000. Ids that no
        longer exist are simply absent from the result.
        """
        wanted = list(dict.fromkeys(i for i in ids if i))
        out: dict[str, dict] = {}
        for start in range(0, len(wanted), _OR_BATCH):
            chunk = wanted[start:start + _OR_BATCH]
            for record in self.query(
                obj, {"$or": [{"record_id": {"$eq": i}} for i in chunk]}
            ):
                out[self.record_id(record)] = record
        return out

    def referencing(self, obj: str, attribute: str, ids,
                    target_object: str = "people") -> list[dict]:
        """Every record of `obj` whose record-reference `attribute` points at
        one of `ids`. Read-only. The single-target form is what the event path
        uses to find one person's enrollments; this is the same filter, batched.
        """
        wanted = list(dict.fromkeys(i for i in ids if i))
        out: list[dict] = []
        for start in range(0, len(wanted), _OR_BATCH):
            chunk = wanted[start:start + _OR_BATCH]
            out.extend(self.query(obj, {"$or": [
                {attribute: {"target_object": target_object, "target_record_id": i}}
                for i in chunk
            ]}))
        return out

    # ------------------------------------------------------------------- writes

    def merge(self, obj: str, record_id: str, values: dict) -> dict | None:
        """Update the fields given, leave every other field untouched.

        This is the ingest default. Uses PUT by record id: it overwrites the
        fields sent (including replacing a multiselect wholesale) and does not
        disturb anything omitted.
        """
        if not values:
            return None
        if self.dry_run:
            self.writes_skipped += 1
            return None
        return self._request(
            "PUT", f"/objects/{obj}/records/{record_id}", {"data": {"values": values}}
        )

    def append_multiselect(self, obj: str, record_id: str, values: dict) -> dict | None:
        """Add to a multiselect without rewriting it.

        Rarely what you want. PATCH cannot remove a value it added, so a wrong
        write here is only fixable by rewriting the whole list with merge().
        """
        if not values:
            return None
        if self.dry_run:
            self.writes_skipped += 1
            return None
        return self._request(
            "PATCH", f"/objects/{obj}/records/{record_id}", {"data": {"values": values}}
        )

    def create(self, obj: str, values: dict) -> dict | None:
        """Make one record. Retried only after a 429: after a 5xx or a
        timeout it raises AttioCreateUnconfirmed (see `_request`)."""
        if self.dry_run:
            self.writes_skipped += 1
            return None
        return self._request("POST", f"/objects/{obj}/records", {"data": {"values": values}})

    # ------------------------------------------------------------------ tasks

    # Attio's task API, confirmed against docs.attio.com (2026-10-24): PATCH
    # /v2/tasks/{id} only touches deadline_at, is_completed, linked_records
    # and assignees — content is create-only, there is no update route for
    # it. A caller that wants to "edit" a task's text has one path: create
    # the task it actually wants, then delete the old one (never the other
    # order — a failed delete leaves a harmless duplicate, a failed create
    # would leave nothing).

    def tasks_for(self, obj: str, record_id: str) -> list[dict]:
        """Every task (open and completed) linked to one record. Read-only;
        the same `GET /tasks?linked_object=...&linked_record_id=...` query
        `events.create_task` already uses to dedupe."""
        data = self._request("GET", f"/tasks?linked_object={obj}&linked_record_id={record_id}&limit=50")
        return [row.get("data", row) for row in (data or {}).get("data") or []]

    def create_task(self, content: str, *, linked_object: str, linked_record_id: str,
                     deadline_at: str | None = None, is_completed: bool = False,
                     assignees: list | None = None) -> str | None:
        """POST /tasks — the same shape `events.create_task` already posts,
        exposed here so a caller outside events.py never has to reach for
        `_request` directly. Dry-run guarded like merge/create."""
        if self.dry_run:
            self.writes_skipped += 1
            return None
        body = {"data": {
            "content": content,
            "format": "plaintext",
            "deadline_at": deadline_at,
            "is_completed": is_completed,
            "linked_records": [{"target_object": linked_object, "target_record_id": linked_record_id}],
            "assignees": assignees or [],
        }}
        created = self._request("POST", "/tasks", body)
        data = (created or {}).get("data") or {}
        task_id = data.get("id")
        if isinstance(task_id, dict):
            return task_id.get("task_id")
        return task_id or None

    def delete_task(self, task_id: str) -> bool:
        """DELETE /tasks/{id}. Dry-run guarded like merge/create — a dry run
        leaves the old task exactly as it was."""
        if self.dry_run:
            self.writes_skipped += 1
            return False
        self._request("DELETE", f"/tasks/{task_id}")
        return True

    # ---------------------------------------------------------------- schema

    # Create-only, deliberately: an option title, once created, can only be
    # archived by a human in the Attio UI — there is no un-create — so nothing
    # in this block archives, deletes, renames or PATCHes an attribute or an
    # option. If a value needs to go away, that is a person in the UI, not a
    # script.
    #
    # `create_attribute`'s `spec` is the full body Attio expects for a
    # create, and a 400 here gives no help figuring out which key was missing
    # — send every one of them, including the ones that look optional:
    #   {"title": str, "description": str, "api_slug": str, "type": str,
    #    "is_multiselect": bool, "is_required": False, "is_unique": False,
    #    "default_value": None, "config": {}}
    # `type` is one of: text, select, date, checkbox, number.

    def attributes(self, obj: str) -> dict[str, dict]:
        """Every attribute on an object, keyed by api_slug — archived ones
        included, because the caller (the schema `check`) needs `is_archived`
        to tell a gap that was never filled from one that was filled and then
        archived by a human; filtering here would hide that difference.

        Attio returns the whole set in one page today and this endpoint's
        response carries no cursor to say otherwise, so one request is all
        this does; there is nothing to page against yet.
        """
        data = self._request("GET", f"/objects/{obj}/attributes")["data"]
        return {a["api_slug"]: a for a in data}

    def attribute_options(self, obj: str, slug: str) -> dict[str, dict]:
        """Every option on a select attribute, keyed by title — archived
        options included, same reasoning as `attributes()`.

        Raises AttioError untouched (including on a 404) so the caller can
        tell "attribute doesn't exist" from "attribute exists, no options".
        """
        data = self._request("GET", f"/objects/{obj}/attributes/{slug}/options")["data"]
        return {o["title"]: o for o in data}

    def create_attribute(self, obj: str, spec: dict) -> dict | None:
        """Create one attribute. `spec` is the full body — see the comment
        above this block for every key Attio requires.
        """
        if self.dry_run:
            self.writes_skipped += 1
            return None
        return self._request("POST", f"/objects/{obj}/attributes", {"data": spec})

    def create_option(self, obj: str, slug: str, title: str) -> dict | None:
        """Create one option on an existing select attribute."""
        if self.dry_run:
            self.writes_skipped += 1
            return None
        return self._request(
            "POST", f"/objects/{obj}/attributes/{slug}/options", {"data": {"title": title}}
        )

    # ----------------------------------------------------------------- helpers

    @staticmethod
    def value(record: dict, slug: str):
        """First value of an attribute, whatever shape Attio stored it in."""
        entries = (record.get("values") or {}).get(slug) or []
        if not entries:
            return None
        first = entries[0]
        return (
            first.get("value")
            or (first.get("option") or {}).get("title")
            or first.get("full_name")
            or first.get("domain")
            or first.get("email_address")
        )

    @staticmethod
    def options(record: dict, slug: str) -> list[str]:
        """Every selected option title of a multiselect."""
        entries = (record.get("values") or {}).get(slug) or []
        return [t for t in ((e.get("option") or {}).get("title") for e in entries) if t]

    @staticmethod
    def record_id(record: dict) -> str:
        return record["id"]["record_id"]
