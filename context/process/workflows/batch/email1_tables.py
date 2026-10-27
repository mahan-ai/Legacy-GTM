"""Tables for the batch report, built from one email1 run: the hook x magnet
pair table (by level), the per-person table, and the "Email 1 rules" check
(how many of the batch's verified hook lines still trip a finding or flag).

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
    PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py --batch <B> [--runs-dir DIR]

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
LEVELS = ('L4', 'L3', 'L2', 'L1')

# tools.ingest.outreach_copy is the stable base config module (stdlib only,
# already built, never W3's parallel-built tools.research.email1): safe to
# import at module load, and binding it here means a later test that shadows
# sys.modules['tools'] (install_fake_email1, the lazy-import test) can never
# break _subject_exact's own import underneath it.
from tools.ingest import outreach_copy as oc


def _check_email1():
    """Lazy import of W3's module, built in parallel with this one."""
    from tools.research.email1 import check_email1
    return check_email1


def load_rows(root: str, batch: str) -> tuple[str | None, dict]:
    """The newest email1 run directory for this batch under `root`
    (tools/research/runs, or a round's own root; run_id ending
    `-<batch>-email1`) and its state.json's `people` dict. (None, {}) when
    no run directory matches or none of them has a readable, dict-shaped
    `people`.

    Directory names are date-prefixed (`<T>-<batch>-email1`), so a plain
    sort of the matching names puts the newest run last; that one is the
    one this report reads, matching `report.newest`'s "newest wins" rule
    elsewhere in this directory."""
    try:
        names = os.listdir(root)
    except OSError:
        return None, {}
    suffix = f'-{batch}-email1'
    candidates = sorted(n for n in names if n.endswith(suffix)
                        and os.path.isdir(os.path.join(root, n)))
    for run_id in reversed(candidates):
        path = os.path.join(root, run_id, 'state.json')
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


def _config_line(people: dict) -> str:
    """'Config: outreach copy <version>', or, when more than one distinct
    `config_version` appears across the run's people (a config change mid
    batch, or two runs' rows merged by hand), '!!!' plus the mixed counts
    so Luka catches it before approving anything."""
    versions: dict[str, int] = {}
    for row in people.values():
        if isinstance(row, dict) and row.get('config_version'):
            v = row['config_version']
            versions[v] = versions.get(v, 0) + 1
    if not versions:
        return 'Config: outreach copy (unknown)'
    if len(versions) == 1:
        return f'Config: outreach copy {next(iter(versions))}'
    mixed = ', '.join(f'{v} {n}' for v, n in sorted(versions.items()))
    return f'Config: outreach copy !!! mixed versions: {mixed}'


def pair_table(people: dict) -> str:
    """Markdown table 'Hook | Magnet | L4 | L3 | L2 | L1 | Total', one row
    per (hook_id, magnet_id) pair found among VERIFIED people only (status
    == 'verified': a held or not-yet-verified row never reaches review),
    sorted by hook id then magnet id (both compared as strings, so H10
    sorts after H9 the way the sheet's ids read). Ends with a "Held before
    review: n (reasons)" line counting every other person, by their stop
    reason (or status, when there is no stop)."""
    counts: dict[tuple[str, str], dict[str, int]] = {}
    held = 0
    held_reasons: dict[str, int] = {}
    for row in people.values():
        if not isinstance(row, dict):
            continue
        if row.get('status') != 'verified':
            held += 1
            stop = row.get('stop')
            reason = stop.get('reason') if isinstance(stop, dict) and stop.get('reason') else None
            reason = reason or row.get('status') or 'unknown'
            held_reasons[reason] = held_reasons.get(reason, 0) + 1
            continue
        key = (str(row.get('hook_id') or '?'), str(row.get('magnet_id') or '?'))
        c = counts.setdefault(key, {lv: 0 for lv in LEVELS})
        level = row.get('level')
        if level in LEVELS:
            c[level] += 1
    lines = ['| Hook | Magnet | L4 | L3 | L2 | L1 | Total |', '|---|---|---|---|---|---|---|']
    if not counts:
        lines.append('| (none) | (none) | 0 | 0 | 0 | 0 | 0 |')
    else:
        for (h, m), c in sorted(counts.items()):
            total = sum(c[lv] for lv in LEVELS)
            lines.append(f"| {h} | {m} | {c['L4']} | {c['L3']} | {c['L2']} | {c['L1']} | {total} |")
    reasons_str = ', '.join(f'{k} {v}' for k, v in sorted(held_reasons.items())) or 'none'
    lines.append('')
    lines.append(f'Held before review: {held} ({reasons_str})')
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


def _magnet_altered(row: dict) -> bool:
    """The magnet line (prepare's filled `magnet_line`, F13.11) is sent
    word for word: it must appear verbatim inside the rendered `email_1`.
    A row with no `magnet_line` (an older run, or a held person) is never
    flagged here."""
    magnet_line = row.get('magnet_line')
    if not magnet_line:
        return False
    return magnet_line not in (row.get('email_1') or '')


def _subject_exact(row: dict) -> bool | None:
    """The canonical check (ORC-CC, F11.3: "subject != the hook subject
    filled"): `subject_1` must equal `hook.subject` (the Outreach Copy
    template) run through `outreach_copy.fill` with this person's own
    `company` (company_short) and `listing_name` when they have one,
    `{{first_name}}` kept literal exactly as prepare keeps it (CONTEXT.md
    3.8's fill split: "fills {{company}} and {{listing_name}} ... keeps
    every {{first_name}}"). Returns True on a mismatch, False on a match,
    and None -- "can't tell" -- when the row carries no usable
    `hook.subject` (an older/fixture row) or `fill` can't reproduce the
    template from what this row has (e.g. it needs `{{listing_name}}` and
    this person has none): the caller falls back to the peer-majority
    heuristic rather than reporting a false clean bill on a row this
    check simply can't evaluate."""
    hook = row.get('hook')
    subject_tpl = hook.get('subject') if isinstance(hook, dict) else None
    if not subject_tpl:
        return None
    values = {'first_name': '{{first_name}}', 'company': row.get('company_short') or ''}
    listing_name = (row.get('values') or {}).get('listing_name') or row.get('listing_name')
    if listing_name:
        values['listing_name'] = listing_name
    try:
        want = oc.fill(subject_tpl, values)
    except oc.ConfigError:
        return None
    return want != (row.get('subject_1') or '')


def _subject_mismatch(people: dict) -> set:
    """Fallback only (`_subject_exact` is the canonical check, F11.3):
    record_ids whose `subject_1` doesn't match its hook_id peers', for
    rows with no usable `hook.subject` to check exactly against. The
    subject is fixed by the hook and filled only with company/listing
    (F13.11), so every person sharing a hook_id should read the same once
    their own company name is removed. An outlier (hand-edited, or paired
    to the wrong hook) stands out against its own hook_id's majority. A
    hook_id with fewer than 2 verified people is never flagged (no peer to
    compare against) -- this is exactly the blind spot `_subject_exact`
    does not have, so callers should prefer it whenever it can tell."""
    by_hook: dict[str, dict[str, list]] = {}
    for rid, row in people.items():
        if not isinstance(row, dict) or row.get('status') != 'verified':
            continue
        hook_id = str(row.get('hook_id') or '?')
        subject = row.get('subject_1') or ''
        company = row.get('company_short') or ''
        sig = subject.replace(company, '\x00') if company else subject
        by_hook.setdefault(hook_id, {}).setdefault(sig, []).append(rid)
    out = set()
    for sigs in by_hook.values():
        if len(sigs) < 2:
            continue
        majority = max(sigs.values(), key=len)
        for sig, rids in sigs.items():
            if rids is not majority:
                out.update(rids)
    return out


def rule_hits(people: dict) -> dict:
    """check_email1 findings/flags across every verified person's current
    hook line (re-derived from `frame`/`email_1`, never a copied regex,
    A80), plus the two checks that are this module's own (F11.3): the
    magnet line not verbatim in `email_1`, and `subject_1` != the hook
    subject filled -- `_subject_exact` wherever a row carries a usable
    `hook.subject`, `_subject_mismatch`'s peer heuristic only for the rows
    it can't evaluate. A person with `status != 'verified'` (held/stopped,
    never sent to review) is skipped and counted in 'stopped'.

    {'people': N, 'stopped': M, 'findings': {code: n}, 'flags': {code: n},
     'magnet_altered': n, 'subject_mismatch': n}"""
    check_email1 = _check_email1()
    findings: dict[str, int] = {}
    flags: dict[str, int] = {}
    n = stopped = magnet_altered = 0
    exact = {rid: _subject_exact(row) for rid, row in people.items()
             if isinstance(row, dict) and row.get('status') == 'verified'}
    no_exact = {rid: people[rid] for rid, v in exact.items() if v is None}
    mismatched = {rid for rid, v in exact.items() if v} | _subject_mismatch(no_exact)
    for rid, row in people.items():
        if not isinstance(row, dict):
            continue
        if row.get('status') != 'verified':
            stopped += 1
            continue
        n += 1
        hook_line = _hook_line_of(row)
        _line, fnds, flgs = check_email1(hook_line, row)
        for code, _detail in fnds:
            findings[code] = findings.get(code, 0) + 1
        for code, _detail in flgs:
            flags[code] = flags.get(code, 0) + 1
        if _magnet_altered(row):
            magnet_altered += 1
    return {'people': n, 'stopped': stopped, 'findings': findings, 'flags': flags,
            'magnet_altered': magnet_altered, 'subject_mismatch': len(mismatched)}


def _total_hits(hits: dict) -> int:
    return (sum(hits['findings'].values()) + sum(hits['flags'].values())
            + hits['magnet_altered'] + hits['subject_mismatch'])


def _counts_str(d: dict) -> str:
    return ', '.join(f'{k} {v}' for k, v in sorted(d.items())) or 'none'


def _rule_line(hits: dict) -> str:
    total = _total_hits(hits)
    if total == 0:
        return 'Email 1 rules: 0 hits'
    return (f"Email 1 rules: {total} hits; findings {_counts_str(hits['findings'])}; "
            f"flags {_counts_str(hits['flags'])}; magnet_altered {hits['magnet_altered']}; "
            f"subject_mismatch {hits['subject_mismatch']}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog='python3 context/process/workflows/batch/email1_tables.py')
    p.add_argument('--batch', required=True)
    p.add_argument('--runs-dir', default=None)
    args = p.parse_args(argv)
    root = args.runs_dir or RUNS_DIR
    run_id, people = load_rows(root, args.batch)
    if not people:
        print(f'no email1 run for {args.batch}')
        return 1
    print(_config_line(people))
    print()
    print(pair_table(people))
    print()
    print(person_table(people))
    print()
    print(_rule_line(rule_hits(people)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
