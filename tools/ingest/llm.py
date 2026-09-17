"""
The model tail, via OpenRouter.

Every classifier in this pipeline is deterministic first and a model only for
what the deterministic tier couldn't answer. On the real Ample Leads file the
lookup table resolved 1,992 of 1,995 titles, so this module handled 3 rows —
which is the design working, not the model being unused.

**OpenRouter, so the model is a config value.** `OPENROUTER_MODEL` swaps it
without touching code; `bench_models.py` scores a candidate against ground truth
before you trust it.

**Optional by construction.** No key, no network, or a bad response and the rows
simply stay unclassified and flagged. A classifier that can fail the whole ingest
is worse than one that occasionally leaves a blank.

### Why the *niche* classifier is deliberately NOT here

Benchmarked against 8,386 companies already classified by Claude Sonnet 5:

    qwen3.7-flash     79% agreement
    qwen3-30b-a3b     64%
    gemma-3-12b       33%

They fail the same way — picking one value where two apply:

    kw.com              Franchise + Real Estate Brokerage  ->  Franchise
    csarealtygroup.com  Property Management + Brokerage    ->  Property Management

Multi-value detection is the entire reason `niche` was migrated to multi-select.
A cheap model silently reverts it to single-select. And there is nothing to save:
the backfill is done, and steady state is a handful of genuinely new companies
per file. Seniority is different — one value from a five-item list, no
multi-value subtlety — so that is what runs here.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .enrich import ROLE_TYPE, SENIORITY, Classification

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
# Best of the cheap tier on our own bench. Override in .env.
DEFAULT_MODEL = "qwen/qwen3.7-flash"
BATCH = 60

SYSTEM = f"""You classify job titles for a CRM. Answer only from the title.

seniority — pick exactly one:
{chr(10).join('  ' + s for s in SENIORITY)}

role_type — pick exactly one:
{chr(10).join('  ' + r for r in ROLE_TYPE)}

Rules:
- Function beats level: "VP of Leasing" is role_type Leasing, seniority VP/Director.
- "Property Management" as a role means managing property for other owners.
- Use null, not a guess, when the title genuinely doesn't say. A blank is cheap;
  a wrong value routes a real person into the wrong campaign.

Reply with ONLY JSONL, one line per input row, no prose and no code fences:
{{"n":0,"seniority":"C-suite","role_type":"Operations"}}"""


def available() -> bool:
    return bool(os.environ.get("OPENROUTER_API_KEY"))


def model_name() -> str:
    return os.environ.get("OPENROUTER_MODEL") or DEFAULT_MODEL


def _request(titles: list[str]) -> list[dict]:
    payload = {
        "model": model_name(),
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": "\n".join(
                json.dumps({"n": i, "title": t}) for i, t in enumerate(titles))},
        ],
    }
    req = urllib.request.Request(
        ENDPOINT, method="POST",
        headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
                 "Content-Type": "application/json"},
        data=json.dumps(payload).encode())
    with urllib.request.urlopen(req, timeout=180) as r:
        text = json.load(r)["choices"][0]["message"]["content"]

    out = []
    for line in text.splitlines():
        line = line.strip().strip("`").strip(",")
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass  # one malformed line loses one title, not the batch
    return out


def classify_titles(titles: list[str]) -> dict[str, Classification]:
    """Classify the titles the lookup table couldn't. Returns only what it could
    answer — callers treat a missing key as "still unknown"."""
    titles = [t for t in dict.fromkeys(t for t in titles if t)]
    if not titles or not available():
        return {}

    resolved: dict[str, Classification] = {}
    for start in range(0, len(titles), BATCH):
        batch = titles[start:start + BATCH]
        try:
            rows = _request(batch)
        except (urllib.error.URLError, OSError, KeyError, ValueError):
            # The tail is an enhancement. Losing it leaves blanks for review,
            # which is the same place an unclassifiable title would land anyway.
            continue
        for row in rows:
            i = row.get("n")
            if not isinstance(i, int) or not (0 <= i < len(batch)):
                continue
            # Never let a model invent an option Attio would reject.
            seniority = row.get("seniority") if row.get("seniority") in SENIORITY else None
            role = row.get("role_type") if row.get("role_type") in ROLE_TYPE else None
            if seniority or role:
                resolved[batch[i]] = Classification(
                    seniority=seniority, role_type=role,
                    seniority_from="model" if seniority else None,
                    role_from="model" if role else None,
                )
    return resolved


def fill_tail(rows, *, classifier=None) -> tuple[int, int]:
    """Classify rows the deterministic tier left incomplete.

    Returns (rows_sent, rows_resolved). `classifier` is the same injection
    seam `tools/finder/rank.classify_tail` uses: None means this module's
    OpenRouter `classify_titles`; a callable (Jev, a test fake) is used
    as-is. The lookup table is never overwritten — only blanks fill.
    """
    pending = [r for r in rows if r.job_title and not (r.seniority and r.role_type)]
    if not pending:
        return 0, 0
    if classifier is None:
        classifier = classify_titles
    answers = classifier([r.job_title for r in pending])
    filled = 0
    for row in pending:
        got = answers.get(row.job_title)
        if not got:
            continue
        # The lookup table is the better evidence — only fill what's still blank.
        if not row.seniority and got.seniority:
            row.seniority = got.seniority
        if not row.role_type and got.role_type:
            row.role_type = got.role_type
        if row.seniority and row.role_type:
            filled += 1
    return len(pending), filled
