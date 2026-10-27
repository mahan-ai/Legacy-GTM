"""Tables for the batch report, built from one email1 run: the hook x magnet
pair table, the per-person table, and the "Email 1 rules" check (how many of
the batch's hook lines still trip a check_email1 finding or flag).

WHY (batch-report-tables, 2026-10-06): both batch systems' finish/report
steps need the same three tables from the same run, so a Claude Code batch
and a Cursor round read the same thing. One module, imported by
batch-cursor's round_report.py (check 7) and run by v5's finish agent as a
CLI. `rule_hits` calls `tools.research.email1.check_email1` itself (no
copied regexes, A80-style): a hand edit after verify, or a drift between
the writer/verifier's own check and this report, still shows up here.

`tools.research.email1` is W3's module, built in parallel with this one; it
is imported lazily (inside `rule_hits`, never at module load) so this file
and its test run before email1.py exists, and `test_email1_tables.py` fakes
it instead of importing the real thing.

CLI:
    PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py <batch> [--runs-dir DIR]

Prints the Config line, the hook x magnet table, the per-person table and
the Email 1 rules line, in that order. Exit 1, printing "no email1 run for
<batch>", when no run directory matches.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

RUNS_DIR = os.path.join(REPO, 'tools', 'research', 'runs')


def _check_email1():
    """Lazy import of W3's module, built in parallel with this one."""
    from tools.research.email1 import check_email1
    return check_email1


def load_rows(batch: str, *, runs_dir: str | None = None) -> tuple[str | None, dict]:
    """The newest email1 run directory for this batch (tools/research/runs/
    <run_id>, run_id ending `-<batch>-email1`) and its state.json's
    `people` dict. (None, {}) when no run directory matches or none of
    them has a readable, dict-shaped `people`.

    Directory names are date-prefixed (`<T>-<batch>-email1`), so a plain
    sort of the matching names puts the newest run last; that one is the
    one this report reads, matching `report.newest`'s "newest wins" rule
    elsewhere in this directory."""
    d = runs_dir or RUNS_DIR
    try:
        names = os.listdir(d)
    except OSError:
        return None, {}
    suffix = f'-{batch}-email1'
    candidates = sorted(n for n in names if n.endswith(suffix)
                        and os.path.isdir(os.path.join(d, n)))
    for run_id in reversed(candidates):
        path = os.path.join(d, run_id, 'state.json')
        try:
            with open(path, encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        people = doc.get('people')
        if isinstance(people, dict):
            return run_id, people
    return None, {}


def _config_version(people: dict) -> str | None:
    for row in people.values():
        if isinstance(row, dict) and row.get('config_version'):
            return row['config_version']
    return None


def pair_table(people: dict) -> str:
    """Markdown table 'Hook x magnet | People', one row per (hook_id,
    magnet_id) pair found in `people`, sorted by hook id then magnet id
    (both compared as strings, so H10 sorts after H9 the way the sheet's
    ids read)."""
    counts: dict[tuple[str, str], int] = {}
    for row in people.values():
        if not isinstance(row, dict):
            continue
        key = (str(row.get('hook_id') or '?'), str(row.get('magnet_id') or '?'))
        counts[key] = counts.get(key, 0) + 1
    lines = ['| Hook x magnet | People |', '|---|---|']
    if not counts:
        lines.append('| (none) | 0 |')
    for (h, m), n in sorted(counts.items()):
        lines.append(f'| {h}x{m} | {n} |')
    return '\n'.join(lines)


def person_table(people: dict) -> str:
    """Markdown table 'Record | Campaign | Pair | Subject', one row per
    person, sorted by record id."""
    lines = ['| Record | Campaign | Pair | Subject |', '|---|---|---|---|']
    for rid, row in sorted(people.items()):
        if not isinstance(row, dict):
            continue
        lines.append(f"| {rid} | {row.get('campaign_name') or ''} | {row.get('pair_label') or ''} "
                     f"| {row.get('subject_1') or ''} |")
    return '\n'.join(lines)


def _hook_line_of(row: dict) -> str:
    """The bare hook line check_email1 wants, pulled back out of the
    rendered `email_1` using `frame` (EMAIL_1_FRAME with the magnet line
    filled and `{{hook}}` kept, spec CONTEXT.md 3.8): the text between the
    same prefix and suffix the frame has around `{{hook}}`. Falls back to
    the whole email_1 when the two don't line up (a row missing `frame`,
    or one whose email_1 was hand-edited after verify), so a report bug
    never crashes on a person it can't fully reconstruct."""
    frame = row.get('frame') or ''
    email_1 = row.get('email_1') or ''
    if '{{hook}}' not in frame:
        return email_1
    pre, _, post = frame.partition('{{hook}}')
    if email_1.startswith(pre) and email_1.endswith(post) and len(email_1) >= len(pre) + len(post):
        return email_1[len(pre):len(email_1) - len(post)]
    return email_1


def rule_hits(people: dict) -> dict:
    """check_email1 findings/flags across every person's current hook line
    (re-derived from `frame`/`email_1`, never a copied regex, A80):
    {'people': N, 'findings': {code: n}, 'flags': {code: n}}. A person with
    no `stop` is checked; a held/stopped person (no email_1 was ever sent)
    is skipped and counted in 'stopped'."""
    check_email1 = _check_email1()
    findings: dict[str, int] = {}
    flags: dict[str, int] = {}
    n = stopped = 0
    for row in people.values():
        if not isinstance(row, dict):
            continue
        if row.get('stop'):
            stopped += 1
            continue
        n += 1
        hook_line = _hook_line_of(row)
        _line, fnds, flgs = check_email1(hook_line, row)
        for code, _detail in fnds:
            findings[code] = findings.get(code, 0) + 1
        for code, _detail in flgs:
            flags[code] = flags.get(code, 0) + 1
    return {'people': n, 'stopped': stopped, 'findings': findings, 'flags': flags}


def _counts_str(d: dict) -> str:
    return ', '.join(f'{k} {v}' for k, v in sorted(d.items())) or 'none'


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog='python3 context/process/workflows/batch/email1_tables.py')
    p.add_argument('batch')
    p.add_argument('--runs-dir', default=None)
    args = p.parse_args(argv)
    run_id, people = load_rows(args.batch, runs_dir=args.runs_dir)
    if not people:
        print(f'no email1 run for {args.batch}')
        return 1
    version = _config_version(people)
    print(f"Config: outreach copy {version or '(unknown)'}")
    print()
    print(pair_table(people))
    print()
    print(person_table(people))
    print()
    hits = rule_hits(people)
    print(f"Email 1 rules: {hits['people']} people checked, {hits['stopped']} stopped; "
          f"findings {_counts_str(hits['findings'])}; flags {_counts_str(hits['flags'])}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
