#!/usr/bin/env python3
"""EXPERIMENTAL: a read-only stand-in for ~/bin/gsheets on a Cursor cloud VM,
which has no crm@ Google login. It serves the ranges a sheet snapshot holds
(batch.py snapshot-sheet, taken where the real helper works) and refuses every
write, so a batch that stops at Attio review never touches the planner sheet.

    GSHEETS_BIN=context/process/workflows/batch-cursor/gsheets_replay.py
    GSHEETS_SNAPSHOT=tools/planner/runs/<date>-<label>-sheet-snapshot.json

`get <sheet_id> <range>` prints the rows as JSON, exactly as the real helper.
"""
import json
import os
import sys


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[0] != 'get':
        print(f'gsheets_replay: read-only snapshot, refusing "{argv[0] if argv else ""}"', file=sys.stderr)
        return 1
    path = os.environ.get('GSHEETS_SNAPSHOT')
    if not path or not os.path.exists(path):
        print('gsheets_replay: GSHEETS_SNAPSHOT is not set or missing', file=sys.stderr)
        return 1
    snap = json.load(open(path))
    sheet_id, a1 = argv[1], argv[2]
    if snap.get('sheet_id') and sheet_id != snap['sheet_id']:
        print(f'gsheets_replay: snapshot is of sheet {snap["sheet_id"]}, not {sheet_id}', file=sys.stderr)
        return 1
    if a1 not in snap.get('ranges', {}):
        print(f'gsheets_replay: range {a1} is not in the snapshot (has: {", ".join(snap.get("ranges", {}))})',
              file=sys.stderr)
        return 1
    print(json.dumps(snap['ranges'][a1]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
