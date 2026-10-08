"""
Fails, loudly and in BOTH directions, the moment `convex/reasons.ts` drifts
from `tools/linkedin/reasons.py` (the source of truth, per `tools/CLAUDE.md`
and PRD §3.8). Runnable as `python3 -m tools.linkedin.test_reasons`, Python
3.14 standard library only — no pytest, matching this tool's convention of
a plain script with asserts (see `tools/finder`'s equivalent).

The TypeScript file is parsed with a regex, not a TypeScript compiler:
`export const NAME = [ ... ] as const;` blocks are read with DOTALL, then
every `"quoted string"` inside a block is taken as one code. That is
deliberately dumb — this test exists to catch the day someone edits one
file and not the other, not to type-check TypeScript.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from tools.linkedin import reasons as py

TS_PATH = Path(__file__).parent / "convex" / "reasons.ts"

CODE_RE = re.compile(r"^[a-z_]+:[a-z0-9_]+$")

# name -> the Python list it must match exactly, as a set, in both
# directions. Every name here must appear in convex/reasons.ts as
# `export const NAME = [...] as const;`.
CHECKED_LISTS: dict[str, tuple[str, ...]] = {
    "LINKEDIN_STAGES": py.LINKEDIN_STAGES,
    "SELECT_STOPS": py.SELECT_STOPS,
    "GOVERN_STOPS": py.GOVERN_STOPS,
    "SEND_STOPS": py.SEND_STOPS,
    "RECORD_STOPS": py.RECORD_STOPS,
    "EVENTS_STOPS": py.EVENTS_STOPS,
    "SEQUENCE_STOPS": py.SEQUENCE_STOPS,
    "SEAT_STOPS": py.SEAT_STOPS,
    "GOVERN_FLAGS": py.GOVERN_FLAGS,
    "GOVERN_DEFERS_WITHOUT_TIME": py.GOVERN_DEFERS_WITHOUT_TIME,
}

# stage -> the *_STOPS tuple that must back it, and the TypeScript
# identifier that `export const REASONS = { <stage>: <IDENT> }` must
# reference for that stage.
STAGE_STOPS: dict[str, tuple[str, ...]] = {
    "select": py.SELECT_STOPS,
    "govern": py.GOVERN_STOPS,
    "send": py.SEND_STOPS,
    "record": py.RECORD_STOPS,
    "events": py.EVENTS_STOPS,
    "sequence": py.SEQUENCE_STOPS,
    "seat": py.SEAT_STOPS,
}
STAGE_CONST_NAME: dict[str, str] = {
    "select": "SELECT_STOPS",
    "govern": "GOVERN_STOPS",
    "send": "SEND_STOPS",
    "record": "RECORD_STOPS",
    "events": "EVENTS_STOPS",
    "sequence": "SEQUENCE_STOPS",
    "seat": "SEAT_STOPS",
}


def parse_ts_arrays(text: str) -> dict[str, list[str]]:
    """Every `export const NAME = [ ... ] as const;` block, as a code list."""
    blocks = re.findall(r"export const (\w+) = \[(.*?)\] as const;", text, re.DOTALL)
    return {name: re.findall(r'"([^"]+)"', body) for name, body in blocks}


def parse_ts_object(text: str, name: str) -> dict[str, str] | None:
    """`export const NAME = { key: IDENT, ... } as const;` as key -> IDENT."""
    match = re.search(
        r"export const " + re.escape(name) + r" = \{(.*?)\} as const;", text, re.DOTALL
    )
    if match is None:
        return None
    return dict(re.findall(r"(\w+)\s*:\s*(\w+)\s*,", match.group(1) + ","))


def main() -> int:
    if not TS_PATH.exists():
        print(f"FAIL: {TS_PATH} does not exist", file=sys.stderr)
        return 1

    text = TS_PATH.read_text()
    ts_lists = parse_ts_arrays(text)
    failures: list[str] = []

    # 1. Every checked list matches exactly, in both directions.
    for name, py_values in CHECKED_LISTS.items():
        if name not in ts_lists:
            failures.append(f"{name}: missing entirely from {TS_PATH.name}")
            continue
        py_set, ts_set = set(py_values), set(ts_lists[name])
        for code in sorted(py_set - ts_set):
            failures.append(f"{name}: '{code}' is in reasons.py but missing from reasons.ts")
        for code in sorted(ts_set - py_set):
            failures.append(f"{name}: '{code}' is in reasons.ts but missing from reasons.py")

    # 2. Every stage in LINKEDIN_STAGES has a key in both REASONS maps: the
    # Python REASONS dict, and the TypeScript REASONS object (checked by
    # name and by which *_STOPS constant it points at).
    py_stages = set(py.LINKEDIN_STAGES)
    if set(py.REASONS) != py_stages:
        failures.append(
            f"reasons.py REASONS keys {sorted(py.REASONS)} != LINKEDIN_STAGES {sorted(py_stages)}"
        )
    ts_reasons_obj = parse_ts_object(text, "REASONS")
    if ts_reasons_obj is None:
        failures.append("reasons.ts: no 'export const REASONS = { ... } as const;' block found")
    else:
        for stage in py.LINKEDIN_STAGES:
            if stage not in ts_reasons_obj:
                failures.append(f"reasons.ts REASONS: no key for stage '{stage}'")
            elif ts_reasons_obj[stage] != STAGE_CONST_NAME[stage]:
                failures.append(
                    f"reasons.ts REASONS.{stage} points at '{ts_reasons_obj[stage]}', "
                    f"expected '{STAGE_CONST_NAME[stage]}'"
                )
        for stage in ts_reasons_obj:
            if stage not in py_stages:
                failures.append(f"reasons.ts REASONS has key '{stage}' not in LINKEDIN_STAGES")

    # 3. Every code is globally unique across stages.
    seen: dict[str, str] = {}
    for stage, codes in py.REASONS.items():
        for code in codes:
            if code in seen and seen[code] != stage:
                failures.append(
                    f"code '{code}' appears in both stage '{seen[code]}' and '{stage}' "
                    "— codes must be globally unique across stages"
                )
            seen[code] = stage

    # 4. Every code matches the closed shape `concept:detail`.
    for stage, codes in py.REASONS.items():
        for code in codes:
            if not CODE_RE.match(code):
                failures.append(f"code '{code}' (stage {stage}) does not match ^[a-z_]+:[a-z0-9_]+$")
    for flag in py.GOVERN_FLAGS:
        if not CODE_RE.match(flag):
            failures.append(f"flag '{flag}' does not match ^[a-z_]+:[a-z0-9_]+$")

    # 5. GOVERN_DEFERS_WITHOUT_TIME (invariant I4) is a subset of GOVERN_STOPS.
    not_subset = set(py.GOVERN_DEFERS_WITHOUT_TIME) - set(py.GOVERN_STOPS)
    if not_subset:
        failures.append(
            f"GOVERN_DEFERS_WITHOUT_TIME has codes not in GOVERN_STOPS: {sorted(not_subset)}"
        )

    # 6. The PRD states both counts (§3.8); assert them so an added code
    # without a PRD update breaks this test.
    if len(py.GOVERN_STOPS) != 23:
        failures.append(f"govern stop count is {len(py.GOVERN_STOPS)}, PRD §3.8 states 23")
    # 25 since WPU15d added `sequence:attribution_hold`, 26 since the
    # 2026-10-08 note gate (`sequence:note_needs_premium`); PRD §3.8 still
    # reads "twenty-four" until the PRD owner applies the same edits.
    if len(py.SEQUENCE_STOPS) != 26:
        failures.append(
            f"sequence stop count is {len(py.SEQUENCE_STOPS)}, expected 26 (PRD §3.8's 24 + WPU15d + the note gate)")
    # WPU17's seat stage: 19 codes (5 verification, 2 create, 4 connect,
    # 5 removal, 3 rebind), plus `seat:not_on_roster` (2026-10-08, the
    # daily-driver roster check) = 20. Not in PRD §3.8 yet; pinned here so
    # a code added without this line changing is noticed.
    if len(py.SEAT_STOPS) != 20:
        failures.append(f"seat stop count is {len(py.SEAT_STOPS)}, expected 20 (WPU17 + the 2026-10-08 roster)")
    # Every seat-stage code carries the `seat:` concept, so it can never be
    # mistaken for a stage-crossing code.
    for code in py.SEAT_STOPS:
        if not code.startswith("seat:"):
            failures.append(f"seat stage code '{code}' does not start with 'seat:'")

    if failures:
        print(f"FAIL: {len(failures)} mismatch(es) between reasons.py and reasons.ts", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    counts = ", ".join(f"{stage}={len(STAGE_STOPS[stage])}" for stage in py.LINKEDIN_STAGES)
    print(f"PASS: reasons.py <-> reasons.ts mirror OK ({counts}, govern_flags={len(py.GOVERN_FLAGS)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
