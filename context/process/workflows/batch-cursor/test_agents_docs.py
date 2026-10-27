#!/usr/bin/env python3
"""ORC-CUR drift guard: round.py's SUBAGENTS dict, the .cursor/agents/*.md
files it names, and AGENT-round.md's rule 6 (the one place a human/Grok
reads "which subagents may I launch") must all agree, and every subagent
pins the one approved model (`model: grok-4.7[fast=false]`, never
`inherit`, which bills at 2x on this plan — 2026-10-24 cost research).

Run as a script, not pytest (CONTEXT.md §8, "batch-cursor tests run as
scripts only"): `python3 context/process/workflows/batch-cursor/test_agents_docs.py`.
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
AGENTS_DIR = os.path.join(ROOT, '.cursor', 'agents')

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def load_round():
    """A fresh round.py module, loaded by path (never imported as a
    package: it is a script, like batch.py)."""
    spec = importlib.util.spec_from_file_location('round_for_agents_docs_test', os.path.join(HERE, 'round.py'))
    rp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rp)
    return rp


def model_pin(path: str) -> str | None:
    with open(path, encoding='utf-8') as f:
        m = re.search(r'^model:\s*(.+?)\s*$', f.read(), re.M)
    return m.group(1) if m else None


def rule_6_block(text: str) -> str:
    """The text of AGENT-round.md's rule 6, from its own line to the next
    `## ` heading (rule 6 is the last numbered rule before "## The loop")."""
    m = re.search(r'^6\.\s.*?(?=^## )', text, re.M | re.S)
    if not m:
        raise AssertionError('AGENT-round.md has no rule 6 (or it moved out of the numbered-rules block)')
    return m.group(0)


def backtick_batch_names(text: str) -> set[str]:
    return set(re.findall(r'`(batch-[a-z0-9-]+)`', text))


def test_every_subagent_file_exists_and_pins_the_model():
    rp = load_round()
    check('SUBAGENTS is not empty', bool(rp.SUBAGENTS), True)
    for kind, name in sorted(rp.SUBAGENTS.items()):
        path = os.path.join(AGENTS_DIR, f'{name}.md')
        check(f"{kind}: {name}.md exists", os.path.exists(path), True)
        if os.path.exists(path):
            check(f'{kind}: {name}.md pins the approved model', model_pin(path), 'grok-4.7[fast=false]')


def test_subagent_names_are_batch_prefixed_and_distinct():
    """A typo or a copy-paste duplicate here would launch the wrong agent,
    or the same one twice under two kinds, silently."""
    rp = load_round()
    names = list(rp.SUBAGENTS.values())
    check('every subagent name starts with batch-', all(n.startswith('batch-') for n in names), True)
    check('no two kinds share one subagent file', len(names), len(set(names)))


def test_agent_round_rule_6_lists_exactly_the_live_subagents():
    """Rule 6 is what a Grok Bot / cloud agent actually reads before
    deciding what it may launch: it must name every subagent SUBAGENTS
    uses, and no retired or made-up one, as the live, launchable set."""
    rp = load_round()
    want = set(rp.SUBAGENTS.values())
    text = open(os.path.join(HERE, 'AGENT-round.md'), encoding='utf-8').read()
    block = rule_6_block(text)
    m = re.search(r'subagents this file names\s*\(([^)]*)\)', block)
    check('rule 6 has the launchable-list parenthetical', bool(m), True)
    got = backtick_batch_names(m.group(1)) if m else set()
    check('rule 6 names exactly the live subagents (no more, no fewer)', got, want)
    check("rule 6 separately says batch-openers is retired, never one of them",
          'batch-openers' in backtick_batch_names(block) - got, True)
    check("rule 6 says how many: 'six'", 'six' in block, True)


def test_retired_subagent_is_named_but_never_in_subagents():
    """batch-openers.md stays on disk (old rounds' history still names it)
    but must never be a value in SUBAGENTS, and rule 6 must say so."""
    rp = load_round()
    check('batch-openers is not a live subagent', 'batch-openers' in rp.SUBAGENTS.values(), False)
    path = os.path.join(AGENTS_DIR, 'batch-openers.md')
    check('batch-openers.md still exists (old rounds reference it)', os.path.exists(path), True)
    if os.path.exists(path):
        text = open(path, encoding='utf-8').read()
        check('its description says RETIRED, never launch', text.startswith('---\nname: batch-openers\n')
              and 'RETIRED' in text.split('\n')[2] and 'never launch' in text.split('\n')[2], True)
    rule6 = rule_6_block(open(os.path.join(HERE, 'AGENT-round.md'), encoding='utf-8').read())
    check('rule 6 itself says never to launch batch-openers', 'batch-openers' in rule6 and 'never launch it' in rule6, True)


TESTS = (test_every_subagent_file_exists_and_pins_the_model, test_subagent_names_are_batch_prefixed_and_distinct,
         test_agent_round_rule_6_lists_exactly_the_live_subagents, test_retired_subagent_is_named_but_never_in_subagents)


def main() -> int:
    for t in TESTS:
        n = len(FAILURES)
        try:
            t()
        except Exception as e:  # noqa: BLE001
            import traceback
            FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}\n{traceback.format_exc()}')
        print(f"{'ok  ' if len(FAILURES) == n else 'FAIL'} {t.__name__}")
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} agents-docs tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
