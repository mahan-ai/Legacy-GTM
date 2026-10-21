"""
The ICP gate — who is allowed into the Campaign queue.

One deterministic rule over facts already on the records, read from
`icp.json`. Everything is still ingested and written to Attio (more data is
better, and the ICP will change); the gate only decides queue entry. Change
the config, re-run the sweep, and the queue rebuilds — no re-ingest, no AI.

AI writes the facts (niche from the website classifier, target_level from the
title taxonomy); the gate just reads them. A missing fact is flagged, never
guessed.

    python3 -m tools.ingest.qualify sweep            # re-check the queue, dry
    python3 -m tools.ingest.qualify sweep --apply    # remove failing entries
"""
from __future__ import annotations

import json
import os

from .attio import Attio
from .size_rule import size_band

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icp.json")


def load_icp() -> dict:
    with open(_CONFIG_PATH) as f:
        return json.load(f)


def qualify_coded(company: dict | None, person: dict | None,
                   icp: dict | None = None, row=None
                   ) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(fail_codes, flag_codes) for one person+company pair, each a
    `(ledger code, text)` pair.

    Empty fail_codes = the pair passes the gate. Flags ride along in the
    report but do not block. Facts are read from the Attio records; `row` is
    the dry-run fallback for a person not yet written (same trick as
    segment.key_and_facts). The codes are the ledger's closed vocabulary
    (`reasons.py`); `qualify()` below strips them for callers that only ever
    wanted the text.
    """
    icp = icp or load_icp()
    fails: list[tuple[str, str]] = []
    flags: list[tuple[str, str]] = []

    # ---- company ----
    if company is None:
        # Brand-new company this run: no facts yet (niche is stamped after
        # import). Pass flagged — the sweep catches it once facts exist.
        flags.append(("gate:new_company", "icp: new company, facts pending"))
    else:
        niches = Attio.options(company, "niche")
        if niches and icp["niche"] not in niches:
            fails.append(("gate:niche", "icp: niche not " + icp["niche"]))
        elif not niches:
            flags.append(("gate:niche_unknown", "icp: niche unknown"))

        # The one size rule (`size_rule.size_band`, Luka 2026-10-21, Rule
        # 10), the same the planner's pick uses: In ICP is in size below
        # 251-1K (1-10 or blank fill the small side); an unverified account
        # needs a `size_bands` range. A blank range nobody verified still
        # passes flagged (`size_blank`): a missing fact flags, never fails.
        size = Attio.value(company, "employee_range")
        band = size_band(company, icp.get("size_bands"))   # absent: icp.json's
        if size and band is None:
            fails.append(("gate:size", f"icp: size {size} out of band"))
        elif band is None and icp.get("size_blank") == "pass_flagged":
            flags.append(("gate:size_unknown", "icp: size unknown"))

    # ---- person ----
    if icp.get("require_target_level"):
        level = (Attio.value(person, "target_level") if person else None) \
            or (getattr(row, "target_level", None) if row is not None else None)
        if not level:
            flags.append(("gate:target_level_unknown", "icp: target level unknown"))

    return fails, flags


def qualify(company: dict | None, person: dict | None,
            icp: dict | None = None, row=None) -> tuple[list[str], list[str]]:
    """(fail_reasons, flags) for one person+company pair — the text-only
    contract `screen.py`, `preflight.py` and `test_icp_gate` were built on.
    `qualify_coded` above is where the rule actually lives."""
    fails, flags = qualify_coded(company, person, icp, row)
    return [text for _, text in fails], [text for _, text in flags]


# ─────────────────────────────────────────────────────────────────── sweep

def sweep(attio: Attio, apply: bool, say=print) -> dict:
    """Re-check every Campaign queue entry against the current icp.json.

    Failing entries are removed from the queue (records untouched). This is
    the "ICP changed" lever: edit the config, run the sweep, queue rebuilds.
    """
    from .queue import LIST_SLUG

    icp = load_icp()
    lists = attio._request("GET", "/lists")["data"]
    list_id = next((l["id"]["list_id"] for l in lists
                    if l.get("api_slug") == LIST_SLUG), None)
    if not list_id:
        raise SystemExit("campaign queue list not found")

    entries, offset = [], 0
    while True:
        page = attio._request("POST", f"/lists/{list_id}/entries/query",
                              {"limit": 500, "offset": offset})["data"]
        entries.extend(page)
        if len(page) < 500:
            break
        offset += len(page)
    say(f"queue has {len(entries)} entries")

    entry_by_person = {e["parent_record_id"]: e["id"]["entry_id"]
                       for e in entries if e.get("parent_record_id")}
    say("indexing people")
    people = {Attio.record_id(p): p for p in attio.query("people")
              if Attio.record_id(p) in entry_by_person}
    company_ids = {((p.get("values") or {}).get("company") or [{}])[0].get("target_record_id")
                   for p in people.values()}
    say("indexing companies")
    companies = {Attio.record_id(c): c for c in attio.query("companies")
                 if Attio.record_id(c) in company_ids}

    report = {"checked": 0, "pass": 0, "fail": 0, "removed": 0,
              "fail_reasons": {}, "flags": {}}
    for pid, entry_id in entry_by_person.items():
        person = people.get(pid)
        if person is None:
            continue
        ref = (person.get("values") or {}).get("company") or []
        company = companies.get(ref[0].get("target_record_id")) if ref else None
        fails, flags = qualify(company, person, icp)
        report["checked"] += 1
        for f in flags:
            report["flags"][f] = report["flags"].get(f, 0) + 1
        if fails:
            report["fail"] += 1
            for f in fails:
                report["fail_reasons"][f] = report["fail_reasons"].get(f, 0) + 1
            if apply:
                attio._request("DELETE", f"/lists/{list_id}/entries/{entry_id}")
                report["removed"] += 1
        else:
            report["pass"] += 1
    return report


if __name__ == "__main__":
    import argparse
    import sys as _sys

    ap = argparse.ArgumentParser(prog="qualify")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sw = sub.add_parser("sweep", help="re-check the Campaign queue against icp.json")
    sw.add_argument("--apply", action="store_true",
                    help="actually remove failing entries (default: report only)")
    args = ap.parse_args()
    if args.cmd == "sweep":
        out = sweep(Attio(dry_run=not args.apply), apply=args.apply)
        json.dump(out, _sys.stdout, indent=1)
        print()
