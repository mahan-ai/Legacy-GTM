"""
`--fixtures DIR` for the find path: every outside service of `find` replaced
by a file in DIR, so the whole batch runs with zero network and zero
secrets (the dry-batch tier of `context/process/e2e-tests.md`).

    accounts.json  Attio-shaped company records (answers resolve_by)
    people.json    Attio-shaped people records (answers referencing; optional)
    linkedin.json  {company_url: {pull_key: {status, usd, items, error}}}
                   (a page with no entry for the merged pull M answers it with
                   the union of its five-pull entries: `FixturePersonaApify`)
    pages.json     {url: {status, url, html}}  (url = final URL, so a redirect is one entry)
    exa.json       {domain: {status, body}}    keyed by includeDomains[0] (team-page search)
    exa_company.json {domain: {status, body}}  keyed by the query (the repair's company search)
    model.json     {extract: {domain: [rows]}, labels: {title: label},
                    icp: {domain: {verdict, evidence} | raw reply}, usd_per_call}

Anything missing answers the way the real service does when there is
nothing there: an unknown pull succeeds with no items, an unknown page is a
404, an unknown Exa domain has no results (and reports no cost).
"""
from __future__ import annotations

import json
import os
import threading

from .http import Page, Response
from .model import FixtureModel
from .models import ApifyRun
from .pulls import LEGACY_KEYS, pull_key_for_input


def _load(directory: str, name: str, default):
    path = os.path.join(directory, name)
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


class FixtureFindAttio:
    """Read-only Attio stand-in: `resolve_by('companies', 'domains', d)` and
    `referencing('people', 'company', ids)`, nothing else. `dry_run` is
    always True, like the real client find builds."""

    dry_run = True

    def __init__(self, records: list[dict], people: list[dict] | None = None) -> None:
        self._records = records
        self._people = people or []
        self.calls: list[tuple[str, str, str]] = []

    def referencing(self, obj: str, attribute: str, ids, target_object: str = 'people') -> list[dict]:
        wanted = set(ids)
        self.calls.append((obj, attribute, ','.join(sorted(wanted))))
        if obj != 'people':
            return []
        return [p for p in self._people
                if any(link.get('target_record_id') in wanted
                       for link in (p.get('values') or {}).get(attribute) or [])]

    def resolve_by(self, obj: str, attribute: str, value: str) -> dict | None:
        self.calls.append((obj, attribute, value))
        if obj != 'companies' or attribute != 'domains':
            return None
        for record in self._records:
            for entry in (record.get('values') or {}).get('domains') or []:
                if isinstance(entry, dict) and entry.get('domain') == value:
                    return record
        return None


class FixturePersonaApify:
    """Answers the persona actor from linkedin.json and refuses every other
    actor with ERROR, so a stray verifier or profile call shows up as a
    failure in the test, not as a silent pass. Thread-safe call log: the
    pulls run concurrently."""

    def __init__(self, runs: dict, config: dict) -> None:
        self._runs = runs
        self._config = config
        self._actor = config['persona_pulls']['actor']
        self._lock = threading.Lock()
        self.calls: list[tuple[str, dict]] = []

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None) -> ApifyRun:
        with self._lock:
            self.calls.append((actor, json.loads(json.dumps(input))))
        if actor != self._actor:
            return ApifyRun(actor=actor, status='ERROR', items=[], usd=0.0,
                            error=f'fixture: actor {actor} is not used by find')
        company = (input.get('companies') or [None])[0]
        key = pull_key_for_input(input, self._config)
        runs = self._runs.get(company) or {}
        entry = runs.get(key)
        if entry is None and key is not None and key not in LEGACY_KEYS:
            return self._union(actor, runs)
        if entry is None:
            return ApifyRun(actor=actor, status='SUCCEEDED', items=[], usd=0.0)
        return ApifyRun(actor=actor, status=entry.get('status', 'SUCCEEDED'),
                        items=list(entry.get('items') or []), usd=float(entry.get('usd') or 0.0),
                        error=entry.get('error'))

    def _union(self, actor: str, runs: dict) -> ApifyRun:
        """A fixture written for the five pulls, answering the one merged
        search (M, 2026-10-14) the way the live test says it does: everyone
        the five returned, in E, L, A, O, X order, each profile once, billed
        one start fee plus each profile at the configured prices. Any of the
        five that failed fails the merged run (one run, one outcome); none
        written answers empty. So one fixture serves `active` M and the
        rollback alike."""
        present = [runs[k] for k in LEGACY_KEYS if k in runs]
        failed = [e for e in present if e.get('status', 'SUCCEEDED') != 'SUCCEEDED']
        if failed:
            return ApifyRun(actor=actor, status=failed[0]['status'], items=[],
                            usd=float(failed[0].get('usd') or 0.0), error=failed[0].get('error'))
        items: list[dict] = []
        seen: set[str] = set()
        for entry in present:
            for item in entry.get('items') or []:
                ident = item.get('linkedinUrl') or item.get('publicIdentifier') or item.get('id')
                if ident and ident in seen:
                    continue
                if ident:
                    seen.add(ident)
                items.append(item)
        unit = self._config['unit_cost_usd']
        usd = round(unit['persona_pull_run'] + len(items) * unit['persona_profile'], 6) \
            if present else 0.0
        return ApifyRun(actor=actor, status='SUCCEEDED', items=items, usd=usd)


def _fetcher(pages: dict):
    def fetch(url: str) -> Page:
        entry = pages.get(url)
        if entry is None:
            return Page(status=404, url=url, text='', content_type='text/html')
        return Page(status=int(entry.get('status', 200)), url=entry.get('url') or url,
                    text=entry.get('html') or '', content_type='text/html')
    return fetch


def _exa_transport(answers: dict, companies: dict | None = None):
    """Team-page searches answer from `answers` by includeDomains[0]; the
    repair's company search (`category: company`) from `companies` by its
    query, the account domain."""
    def transport(url: str, headers: dict, body: dict) -> Response:
        if body.get('category') == 'company':
            entry = (companies or {}).get(body.get('query'))
        else:
            entry = answers.get((body.get('includeDomains') or [''])[0])
        if entry is None:
            payload = {'results': []}
            return Response(status=200, body=payload, text=json.dumps(payload))
        payload = entry.get('body')
        return Response(status=int(entry.get('status', 200)),
                        body=payload if isinstance(payload, dict) else None,
                        text=json.dumps(payload))
    return transport


def build_fixture_clients(fixtures_dir: str, config: dict) -> dict:
    """The same client dict `find.find_batch` builds for a real run, every
    one answering from `fixtures_dir`."""
    model_spec = _load(fixtures_dir, 'model.json', {})
    return {
        'attio': FixtureFindAttio(_load(fixtures_dir, 'accounts.json', []),
                                  _load(fixtures_dir, 'people.json', [])),
        'apify': FixturePersonaApify(_load(fixtures_dir, 'linkedin.json', {}), config),
        'fetch': _fetcher(_load(fixtures_dir, 'pages.json', {})),
        'exa_transport': _exa_transport(_load(fixtures_dir, 'exa.json', {}),
                                        _load(fixtures_dir, 'exa_company.json', {})),
        'exa_key': 'fixture',
        'model': FixtureModel(extract=model_spec.get('extract'), labels=model_spec.get('labels'),
                              icp=model_spec.get('icp'),
                              usd_per_call=float(model_spec.get('usd_per_call', 0.0))),
    }
