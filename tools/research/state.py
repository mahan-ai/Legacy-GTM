"""
The run directory and the cross-invocation handoff.

Every `python3 -m tools.research` subcommand is its own process; the only
thing that carries state from one invocation to the next is
`tools/research/runs/<run_id>/state.json`. This module owns that file's
shape (the skeleton below) and the directory it lives beside — packs,
prompt files, response files — so every other module in this package reads
and writes the same paths the same way.

`RUN_ROOT` names the runs directory the way `report.runs_dir()` does for
tools/ingest; `open_run`/`find_run` resolve it to an absolute path so every
caller lands in the same place regardless of its own working directory, and
every test can override it with a tempfile.TemporaryDirectory() via `root`.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, fields

from ..ingest.report import now_iso

RUN_ROOT = 'tools/research/runs'


def _default_root() -> str:
    # Three dirnames up from this file lands on the repo root, exactly like
    # tools/ingest/report.py's runs_dir() (this file sits at the same depth,
    # tools/<tool>/<module>.py).
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(repo_root, 'tools', 'research', 'runs')


def slug(text: str) -> str:
    """Same rule as report._slugify: lowercase, non-alphanumerics collapse
    to one hyphen, no leading/trailing hyphen, never empty."""
    s = re.sub(r'[^a-z0-9]+', '-', (text or '').lower()).strip('-')
    return s or 'run'


@dataclass
class Person:
    key: str
    name: str = ''
    company: str = ''
    domain: str = ''
    title: str = ''
    city: str = ''
    email: str = ''
    record_id: str = ''
    lane: str = ''          # raw Attio outreach_track title, '' when unset
    hook_status: str = ''   # '' | none | draft | approved | rejected
    target_level: str = ''  # '' | L1..L4
    channel: str = ''       # the planner pick's channel ('LinkedIn' | 'Email'), '' when unknown

    @property
    def ledger_id(self) -> str:
        return self.key

    def to_json(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_json(cls, d: dict) -> 'Person':
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (d or {}).items() if k in known})


def _fresh_state() -> dict:
    return {
        'run_id': '',
        'label': '',
        'started': now_iso(),
        'source': '',
        'people': {},
        'batches': {'identify': [], 'write': [], 'judge': []},
        'dig_list': [],
        'cost': {'exa_searches': 0, 'exa_usd': 0.0},
    }


@dataclass
class RunDir:
    run_id: str
    label: str
    root: str

    def ensure(self) -> None:
        for sub in ('', 'packs', 'prompts', 'responses'):
            os.makedirs(os.path.join(self.root, sub) if sub else self.root, exist_ok=True)

    def pack_path(self, key: str) -> str:
        return os.path.join(self.root, 'packs', f'{slug(key)}.json')

    def prompt_path(self, stage: str, n: int) -> str:
        return os.path.join(self.root, 'prompts', f'{stage}-{n:02d}.md')

    def response_path(self, stage: str, n: int) -> str:
        return os.path.join(self.root, 'responses', f'{stage}-{n:02d}.json')

    def state_path(self) -> str:
        return os.path.join(self.root, 'state.json')

    def load(self) -> dict:
        path = self.state_path()
        if os.path.exists(path):
            with open(path) as f:
                return json.load(f)
        state = _fresh_state()
        state['run_id'] = self.run_id
        state['label'] = self.label
        return state

    def save(self, state: dict) -> None:
        with open(self.state_path(), 'w') as f:
            f.write(json.dumps(state, indent=1))
            f.write('\n')


def open_run(label: str, *, root: str | None = None, resume: bool = True) -> RunDir:
    """Opens the run for `label`, today. `resume=True` (the default) reuses
    an existing same-day run of the same label so re-running `prepare`
    against a run in progress lands on the same directory and the same
    state.json; `resume=False` always starts a fresh one, appending -2, -3
    on a collision (same rule as report.write_report)."""
    base = root if root is not None else _default_root()
    date = now_iso()[:10]
    run_id = f"{date}-{slug(label)}"
    if not resume:
        n = 2
        while os.path.isdir(os.path.join(base, run_id)):
            run_id = f"{date}-{slug(label)}-{n}"
            n += 1
    run = RunDir(run_id=run_id, label=label, root=os.path.join(base, run_id))
    run.ensure()
    return run


def find_run(run_id: str, *, root: str | None = None) -> RunDir:
    """Reopens an existing run by its full id. Raises FileNotFoundError if
    the directory isn't there — a typo'd --run is a mistake worth stopping
    on, not a silently fresh run."""
    base = root if root is not None else _default_root()
    path = os.path.join(base, run_id)
    if not os.path.isdir(path):
        raise FileNotFoundError(f'no run at {path}')
    # label is the run_id with its leading YYYY-MM-DD- date stripped, same
    # split open_run used to build it.
    label = run_id[11:] if len(run_id) > 11 and run_id[10] == '-' else run_id
    run = RunDir(run_id=run_id, label=label, root=path)
    run.ensure()
    return run


def stop_row(state: dict, key: str, stage_name: str, reason: str, detail: str = '') -> None:
    """Every unit uses this so `status`/`stop` stay consistent on a person
    already recorded in `state['people']` (written there by `intake`, the
    first stage every row passes through). Stamps `status = 'stopped'` and
    records where and why, leaving every other field on the entry alone."""
    entry = state['people'].setdefault(key, {'person': {}, 'status': ''})
    entry['status'] = 'stopped'
    entry['stop'] = {'stage': stage_name, 'reason': reason, 'detail': detail}
