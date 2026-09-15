"""
tools/finder/run.py — orchestration for the five stations, the ledger, and
the run report. The one place that wires roster -> rank -> convention ->
finders -> verify -> hand-off together; every station's own module owns its
station's logic, this module owns only the order and the plumbing.

`run_batch(...)` is the real entry point — pure enough to unit-test (it
takes every external effect as an argument or builds it from a `fixtures_dir`
switch) and returns `(exit_code, report_dict)`. `main(argv)` is the thin
argparse wrapper `__main__.py` delegates to, and returns only the exit code,
per `context/process/e2e-tests.md`'s "dry run is the default, `--apply` is
the only thing that writes."

`--fixtures DIR` swaps every vendor client (Attio, Apify, the three finder
HTTP adapters) for a deterministic, network-free fake seeded from
`DIR/accounts_25.json` — the dry-batch tier of the e2e test philosophy,
runnable in any environment with zero secrets and zero network. It does NOT
replay the individual per-station fixture recordings under `fixtures/*.json`
(those belong to each station's own unit tests, `test_roster_rank.py` /
`test_convention_verify.py` / `test_finders.py`); it only needs
`accounts_25.json` to exist in `DIR`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

from ..ingest import report as report_mod
from ..ingest.attio import Attio
from ..ingest.ledger import Ledger
from . import accounts as accounts_mod
from . import convention, finders, handoff, rank as rank_mod, roster, verify as verify_mod
from .apify import ApifyClient
from .budget import Budget
from .config import load as load_config
from .http import Response, Transport, urllib_transport
from .models import Account, ApifyRun
from .reasons import FINDER_STAGES, FLAGS, REASONS

# The one LinkedIn URL `FixtureApify` recognises as "the actor ran and found
# nobody" (bake-off: 5 of 48 real accounts covered nothing). Matched on the
# company URL, exactly how the real roster call is keyed
# (`companies: [account.linkedin]`), not on the account's domain.
EMPTY_ROSTER_LINKEDIN = 'https://www.linkedin.com/company/emptyroster-co'

# The company name every synthetic roster person is given, identical across
# every fixture account. `rank.py`'s leaver check
# (`_company_matches(resolved, roster_company, account_name)`) only cares
# that the profile-resolve echo agrees with what roster reported — using one
# constant string for both keeps that agreement trivially true without
# needing per-account bookkeeping in the fixture harness.
_FIXTURE_COMPANY = 'Placeholder Realty Group'

# One shared synthetic roster, reused for every fixture account (the
# ledger id is `person:<domain>:<urn>`, so reusing the same URNs across
# accounts never collides). Four classify cleanly into four distinct
# slices; the fifth is deliberately unclassifiable
# (`rank:unclassified_title`) — the one rank-stage stop this batch exercises
# on purpose, alongside the two roster-stage stops above.
_FIXTURE_ROSTER = [
    {'firstName': 'Mary', 'lastName': 'Owner', 'urn': 'ACwAA_FIXTURE_OWNER',
     'title': 'Owner'},
    {'firstName': 'Vera', 'lastName': 'Pace', 'urn': 'ACwAA_FIXTURE_VP',
     'title': 'VP of Leasing'},
    {'firstName': 'Paul', 'lastName': 'Manning', 'urn': 'ACwAA_FIXTURE_PM',
     'title': 'Property Manager'},
    {'firstName': 'Rita', 'lastName': 'Gionne', 'urn': 'ACwAA_FIXTURE_REGIONAL',
     'title': 'Regional Manager'},
    {'firstName': 'Gil', 'lastName': 'Hacker', 'urn': 'ACwAA_FIXTURE_UNCLASSIFIED',
     'title': 'Growth Hacker Ninja'},
]


def _slugify(label: str) -> str:
    # Same rule as `tools/ingest/report.py`'s own `_slugify` — duplicated as
    # three lines rather than imported, since that one is that module's own
    # internal helper, not part of the tool-agnostic contract this file
    # relies on (`build_report`/`write_report`/`runs_dir`).
    slug = re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')
    return slug or 'run'


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# ------------------------------------------------------------- fixture fakes


class FixtureAttio:
    """The `--fixtures` stand-in for `tools.ingest.attio.Attio`.

    Reads `<directory>/accounts_25.json` once at construction (the exact
    Attio-shaped records `accounts._account_from_record` already knows how
    to read) and answers every read from that in-memory list — no filter
    interpretation, because every fixture account is already pre-shaped to
    the ICP query's result set. `query('people', ...)` and `referencing(...)`
    always answer empty: this batch's whole point is a domain with nothing
    already known, learning its convention from what this run itself finds.
    `merge()` only ever records the call; `dry_run` is always True, so a
    `--fixtures --apply` combination (which nothing in this CLI can even
    produce, since the two aren't mutually exclusive at the argparse level)
    still never touches anything.
    """

    dry_run = True

    def __init__(self, directory: str) -> None:
        path = os.path.join(directory, 'accounts_25.json')
        with open(path) as f:
            self._companies: list[dict] = json.load(f)
        self.merge_calls: list[tuple[str, str, dict]] = []

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        if obj == 'companies':
            return list(self._companies)
        return []

    def resolve_by(self, obj: str, attribute: str, value: str) -> dict | None:
        if obj != 'companies' or attribute != 'domains':
            return None
        for record in self._companies:
            for entry in (record.get('values') or {}).get('domains') or []:
                if entry.get('domain') == value:
                    return record
        return None

    def referencing(self, obj: str, attribute: str, ids,
                     target_object: str = 'people') -> list[dict]:
        return []

    def merge(self, obj: str, record_id: str, values: dict) -> dict | None:
        self.merge_calls.append((obj, record_id, values))
        return None


class FixtureApify:
    """The `--fixtures` stand-in for `.apify.ApifyClient`. Branches on the
    actor name — the same four actors `config.json` names — and answers
    deterministically from the shared synthetic roster above, never from the
    network.
    """

    def __init__(self, config: dict) -> None:
        self._cfg = config['apify']
        self._by_urn = {p['urn']: p for p in _FIXTURE_ROSTER}
        self.calls: list[tuple[str, dict]] = []

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None) -> ApifyRun:
        self.calls.append((actor, input))

        if actor == roster.ROSTER_ACTOR:
            company_url = (input.get('companies') or [None])[0]
            if company_url == EMPTY_ROSTER_LINKEDIN:
                return ApifyRun(actor=actor, status='SUCCEEDED', items=[], usd=0.0002)
            items = [
                {'firstName': p['firstName'], 'lastName': p['lastName'],
                 'currentPositions': [{'title': p['title'], 'companyName': _FIXTURE_COMPANY}],
                 'linkedinUrl': f"https://www.linkedin.com/in/{p['urn']}",
                 'location': {'linkedinText': 'Austin, Texas, United States'}}
                for p in _FIXTURE_ROSTER
            ]
            return ApifyRun(actor=actor, status='SUCCEEDED', items=items, usd=0.02)

        if actor == self._cfg['profile_actor']:
            urns = input.get('profileIds') or []
            items = []
            for urn in urns:
                person = self._by_urn.get(urn)
                if person is None:
                    items.append({})
                    continue
                items.append({
                    'firstName': person['firstName'], 'lastName': person['lastName'],
                    'currentPosition': [{'companyName': _FIXTURE_COMPANY}],
                    'linkedinUrl': f"https://www.linkedin.com/in/"
                                   f"{person['firstName'].lower()}-{person['lastName'].lower()}",
                })
            return ApifyRun(actor=actor, status='SUCCEEDED', items=items,
                             usd=round(0.004 * len(urns), 4))

        if actor == self._cfg['verifier_actor']:
            emails = input.get('emails') or []
            items = [{'input_email': e, 'checked': True, 'status': 'valid', 'is_valid': True,
                      'provider': 'fixture', 'error': None} for e in emails]
            return ApifyRun(actor=actor, status='SUCCEEDED', items=items,
                             usd=round(0.002 * len(emails), 4))

        if actor == self._cfg['catch_all_actor']:
            # Never exercised by the dry batch — every fixture account
            # already has a known `catch_all`, so `probe_catch_all` never
            # calls this actor at all — kept only so a config or fixture
            # change that DOES need a probe degrades to "found nothing"
            # rather than an unhandled actor.
            return ApifyRun(actor=actor, status='SUCCEEDED', items=[], usd=0.0)

        return ApifyRun(actor=actor, status='ERROR', items=[], usd=0.0,
                         error=f'FixtureApify: unrecognised actor {actor!r}')


def _fixture_vendor_transport(url: str, headers: dict, body: dict) -> Response:
    """Every finder rung misses, for free — `{}` parses as "no email" to all
    three adapters (`Findymail._parse` reads `body.get('contact')`,
    `Anymailfinder._parse` reads `body.get('email')`, and `Prospeo._parse`'s
    empty `matched`/`not_matched` falls through to its own "nobody named,
    still give every row a verdict" loop) and is never mistaken for a
    refusal (`_is_refusal` needs a 4xx status or a credit/quota word, and an
    empty dict has neither).
    """
    return Response(status=200, body={}, text='{}')


def _build_clients(*, fixtures_dir: str | None, config: dict, apply: bool):
    """Returns `(attio, apify, vendor_env, transport)`. The only place that
    decides real-vs-fixture, so `run_batch` never branches on it again."""
    if fixtures_dir:
        attio = FixtureAttio(fixtures_dir)
        apify = FixtureApify(config)
        vendor_env = {'FINDYMAIL_API_KEY': 'fixture', 'PROSPEO_API_KEY': 'fixture',
                      'ANYMAILFINDER_API_KEY': 'fixture'}
        transport: Transport = _fixture_vendor_transport
        return attio, apify, vendor_env, transport

    attio = Attio(dry_run=not apply)
    apify = ApifyClient(os.environ.get('APIFY_TOKEN'))
    return attio, apify, os.environ, urllib_transport


# --------------------------------------------------------------- the batch


def run_batch(*, accounts_n: int | None, account_domain: str | None, apply: bool,
              label: str = 'batch', cap_usd: float | None = None,
              demand_path: str | None = None, fixtures_dir: str | None = None,
              no_report: bool = False, runs_directory: str | None = None
              ) -> tuple[int, dict]:
    """Runs the five stations end to end and returns `(exit_code, report)`.

    Exactly one of `accounts_n` / `account_domain` should be set (the CLI
    enforces "one required" as a mutually exclusive group; called directly,
    `accounts_n` wins if both are given). `runs_directory` overrides where
    the CSV, the finds JSONL and the report land — the real CLI never sets
    it (defaults to `tools/finder/runs/`), tests always do, so a test run
    never writes into the committed runs directory.
    """
    started = _now_iso()
    cfg = load_config()
    if cap_usd is not None:
        cfg['usd_per_run'] = cap_usd

    budget = Budget(cfg['usd_per_run'], cfg['unit_cost_usd'])
    ledger = Ledger('finder', REASONS, FLAGS)
    for name in FINDER_STAGES:
        ledger.stage(name)

    demand = None
    if demand_path:
        with open(demand_path) as f:
            demand = json.load(f)

    attio, apify, vendor_env, transport = _build_clients(
        fixtures_dir=fixtures_dir, config=cfg, apply=apply)

    run_id = f"{started[:10]}-{_slugify(label)}"
    directory = runs_directory if runs_directory is not None else report_mod.runs_dir('finder')
    csv_path = os.path.join(directory, f'{run_id}-people.csv')
    jsonl_path = os.path.join(directory, f'{run_id}-finds.jsonl')

    # ---- accounts

    if account_domain:
        picked = accounts_mod.one(attio, account_domain)
        picked_accounts: list[Account] = [picked] if picked is not None else []
    else:
        picked_accounts = accounts_mod.pick(attio, accounts_n or 0)
    accounts_mod.load_known_emails(attio, picked_accounts)

    # ---- station 1: roster

    people = roster.harvest(picked_accounts, ledger.stage('roster'),
                             apify=apify, cap=cfg['roster_cap'], budget=budget)

    # ---- station 2: rank

    ranked = rank_mod.rank(people, ledger.stage('rank'), apify=apify, demand=demand,
                            picks_per_account=cfg['picks_per_account'], budget=budget,
                            config=cfg)

    # ---- catch-all: known values first, probe only what's genuinely unknown

    catch_all_map: dict[str, str] = {
        a.domain: a.catch_all for a in picked_accounts if a.catch_all in ('Yes', 'No')
    }
    ranked_domains = {p.account.domain for p in ranked}
    need_probe = [
        a.domain for a in picked_accounts
        if a.domain in ranked_domains and a.catch_all not in ('Yes', 'No')
    ]
    probed = convention.probe_catch_all(need_probe, apify=apify, config=cfg, budget=budget)
    catch_all_map.update(probed)

    # ---- station 3: convention

    with_email, no_email = convention.apply_convention(
        ranked, ledger.stage('convention'), apify=apify, config=cfg, budget=budget,
        catch_all=catch_all_map)

    # ---- station 4: finders

    sink = handoff.FindSink(jsonl_path)
    try:
        vendors = finders.build_vendors(cfg, vendor_env, transport=transport)
        found, _still_none = finders.run_waterfall(
            no_email, ledger.stage('finders'), vendors=vendors, on_found=sink.append,
            budget=budget, config=cfg)
    finally:
        sink.close()

    # ---- station 5: verify

    verified = verify_mod.verify(with_email + found, ledger.stage('verify'), apify=apify,
                                  config=cfg, budget=budget, catch_all=catch_all_map)

    # ---- second convention pass: teach Attio what this run learned

    verified_pairs_by_domain: dict[str, list[tuple[str, str, str]]] = {}
    for person in verified:
        verified_pairs_by_domain.setdefault(person.account.domain, []).append(
            (person.first_name, person.last_name, person.email or ''))

    learned_conventions: dict[str, str] = {}
    attio_writes: list[dict] = []
    for account in picked_accounts:
        if account.email_convention:
            continue
        known = verified_pairs_by_domain.get(account.domain, [])
        pattern = convention.learn(account.domain, known) if known else None
        new_catch_all = probed.get(account.domain)
        if new_catch_all == 'Error':
            # the probe run failed outright — Attio's `catch_all` field
            # only ever holds 'Yes'/'No'/'Unknown' (normalize.py); leave it
            # untouched so a bad probe run never writes a bogus value, and
            # the domain stays a probe candidate on the next run instead of
            # looking "handled".
            new_catch_all = None
        if pattern:
            learned_conventions[account.domain] = pattern
        if pattern or new_catch_all:
            result = accounts_mod.write_company_facts(
                attio, account, email_convention=pattern, catch_all=new_catch_all)
            attio_writes.append({
                'domain': account.domain, 'email_convention': pattern,
                'catch_all': new_catch_all, **result,
            })

    # ---- hand-off: everyone who passed `rank`, with or without an email

    handoff.write_csv(ranked, csv_path, source_list=f'finder/{run_id}')

    # ---- report

    ended = _now_iso()
    apify_kinds = ('roster_profile', 'profile_resolve', 'verify', 'catch_all_probe')
    cost = {
        'apify_usd': round(sum(budget.by_kind.get(k, 0.0) for k in apify_kinds), 4),
        'findymail_finds': sum(1 for p in found if p.email_source == 'findymail'),
        'prospeo_finds': sum(1 for p in found if p.email_source == 'prospeo'),
        'anymailfinder_finds': sum(1 for p in found if p.email_source == 'anymailfinder'),
        'total_usd': round(budget.spent_usd, 4),
    }

    roster_counts: dict[str, int] = {}
    for p in people:
        roster_counts[p.account.domain] = roster_counts.get(p.account.domain, 0) + 1
    picked_counts: dict[str, int] = {}
    emailable_counts: dict[str, int] = {}
    for p in ranked:
        picked_counts[p.account.domain] = picked_counts.get(p.account.domain, 0) + 1
        if p.email:
            emailable_counts[p.account.domain] = emailable_counts.get(p.account.domain, 0) + 1
    account_stats = [
        {'domain': a.domain, 'roster': roster_counts.get(a.domain, 0),
         'picked': picked_counts.get(a.domain, 0),
         'emailable': emailable_counts.get(a.domain, 0)}
        for a in picked_accounts
    ]

    conventions_used = {a.domain: a.email_convention for a in picked_accounts
                         if a.email_convention}
    conventions_used.update(learned_conventions)

    extra = {
        'csv': csv_path,
        'finds_jsonl': jsonl_path,
        'budget': budget.to_dict(),
        'accounts': account_stats,
        'conventions': conventions_used,
        'catch_all': catch_all_map,
        'attio_writes': attio_writes,
    }

    report_path = None
    report_dict = report_mod.build_report(
        tool='finder', label=label, ledger=ledger, started=started, ended=ended,
        cost=cost, applied=apply, extra=extra)
    if not no_report:
        report_path, report_dict = report_mod.write_report(
            tool='finder', label=label, ledger=ledger, started=started, ended=ended,
            cost=cost, applied=apply, extra=extra, directory=directory)

    print(ledger.render())

    balanced = ledger.balanced()
    report_ok = no_report or report_path is not None
    exit_code = 0 if (balanced and report_ok) else 1
    return exit_code, report_dict


# -------------------------------------------------------------------- CLI


BATCH_CAP = 25  # accounts per batch, the hard rule of 2026-09-15


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog='python3 -m tools.finder run')
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--accounts', type=int, help='pick N ICP accounts from Attio (25 at most)')
    target.add_argument('--account', type=str, help='run a single account by domain')
    parser.add_argument('--apply', action='store_true',
                         help='write to Attio; default is dry run')
    parser.add_argument('--label', type=str, default='batch')
    parser.add_argument('--cap-usd', type=float, default=None, dest='cap_usd',
                         help="override config.json's usd_per_run for this run")
    parser.add_argument('--demand', type=str, default=None,
                         help='path to a JSON lane-demand file')
    parser.add_argument('--fixtures', type=str, default=None,
                         help='replay mode: directory holding accounts_25.json, '
                              'zero network, every vendor client faked')
    parser.add_argument('--no-report', action='store_true', dest='no_report')
    args = parser.parse_args(argv)
    if args.accounts is not None and args.accounts > BATCH_CAP:
        # Luka, 2026-09-15: the loop works 25 accounts at a time, no more,
        # however far behind the daily KPI it is (decisions.md).
        parser.error(f'--accounts {args.accounts}: batches are {BATCH_CAP} accounts, no more '
                     f'(context/process/decisions.md, 2026-09-15); run more batches instead')
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    exit_code, _report = run_batch(
        accounts_n=args.accounts, account_domain=args.account, apply=args.apply,
        label=args.label, cap_usd=args.cap_usd, demand_path=args.demand,
        fixtures_dir=args.fixtures, no_report=args.no_report,
    )
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
