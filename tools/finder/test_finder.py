"""
Tests for the spine (unit U1): `models.py`, `reasons.py`, `budget.py`,
`accounts.py`'s `pick()`, `handoff.py`, and one full `--fixtures` dry batch
over the whole five-station pipeline. Stdlib only, no network:

    python3 -m tools.finder.test_finder

Same FAILURES-list style as `tools/ingest/test_ledger.py`.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile

from .accounts import pick
from .budget import Budget
from .handoff import CSV_COLUMNS, FindSink, write_csv
from .models import Account, Find, Person, bare_domain, split_name
from .reasons import FINDER_STAGES, FLAGS, REASONS
from .run import run_batch

FAILURES: list[str] = []
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# --------------------------------------------------------------- models.py


def test_bare_domain() -> None:
    check("strips scheme and www", bare_domain('https://www.Acme.com/'), 'acme.com')
    check("strips path", bare_domain('acme.com/careers?x=1'), 'acme.com')
    check("blank is None", bare_domain(''), None)
    check("None is None", bare_domain(None), None)
    check("no dot is None", bare_domain('localhost'), None)
    check("ueniweb subdomain dropped", bare_domain('mysite.ueniweb.com'), None)
    check("ueniweb with scheme dropped", bare_domain('https://other.UENIWEB.com/'), None)
    check("bare host unchanged", bare_domain('sub.acme.com'), 'sub.acme.com')


def test_split_name() -> None:
    check("credential suffix stripped", split_name('Jane', 'Doe, CPM'), ('Jane', 'Doe'))
    check("non-letters stripped", split_name('Jane2', "O'Bri3n"), ('Jane', "O'Brin"))
    check("hyphen and apostrophe kept", split_name('Anne-Marie', "O'Brien"),
          ('Anne-Marie', "O'Brien"))
    check("blank in, blank out", split_name('', ''), ('', ''))
    check("case preserved", split_name('JANE', 'doe'), ('JANE', 'doe'))


# --------------------------------------------------------------- budget.py


def test_budget() -> None:
    budget = Budget(10.0, {'widget': 2.0})
    check("estimate is unit_cost * n", budget.estimate('widget', 3), 6.0)
    check("unknown kind estimates to 0", budget.estimate('mystery', 5), 0.0)
    check("not exceeded yet", budget.would_exceed('widget', 3), False)
    budget.charge('widget', n=3)
    check("spent tracks the estimate", budget.spent_usd, 6.0)
    check("by_kind tracks the estimate", budget.by_kind['widget'], 6.0)
    check("not exceeded at exactly the cap", budget.would_exceed('widget', 2), False)
    check("would exceed one past the cap", budget.would_exceed('widget', 3), True)
    check("not exceeded yet (exceeded())", budget.exceeded(), False)
    budget.charge('widget', n=1, usd=10.0)  # an explicit usd wins over the estimate
    check("explicit usd overrides the estimate", budget.spent_usd, 16.0)
    check("now over the cap", budget.exceeded(), True)
    check("to_dict shape", budget.to_dict(),
          {'cap_usd': 10.0, 'spent_usd': 16.0, 'by_kind': {'widget': 16.0}})


# --------------------------------------------------------------- Person.ledger_id


def test_person_ledger_id() -> None:
    account_a = Account(record_id='r1', name='Acme', domain='acme.com', linkedin=None,
                         employee_range=None, sub_niche=[], sweep_state=None,
                         catch_all=None, email_convention=None)
    account_b = Account(record_id='r2', name='Beta', domain='beta.com', linkedin=None,
                         employee_range=None, sub_niche=[], sweep_state=None,
                         catch_all=None, email_convention=None)

    with_urn = Person(account=account_a, first_name='Jane', last_name='Doe', urn='ACwAA1')
    check("urn-based id", with_urn.ledger_id, 'person:acme.com:ACwAA1')

    same_urn_twice = Person(account=account_a, first_name='Jane', last_name='Doe', urn='ACwAA1')
    check("stable: same person, same id", same_urn_twice.ledger_id, with_urn.ledger_id)

    same_urn_other_account = Person(account=account_b, first_name='Jane', last_name='Doe',
                                     urn='ACwAA1')
    check("unique: same urn, different account", same_urn_other_account.ledger_id != with_urn.ledger_id,
          True)

    no_urn = Person(account=account_a, first_name='John', last_name='Q Smith')
    check("falls back to slugified name", no_urn.ledger_id, 'person:acme.com:john-q-smith')

    no_urn_again = Person(account=account_a, first_name='John', last_name='Q Smith')
    check("stable fallback id", no_urn_again.ledger_id, no_urn.ledger_id)

    different_name = Person(account=account_a, first_name='Jack', last_name='Q Smith')
    check("unique: different name, same account",
          different_name.ledger_id != no_urn.ledger_id, True)


# --------------------------------------------------------------- accounts.pick


class FakeAttio:
    """Only `query` / `referencing` / `merge`, exactly what `accounts.py`
    promises to call against — plus `dry_run`, which `write_company_facts`
    reads. `query` applies a best-effort filter: a leaf condition on a field
    the fixture record doesn't model at all is treated as always-true (this
    fixture's companies carry no `niche` value at all — only `employee_range`
    is meant to be exercised), so `rec-wrongsize` is excluded on
    `employee_range` alone, exactly like the real ICP query would exclude it.
    """

    def __init__(self, companies: list[dict], people: list[dict]):
        self._data = {'companies': companies, 'people': people}
        self.dry_run = True
        self.merge_calls: list[tuple[str, str, dict]] = []

    @staticmethod
    def _value(record: dict, field: str):
        entries = (record.get('values') or {}).get(field)
        if not entries:
            return None
        first = entries[0]
        return first.get('value') or (first.get('option') or {}).get('title')

    def _matches(self, record: dict, filt) -> bool:
        if not filt:
            return True
        if '$and' in filt:
            return all(self._matches(record, f) for f in filt['$and'])
        if '$or' in filt:
            return any(self._matches(record, f) for f in filt['$or'])
        for field, cond in filt.items():
            want = cond['$eq'] if isinstance(cond, dict) and '$eq' in cond else cond
            if field not in (record.get('values') or {}):
                continue  # the fixture doesn't model this attribute at all
            if self._value(record, field) != want:
                return False
        return True

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        return [r for r in self._data.get(obj, []) if self._matches(r, filter)]

    def resolve_by(self, obj: str, attribute: str, value: str) -> dict | None:
        found = self.query(obj, {attribute: value}, limit=2)
        return found[0] if found else None

    def referencing(self, obj: str, attribute: str, ids,
                     target_object: str = 'people') -> list[dict]:
        wanted = set(ids)
        out = []
        for record in self._data.get(obj, []):
            for link in (record.get('values') or {}).get(attribute) or []:
                if link.get('target_record_id') in wanted and \
                        link.get('target_object') == target_object:
                    out.append(record)
                    break
        return out

    def merge(self, obj: str, record_id: str, values: dict) -> dict | None:
        self.merge_calls.append((obj, record_id, values))
        return None


def _load_json(name: str):
    with open(os.path.join(_FIXTURES, name)) as f:
        return json.load(f)


def test_pick_ordering() -> None:
    companies = _load_json('attio_accounts.json')
    people = _load_json('attio_company_people.json')
    attio = FakeAttio(companies, people)

    result = pick(attio, 5)
    domains = [a.domain for a in result]
    # rec-b/rec-tie1/rec-tie2 tie at 0 verified people, broken by record_id;
    # rec-z has 1, rec-a has 2 — fewest free verified people first.
    # rec-nolinkedin, rec-nodomain, rec-ueni (a *.ueniweb.com subdomain) and
    # rec-wrongsize (employee_range outside the ICP bands) never qualify at all.
    check("pick(5) ordering", domains,
          ['bright.test', 'tie1.test', 'tie2.test', 'zephyr.test', 'acme.test'])

    check("pick(3) takes the first 3 of that order",
          [a.domain for a in pick(attio, 3)], ['bright.test', 'tie1.test', 'tie2.test'])

    by_domain = {a.domain: a for a in result}
    check("known email_convention carried onto the Account",
          by_domain['acme.test'].email_convention, 'flast')
    check("blank email_convention reads as None",
          by_domain['bright.test'].email_convention, None)
    check("known catch_all carried onto the Account",
          by_domain['bright.test'].catch_all, 'No')
    check("company linkedin URL keeps www.",
          by_domain['acme.test'].linkedin, 'https://www.linkedin.com/company/acme')

    check("excluded accounts never appear", 'nolinkedin.test' in domains, False)
    check("excluded accounts never appear (no domain)", 'nodomain.test' in domains, False)
    check("ueniweb subdomain excluded", 'mysite.ueniweb.com' in domains, False)
    check("wrong-size account excluded", 'toobig.test' in domains, False)

    check("pick(0) is empty", pick(attio, 0), [])


# --------------------------------------------------------------- handoff.py


def test_write_csv() -> None:
    account = Account(record_id='r1', name='Acme Realty', domain='acme.com', linkedin=None,
                       employee_range='11-50', sub_niche=[], sweep_state=None,
                       catch_all=None, email_convention=None)
    person = Person(account=account, first_name='Jane', last_name='Doe',
                     job_title='Property Manager', target_level='L1', role_type='Property Management',
                     slice='Ops/L1/sales', email='jane.doe@partnersite.com',
                     email_verification='Verified', bench=True)

    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'nested', 'out.csv')
        write_csv([person], path, source_list='finder/2026-09-14-test')
        with open(path, newline='') as f:
            reader = csv.DictReader(f)
            check("column order is exactly CSV_COLUMNS", tuple(reader.fieldnames), CSV_COLUMNS)
            rows = list(reader)
        check("one row written", len(rows), 1)
        row = rows[0]
        check("company_domain is the ACCOUNT's domain, never the email's off-domain host",
              row['company_domain'], 'acme.com')
        check("email kept even though off-domain", row['email'], 'jane.doe@partnersite.com')
        check("bench written lowercase true", row['bench'], 'true')

    # A person with bench=False (the default) writes 'false', not 'False'.
    person2 = Person(account=account, first_name='No', last_name='Email')
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'out2.csv')
        write_csv([person2], path, source_list='finder/test')
        with open(path, newline='') as f:
            row = list(csv.DictReader(f))[0]
        check("bench false written lowercase", row['bench'], 'false')
        check("no email writes an empty string, not None", row['email'], '')


def test_findsink_roundtrip() -> None:
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'finds.jsonl')
        sink = FindSink(path)
        f1 = Find(person_id='person:acme.com:u1', vendor='findymail', verdict='found',
                  email='jane@acme.com', credits=1, http_status=200)
        f2 = Find(person_id='person:acme.com:u2', vendor='prospeo', verdict='not_found')
        sink.append(f1)
        sink.append(f2)
        sink.close()

        with open(path) as fh:
            lines = [json.loads(line) for line in fh if line.strip()]
        check("two lines written", len(lines), 2)
        check("first find round-trips", lines[0],
              {'person_id': 'person:acme.com:u1', 'vendor': 'findymail', 'verdict': 'found',
               'email': 'jane@acme.com', 'detail': '', 'credits': 1, 'off_domain': False,
               'http_status': 200})
        check("second find round-trips", lines[1],
              {'person_id': 'person:acme.com:u2', 'vendor': 'prospeo', 'verdict': 'not_found',
               'email': None, 'detail': '', 'credits': 0, 'off_domain': False,
               'http_status': None})


# --------------------------------------------------------------- vocabulary shape


def test_vocabulary_shape() -> None:
    check("REASONS and FLAGS cover exactly the five stages",
          set(REASONS) == set(FLAGS) == set(FINDER_STAGES), True)
    for stage in FINDER_STAGES:
        for reason in REASONS[stage]:
            check(f"reason '{reason}' is namespaced sensibly",
                  ':' in reason, True)


# --------------------------------------------------------------- full dry batch


def test_fixtures_dry_batch() -> None:
    with tempfile.TemporaryDirectory() as runs_dir:
        exit_code, report = run_batch(
            accounts_n=25, account_domain=None, apply=False, label='test-dry-batch',
            fixtures_dir=_FIXTURES, runs_directory=runs_dir,
        )
        check("exit code is 0", exit_code, 0)
        check("report balanced", report['balanced'], True)
        check("no unbalanced stages listed", report['unbalanced'], [])

        stage_names = [s['name'] for s in report['stages']]
        check("all five stages present, in order", stage_names, list(FINDER_STAGES))

        for stage in report['stages']:
            for stop in stage['stopped']:
                check(f"{stage['name']} stop reason '{stop['reason']}' is in the closed list",
                      stop['reason'] in REASONS[stage['name']], True)

        by_name = {s['name']: s for s in report['stages']}
        check("roster arrived 25", by_name['roster']['arrived'], 25)
        check("roster passed 23 (2 stopped: Engaged + empty)", by_name['roster']['passed'], 23)
        check("rank arrived 115 (23 accounts x 5 roster rows)", by_name['rank']['arrived'], 115)
        check("rank passed 92 (4 clean slices x 23 accounts)", by_name['rank']['passed'], 92)
        check("convention arrived 92", by_name['convention']['arrived'], 92)
        check("convention passed 48 (12 patterned accounts x 4)",
              by_name['convention']['passed'], 48)
        check("finders arrived 44 (the convention misses)", by_name['finders']['arrived'], 44)
        check("finders passed 0 (fixture vendors always miss)", by_name['finders']['passed'], 0)
        check("verify arrived 48 (convention's 48 passes)", by_name['verify']['arrived'], 48)
        check("verify passed 40 (10 non-catch-all patterned accounts x 4)",
              by_name['verify']['passed'], 40)

        check("hand-off CSV was written", os.path.exists(report['report']['csv']), True)
        with open(report['report']['csv'], newline='') as f:
            rows = list(csv.DictReader(f))
        check("CSV holds every person who passed rank (92)", len(rows), 92)
        check("finds JSONL exists (even with nothing found)",
              os.path.exists(report['report']['finds_jsonl']), True)

        report_files = [f for f in os.listdir(runs_dir) if f.endswith('.json')]
        check("exactly one report file written", len(report_files), 1)


TESTS = (
    test_bare_domain, test_split_name, test_budget, test_person_ledger_id,
    test_pick_ordering, test_write_csv, test_findsink_roundtrip,
    test_vocabulary_shape, test_fixtures_dry_batch,
)


def main() -> int:
    for fn in TESTS:
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} finder spine tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
