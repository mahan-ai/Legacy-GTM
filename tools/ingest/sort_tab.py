"""
sort_tab.py — put the Campaigns tab in Luka's reading order (2026-10-04).

Order, top to bottom:
  1. Status group: Live, then Planning, then Archived; blank-name rows last.
  2. Level, highest first: L4, L3, L2, L1 (a cell like "L3,L4" sorts by its highest level).
  3. Approach: sales, podcast, mentorship, content, anything else after.
  4. Channel (Email before LinkedIn), then name, so the order is stable.

Google Sheets cannot keep a custom order on its own, so this re-applies it on
demand: run it after any tool or human adds rows. Rows are MOVED whole
(`moveDimension`), so borders and formatting travel with their row. Columns
are found by header text, like every other reader of this tab. Moving rows is
safe for the tools: every write-back finds its row by name right before it
writes (2026-10-04).

    python3 -m tools.ingest.sort_tab            # dry run: print the new order
    python3 -m tools.ingest.sort_tab --apply    # move the rows
    python3 -m tools.ingest.sort_tab --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import datetime

from .campaign_reconcile import GSHEETS, SHEET_ID, TAB, norm_header, read_tab

STATUS_RANK = {"live": 0, "planning": 1}          # Archived and anything else: 2
LEVEL_RANK = {"L4": 0, "L3": 1, "L2": 2, "L1": 3}  # no level: 4
APPROACH_RANK = {"sales": 0, "podcast": 1, "mentorship": 2, "content": 3}  # other: 4
CHANNEL_RANK = {"email": 0, "": 0, "linkedin": 1}
RUNS = os.path.join(os.path.dirname(__file__), "runs")


def _col(header: list[str], name: str) -> int | None:
    want = norm_header(name)
    hits = [i for i, h in enumerate(header) if norm_header(h) == want]
    return hits[0] if len(hits) == 1 else None


def sort_key(row: list[str], cols: dict[str, int | None]) -> tuple:
    def cell(field: str) -> str:
        i = cols.get(field)
        return (row[i] if i is not None and i < len(row) else "").strip()

    name = cell("name")
    if not name:
        return (9, 0, 0, 0, "")
    status = cell("status").lower()
    s_rank = STATUS_RANK.get(status, 2 if status.startswith(("archiv", "archiev")) else 1)
    levels = [LEVEL_RANK[t.strip().upper()] for t in cell("level").split(",")
              if t.strip().upper() in LEVEL_RANK]
    approach = cell("approach").lower()
    if not approach:                                  # older rows: take it from the name
        tokens = [t for t in name.split("/") if t]
        if tokens and tokens[0] == "li":
            tokens = tokens[1:]
        approach = tokens[0].lower() if tokens else ""
    return (s_rank, min(levels) if levels else 4, APPROACH_RANK.get(approach, 4),
            CHANNEL_RANK.get(cell("channel").lower(), 2), name)


def plan_moves(order_now: list[int], order_wanted: list[int]) -> list[tuple[int, int]]:
    """(from, to) 0-based positions among the data rows, applied in sequence,
    each move seeing the result of the previous one. Every move is upward:
    positions above `to` are already final."""
    current = list(order_now)
    moves = []
    for i, rid in enumerate(order_wanted):
        cur = current.index(rid)
        if cur != i:
            moves.append((cur, i))
            current.insert(i, current.pop(cur))
    assert current == order_wanted
    return moves


def plan(grid: list[list[str]]) -> tuple[list[int], list[tuple[int, int]], list[str]]:
    header = grid[0] if grid else []
    cols = {"name": _col(header, "name"), "status": _col(header, "Status"),
            "level": _col(header, "target_level"), "approach": _col(header, "Approach"),
            "channel": _col(header, "channel")}
    missing = [f for f in ("name", "status", "level") if cols[f] is None]
    if missing:
        raise SystemExit(f"sort_tab: header row lacks (or repeats) {missing}; nothing moved")
    rows = grid[1:]
    wanted = sorted(range(len(rows)), key=lambda r: (sort_key(rows[r], cols), r))
    names = [(rows[r][cols["name"]] if cols["name"] < len(rows[r]) else "") for r in wanted]
    return wanted, plan_moves(list(range(len(rows))), wanted), names


def requests_for(sheet_tab_id: int, moves: list[tuple[int, int]]) -> list[dict]:
    # +1: data row k sits at sheet index k+1 (row 0 is the header).
    return [{"moveDimension": {
        "source": {"sheetId": sheet_tab_id, "dimension": "ROWS",
                   "startIndex": src + 1, "endIndex": src + 2},
        "destinationIndex": dst + 1}} for src, dst in moves]


def _selftest() -> None:
    header = ["name", "Status", "Approach", "target_level", "channel"]
    grid = [header,
            ["content/L1/x", "Planning", "content", "L1", "Email"],
            ["old/a", "Archieved", "sales", "L4", "Email"],
            ["sales/L3/x", "Planning", "sales", "L3", "Email"],
            ["", "Archieved"],
            ["podcast/L4/x", "Planning", "podcast", "L4", "Email"],
            ["sales/L4/x", "Live", "sales", "L4", "Email"],
            ["li/podcast/L4/n", "Archieved", "", "L3,L4", "LinkedIn"],
            ["sales/L4/y", "Planning", "sales", "L4", "Email"]]
    _, moves, names = plan(grid)
    expect = ["sales/L4/x", "sales/L4/y", "podcast/L4/x", "sales/L3/x", "content/L1/x",
              "old/a", "li/podcast/L4/n", ""]
    assert names == expect, names
    rows = grid[1:]
    sim = list(range(len(rows)))
    for src, dst in moves:
        sim.insert(dst, sim.pop(src))
    assert [rows[r][0] if rows[r] else "" for r in sim] == expect
    # reordered columns sort the same
    perm = [4, 2, 0, 3, 1]
    grid2 = [[r[i] if i < len(r) else "" for i in perm] for r in grid]
    assert plan(grid2)[2] == expect
    assert plan([header] + [grid[i] for i in (6, 8, 5, 3, 1, 2, 7, 4)])[1] == []  # already sorted: no moves
    print("sort_tab selftest passed (4 checks)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--apply", action="store_true", help="move the rows (default: dry run)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return _selftest()

    grid = read_tab()                       # fresh read, right before any move
    _, moves, names = plan(grid)
    for n in names:
        print(n or "(blank row)")
    print(f"{len(moves)} row moves needed" + ("" if args.apply else " (dry run; --apply to move)"))
    report = {"tool": "sort_tab", "applied": bool(args.apply and moves),
              "at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "moves": len(moves), "order": names}
    if args.apply and moves:
        tab_id = int(subprocess.run([GSHEETS, "sheet-id", SHEET_ID, TAB], check=True,
                                    capture_output=True, text=True).stdout.strip())
        out = subprocess.run([GSHEETS, "batch", SHEET_ID], input=json.dumps(requests_for(tab_id, moves)),
                             check=True, capture_output=True, text=True).stdout.strip()
        print(out)
        after = plan(read_tab())
        report["after_moves_needed"] = len(after[1])
        print("verify: " + ("in order" if not after[1] else f"{len(after[1])} moves still needed"))
    os.makedirs(RUNS, exist_ok=True)
    path = os.path.join(RUNS, f"{datetime.now():%Y-%m-%d-%H%M%S}-sort-tab"
                              + ("-apply" if report["applied"] else "-dry") + ".json")
    with open(path, "w") as f:
        json.dump(report, f, indent=1)
    print("report:", os.path.relpath(path))


if __name__ == "__main__":
    main()
