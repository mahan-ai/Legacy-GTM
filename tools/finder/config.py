"""
Loads `config.json` next to this module. The in-code default below is the
exact same shape as the file on disk, so a missing or corrupt file never
crashes a run — it just falls back to the numbers `decisions.md` and the
bake-off already settled.

Unit costs are grounded, not guessed: the Apify figures are measured in
`context/research/people-finder-bakeoff-2026-09-10.md`; Findymail Business
$249/15,000 and Prospeo Pro $249/15,000 = $0.0166 each; Anymailfinder
$29/400 = $0.0725 — all from `context/process/decisions.md`. `llm_classify`
is the model tail (`tools/ingest/llm.py` over OpenRouter): measured
2026-09-15 on `qwen/qwen3.7-flash`, 30 unclassifiable PM titles in one
batch, 697 prompt + 4,992 completion tokens, $0.00067 total = $0.0000223 a
title, rounded up to $0.000025. It is an estimate per title sent, not a
receipt — OpenRouter reports the true cost per request and `llm.py` (which
this tool only reads) does not return it.

There is no `catch_all_actor` any more: catch-all is decided by
`convention.probe_catch_all`'s garbage-address control on
`verifier_actor` itself (2026-09-15), so `catch_all_probe` in
`unit_cost_usd` is vulnv's own $0.002 a check, charged three times per
domain.

The two candidate caps, `per_slice_candidates` and
`candidates_per_account`, are rank's discovery limits, NOT the dispatch
rule: one active person per slice is enforced later, at fill time, where
the lane is actually known (`tools/planner/fill.py`). See rank.py's
docstring for why they were raised on 2026-09-15.
"""
from __future__ import annotations

import copy
import json
import os

DEFAULT: dict = {
    'usd_per_run': 30,
    'roster_cap': 50,
    'picks_per_account': 10,
    'per_slice_candidates': 3,
    'candidates_per_account': 12,
    'consecutive_refusals_stop': 3,
    'drop_on_resolve_failure': False,
    'finder_order': ['findymail', 'prospeo', 'anymailfinder'],
    'apify': {
        'roster_actor': 'harvestapi~linkedin-company-employees',
        'profile_actor': 'harvestapi~linkedin-profile-scraper',
        'profile_mode': 'Profile details no email ($4 per 1k)',
        'verifier_actor': 'vulnv~email-validator',
    },
    'unit_cost_usd': {
        'roster_profile': 0.004,
        'profile_resolve': 0.004,
        'verify': 0.002,
        'catch_all_probe': 0.002,
        'findymail_find': 0.0166,
        'prospeo_find': 0.0166,
        'anymailfinder_find': 0.0725,
        'llm_classify': 0.000025,
    },
}

_HERE = os.path.dirname(os.path.abspath(__file__))


def load(path: str | None = None) -> dict:
    """Reads `config.json` next to this module (or `path`, when given),
    merged onto `DEFAULT` so a partial or missing file still yields every
    key a caller might read. `--cap-usd` on the CLI overrides
    `usd_per_run` after this returns — this function never looks at argv."""
    cfg = copy.deepcopy(DEFAULT)
    target = path or os.path.join(_HERE, 'config.json')
    try:
        with open(target) as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return cfg
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                cfg[key] = {**cfg[key], **value}
            else:
                cfg[key] = value
    return cfg
