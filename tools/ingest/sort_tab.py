"""
sort_tab.py — put the Campaigns tab in Luka's reading order (2026-10-04).

Order, top to bottom:
  1. Status group: Live, then Planning, then Archived; blank-name rows last.
  2. Level, highest first: L4, L3, L2, L1 (a cell like "L3,L4" sorts by its highest level).
  3. Approach: sales, podcast, mentorship, content, anything else after.
  4. Channel (Email before LinkedIn), then name, so the order is stable.
     A row named in another row's `Fallback` cell (same status, level and
     approach) sits right after that row, so a chain reads head first
     (2026-10-05, research-driven allocation).

Google Sheets cannot keep a custom order on its own, so this re-applies it on
demand: run it after any tool or human adds rows. Rows are MOVED whole
(`moveDimension`), so formatting travels with its row. Then the horizontal
lines inside the data are cleared and one line is drawn under the last row of
each level (and so of each status group): the separators always match the
order, never wherever a row used to be. Columns
are found by header text, like every other reader of this tab. Moving rows is
safe for the tools: every write-back finds its row by name right before it
writes (2026-10-04).

    python3 -m tools.ingest.sort_tab            # dry run: print the new order
    python3 -m tools.ingest.sort_tab --apply    # move the rows, redraw the level lines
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


def _chain_keys(rows: list[list[str]], cols: dict, fb_col: int | None) -> list[tuple]:
    """(chain head's name, depth, name) per row. A row is a link of its
    predecessor's chain only when the predecessor names it in `Fallback`
    AND both share status, level and approach; a fallback into another
    approach (sales -> content) leaves the target in its own group."""
    def cell(row: list[str], i: int | None) -> str:
        return (row[i] if i is not None and i < len(row) else "").strip()
    names = [cell(r, cols["name"]) for r in rows]
    group = {n: sort_key(r, cols)[:4] for n, r in zip(names, rows) if n}
    pred: dict[str, str] = {}
    for n, r in zip(names, rows):
        target = cell(r, fb_col)
        if n and target in group and group[target] == group[n] and target not in pred:
            pred[target] = n
    out = []
    for n in names:
        head, depth, seen = n, 0, {n}
        while head in pred and pred[head] not in seen:
            head = pred[head]
            seen.add(head)
            depth += 1
        out.append((head, depth, n))
    return out


def plan(grid: list[list[str]]) -> tuple[list[int], list[tuple[int, int]], list[str]]:
    header = grid[0] if grid else []
    cols = {"name": _col(header, "name"), "status": _col(header, "Status"),
            "level": _col(header, "target_level"), "approach": _col(header, "Approach"),
            "channel": _col(header, "channel")}
    missing = [f for f in ("name", "status", "level") if cols[f] is None]
    if missing:
        raise SystemExit(f"sort_tab: header row lacks (or repeats) {missing}; nothing moved")
    rows = grid[1:]
    chain = _chain_keys(rows, cols, _col(header, "Fallback"))
    wanted = sorted(range(len(rows)),
                    key=lambda r: (sort_key(rows[r], cols)[:4] + chain[r], r))
    names = [(rows[r][cols["name"]] if cols["name"] < len(rows[r]) else "") for r in wanted]
    return wanted, plan_moves(list(range(len(rows))), wanted), names


def group_ends(grid: list[list[str]]) -> list[int]:
    """0-based data-row positions that close a (status, level) group in the
    grid AS IT STANDS (call it on the sorted grid). Blank rows close nothing."""
    header = grid[0] if grid else []
    cols = {"name": _col(header, "name"), "status": _col(header, "Status"),
            "level": _col(header, "target_level"), "approach": _col(header, "Approach"),
            "channel": _col(header, "channel")}
    keys = [sort_key(r, cols)[:2] for r in grid[1:]]
    return [k for k, key in enumerate(keys)
            if key[0] != 9 and (k + 1 == len(keys) or keys[k + 1] != key)]


def border_requests(sheet_tab_id: int, ends: list[int], n_rows: int, n_cols: int) -> list[dict]:
    """Clear every horizontal line inside the data rows (the header's own
    bottom line is untouched), then a solid line under each group end."""
    line = {"style": "SOLID", "color": {"red": 0, "green": 0, "blue": 0}}
    none = {"style": "NONE"}
    reqs = [{"updateBorders": {"range": {"sheetId": sheet_tab_id, "startRowIndex": 1,
                                         "endRowIndex": n_rows + 1, "startColumnIndex": 0,
                                         "endColumnIndex": n_cols},
                               "innerHorizontal": none, "bottom": none}}]
    reqs += [{"updateBorders": {"range": {"sheetId": sheet_tab_id, "startRowIndex": k + 1,
                                          "endRowIndex": k + 2, "startColumnIndex": 0,
                                          "endColumnIndex": n_cols},
                                "bottom": line}} for k in ends]
    return reqs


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
    sorted_grid = [header] + [grid[i] for i in (6, 8, 5, 3, 1, 2, 7, 4)]
    assert plan(sorted_grid)[1] == []  # already sorted: no moves
    # lines: Live L4 | Planning L4 | Planning L3 | Planning L1 | Archived L4 (old/a + li row)
    assert group_ends(sorted_grid) == [0, 2, 3, 4, 6], group_ends(sorted_grid)
    reqs = border_requests(7, group_ends(sorted_grid), 8, 5)
    assert reqs[0]["updateBorders"]["innerHorizontal"]["style"] == "NONE" and len(reqs) == 6
    # a chain reads head first; a fallback into another approach stays put
    hdr = ["name", "Status", "Approach", "target_level", "channel", "Fallback"]
    chain = [hdr,
             ["content/L4/advice", "Planning", "content", "L4", "Email", ""],
             ["sales/L4/listing-named", "Planning", "sales", "L4", "Email", "content/L4/advice"],
             ["sales/L4/slow-listing", "Planning", "sales", "L4", "Email",
              "sales/L4/listing-named"]]
    assert plan(chain)[2] == ["sales/L4/slow-listing", "sales/L4/listing-named",
                              "content/L4/advice"], plan(chain)[2]
    print("sort_tab selftest passed (7 checks)")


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
    if args.apply:
        tab_id = int(subprocess.run([GSHEETS, "sheet-id", SHEET_ID, TAB], check=True,
                                    capture_output=True, text=True).stdout.strip())

        def batch(reqs: list[dict]) -> str:
            return subprocess.run([GSHEETS, "batch", SHEET_ID], input=json.dumps(reqs),
                                  check=True, capture_output=True, text=True).stdout.strip()

        if moves:
            print(batch(requests_for(tab_id, moves)))
        grid = read_tab()                   # the sorted tab, re-read before drawing lines
        after = plan(grid)
        ends = group_ends(grid)
        print(batch(border_requests(tab_id, ends, len(grid) - 1, len(grid[0]))))
        report.update(applied=True, after_moves_needed=len(after[1]), lines_under_rows=[k + 2 for k in ends])
        print("verify: " + ("in order" if not after[1] else f"{len(after[1])} moves still needed")
              + f"; lines under sheet rows {[k + 2 for k in ends]}")
    os.makedirs(RUNS, exist_ok=True)
    path = os.path.join(RUNS, f"{datetime.now():%Y-%m-%d-%H%M%S}-sort-tab"
                              + ("-apply" if report["applied"] else "-dry") + ".json")
    with open(path, "w") as f:
        json.dump(report, f, indent=1)
    print("report:", os.path.relpath(path))


if __name__ == "__main__":
    main()
