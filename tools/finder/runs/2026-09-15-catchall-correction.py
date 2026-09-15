"""
The 2026-09-15 catch-all correction. Originally pinned to the cohort's five
false positives; generalised the same day so it can also apply the sweep's
findings (`2026-09-15-catchall-sweep.py`) to any other domain the same
broken decider mislabelled — the correction logic is identical, only the
domain list changed.

WHY. Until 2026-09-15 `convention.probe_catch_all` decided "is this domain
accept-all?" from `sumitr_mardy~email-verifier`'s own accept-all flag. On
the cohort's five domains that flag said Yes while `vulnv~email-validator`
— the actor the finder actually grades people with — rejected all fifteen
random 12-character garbage locals thrown at them as invalid
(`2026-09-15-catchall-step0.json`). A server that rejects a mailbox nobody
owns is not accept-all. So those companies carried `catch_all = Yes` in
Attio, every person the finder resolved at them was graded `Catch-all`
off that company flag rather than off their own address, and the planner
then capped each account at one send a cycle. The dry sweep
(`2026-09-15-catchall-sweep-dry.json`) ran the same garbage control over
every OTHER company Attio held at `catch_all = Yes` and found the same
false positive on all of them: 21 domains, garbage rejected on every one,
33 Catch-all people who all re-verify valid.

WHAT THIS DOES, on `--apply`, for whichever domains it is given (Luka's
outcome rule, 2026-09-15 23:15):

  1. companies.catch_all = No on each one.
  2. every person at them whose `email_verification` is `Catch-all` is
     re-verified against vulnv — one check per address, one batched run —
     and rewritten Verified / Invalid / Unknown from vulnv's own verdict on
     their own address. Writing the select is what stamps the verification
     date: Attio sets the value entry's `active_from`, which is exactly
     what `tools/ingest/preflight.py:verification_age_days` reads to age a
     benched address.

The domain list comes from one of three sources, in this order:
  --domain <domain>          repeatable, an explicit list
  --domains-from <path>      a sweep-dry report JSON; takes every domain
                              whose `would_flip_to_no` is true
  (neither given)            the original pinned cohort of five, unchanged

It writes `<date>-<label>.json` (default label `catchall-correction`; pass
`--label` to route a sweep-apply run to its own report) with two ledger
stages, companies and people, both balanced, and prints before/after per
domain.

The reason vocabulary is defined here, not in `tools/finder/reasons.py`:
this is a one-off correction of existing records, not a station in the
five-station pipeline, and the pipeline's closed per-stage lists must not
grow codes no station can ever emit.

    python3 tools/finder/runs/2026-09-15-catchall-correction.py            # dry, cohort of 5
    python3 tools/finder/runs/2026-09-15-catchall-correction.py --apply     # writes, cohort of 5
    python3 tools/finder/runs/2026-09-15-catchall-correction.py \\
        --domains-from tools/finder/runs/2026-09-15-catchall-sweep-dry.json \\
        --label catchall-sweep-apply                                       # dry, the 21 swept domains
"""
from __future__ import annotations

import argparse
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
sys.path.insert(0, REPO)

from tools.finder.apify import ApifyClient                    # noqa: E402
from tools.finder.budget import Budget                        # noqa: E402
from tools.finder.config import load as load_config           # noqa: E402
from tools.finder.verify import _vulnv_verdict                # noqa: E402
from tools.ingest.attio import Attio                          # noqa: E402
from tools.ingest.ledger import Ledger                        # noqa: E402
from tools.ingest import report as report_mod                 # noqa: E402

DEFAULT_LABEL = 'catchall-correction'
DEFAULT_COHORT = [
    'renewinginc.com',
    'burkelycommunities.com',
    'tamresidential.com',
    'newportpacific.com',
    'koelbelco.com',
]


def domains_from_sweep_report(path: str) -> list[str]:
    """The domains a sweep-dry report proved should flip `catch_all` to
    `No` — i.e. the ones whose garbage control failed. Reads
    `report.would_flip_to_no` when present (the sweep already computed it);
    otherwise falls back to filtering `report.domains` for
    `would_flip_to_no: true`, so a differently-shaped report still works."""
    with open(path) as f:
        data = json.load(f)
    inner = data.get('report') or {}
    flip = inner.get('would_flip_to_no')
    if flip is not None:
        return list(flip)
    return [row['domain'] for row in inner.get('domains') or []
            if row.get('would_flip_to_no')]


REASONS = {
    'companies': frozenset({
        # no company record in Attio for this domain.
        'company:not_found',
        # the record is not flagged `catch_all = Yes` — nothing to correct,
        # and this script never touches a field it did not come to fix.
        'company:not_flagged',
        # dry run: the write was not made.
        'company:dry_run',
    }),
    'people': frozenset({
        # a Catch-all grade with no address to re-check.
        'person:no_email',
        # vulnv had nothing definite to say (`checked is False`, an
        # `error`, or no row joined back). Written `Unknown` — never left
        # `Catch-all`, which is a claim about a domain now known to be
        # false, and never guessed either way.
        'person:vulnv_unknown',
        # the verify run itself failed; nobody is regraded off a run that
        # never checked anything.
        'person:verify_run_failed',
        # dry run: the write was not made.
        'person:dry_run',
    }),
}
FLAGS = {'companies': frozenset(), 'people': frozenset()}


def person_email(record: dict) -> str | None:
    for entry in (record.get('values') or {}).get('email_addresses') or []:
        if entry.get('email_address'):
            return entry['email_address']
    return None


def person_name(record: dict) -> str:
    entries = (record.get('values') or {}).get('name') or []
    if not entries:
        return ''
    e = entries[0]
    return ' '.join(x for x in (e.get('first_name'), e.get('last_name')) if x)


def verification_active_from(record: dict) -> str | None:
    entries = (record.get('values') or {}).get('email_verification') or []
    return entries[0].get('active_from') if entries else None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true',
                    help='write to Attio (default: dry, read + verify only)')
    ap.add_argument('--cap-usd', type=float, default=1.0)
    ap.add_argument('--domain', action='append', default=[],
                    help='a domain to correct; repeatable')
    ap.add_argument('--domains-from', default=None,
                    help='a catchall-sweep-dry report JSON; corrects every '
                         'domain whose would_flip_to_no is true')
    ap.add_argument('--label', default=DEFAULT_LABEL,
                    help='run label -> report filename <date>-<label>.json')
    args = ap.parse_args(argv)

    if args.domain:
        domains = list(dict.fromkeys(args.domain))
    elif args.domains_from:
        domains = domains_from_sweep_report(args.domains_from)
    else:
        domains = list(DEFAULT_COHORT)
    if not domains:
        print('[correction] no domains to correct — nothing to do', file=sys.stderr)
        return 0

    cfg = load_config()
    budget = Budget(args.cap_usd, cfg['unit_cost_usd'])
    attio = Attio(dry_run=not args.apply)
    apify = ApifyClient()
    ledger = Ledger('finder', vocabulary=REASONS, flag_vocabulary=FLAGS)
    started = report_mod.now_iso()

    # ---- companies

    comp_stage = ledger.stage('companies')
    comp_stage.arrive(list(domains))

    records: dict[str, dict] = {}
    company_rows: list[dict] = []
    for domain in domains:
        record = attio.resolve_by('companies', 'domains', domain)
        if record is None:
            comp_stage.stop(domain, 'company:not_found')
            company_rows.append({'domain': domain, 'found': False})
            continue
        records[domain] = record
        before = Attio.value(record, 'catch_all')
        row = {'domain': domain, 'record_id': Attio.record_id(record),
               'catch_all_before': before, 'catch_all_after': before}
        company_rows.append(row)
        if before != 'Yes':
            comp_stage.stop(domain, 'company:not_flagged', detail=str(before))
            continue
        if not args.apply:
            comp_stage.stop(domain, 'company:dry_run')
            row['catch_all_after'] = 'No (would write)'
            continue
        attio.merge('companies', Attio.record_id(record), {'catch_all': 'No'})
        row['catch_all_after'] = 'No'
        comp_stage.pass_on(domain)

    # ---- people: everyone at these domains graded Catch-all

    ids = {Attio.record_id(r): d for d, r in records.items()}
    linked = attio.referencing('people', 'company', list(ids),
                               target_object='companies') if ids else []

    by_person_domain: dict[str, str] = {}
    catch_all_people: list[dict] = []
    before_counts: dict[str, dict[str, int]] = {d: {} for d in domains}
    for person in linked:
        domain = None
        for link in (person.get('values') or {}).get('company') or []:
            domain = ids.get(link.get('target_record_id'))
            if domain:
                break
        if domain is None:
            continue
        state = Attio.value(person, 'email_verification')
        before_counts[domain][str(state)] = before_counts[domain].get(str(state), 0) + 1
        if state == 'Catch-all':
            by_person_domain[Attio.record_id(person)] = domain
            catch_all_people.append(person)

    ppl_stage = ledger.stage('people')
    ppl_stage.arrive(catch_all_people)

    to_check = [(p, person_email(p)) for p in catch_all_people]
    checkable = [(p, e) for p, e in to_check if e]
    for person, email in to_check:
        if not email:
            ppl_stage.stop(person, 'person:no_email')

    verdicts: dict[str, str] = {}
    run_status = 'SKIPPED'
    if checkable:
        n = len(checkable)
        if budget.would_exceed('verify', n):
            print(f'[correction] REFUSED: {n} verify checks would exceed '
                  f'${args.cap_usd} cap', file=sys.stderr)
            return 2
        run = apify.run_actor(cfg['apify']['verifier_actor'],
                              {'emails': [e for _, e in checkable]})
        budget.charge('verify', n=n, usd=run.usd)
        run_status = run.status
        if run.status == 'SUCCEEDED':
            rows = {}
            for item in run.items:
                key = (item.get('input_email') or '').strip().lower()
                if key:
                    rows[key] = item
            for _, email in checkable:
                verdicts[email.strip().lower()] = _vulnv_verdict(rows.get(email.strip().lower()))

    people_rows: list[dict] = []
    after_counts: dict[str, dict[str, int]] = {d: dict(before_counts[d]) for d in domains}

    for person, email in checkable:
        pid = Attio.record_id(person)
        domain = by_person_domain[pid]
        row = {'record_id': pid, 'domain': domain, 'name': person_name(person),
               'email': email, 'before': 'Catch-all'}
        people_rows.append(row)

        if run_status != 'SUCCEEDED':
            row['after'] = 'Catch-all (unchanged)'
            row['verdict'] = 'run_failed'
            ppl_stage.stop(person, 'person:verify_run_failed', detail=run_status)
            continue

        verdict = verdicts.get(email.strip().lower(), 'unknown')
        row['verdict'] = verdict
        new_state = {'valid': 'Verified', 'invalid': 'Invalid'}.get(verdict, 'Unknown')
        row['after'] = new_state

        if not args.apply:
            row['after'] = f'{new_state} (would write)'
            ppl_stage.stop(person, 'person:dry_run', detail=new_state)
            continue

        attio.merge('people', pid, {'email_verification': new_state})
        after_counts[domain]['Catch-all'] = after_counts[domain].get('Catch-all', 1) - 1
        after_counts[domain][new_state] = after_counts[domain].get(new_state, 0) + 1
        if verdict == 'unknown':
            ppl_stage.stop(person, 'person:vulnv_unknown')
        else:
            ppl_stage.pass_on(person)

    # ---- read back the verification date Attio stamped on the writes

    if args.apply and people_rows:
        written = [r['record_id'] for r in people_rows if not r['after'].endswith(')')]
        fresh = attio.by_ids('people', written) if written else {}
        for row in people_rows:
            record = fresh.get(row['record_id'])
            if record is not None:
                row['verification_date'] = verification_active_from(record)
                row['read_back'] = Attio.value(record, 'email_verification')

    # ---- report

    ended = report_mod.now_iso()
    extra = {
        'why': (f"sumitr_mardy~email-verifier's accept-all flag mislabelled these "
                f"{len(domains)} domain(s) catch-all; vulnv's garbage-address "
                "control rejected every garbage local it was sent on the same "
                "domains. Not catch-all. See 2026-09-15-catchall-step0.json "
                "(cohort) and 2026-09-15-catchall-sweep-dry.json (sweep)."),
        'domains': domains,
        'companies': company_rows,
        'people': people_rows,
        'before_counts': before_counts,
        'after_counts': after_counts if args.apply else None,
        'vulnv_run_status': run_status,
        'budget': budget.to_dict(),
    }
    path, report = report_mod.write_report(
        tool='finder', label=args.label, ledger=ledger, started=started, ended=ended,
        cost=budget.to_dict(), applied=args.apply, extra=extra)

    # ---- print

    mode = 'APPLIED' if args.apply else 'DRY'
    print(f'\n[{mode}] catch-all correction, {len(domains)} domain(s)\n')
    width = max(len(d) for d in domains)
    print(f'{"domain".ljust(width)}  catch_all      people before                people after')
    for row in company_rows:
        d = row['domain']
        b = ', '.join(f'{k} {v}' for k, v in sorted(before_counts[d].items()))
        a = (', '.join(f'{k} {v}' for k, v in sorted(after_counts[d].items()) if v)
             if args.apply else '(dry)')
        print(f'{d.ljust(width)}  {row.get("catch_all_before")} -> '
              f'{row.get("catch_all_after")}   {b}   |   {a}')
    print()
    for name, stage in ledger._stages.items():
        arrived, passed, stopped = (len(stage._arrived), len(stage._passed),
                                    len(stage._stopped))
        ok = 'BALANCED' if arrived == passed + stopped else 'UNBALANCED'
        print(f'{name}: arrived {arrived}  passed {passed}  stopped {stopped}  {ok}')
    by_reason: dict[str, int] = {}
    for stop in ledger._stages['people']._stopped:
        by_reason[stop.reason] = by_reason.get(stop.reason, 0) + 1
    for reason, n in sorted(by_reason.items()):
        print(f'  {reason}  ({n})')
    print(f'\nspend ${budget.spent_usd:.4f}   report {path}')
    return 0 if report['balanced'] else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
