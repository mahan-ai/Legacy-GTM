"""
The finder's seam to the cheap model (OpenRouter), used by the team-page
reader (name + title extraction) and the persona tail (titles the rules
cannot decide).

Why not `tools/ingest/llm.py` directly: it only exposes `classify_titles`,
a fixed seniority/role prompt, and does not return the cost. The finder
needs a plain `chat(system, user)` that reports `usage.cost` for the budget.
So this module reuses llm.py's `ENDPOINT`, `model_name()` and `available()`
(imported, not copied: `OPENROUTER_MODEL` swaps the model for both tools)
and makes its own small call through the injectable `Transport`, which keeps
tests off the network. A generic `chat()` belongs in llm.py later.

The protocol every caller relies on is only `available()` and
`chat(system, user) -> (text, usd | None)`; `FixtureModel` is the
network-free stand-in tests and `--fixtures` runs use.
"""
from __future__ import annotations

import functools
import json
import os
import re

from ..ingest import llm
from .http import Transport, urllib_transport


class ModelError(RuntimeError):
    """The call failed or the reply had no content. Never carries the key."""


class OpenRouterModel:
    def __init__(self, *, transport: Transport | None = None, timeout_s: int = 120) -> None:
        self._transport = transport or functools.partial(urllib_transport, timeout=timeout_s)

    def available(self) -> bool:
        return llm.available()

    def chat(self, system: str, user: str) -> tuple[str, float | None]:
        """One temperature-0 call. Returns (content, usd) where usd is
        OpenRouter's own `usage.cost` when it reports one."""
        key = os.environ.get('OPENROUTER_API_KEY') or ''
        if not key:
            raise ModelError('OPENROUTER_API_KEY not set')
        body = {
            'model': llm.model_name(),
            'temperature': 0,
            'messages': [{'role': 'system', 'content': system},
                         {'role': 'user', 'content': user}],
            'usage': {'include': True},
        }
        response = self._transport(llm.ENDPOINT, {'Authorization': f'Bearer {key}'}, body)
        text = (response.text or '').replace(key, '***')
        content = None
        if response.status == 200 and isinstance(response.body, dict):
            try:
                content = response.body['choices'][0]['message']['content']
            except (KeyError, IndexError, TypeError):
                content = None
        if response.status != 200 or not isinstance(content, str) or not content:
            raise ModelError(f'{response.status}: {text[:200]}')
        usage = response.body.get('usage') if isinstance(response.body, dict) else None
        cost = usage.get('cost') if isinstance(usage, dict) else None
        usd = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
        return content, usd


_ACCOUNT_DOMAIN = re.compile(r'\(([^()]*)\)\s*$')


class FixtureModel:
    """A deterministic model for tests and `--fixtures` runs. `extract` maps
    a domain to the people rows the model "reads" off its pages; `labels`
    maps a title to the persona label the model "answers"; `icp` maps a
    domain to the ICP pre-check's answer (a {"verdict", "evidence"} dict,
    or a string sent back as the raw reply; a domain not listed answers
    unclear)."""

    def __init__(self, *, extract: dict[str, list[dict]] | None = None,
                 labels: dict[str, str] | None = None, icp: dict | None = None,
                 available: bool = True, fail: bool = False, usd_per_call: float = 0.0) -> None:
        self.extract = extract or {}
        self.labels = labels or {}
        self.icp = icp or {}
        self._available = available
        self.fail = fail
        self.usd_per_call = usd_per_call
        self.calls: list[tuple[str, str]] = []

    def available(self) -> bool:
        return self._available

    def chat(self, system: str, user: str) -> tuple[str, float | None]:
        lines = (user or '').splitlines()
        first = lines[0] if lines else ''
        task = first.split(':', 1)[1].strip() if first.startswith('TASK:') else ''
        self.calls.append((task, user))
        if self.fail:
            raise ModelError('fixture model set to fail')
        if task in ('extract_people', 'icp_verdict'):
            match = _ACCOUNT_DOMAIN.search(lines[1]) if len(lines) > 1 else None
            domain = match.group(1).strip() if match else ''
            if task == 'icp_verdict':
                answer = self.icp.get(domain)
                if isinstance(answer, str):
                    return answer, self.usd_per_call
                return (json.dumps(answer or {'verdict': 'unclear', 'evidence': ''}),
                        self.usd_per_call)
            return json.dumps({'people': self.extract.get(domain, [])}), self.usd_per_call
        if task == 'label_personas':
            out = []
            for row in parse_jsonl('\n'.join(lines[1:])):
                title = row.get('title')
                if isinstance(title, str) and title in self.labels:
                    out.append(json.dumps({'n': row.get('n'), 'label': self.labels[title]}))
            return '\n'.join(out), self.usd_per_call
        return '', self.usd_per_call


def parse_jsonl(text: str) -> list[dict]:
    """Same tolerance as `llm._request`: one malformed line loses one row,
    not the batch."""
    out = []
    for line in (text or '').splitlines():
        line = line.strip().strip('`').strip(',')
        if line.startswith('{'):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                out.append(row)
    return out


def parse_json_object(text: str) -> dict | None:
    """The one JSON object in a reply, tolerating ``` fences and a line of
    prose around it. None when there is no object to read."""
    value = (text or '').strip()
    value = re.sub(r'^```[a-zA-Z]*\s*', '', value)
    value = re.sub(r'\s*```\s*$', '', value)
    start, end = value.find('{'), value.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(value[start:end + 1])
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None
