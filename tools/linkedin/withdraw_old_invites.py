"""Withdraw a seat's old, hand-sent pending invitations (Luka 2026-11-03: "withdraw old please").

luka-main carried 269 pending invites, 211 of them sent by hand more than 60
days ago. The engine stops inviting at 350 pending (pacing.PENDING_STOP), and
a big pile of stale invites is a LinkedIn risk signal of its own. The engine
withdraws only its own invites (accept window -> withdraw); nothing in it
touches a human's. This one-off does, paced like a person clearing a list.

Only invitations older than --older-than-days (default 60) are touched. The
engine's first real invite went out 2026-10-12, so anything older than that is
by hand; the script refuses a cutoff newer than ENGINE_START.

Dry by default. --apply withdraws, one every 60-120 s (random), optionally
waiting until --start-at (UTC HH:MM) so it runs after the day's send window.
It stops at the first 422/429 or two failures in a row. Every result is
appended to tools/linkedin/runs/<date>-withdraw-old-<seat>.jsonl.

  python3 -m tools.linkedin.withdraw_old_invites --seat-name Luka
  python3 -m tools.linkedin.withdraw_old_invites --seat-name Luka --apply --limit 1
  python3 -m tools.linkedin.withdraw_old_invites --seat-name Luka --apply --start-at 12:25
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RUNS = Path(__file__).resolve().parent / "runs"
ENGINE_START = datetime(2026, 10, 12, tzinfo=timezone.utc)
GAP_S = (60, 120)


def _base() -> str:
    dsn = os.environ["UNIPILE_DSN"].rstrip("/")
    return dsn if dsn.startswith("http") else f"https://{dsn}"


def _call(method: str, path: str) -> tuple[int, dict]:
    req = urllib.request.Request(f"{_base()}/api/v1{path}", method=method,
                                 headers={"X-API-KEY": os.environ["UNIPILE_API_KEY"], "accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                return r.status, (json.loads(body) if body else {})
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}
        except (urllib.error.URLError, TimeoutError, OSError):
            # 2026-11-04: a DNS blip killed the day's run after 4. A network
            # error is retried twice, a minute apart, then counts as a failure.
            if attempt < 2:
                time.sleep(60)
    return 0, {"error": "network"}


def account_id(name_prefix: str) -> str:
    status, d = _call("GET", "/accounts?limit=50")
    for a in d.get("items", []):
        if str(a.get("name", "")).startswith(name_prefix):
            return a["id"]
    raise SystemExit(f"no Unipile account named {name_prefix!r}")


def pending(acc: str) -> list[dict]:
    out, cursor = [], None
    while True:
        q = {"account_id": acc, "limit": 100, **({"cursor": cursor} if cursor else {})}
        status, d = _call("GET", "/users/invite/sent?" + urllib.parse.urlencode(q))
        if status != 200:
            raise SystemExit(f"list failed: HTTP {status}")
        out.extend(d.get("items", []))
        cursor = d.get("cursor")
        if not cursor or not d.get("items"):
            return out


def sent_at(item: dict) -> datetime | None:
    raw = item.get("parsed_datetime")
    return datetime.fromisoformat(raw.replace("Z", "+00:00")) if raw else None


def main(argv: list[str]) -> None:
    p = argparse.ArgumentParser(prog="withdraw_old_invites")
    p.add_argument("--seat-name", required=True, help="Unipile account name prefix, e.g. Luka")
    p.add_argument("--older-than-days", type=int, default=60)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--start-at", default=None, help="UTC HH:MM to wait for before the first withdrawal")
    a = p.parse_args(argv)

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=a.older_than_days)
    if cutoff >= ENGINE_START:
        raise SystemExit(f"refused: cutoff {cutoff:%Y-%m-%d} would reach engine invites (from {ENGINE_START:%Y-%m-%d})")
    acc = account_id(a.seat_name)
    items = pending(acc)
    old = sorted((i for i in items if (sent_at(i) or now) < cutoff), key=lambda i: sent_at(i))
    if a.limit:
        old = old[: a.limit]
    print(f"{len(items)} pending, {len(old)} older than {a.older_than_days} days (before {cutoff:%Y-%m-%d})")
    if not a.apply:
        for i in old[:5]:
            print(f"  {sent_at(i):%Y-%m-%d} {i.get('invited_user_public_id')}")
        return

    if a.start_at:
        hh, mm = (int(x) for x in a.start_at.split(":"))
        start = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if start > now:
            print(f"waiting until {start:%H:%M} UTC")
            sys.stdout.flush()
            time.sleep((start - now).total_seconds())

    RUNS.mkdir(parents=True, exist_ok=True)
    log = RUNS / f"{now:%Y-%m-%d}-withdraw-old-{a.seat_name.lower()}.jsonl"
    done = failed_in_row = 0
    for n, item in enumerate(old):
        status, body = _call("DELETE", f"/users/invite/sent/{item['id']}?account_id={acc}")
        ok = 200 <= status < 300
        with open(log, "a", encoding="utf-8") as f:  # append, never truncate
            f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "invitation_id": item["id"],
                                "public_id": item.get("invited_user_public_id"),
                                "sent_at": item.get("parsed_datetime"), "status": status, "ok": ok}) + "\n")
        done += ok
        failed_in_row = 0 if ok else failed_in_row + 1
        print(f"{n + 1}/{len(old)} HTTP {status}")
        sys.stdout.flush()
        if status in (422, 429) or failed_in_row >= 2:
            print(f"stopped: HTTP {status} {json.dumps(body)[:200]}")
            break
        if n + 1 < len(old):
            time.sleep(random.uniform(*GAP_S))
    print(f"withdrawn {done} of {len(old)}; log {log}")


if __name__ == "__main__":
    main(sys.argv[1:])
