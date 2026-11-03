"""UAE network outreach (Luka 2026-11-02): one coffee ask to every high-value person.

Account mapping and people search give a CSV of Dubai brokerage / property
management leaders. Ingest banks them in Attio. This script puts each one on
an Attio review list with the exact messages they would get, and after
Luka's review turns every entry he kept into one engine order. It skips the
planner, hooks, judge and dispatch on purpose: the same copy goes to
everyone, only the first name and the seat's city change.

A/B test: note vs no-note on the invite, inside each seat. A hash of the
Attio record id picks the seat and the arm, so a re-run lands a person in
the same place. The no-note arm's m1 carries the intro line instead, so both
arms hear the same thing and only where the intro lands differs.

The review list is the source of truth for sending: whatever text sits on an
entry (edited by hand or not) is what the engine gets. An entry set to Drop
is never sent; a sent one is marked Sent.

Everything is dry by default; `--apply` is the only thing that writes.

  python3 -m tools.linkedin.uae_network campaigns [--apply]        # 4 engine campaigns
  python3 -m tools.linkedin.uae_network review PEOPLE.csv [--apply] # Attio review list
  python3 -m tools.linkedin.uae_network orders [--apply]            # list -> engine

PEOPLE.csv needs `linkedin_url` and `first_name` (plus `title`,
`company_short_name`, `agents_count`/`company_size`, `source` for the
review columns); the person must already be in Attio (ingest first).
`orders --apply` refuses until `uae_network_copy.json` carries Luka's go.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

from tools.linkedin.engine_client import (
    EngineClient, EngineRejected, body_hash, order_immutable_hash, order_key,
)

HERE = Path(__file__).resolve().parent
COPY_PATH = HERE / "uae_network_copy.json"
RUNS = HERE / "runs" / "uae-network-2026-11-02"
LANE = "uae-network"
SEATS = ("luka-main", "mahan-main")
SEAT_LABEL = {"luka-main": "Luka", "mahan-main": "Mahan"}
ARMS = ("note", "no-note")
TIMEZONE = "Asia/Dubai"
NOTE_MAX = 280
# Recipient-local, Mon-Fri (0=Sun). UAE weekend is Sat-Sun.
SEND_WINDOW = {"startLocal": "09:00", "endLocal": "17:00", "days": [1, 2, 3, 4, 5]}
# delayAfterDays is the wait AFTER a step: m1 right after the accept,
# m2 three (business) days after m1.
STEPS = [
    {"stepId": "invite", "delayAfterDays": 0},
    {"stepId": "m1", "delayAfterDays": 3},
    {"stepId": "m2", "delayAfterDays": 0},
]
BY = "luka"

LIST_SLUG = "uae_network_review"
LIST_NAME = "UAE network review"
TO_REVIEW, DROP, SENT = "To review", "Drop", "Sent"
LIST_ATTRIBUTES = [
    {"api_slug": "review_status", "title": "Review", "type": "select", "options": [TO_REVIEW, DROP, SENT],
     "description": "Set Drop to keep this person out. Sent = the engine has the order."},
    {"api_slug": "seat", "title": "Seat", "type": "select", "options": list(SEAT_LABEL.values()),
     "description": "Whose LinkedIn sends."},
    {"api_slug": "arm", "title": "A/B arm", "type": "select", "options": list(ARMS),
     "description": "note = intro in the connection request; no-note = intro in message 1."},
    {"api_slug": "job_title", "title": "Title", "type": "text", "options": [], "description": "Their current title."},
    {"api_slug": "company_name", "title": "Company", "type": "text", "options": [], "description": "Short name."},
    {"api_slug": "firm_size", "title": "Firm size", "type": "text", "options": [],
     "description": "Agents on Property Finder, or the LinkedIn size band."},
    {"api_slug": "linkedin_url", "title": "LinkedIn", "type": "text", "options": [], "description": "Profile URL."},
    {"api_slug": "connection_note", "title": "Connection note", "type": "text", "options": [],
     "description": "Sent with the invite (note arm only; empty = no note)."},
    {"api_slug": "message_1", "title": "Message 1", "type": "text", "options": [],
     "description": "Right after they accept."},
    {"api_slug": "message_2", "title": "Message 2", "type": "text", "options": [],
     "description": "3 business days after message 1, if no reply."},
    {"api_slug": "source", "title": "Source", "type": "text", "options": [], "description": "Where we found them."},
]


# ─────────────────────────────────────────────────────────────── pure parts

def campaign_id(seat: str, arm: str) -> str:
    return f"li-{LANE}-{seat.removesuffix('-main')}-{arm}"


def campaign_row(seat: str, arm: str, copy_approved_at: int | None) -> dict:
    row = {
        "name": f"li/{LANE}/L4/{seat.removesuffix('-main')}/{arm}",
        "channel": "linkedin",
        "seatId": seat,
        "live": False,
        "steps": STEPS,
        "variant": arm,
        "noteRequiresHook": False,
        "sendWindow": SEND_WINDOW,
        "updatedBy": BY,
    }
    if copy_approved_at:
        row["copyApprovedAt"] = copy_approved_at
    return row


def assign(person_id: str) -> tuple[str, str]:
    """Seat and arm from two independent bits of one hash: balanced, stable."""
    h = hashlib.sha256(f"{LANE}\n{person_id}".encode()).digest()
    return SEATS[h[0] & 1], ARMS[h[1] & 1]


_HONORIFIC = re.compile(r"^(dr|eng|mr|mrs|ms|sheikh|h\.?e)\.?\s+", re.IGNORECASE)


# A leading name part people are rarely greeted by when another follows
# ("Syed Raheel" -> Raheel, "Muhammad Umair" -> Umair).
_NAME_PREFIXES = {"syed", "seyed", "sayed", "sayyed", "muhammad", "mohammad", "mohammed", "md"}


def clean_first_name(raw: str) -> str | None:
    """A greeting-safe first name, or None (the person is skipped, never guessed)."""
    name = re.sub(r"[^\w\s'\-]", "", raw or "", flags=re.UNICODE).strip()
    words = _HONORIFIC.sub("", name).split() if name else []
    if len(words) > 1 and words[0].lower() in _NAME_PREFIXES:
        words = words[1:]
    name = words[0] if words else ""
    if len(name) < 2 or any(ch.isdigit() for ch in name):
        return None
    if name.isupper() or name.islower():
        name = "-".join(part[:1].upper() + part[1:].lower() for part in name.split("-"))
    return name


def public_identifier(url: str) -> str | None:
    m = re.search(r"linkedin\.com/in/([^/?#]+)", url or "", re.IGNORECASE)
    return m.group(1).strip("/") if m else None


def load_copy() -> dict:
    copy = json.loads(COPY_PATH.read_text())
    for key in ("note", "m1_note", "m1_no_note", "m2", "seat_city"):
        if not copy.get(key):
            raise SystemExit(f"copy: {COPY_PATH.name} has no {key!r}")
    return copy


def render(copy: dict, seat: str, arm: str, first: str) -> dict:
    fill = lambda t: t.replace("{first_name}", first).replace("{city}", copy["seat_city"][seat])  # noqa: E731
    return {
        "connection_note": fill(copy["note"]) if arm == "note" else "",
        "message_1": fill(copy["m1_note"] if arm == "note" else copy["m1_no_note"]),
        "message_2": fill(copy["m2"]),
    }


def check_texts(arm: str, texts: dict) -> str | None:
    """Why these texts can't go, or None."""
    if "—" in "".join(texts.values()):
        return "em_dash"
    if not texts["message_1"] or not texts["message_2"]:
        return "empty_message"
    if arm == "note" and not texts["connection_note"]:
        return "note_arm_without_note"
    if arm == "no-note" and texts["connection_note"]:
        return "no_note_arm_with_note"
    if len(texts["connection_note"]) > NOTE_MAX:
        return "note_too_long"
    if "{" in "".join(texts.values()):
        return "unfilled_variable"
    return None


def build_order(cid: str, seat: str, person_id: str, url: str, slug: str, texts: dict) -> dict:
    steps = [{"stepId": "invite", "text": texts["connection_note"]},
             {"stepId": "m1", "text": texts["message_1"]},
             {"stepId": "m2", "text": texts["message_2"]}]
    hashes = [body_hash(s["text"]) for s in steps]
    return {
        "campaignId": cid,
        "personId": person_id,
        "seatId": seat,
        "attioRecordId": person_id,
        "profileUrl": url,
        "publicIdentifier": slug,
        "steps": [{**s, "bodyHash": h} for s, h in zip(steps, hashes)],
        "noteRequiresHook": False,
        "variantIndex": 0,
        "recipientTimezone": TIMEZONE,
        "recipientTzSource": "default",
        "campaignWindow": {**SEND_WINDOW, "source": "tab"},
        "orderKey": order_key(cid, person_id, seat, hashes),
        "orderImmutableHash": order_immutable_hash(cid, person_id, seat, hashes),
        "orderedAt": int(time.time() * 1000),
    }


# ─────────────────────────────────────────────────────────────── Attio list

def attio_client():
    from tools.ingest.attio import Attio
    return Attio(dry_run=True)  # this module gates every write itself


def find_list(attio) -> str | None:
    for lst in attio._request("GET", "/lists")["data"]:
        if lst.get("api_slug") == LIST_SLUG:
            return lst["id"]["list_id"]
    return None


def ensure_list(attio, apply: bool) -> str | None:
    list_id = find_list(attio)
    if list_id is None:
        print(f"list {LIST_NAME!r}: missing{', creating' if apply else ''}")
        if not apply:
            return None
        list_id = attio._request("POST", "/lists", {"data": {
            "name": LIST_NAME, "api_slug": LIST_SLUG, "parent_object": "people",
            "workspace_access": "full-access", "workspace_member_access": []}})["data"]["id"]["list_id"]
    have = {a["api_slug"]: a for a in attio._request("GET", f"/lists/{list_id}/attributes")["data"]}
    for spec in LIST_ATTRIBUTES:
        slug = spec["api_slug"]
        if slug not in have:
            print(f"  attribute {slug}: creating")
            if apply:
                attio._request("POST", f"/lists/{list_id}/attributes", {"data": {
                    "title": spec["title"], "description": spec["description"], "api_slug": slug,
                    "type": spec["type"], "is_multiselect": False, "is_required": False,
                    "is_unique": False, "default_value": None, "config": {}}})
            existing = set()
        elif spec["options"]:
            existing = {o.get("title") for o in
                        attio._request("GET", f"/lists/{list_id}/attributes/{slug}/options")["data"]}
        else:
            existing = set()
        for title in spec["options"]:
            if title not in existing and apply:
                attio._request("POST", f"/lists/{list_id}/attributes/{slug}/options", {"data": {"title": title}})
    return list_id


def list_entries(attio, list_id: str) -> list[dict]:
    out, offset = [], 0
    while True:
        page = attio._request("POST", f"/lists/{list_id}/entries/query",
                              {"limit": 500, "offset": offset})["data"]
        out.extend(page)
        if len(page) < 500:
            return out
        offset += 500


def flat(entry_values: dict) -> dict:
    out: dict = {}
    for slug, items in (entry_values or {}).items():
        if not items or not isinstance(items, list):
            continue
        first = items[0] if isinstance(items[0], dict) else {}
        option = first.get("option") if isinstance(first.get("option"), dict) else {}
        out[slug] = option.get("title") if option.get("title") else first.get("value")
    return out


def upsert_entry(attio, list_id: str, person_id: str, values: dict) -> None:
    attio._request("PUT", f"/lists/{list_id}/entries", {"data": {
        "parent_record_id": person_id, "parent_object": "people", "entry_values": values}})


def person_id_by_linkedin(attio, url: str) -> str | None:
    from tools.ingest.resolve import PEOPLE
    rec = attio.resolve_by(PEOPLE, "linkedin", url)
    return ((rec or {}).get("id") or {}).get("record_id")


# ─────────────────────────────────────────────────────────────── commands

def write_ledger(name: str, rows: list[dict]) -> Path:
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.csv"
    fields = sorted({k for r in rows for k in r})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return path


def tally(rows: list[dict]) -> None:
    counts: dict[tuple, int] = {}
    for r in rows:
        k = (r["outcome"], r.get("seat", "-"), r.get("arm", "-"), r.get("reason", ""))
        counts[k] = counts.get(k, 0) + 1
    for k, n in sorted(counts.items()):
        print(f"{n:4}", *k)


def cmd_campaigns(client: EngineClient, apply: bool) -> None:
    copy = load_copy()
    approved_at = copy.get("approved_at_ms")
    for seat in SEATS:
        for arm in ARMS:
            cid = campaign_id(seat, arm)
            row = campaign_row(seat, arm, approved_at)
            print(f"{cid}: {json.dumps(row)}")
            if not apply:
                continue
            client.put_campaign(cid, row)
            if approved_at:
                client.activate_campaign(cid, live=True, by=BY, reason="UAE network launch (Luka go)")
                print("  live")
            else:
                print("  saved, NOT live: no go from Luka yet")


def cmd_review(leads_path: str, apply: bool) -> None:
    copy = load_copy()
    attio = attio_client()
    list_id = ensure_list(attio, apply)
    already = {}
    if list_id:
        already = {e["parent_record_id"]: flat(e.get("entry_values")) for e in list_entries(attio, list_id)}
    rows, seen = [], set()
    for row in csv.DictReader(open(leads_path, newline="", encoding="utf-8")):
        url = (row.get("linkedin_url") or "").strip()
        slug = public_identifier(url)
        first = clean_first_name(row.get("first_name", ""))
        rec = {"linkedin_url": url, "name": row.get("full_name", ""), "company": row.get("company_short_name", "")}
        if not slug or not first:
            rows.append({**rec, "outcome": "skipped", "reason": "no_slug" if not slug else "bad_first_name"})
            continue
        if slug.lower() in seen:
            rows.append({**rec, "outcome": "skipped", "reason": "duplicate_in_file"})
            continue
        seen.add(slug.lower())
        person_id = person_id_by_linkedin(attio, url)
        if not person_id:
            rows.append({**rec, "outcome": "skipped", "reason": "not_in_attio"})
            continue
        if person_id in already:
            rows.append({**rec, "person_id": person_id, "outcome": "kept", "reason": "already_on_list"})
            continue
        seat, arm = assign(person_id)
        texts = render(copy, seat, arm, first)
        bad = check_texts(arm, texts)
        if bad:
            rows.append({**rec, "outcome": "skipped", "reason": bad})
            continue
        size = row.get("agents_count") and f"{row['agents_count']} agents" or row.get("company_size", "")
        values = {"review_status": TO_REVIEW, "seat": SEAT_LABEL[seat], "arm": arm,
                  "job_title": row.get("title", ""), "company_name": row.get("company_short_name", "")
                  or row.get("company_name", ""), "firm_size": size, "linkedin_url": url,
                  "source": row.get("source", ""), **texts}
        if apply:
            upsert_entry(attio, list_id, person_id, values)
        rows.append({**rec, "person_id": person_id, "seat": seat, "arm": arm,
                     "outcome": "added" if apply else "dry", "reason": "", **texts})
    tally(rows)
    print(f"ledger: {write_ledger('review-' + ('apply' if apply else 'dry'), rows)}")


def cmd_orders(client: EngineClient, apply: bool) -> None:
    copy = load_copy()
    if apply and not copy.get("approved_by_quote"):
        raise SystemExit("orders --apply refused: uae_network_copy.json has no approved_by_quote from Luka")
    attio = attio_client()
    list_id = find_list(attio)
    if not list_id:
        raise SystemExit(f"no Attio list {LIST_SLUG!r}: run `review --apply` first")
    label_to_seat = {v: k for k, v in SEAT_LABEL.items()}
    rows = []
    for entry in list_entries(attio, list_id):
        v = flat(entry.get("entry_values"))
        person_id = entry["parent_record_id"]
        rec = {"person_id": person_id, "company": v.get("company_name", ""), "linkedin_url": v.get("linkedin_url", "")}
        status = v.get("review_status")
        if status in (DROP, SENT):
            rows.append({**rec, "outcome": "skipped", "reason": status.lower()})
            continue
        seat, arm = label_to_seat.get(v.get("seat", "")), v.get("arm")
        url = v.get("linkedin_url", "")
        slug = public_identifier(url)
        texts = {k: (v.get(k) or "").strip() for k in ("connection_note", "message_1", "message_2")}
        bad = (not seat and "no_seat") or (arm not in ARMS and "no_arm") or (not slug and "no_slug") \
            or check_texts(arm, texts)
        if bad:
            rows.append({**rec, "outcome": "held", "reason": bad})
            continue
        rec.update(seat=seat, arm=arm)
        cid = campaign_id(seat, arm)
        order = build_order(cid, seat, person_id, url, slug, texts)
        if not apply:
            rows.append({**rec, "outcome": "dry", "reason": ""})
            continue
        try:
            res = client.submit_order(order)
            rows.append({**rec, "outcome": "submitted", "reason": str(res.get("state") or res.get("outcome") or "")})
            upsert_entry(attio, list_id, person_id, {"review_status": SENT})
        except EngineRejected as e:
            rows.append({**rec, "outcome": "refused", "reason": e.code})
    tally(rows)
    print(f"ledger: {write_ledger('orders-' + ('apply' if apply else 'dry'), rows)}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="uae_network")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("campaigns").add_argument("--apply", action="store_true")
    r = sub.add_parser("review")
    r.add_argument("leads")
    r.add_argument("--apply", action="store_true")
    sub.add_parser("orders").add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    for key in ("ENGINE_URL", "ATTIO_API_KEY"):
        if not os.environ.get(key):
            raise SystemExit(f"{key} missing: set -a && source .env && set +a")
    client = EngineClient(dry_run=not a.apply)
    if a.cmd == "campaigns":
        cmd_campaigns(client, a.apply)
    elif a.cmd == "review":
        cmd_review(a.leads, a.apply)
    else:
        cmd_orders(client, a.apply)


if __name__ == "__main__":
    main(sys.argv[1:])
