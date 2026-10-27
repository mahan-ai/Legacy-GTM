"""
The "Magnet needed" Attio people list (RA-3, F17): every magnet yes lands on
it; it comes off on delivery or cancel. Mirrors `bookings.py`'s shape
(`LIST_SLUG`, `list_id`, `ensure_list`, `sync_booking`), reusing its generic
keyword params rather than duplicating the Attio calls.

`remove` is the one place in the whole codebase allowed to delete a Magnet
needed entry (F17.5): it takes no default slug, and refuses anything but
`magnet_needed`, so a bug that calls it for another list (Booked
conversations included) raises instead of deleting the wrong row.

    python3 -m tools.ingest.magnet_list schema [--apply]
    python3 -m tools.ingest.magnet_list show
    python3 -m tools.ingest.magnet_list --selftest
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from . import bookings

MAGNET_LIST_SLUG = "magnet_needed"
MAGNET_LIST_NAME = "Magnet needed"
STAGE_NEEDED = "Needed"
STAGE_DRAFT = "Draft in Slack"
STAGES = (STAGE_NEEDED, STAGE_DRAFT)
SELECT_KEYS = ("stage",)

ATTRIBUTES: list[dict] = [
    {"api_slug": "magnet", "title": "Magnet", "type": "text", "options": [],
     "description": "The lead magnet they said yes to, e.g. '24 · Get your listings leased quicker'."},
    {"api_slug": "hook", "title": "Hook", "type": "text", "options": [],
     "description": "The hook email 1 used, e.g. '1 · Slow listing'."},
    {"api_slug": "said_yes_at", "title": "Said yes at", "type": "timestamp", "options": [],
     "description": "When they accepted the magnet."},
    {"api_slug": "draft_due", "title": "Draft due", "type": "date", "options": [],
     "description": "When the chase drafts the delivery email (the last workday on or before yes + 3 days)."},
    {"api_slug": "deliver_by", "title": "Deliver by", "type": "date", "options": [],
     "description": "Luka's 5-day promise: yes + 5 calendar days."},
    {"api_slug": "stage", "title": "Stage", "type": "select", "options": list(STAGES),
     "description": "Needed, or the delivery draft has landed in Slack."},
    {"api_slug": "campaign", "title": "Campaign", "type": "text", "options": [],
     "description": "The Smartlead campaign they replied to."},
    {"api_slug": "slack_thread", "title": "Slack thread", "type": "text", "options": [],
     "description": "The lead's fast-reply thread."},
]


def _iso(moment=None) -> str:
    moment = moment or datetime.now(timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def entry_values(ref: dict, magnet, hook, *, said_yes_at: str, draft_due: str | None, deliver_by: str | None,
                 stage: str = STAGE_NEEDED, campaign: str | None, slack_thread: str | None) -> dict:
    """The 8 values for one person's entry. `magnet`/`hook` are
    `outreach_copy.Magnet`/`Hook` (or `None`, when the config can't be read:
    `ref`'s bare ids are used instead, so the entry is never skipped over a
    config hiccup)."""
    values = {
        "magnet": f"{magnet.id} · {magnet.name}" if magnet is not None else str(ref.get("magnet_id") or ""),
        "hook": f"{hook.id} · {hook.name}" if hook is not None else str(ref.get("hook_id") or ""),
        "said_yes_at": said_yes_at, "draft_due": draft_due, "deliver_by": deliver_by,
        "stage": stage, "campaign": campaign, "slack_thread": slack_thread,
    }
    return {k: v for k, v in values.items() if v}


def schema(attio, *, apply: bool) -> dict:
    return bookings.ensure_list(attio, apply=apply, slug=MAGNET_LIST_SLUG, name=MAGNET_LIST_NAME,
                                attributes=ATTRIBUTES)


def sync(attio, *, person_id: str, values: dict) -> str:
    """Upsert this person's entry; returns 'created' / 'updated'."""
    return bookings.sync_booking(attio, person_id=person_id, values=values, slug=MAGNET_LIST_SLUG,
                                 select_keys=SELECT_KEYS)


def _flat(raw_entry_values: dict) -> dict:
    """An entry's current values back from Attio's shape
    (`{slug: [{"value": ...}]}` or `{slug: [{"option": {"title": ...}}]}`)."""
    out: dict = {}
    for slug, items in (raw_entry_values or {}).items():
        if not items or not isinstance(items, list) or not isinstance(items[0], dict):
            continue
        option = items[0].get("option") if isinstance(items[0].get("option"), dict) else None
        out[slug] = (option or {}).get("title") if option else items[0].get("value")
    return out


def show(attio) -> list[dict]:
    """Every entry on the list, as `{person_id, <the 8 slugs that have a
    value>}`. An empty list when the Magnet needed list doesn't exist yet."""
    lid = bookings.list_id(attio, slug=MAGNET_LIST_SLUG)
    if lid is None:
        return []
    out = []
    for entry in attio._request("POST", f"/lists/{lid}/entries/query", {"limit": 500}).get("data") or []:
        out.append({"person_id": entry.get("parent_record_id"), **_flat(entry.get("entry_values") or {})})
    return out


def remove(attio, *, person_id: str, slug: str) -> bool:
    """Delete this person's Magnet needed entry (delivered, or the thread
    was cancelled). `slug` is required and asserted equal to
    `MAGNET_LIST_SLUG`: the one Magnet-needed delete site in the codebase
    (F17.5), fenced so it can never reach Booked conversations or another
    list by a copy-paste mistake. Returns False when there was nothing to
    remove (already gone, or the list doesn't exist)."""
    if slug != MAGNET_LIST_SLUG:
        raise ValueError(f"magnet_list.remove refuses slug {slug!r}: only {MAGNET_LIST_SLUG!r} may be removed here")
    lid = bookings.list_id(attio, slug=slug)
    if lid is None:
        return False
    found = [e for e in attio._request("POST", f"/lists/{lid}/entries/query", {"limit": 500}).get("data") or []
             if e.get("parent_record_id") == person_id]
    if not found:
        return False
    attio._request("DELETE", f"/lists/{lid}/entries/{found[0]['id']['entry_id']}")
    return True


# ──────────────────────────────────────────────────────────────── selftest

def _check(label: str, cond: bool, failures: list[str]) -> None:
    print(("  PASS  " if cond else "  FAIL  ") + label)
    if not cond:
        failures.append(label)


def selftest() -> list[str]:
    failures: list[str] = []

    def _as_read_shape(entry_values: dict) -> dict:
        """Real Attio writes a select as a bare option title but reads it
        back as `{"option": {"title": ...}}`; the fake mirrors that so
        `show()` is exercised against the real read shape, not the write
        shorthand."""
        out = {}
        for slug, items in entry_values.items():
            fixed = []
            for item in items:
                if isinstance(item, dict) and isinstance(item.get("option"), str):
                    fixed.append({"option": {"title": item["option"]}})
                else:
                    fixed.append(item)
            out[slug] = fixed
        return out

    class FakeAttio:
        def __init__(self) -> None:
            self.lists: list[dict] = []
            self._next_list = 1
            self.attrs: dict[str, list[dict]] = {}
            self.options: dict[tuple, set] = {}
            self.entries: dict[str, list[dict]] = {}
            self._next_entry = 1

        def _request(self, method: str, path: str, body: dict | None = None) -> dict:
            if method == "GET" and path == "/lists":
                return {"data": self.lists}
            if method == "POST" and path == "/lists":
                lid = f"lid-{self._next_list}"
                self._next_list += 1
                self.lists.append({"api_slug": body["data"]["api_slug"], "id": {"list_id": lid}})
                self.attrs[lid] = []
                self.entries[lid] = []
                return {"data": {"id": {"list_id": lid}}}
            if method == "GET" and path.endswith("/attributes"):
                lid = path.split("/")[2]
                return {"data": self.attrs.get(lid, [])}
            if method == "POST" and path.endswith("/attributes"):
                lid = path.split("/")[2]
                self.attrs[lid].append({"api_slug": body["data"]["api_slug"]})
                return {"data": {}}
            if method == "GET" and path.endswith("/options"):
                parts = path.split("/")
                lid, slug = parts[2], parts[4]
                return {"data": [{"title": t} for t in self.options.get((lid, slug), set())]}
            if method == "POST" and path.endswith("/options"):
                parts = path.split("/")
                lid, slug = parts[2], parts[4]
                self.options.setdefault((lid, slug), set()).add(body["data"]["title"])
                return {"data": {}}
            if method == "POST" and path.endswith("/entries/query"):
                lid = path.split("/")[2]
                return {"data": self.entries.get(lid, [])}
            if method == "POST" and path.endswith("/entries"):
                lid = path.split("/")[2]
                eid = f"e{self._next_entry}"
                self._next_entry += 1
                entry = {"id": {"entry_id": eid}, "parent_record_id": body["data"]["parent_record_id"],
                         "entry_values": _as_read_shape(body["data"]["entry_values"])}
                self.entries[lid].append(entry)
                return {"data": entry}
            if method == "PATCH" and "/entries/" in path:
                lid, eid = path.split("/")[2], path.split("/")[4]
                for e in self.entries[lid]:
                    if e["id"]["entry_id"] == eid:
                        # A real PATCH merges: untouched slugs keep their value.
                        e["entry_values"].update(_as_read_shape(body["data"]["entry_values"]))
                return {"data": {}}
            if method == "DELETE" and "/entries/" in path:
                lid, eid = path.split("/")[2], path.split("/")[4]
                self.entries[lid] = [e for e in self.entries[lid] if e["id"]["entry_id"] != eid]
                return {"data": {}}
            raise AssertionError(f"unexpected call: {method} {path}")

    print("magnet_list: schema (dry writes nothing, apply is idempotent)")
    a = FakeAttio()
    dry = schema(a, apply=False)
    _check("a dry schema creates nothing and reports every attribute",
           dry["list"] == "would create" and len(dry["created"]) == 8 and a.lists == [], failures)
    applied = schema(a, apply=True)
    _check("apply creates the list, all 8 attributes, and the 2 stage options",
           applied["list"] == "created" and len(applied["created"]) == 8
           and applied["options_created"] == [f"stage: {STAGE_NEEDED}", f"stage: {STAGE_DRAFT}"], failures)
    again = schema(a, apply=True)
    _check("a second apply is idempotent: nothing new created",
           again["list"] == "present" and again["created"] == [] and again["options_created"] == [], failures)

    print("magnet_list: sync (create then update)")
    vals1 = entry_values({"hook_id": "H90", "magnet_id": "91"}, None, None, said_yes_at="2026-10-26T15:00:00.000Z",
                         draft_due="2026-10-29", deliver_by="2026-10-31", campaign="sales/.../magnet",
                         slack_thread="https://s/t1")
    created = sync(a, person_id="person-1", values=vals1)
    shown = show(a)
    _check("the entry carries the 8 values, magnet/hook falling back to the bare ids with no config",
           created == "created" and len(shown) == 1 and shown[0]["person_id"] == "person-1"
           and shown[0]["magnet"] == "91" and shown[0]["hook"] == "H90" and shown[0]["stage"] == STAGE_NEEDED
           and shown[0]["deliver_by"] == "2026-10-31", failures)
    updated = sync(a, person_id="person-1", values={"stage": STAGE_DRAFT})
    _check("sync again upserts the same entry (stage moves on, the rest stays)",
           updated == "updated" and show(a)[0]["stage"] == STAGE_DRAFT and show(a)[0]["deliver_by"] == "2026-10-31"
           and len(show(a)) == 1, failures)

    class Magnet:
        id, name = "24", "Get your listings leased quicker"

    class Hook:
        id, name = "H1", "Slow listing"

    vals2 = entry_values({"hook_id": "H1", "magnet_id": "24"}, Magnet(), Hook(),
                         said_yes_at="2026-10-26T16:00:00.000Z", draft_due="2026-10-29", deliver_by="2026-10-31",
                         campaign="sales/.../magnet", slack_thread="https://s/t2")
    sync(a, person_id="person-2", values=vals2)
    _check("with a readable config, magnet/hook are '<id> · <name>'",
           any(e["magnet"] == "24 · Get your listings leased quicker" and e["hook"] == "H1 · Slow listing"
               for e in show(a) if e["person_id"] == "person-2"), failures)

    print("magnet_list: remove (guarded, idempotent, never Booked conversations)")
    removed = remove(a, person_id="person-1", slug=MAGNET_LIST_SLUG)
    gone = [e["person_id"] for e in show(a)]
    _check("removing person-1's entry: deleted, then reports absent on a second call",
           removed is True and "person-1" not in gone and remove(a, person_id="person-1",
                                                                 slug=MAGNET_LIST_SLUG) is False, failures)
    try:
        remove(a, person_id="person-2", slug="booked_conversations")
        raised = False
    except ValueError as e:
        raised = MAGNET_LIST_SLUG in str(e)
    _check("remove with any other slug raises and deletes nothing",
           raised and any(e["person_id"] == "person-2" for e in show(a)), failures)
    booked = FakeAttio()
    schema(booked, apply=True)  # Magnet needed only, in this fake; never confuse list ids
    booked.lists.append({"api_slug": bookings.LIST_SLUG, "id": {"list_id": "lid-booked"}})
    booked.entries["lid-booked"] = [{"id": {"entry_id": "eX"}, "parent_record_id": "someone"}]
    try:
        remove(booked, person_id="someone", slug=bookings.LIST_SLUG)
        raised2 = False
    except ValueError:
        raised2 = True
    _check("the booked-conversations list id is never the one `remove` targets",
           raised2 and any(e["id"]["entry_id"] == "eX" for e in booked.entries["lid-booked"]), failures)

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall magnet_list checks passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m tools.ingest.magnet_list", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    s = sub.add_parser("schema", help="create the Magnet needed list (dry unless --apply)")
    s.add_argument("--apply", action="store_true")
    sub.add_parser("show", help="list every entry (read-only)")
    args = parser.parse_args(argv)
    if args.selftest:
        return 1 if selftest() else 0
    from .attio import Attio
    if args.cmd == "schema":
        print(schema(Attio(dry_run=False), apply=args.apply))
        return 0
    if args.cmd == "show":
        for entry in show(Attio(dry_run=True)):
            print(entry)
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
