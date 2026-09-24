"""WPU13: the SIMULATED gap for the restore rehearsal (decisions.md
2026-09-24 17:14, OI-1: "the rehearsal makes NO LinkedIn action ... the gap
is simulated").

A real restore has a gap: the snapshot is taken at T0, the live engine
keeps sending until a human pauses it at Tp, and the restore runs at T1.
The dev snapshot the rehearsal restores has no enrollments at all (stage 0
has not started), so there is nothing in it for PRD 3.7 steps 3 and 4 to
quarantine or reconcile. This module layers a small synthetic cohort into
the rehearsal's own COPY of the snapshot, as the engine would have held it
at T0 (never the snapshot file itself, never inside git), and resolves the
fixture-backed evidence of what "happened" in the gap:

- `fakeUnipile`: what the provider's own history would show as delivered
  (the FakeUnipile stand-in for PRD 5.5's provider read, D1);
- `attioActivities`: `linkedin_activities` rows in the real Attio record
  shape (D2), served from the fixture, so step 4 never calls Attio.

Every instant in the fixture is `[anchor, offsetMs]`, resolved at run time:
`snapshot` (the export's own start), `livePaused` (the pause instant step 1
read from live), `restore` (the instant the quarantine is computed at) and
`pauseToRestore` (halfway between the last two).

Synthetic rows need real Convex document ids so every existing code path
(the quarantine transform, `applyQuarantineResolution`'s `v.id`
validators, the slot/plan proofs) treats them exactly like restored rows.
`mint_id` builds one the way Convex encodes them: a varint table number,
16 random bytes, a Fletcher-16 footer, base32. The format was checked
against every one of the 1,323 ids in the 2026-09-24 dev snapshot before
this was written, and `convex import` rejects a malformed id outright, so
a mistake here fails loudly rather than silently.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from tools.linkedin.deploy import quarantine as _quarantine

_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
DAY_MS = 86_400_000


class GapSeedError(Exception):
    """The cohort could not be layered into the snapshot copy."""


# ------------------------------------------------------------------ Convex ids

def _vint(n: int) -> bytes:
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _fletcher16(data: bytes) -> bytes:
    s1 = s2 = 0
    for b in data:
        s1 = (s1 + b) % 256
        s2 = (s2 + s1) % 256
    return bytes([s1, s2])


def _b32encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    chars = []
    for _ in range(len(raw) * 8 // 5):
        chars.append(_ALPHABET[n & 31])
        n >>= 5
    return "".join(reversed(chars))


def _b32decode(text: str) -> bytes | None:
    n = 0
    for c in text:
        i = _ALPHABET.find(c)
        if i < 0:
            return None
        n = n * 32 + i
    return n.to_bytes(len(text) * 5 // 8, "big")


def mint_id(table_number: int, random_bytes: bytes | None = None) -> str:
    """A document id for `table_number`. Only table numbers whose varint is
    two bytes (128..16383, every user table Convex assigns from 10001) are
    supported: that makes the id exactly 20 bytes, 32 base32 characters,
    with no padding question to answer."""
    if not 128 <= table_number < 16384:
        raise GapSeedError(f"unsupported table number {table_number}")
    body = _vint(table_number) + (random_bytes if random_bytes is not None else secrets.token_bytes(16))
    if len(body) != 18:
        raise GapSeedError("an id body is a 2-byte table number plus 16 bytes")
    return _b32encode(body + _fletcher16(body))


def id_table_number(doc_id: str) -> int | None:
    """The table number a well-formed 32-character id carries, or None."""
    if len(doc_id) != 32:
        return None
    raw = _b32decode(doc_id)
    if raw is None or len(raw) != 20 or _fletcher16(raw[:18]) != raw[18:]:
        return None
    n, shift, i = 0, 0, 0
    while True:
        b = raw[i]
        n |= (b & 0x7F) << shift
        i += 1
        if not b & 0x80:
            return n
        shift += 7


# -------------------------------------------------------------------- anchors

def resolve_at(spec, anchors: dict[str, int]) -> int:
    name, offset = spec
    if name == "pauseToRestore":
        base = (anchors["livePaused"] + anchors["restore"]) // 2
    else:
        base = anchors[name]
    return int(base + offset)


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def as_convex_numbers(value):
    """Every JSON integer as a float. A Convex snapshot import reads a bare
    integer as int64, which a `v.number()` (float64) field rejects -- the
    first seeded import failed on `slots.at` exactly that way. Convex's own
    exports write every number as a float for the same reason."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return float(value)
    if isinstance(value, dict):
        return {k: as_convex_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [as_convex_numbers(v) for v in value]
    return value


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# ---------------------------------------------------------------------- seeding

@dataclass
class SeededGap:
    deliveries: list[dict] = field(default_factory=list)
    attio_activities: list[dict] = field(default_factory=list)
    cohort: list[dict] = field(default_factory=list)
    anchors: dict = field(default_factory=dict)
    open_slot_ids: list[str] = field(default_factory=list)


def load_cohort(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


def _read_jsonl(zf: zipfile.ZipFile, member: str) -> list[dict]:
    try:
        raw = zf.read(member)
    except KeyError:
        return []
    return [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]


def write_seeded_snapshot(src_zip: str, dst_zip: str, cohort: dict, *,
                          anchors: dict[str, int]) -> SeededGap:
    """Copies `src_zip` to `dst_zip`, appending the cohort's synthetic
    `enrollments`, `outbox`, `dayPlans` and `slots` rows and applying the
    fixture's `seatPatch` to the snapshot's first seat. Refuses a
    destination inside a git work tree or one that already exists."""
    dst_dir = os.path.dirname(os.path.abspath(dst_zip)) or "."
    if _quarantine._inside_git_worktree(dst_dir):
        raise GapSeedError("refusing to write a seeded snapshot inside a git work tree")
    if os.path.exists(dst_zip):
        raise GapSeedError("refusing to overwrite an existing seeded snapshot")

    with zipfile.ZipFile(src_zip, "r") as zf:
        table_numbers = {row["name"]: int(row["id"]) for row in _read_jsonl(zf, "_tables/documents.jsonl")}
        seats = _read_jsonl(zf, "seats/documents.jsonl")
        campaigns = _read_jsonl(zf, "campaigns/documents.jsonl")
    for table in ("enrollments", "outbox", "dayPlans", "slots"):
        if table not in table_numbers:
            raise GapSeedError(f"the snapshot has no `{table}` table to seed")
    if not seats:
        raise GapSeedError("the snapshot has no seat to hang the cohort on")
    seat = seats[0]
    campaign = next((c for c in campaigns if c.get("seatId") == seat["_id"]), None) or \
        (campaigns[0] if campaigns else None)
    if campaign is None:
        raise GapSeedError("the snapshot has no campaign to enroll the cohort in")

    tz = cohort.get("recipientTimezone", "America/New_York")
    window = campaign.get("sendWindow") or {}
    order_at = resolve_at(["snapshot", -DAY_MS], anchors)
    step_ids = [s["stepId"] for s in campaign.get("steps", [])] or ["invite", "m1", "m2", "m3"]

    result = SeededGap(anchors=dict(anchors))
    new_rows: dict[str, list[dict]] = {"enrollments": [], "outbox": [], "dayPlans": [], "slots": []}
    keys: dict[str, dict] = {}

    for spec in cohort.get("enrollments", []):
        key = spec["key"]
        person_id = spec["personId"]
        enrollment_key = f"{campaign['campaignId']}#{person_id}"
        steps = []
        for sid in step_ids:
            text = f"Synthetic restore-rehearsal copy, {key} {sid}. Never sent to anyone."
            steps.append({"stepId": sid, "text": text, "bodyHash": _sha(text)})
        row = {
            "_id": mint_id(table_numbers["enrollments"]),
            "enrollmentId": enrollment_key,
            "orderKey": f"wpu13-rehearsal-{key}",
            "seatId": seat["_id"],
            "campaignId": campaign["campaignId"],
            "personId": person_id,
            "attioRecordId": f"wpu13-rehearsal-attio-{key}",
            "state": spec["state"],
            "stateSince": order_at,
            "updatedAt": order_at,
            "publicIdentifier": f"wpu13-rehearsal-{key.lower()}",
            "profileUrl": f"https://example.invalid/wpu13-rehearsal/{key.lower()}",
            "steps": steps,
            "noteRequiresHook": False,
            "variantIndex": 0,
            "orderImmutableHash": _sha(f"{enrollment_key}|{seat['_id']}"),
            "orderAcceptedAt": order_at,
            "recipientTimezone": tz,
            "recipientTzSource": "default",
            "campaignWindowAtOrder": {
                "startLocal": window.get("startLocal", "09:00"),
                "endLocal": window.get("endLocal", "17:00"),
                "days": window.get("days", [1, 2, 3, 4, 5]),
                "source": "default",
            },
            "attempts": {},
            "verifyAttempts": 0,
        }
        if spec.get("nextStepId"):
            row["nextStepId"] = spec["nextStepId"]
        if spec.get("nextDueAt"):
            row["nextDueAt"] = resolve_at(spec["nextDueAt"], anchors)
        for field_name, at_spec in (spec.get("instants") or {}).items():
            row[field_name] = resolve_at(at_spec, anchors)
        for field_name, value in (spec.get("fields") or {}).items():
            row[field_name] = value
        new_rows["enrollments"].append(row)
        keys[key] = row

        outbox = spec.get("outbox")
        if outbox:
            step_id = spec["nextStepId"]
            claimed = resolve_at(outbox["claimedAt"], anchors)
            new_rows["outbox"].append({
                "_id": mint_id(table_numbers["outbox"]),
                "actionKey": f"{enrollment_key}#{step_id}",
                "seatId": seat["_id"],
                "actionType": "invite" if step_id == "invite" else "message",
                "stepId": step_id,
                "state": outbox["state"],
                "attemptId": f"wpu13-rehearsal-attempt-{key}",
                "fence": 0,
                "claimedAt": claimed,
                "sendingAt": claimed,
                "retriesUsed": 0,
                "noRetry": False,
                "attemptHistory": [],
                "bodyHash": next(s["bodyHash"] for s in steps if s["stepId"] == step_id),
            })

        result.cohort.append({"key": key, "enrollmentKey": enrollment_key,
                              "state": spec["state"], "nextStepId": spec.get("nextStepId"),
                              "expect": spec.get("expect", "")})

    for d in cohort.get("fakeUnipile", []):
        row = keys[d["key"]]
        result.deliveries.append({
            "enrollmentKey": row["enrollmentId"], "stepId": d["stepId"],
            "externalId": d.get("externalId"), "observedAtMs": resolve_at(d["observedAt"], anchors),
        })

    for a in cohort.get("attioActivities", []):
        row = keys[a["key"]]
        text = next(s["text"] for s in row["steps"] if s["stepId"] == a["stepId"])
        result.attio_activities.append({
            "id": {"workspace_id": "wpu13-rehearsal", "object_id": "linkedin_activities",
                   "record_id": f"wpu13-rehearsal-activity-{a['key']}"},
            "values": {
                "lead": [{"target_object": "people", "target_record_id": row["personId"]}],
                "event_type": [{"option": {"title": a["eventType"]}}],
                "occurred_at": [{"value": _iso(resolve_at(a["occurredAt"], anchors))}],
                "content": [{"value": text}],
                "provider_event_id": [{"value": a.get("providerEventId", "")}],
            },
        })

    seat_patch = cohort.get("seatPatch") or {}
    slot_spec = cohort.get("openSlotToday")
    if slot_spec:
        local_date = datetime.fromtimestamp(anchors["restore"] / 1000, tz=ZoneInfo(seat["timezone"])) \
            .strftime("%Y-%m-%d")
        drawn = resolve_at(slot_spec["drawnAt"], anchors)
        plan_id = mint_id(table_numbers["dayPlans"])
        new_rows["dayPlans"].append({
            "_id": plan_id, "seatId": seat["_id"], "localDate": local_date, "revision": 0,
            "drawnCap": 1, "windowOpen": _iso(drawn), "windowClose": _iso(drawn + DAY_MS),
            "windowBasis": "wpu13-rehearsal", "randomSeed": "wpu13-rehearsal",
            "drawnAt": drawn, "superseded": False, "expiresAt": drawn + 90 * DAY_MS,
        })
        at = resolve_at(slot_spec["at"], anchors)
        slot_id = mint_id(table_numbers["slots"])
        new_rows["slots"].append({
            "_id": slot_id, "planId": plan_id, "seatId": seat["_id"], "index": 0,
            "at": at, "state": "open", "expiresAt": at + 90 * DAY_MS,
        })
        result.open_slot_ids.append(slot_id)

    def patch_seats(lines: list[dict]) -> list[dict]:
        return [dict(r, **seat_patch) if r["_id"] == seat["_id"] else r for r in lines]

    new_rows = {t: [as_convex_numbers(r) for r in rows] for t, rows in new_rows.items()}
    seat_patch = as_convex_numbers(seat_patch)
    _copy_with_rows(src_zip, dst_zip, new_rows, {"seats/documents.jsonl": patch_seats})
    return result


def _copy_with_rows(src_zip: str, dst_zip: str, new_rows: dict[str, list[dict]], patchers: dict) -> None:
    written: set[str] = set()
    with zipfile.ZipFile(src_zip, "r") as src, zipfile.ZipFile(dst_zip, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            raw = src.read(info.filename)
            table = info.filename.split("/", 1)[0]
            if info.filename.endswith("/documents.jsonl") and (table in new_rows or info.filename in patchers):
                rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
                patcher = patchers.get(info.filename)
                if patcher:
                    rows = patcher(rows)
                rows += new_rows.get(table, [])
                raw = "".join(json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n"
                              for r in rows).encode("utf-8")
                written.add(table)
            dst.writestr(info, raw)
        for table, rows in new_rows.items():
            if table not in written and rows:
                dst.writestr(f"{table}/documents.jsonl",
                             "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
