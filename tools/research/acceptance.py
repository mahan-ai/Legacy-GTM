"""
The acceptance test named in `context/process/05-personalize.md`: run the
pipeline on batch 4's 15 researched people and compare against the 10
approved hooks in `data-hook-drafts-batch-4.json`. Pass is 8+ of 10 matched
on artifact and angle, zero hooks naming a company, and every opener
distinct — the same three checks `context/process/e2e-tests.md` lists for
this section, read here off `judge.py`'s regex pass rather than re-derived.

Nothing here writes to Attio or a vendor. The only file this module writes
is its own report, `tools/research/runs/<run_id>/acceptance.md`.

`RunDir` comes from `tools/research/state.py` (Unit A) — imported only for
typing, under TYPE_CHECKING, so this module has no hard runtime dependency
on a file it does not own. `judge` (Unit B) is a real runtime dependency:
the two batch-level checks are read off its regex pass, not re-derived.
"""
from __future__ import annotations

import json
import os
import re
from typing import TYPE_CHECKING

from . import judge

if TYPE_CHECKING:
    from .state import RunDir

# Words too common to count as a shared "distinctive" token between an
# artifact and its approved topic — generic English fill plus the handful of
# PM/podcast-domain nouns that show up in nearly every topic string
# regardless of whether two artifacts are actually the same thing
# ("business", "property", "owner" appear in most of batch 4's topics on
# their own). Kept short on purpose: this is a filter against false
# positives, not a stopword list for prose.
GENERIC_TOKENS = frozenset({
    'about', 'after', 'their', 'which', 'where', 'these', 'those', 'while',
    'being', 'other', 'group', 'world', 'story', 'stories', 'years', 'today',
    'talk', 'talking', 'podcast', 'guest', 'guests', 'invite', 'would',
    'love', 'have', 'that', 'this', 'with', 'from', 'into', 'onto', 'over',
    'business', 'businesses', 'company', 'companies', 'building', 'buildings',
    'people', 'person', 'property', 'properties', 'management', 'manager',
    'managers', 'owner', 'owners', 'operator', 'operators', 'family',
    'market', 'markets', 'industry', 'article', 'piece', 'feature', 'post',
    'linkedin', 'interview',
})

_WORD = re.compile(r"[a-z0-9']+")


def _field(entry: dict, name: str, default=''):
    """Same stopgap as `stamp._field`: a `state.Person`-derived field
    (email, company, domain, ...) sometimes arrives flat on the entry and
    sometimes nested under `entry['person']` depending on which stage last
    touched the row. See tools/research/CLAUDE.md."""
    value = entry.get(name)
    if value:
        return value
    person = entry.get('person')
    if isinstance(person, dict):
        return person.get(name, default)
    return default


def _by_email(state: dict) -> dict[str, dict]:
    """`state['people']` is keyed by whatever `intake._key_for` picked
    (record id, then email, then a name/anchor slug) — never reliably the
    email itself. The approved file is keyed by email, so matching against
    it needs its own index."""
    out: dict[str, dict] = {}
    for entry in (state.get('people') or {}).values():
        email = (_field(entry, 'email') or '').strip().lower()
        if email:
            out[email] = entry
    return out


def _tokens(text: str) -> set[str]:
    words = _WORD.findall((text or '').lower())
    return {w for w in words if len(w) >= 4 and w not in GENERIC_TOKENS}


def _parse_approved_url(evidence: str) -> tuple[str, str]:
    """Approved evidence strings end `<citation prose> · <url-ish
    string>` (see `data-hook-drafts-batch-4.json`), and the url-ish string is
    sometimes bare (`bisnow.com`, no scheme, sometimes no path at all).
    Returns `(host, last_path_segment)`; `last_path_segment` is '' when the
    url is a bare host."""
    marker = '·'
    tail = evidence.rsplit(marker, 1)[-1].strip() if marker in evidence else evidence.strip()
    tail = re.sub(r'^https?://', '', tail)
    tail = tail.split()[0] if tail.split() else tail
    parts = [p for p in tail.split('/') if p]
    if not parts:
        return '', ''
    host = parts[0].lower()
    last = parts[-1].lower() if len(parts) > 1 else ''
    return host, last


def artifact_match(ours: dict, approved_evidence: str, approved_topic: str) -> tuple[bool, str]:
    """True when either signal says the two artifacts are the same finding:
    the approved evidence's URL (host plus its last path segment) shows up
    inside our artifact's URL, or our artifact's title/what shares at least
    two distinctive tokens with the approved topic. Either way the reason
    string explains which, so a human reading `acceptance.md` can see why a
    row landed where it did."""
    ours = ours or {}
    our_url = (ours.get('url') or '').lower()
    host, last_segment = _parse_approved_url(approved_evidence or '')
    if host and host in our_url and (not last_segment or last_segment in our_url):
        return True, f"url: host '{host}' and segment '{last_segment}' found in our artifact url"

    our_text = f"{ours.get('title', '')} {ours.get('what', '')}"
    shared = _tokens(our_text) & _tokens(approved_topic or '')
    if len(shared) >= 2:
        return True, f"topic tokens shared: {sorted(shared)}"

    return False, f"no url overlap (host '{host}') and fewer than 2 shared topic tokens"


def compare(state: dict, approved: dict) -> dict:
    """One row per approved email, matched against our person of the same
    email if we have one. `total` is always `len(approved)` (10 for batch
    4) even when our run found fewer or more people, because the acceptance
    bar is stated against the approved ten, not against however many rows
    happen to be in `state['people']`."""
    ours = _by_email(state)
    rows = []
    matched = 0

    for email, appr in approved.items():
        our = ours.get(email.strip().lower())
        approved_angle = appr.get('angle')
        approved_topic = appr.get('topic')
        row = {'email': email, 'name': appr.get('name'),
               'approved_angle': approved_angle, 'approved_artifact': approved_topic}

        if not isinstance(our, dict):
            row.update({
                'our_angle': None, 'our_artifact': None,
                'artifact_match': False, 'artifact_reason': 'no matching person in our run',
                'angle_match': False, 'matched': False,
            })
            rows.append(row)
            continue

        art_ok, art_reason = artifact_match(
            our.get('artifact') or {}, appr.get('evidence', ''), approved_topic or ''
        )
        our_angle = our.get('angle')
        ang_ok = our_angle == approved_angle
        both = art_ok and ang_ok
        if both:
            matched += 1
        row.update({
            'our_angle': our_angle,
            'our_artifact': (our.get('artifact') or {}).get('title') or (our.get('artifact') or {}).get('url'),
            'artifact_match': art_ok, 'artifact_reason': art_reason,
            'angle_match': ang_ok, 'matched': both,
        })
        rows.append(row)

    # Batch-level checks run over OUR hooks (every person we wrote a hook
    # for, not just the ones that also matched an approved row) — company
    # naming and opener repetition are properties of the whole batch we
    # produced, independent of whether any one row matched.
    our_hooks = [
        (entry.get('hook', ''), _field(entry, 'company', ''), _field(entry, 'domain', ''))
        for entry in (state.get('people') or {}).values()
        if entry.get('hook')
    ]
    company_named = [
        hook for hook, company, domain in our_hooks
        if any(f.code == 'judge:company_named'
               for f in judge.regex_judge(hook, company=company, domain=domain))
    ]
    no_company_named = not company_named

    openers = [judge.opener_key(hook) for hook, _, _ in our_hooks]
    distinct_openers = len(openers) == len(set(openers))

    return {
        'total': len(approved),
        'matched': matched,
        'threshold': 8,
        'passed': matched >= 8 and no_company_named and distinct_openers,
        'rows': rows,
        'no_company_named': no_company_named,
        'distinct_openers': distinct_openers,
    }


def _fmt_cost(cost: dict) -> str:
    if not cost:
        return 'no cost recorded'
    return ', '.join(f"{k} {v}" for k, v in cost.items())


def write_markdown(summary: dict, path: str) -> None:
    """Renders `acceptance.md`: header (run id, source, Exa cost), one
    comparison table, the three batch checks and the verdict, then every
    hook we wrote in full so a human can read them beside the approved ten
    without opening a second file."""
    lines = [
        f"# Acceptance run — {summary.get('run_id', '?')}",
        '',
        f"Source: `{summary.get('source', '?')}`",
        f"Exa cost: {_fmt_cost(summary.get('cost') or {})}",
        '',
        '| Email | Name | Our angle / Approved angle | Our artifact / Approved artifact | '
        'Artifact match | Angle match | Matched |',
        '|---|---|---|---|---|---|---|',
    ]
    for row in summary.get('rows', []):
        lines.append(
            f"| {row.get('email', '')} | {row.get('name', '') or ''} | "
            f"{row.get('our_angle')} / {row.get('approved_angle')} | "
            f"{row.get('our_artifact')} / {row.get('approved_artifact')} | "
            f"{'yes' if row.get('artifact_match') else 'no'} | "
            f"{'yes' if row.get('angle_match') else 'no'} | "
            f"{'yes' if row.get('matched') else 'no'} |"
        )
    lines += [
        '',
        f"No company named: {'PASS' if summary.get('no_company_named') else 'FAIL'}",
        f"Distinct openers: {'PASS' if summary.get('distinct_openers') else 'FAIL'}",
        f"Matched: {summary.get('matched')}/{summary.get('total')} "
        f"(threshold {summary.get('threshold')})",
        '',
        f"**Verdict: {'PASSED' if summary.get('passed') else 'FAILED'}**",
        '',
        '## Our hooks, in full',
        '',
    ]
    hooks = summary.get('hooks') or {}
    for email, hook in hooks.items():
        lines.append(f"- **{email}**: {hook}")

    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, 'w') as f:
        f.write('\n'.join(lines))
        f.write('\n')


def _acceptance_path(run: RunDir) -> str:
    root = getattr(run, 'root', None)
    if root:
        return os.path.join(root, 'acceptance.md')
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    run_id = getattr(run, 'run_id', None) or getattr(run, 'label', 'run')
    return os.path.join(repo_root, 'tools', 'research', 'runs', run_id, 'acceptance.md')


def run_acceptance(run: RunDir, state: dict, against_path: str) -> dict:
    """Glue: load the approved file, compare, render the markdown into the
    run's own directory, hand the summary back for the CLI's report
    `extra`."""
    with open(against_path) as f:
        approved = json.load(f)
    summary = compare(state, approved)

    cost = state.get('cost') if isinstance(state, dict) else {}
    hooks: dict[str, str] = {}
    for entry in (state.get('people') or {}).values():
        hook = entry.get('hook')
        email = _field(entry, 'email')
        if hook and email:
            hooks[email] = hook

    md_summary = dict(summary)
    md_summary.update({
        'run_id': getattr(run, 'run_id', '?'),
        'source': against_path,
        'cost': cost if isinstance(cost, dict) else {},
        'hooks': hooks,
    })
    write_markdown(md_summary, _acceptance_path(run))
    return summary
