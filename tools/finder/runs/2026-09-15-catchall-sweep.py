"""
The 2026-09-15 catch-all sweep — DRY, read-only, no Attio write of any kind.

The cohort's five `catch_all = Yes` companies were false positives (see
`2026-09-15-catchall-correction.py`). The same broken decider —
`sumitr_mardy~email-verifier`'s accept-all flag — stamped every OTHER
company Attio holds at `catch_all = Yes`. This asks the new control about
each of them: three random 12-character garbage locals per domain through
`vulnv~email-validator`, via `convention.probe_catch_all` itself, so the
sweep measures the shipped code path and not a copy of it.

It reports, per domain: the control's verdict, whether it would flip to
`No`, how many people at that company are currently graded `Catch-all` (the
size of the prize — those are the rows the planner caps at one send an
account per cycle), and what those addresses would be regraded to.

That last column is the POSITIVE half of the control, and it is what makes
the negative half mean anything. "vulnv rejected three garbage locals" only
proves the domain discriminates if vulnv also ACCEPTS something on the same
domain in the same window — otherwise a verifier that simply rejects every
address it has never seen would look identical. So this also re-checks each
domain's real Catch-all addresses, read-only, and reports both halves side
by side. A domain where garbage comes back invalid and real mailboxes come
back valid is discriminating, and is not accept-all.

It writes NOTHING to Attio. Luka's OK is what turns this list into writes.

Domains already corrected by `2026-09-15-catchall-correction.py` are
skipped. `--cap-usd` (default 2.0) is a hard refusal, not a soft cap: if
three checks per domain across the whole list would exceed it, the sweep
stops and reports rather than probing a partial list.

    python3 tools/finder/runs/2026-09-15-catchall-sweep.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
RUNS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)

from tools.finder import convention                           # noqa: E402
from tools.finder.apify import ApifyClient                    # noqa: E402
from tools.finder.budget import Budget                        # noqa: E402
from tools.finder.config import load as load_config           # noqa: E402
from tools.ingest.attio import Attio                          # noqa: E402
from tools.ingest import report as report_mod                 # noqa: E402
from tools.ingest.ledger import Ledger                        # noqa: E402
from tools.finder import verify as verify_mod                 # noqa: E402

LABEL = 'catchall-sweep-dry'
ALREADY_CORRECTED = {
    'renewinginc.com', 'burkelycommunities.com', 'tamresidential.com',
    'newportpacific.com', 'koelbelco.com',
}

REASONS = {
    'domains': frozenset({
        # the control proved the domain accept-all after all — the stored
        # `Yes` stands, nothing to flip.
        'sweep:confirmed_catch_all',
        # the control came back inconclusive (vulnv errored or nothing
        # joined back, and it rejected none of the three) — a retry
        # candidate, never a verdict, and never a flip.
        'sweep:unknown',
        # the control run itself failed outright.
        'sweep:control_failed',
        # the domain was not probed at all (budget refusal).
        'sweep:not_probed',
    }),
}
FLAGS = {'domains': frozenset()}


def stamping_runs() -> dict[str, list[str]]:
    """`{domain: [run_id, ...]}` for every 2026-09-15 finder run report that
    wrote `catch_all: 'Yes'` onto a company. Provenance only — Attio is the
    authority on what is flagged today, and this just names which run put it
    there."""
    out: dict[str, list[str]] = {}
    for name in sorted(os.listdir(RUNS)):
        if not name.startswith('2026-09-15-') or not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(RUNS, name)) as f:
                report = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        for write in (report.get('report') or {}).get('attio_writes') or []:
            if write.get('catch_all') == 'Yes' and write.get('domain'):
                out.setdefault(write['domain'], []).append(report.get('run_id') or name)
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--cap-usd', type=float, default=2.0)
    args = ap.parse_args(argv)

    cfg = load_config()
    attio = Attio(dry_run=True)
    apify = ApifyClient()
    started = report_mod.now_iso()

    flagged = attio.query('companies', {'catch_all': 'Yes'})
    by_domain: dict[str, dict] = {}
    for record in flagged:
        for entry in (record.get('values') or {}).get('domains') or []:
            domain = entry.get('domain')
            if domain:
                by_domain[domain] = record
                break

    targets = sorted(d for d in by_domain if d not in ALREADY_CORRECTED)
    provenance = stamping_runs()

    # ---- how many Catch-all people each one holds

    ids = {Attio.record_id(by_domain[d]): d for d in targets}
    linked = attio.referencing('people', 'company', list(ids),
                               target_object='companies') if ids else []
    catch_all_people: dict[str, int] = {d: 0 for d in targets}
    all_people: dict[str, int] = {d: 0 for d in targets}
    for person in linked:
        domain = None
        for link in (person.get('values') or {}).get('company') or []:
            domain = ids.get(link.get('target_record_id'))
            if domain:
                break
        if domain is None:
            continue
        all_people[domain] += 1
        if Attio.value(person, 'email_verification') == 'Catch-all':
            catch_all_people[domain] += 1

    # ---- the control

    checks = len(targets) * convention.CONTROL_LOCALS
    estimate = cfg['unit_cost_usd']['catch_all_probe'] * checks
    budget = Budget(args.cap_usd, cfg['unit_cost_usd'])
    refused = estimate > args.cap_usd
    evidence: dict = {}
    verdicts: dict[str, str] = {}
    if targets and not refused:
        verdicts = convention.probe_catch_all(
            targets, apify=apify, config=cfg, budget=budget, evidence=evidence)

    # ---- positive half of the control: the real addresses on those domains

    real_by_domain: dict[str, list[tuple[str, str]]] = {d: [] for d in targets}
    for person in linked:
        if Attio.value(person, 'email_verification') != 'Catch-all':
            continue
        domain = None
        for link in (person.get('values') or {}).get('company') or []:
            domain = ids.get(link.get('target_record_id'))
            if domain:
                break
        if domain is None:
            continue
        for entry in (person.get('values') or {}).get('email_addresses') or []:
            if entry.get('email_address'):
                real_by_domain[domain].append(
                    (Attio.record_id(person), entry['email_address']))
                break

    real_addresses = [(d, pid, e) for d in targets for pid, e in real_by_domain[d]]
    real_verdicts: dict[str, str] = {}
    real_run_status = 'SKIPPED'
    if real_addresses and not refused:
        if budget.would_exceed('verify', len(real_addresses)):
            print(f'[sweep] positive control skipped: {len(real_addresses)} checks '
                  f'would exceed the ${args.cap_usd} cap', file=sys.stderr)
        else:
            run = apify.run_actor(cfg['apify']['verifier_actor'],
                                  {'emails': [e for _, _, e in real_addresses]})
            budget.charge('verify', n=len(real_addresses), usd=run.usd)
            real_run_status = run.status
            if run.status == 'SUCCEEDED':
                rows_by_email = {}
                for item in run.items:
                    key = (item.get('input_email') or '').strip().lower()
                    if key:
                        rows_by_email[key] = item
                for _, _, email in real_addresses:
                    key = email.strip().lower()
                    real_verdicts[key] = verify_mod._vulnv_verdict(rows_by_email.get(key))

    would_become: dict[str, dict[str, int]] = {d: {} for d in targets}
    for domain, _pid, email in real_addresses:
        verdict = real_verdicts.get(email.strip().lower(), 'unknown')
        state = {'valid': 'Verified', 'invalid': 'Invalid'}.get(verdict, 'Unknown')
        would_become[domain][state] = would_become[domain].get(state, 0) + 1

    ledger = Ledger('finder', vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = ledger.stage('domains')
    stage.arrive(list(targets))

    rows: list[dict] = []
    for domain in targets:
        verdict = verdicts.get(domain)
        row = {
            'domain': domain,
            'record_id': Attio.record_id(by_domain[domain]),
            'name': Attio.value(by_domain[domain], 'name'),
            'attio_catch_all': 'Yes',
            'control': verdict or 'not probed',
            'garbage_verdicts': (evidence.get(domain) or {}).get('verdicts'),
            'would_flip_to_no': verdict == 'No',
            'catch_all_people': catch_all_people.get(domain, 0),
            'people_total': all_people.get(domain, 0),
            # the positive half: what those same Catch-all addresses come
            # back as when re-checked against vulnv right now.
            'would_become': would_become.get(domain, {}),
            'discriminates': (verdict == 'No'
                              and would_become.get(domain, {}).get('Verified', 0) > 0),
            'stamped_by': provenance.get(domain, []),
        }
        rows.append(row)
        if verdict == 'No':
            stage.pass_on(domain)          # "passed" = would be corrected
        elif verdict == 'Yes':
            stage.stop(domain, 'sweep:confirmed_catch_all')
        elif verdict == 'Error':
            stage.stop(domain, 'sweep:control_failed')
        elif verdict == 'Unknown':
            stage.stop(domain, 'sweep:unknown')
        else:
            stage.stop(domain, 'sweep:not_probed',
                       detail=f'estimate ${estimate:.4f} over cap ${args.cap_usd}')

    ended = report_mod.now_iso()
    flip = [r for r in rows if r['would_flip_to_no']]
    extra = {
        'dry': True,
        'attio_writes': 'NONE — this sweep never writes. Luka\'s OK turns it into writes.',
        'cap_usd': args.cap_usd,
        'checks_planned': checks,
        'estimate_usd': round(estimate, 4),
        'refused_over_cap': refused,
        'skipped_already_corrected': sorted(ALREADY_CORRECTED),
        'domains': rows,
        'would_flip_to_no': [r['domain'] for r in flip],
        'catch_all_people_freed': sum(r['catch_all_people'] for r in flip),
        'would_become_verified': sum(r['would_become'].get('Verified', 0) for r in flip),
        'would_become_invalid': sum(r['would_become'].get('Invalid', 0) for r in flip),
        'would_become_unknown': sum(r['would_become'].get('Unknown', 0) for r in flip),
        'positive_control_run_status': real_run_status,
        'domains_proven_discriminating': [r['domain'] for r in rows if r['discriminates']],
        'budget': budget.to_dict(),
    }
    path, report = report_mod.write_report(
        tool='finder', label=LABEL, ledger=ledger, started=started, ended=ended,
        cost=budget.to_dict(), applied=False, extra=extra)

    print(f'\n[DRY] catch-all sweep: {len(targets)} companies flagged catch_all=Yes '
          f'in Attio (excluding the 5 already corrected)')
    if refused:
        print(f'REFUSED: {checks} checks would cost ~${estimate:.4f}, '
              f'over the ${args.cap_usd} cap. Nothing probed.')
    print()
    width = max((len(r['domain']) for r in rows), default=10)
    print(f'{"domain".ljust(width)}  garbage  flip?  Catch-all  would become')
    for row in rows:
        flip_s = 'YES' if row['would_flip_to_no'] else '-'
        became = ', '.join(f'{k} {v}' for k, v in sorted(row['would_become'].items())) or '-'
        print(f'{row["domain"].ljust(width)}  {str(row["control"]).ljust(7)}  '
              f'{flip_s.ljust(5)}  {str(row["catch_all_people"]).rjust(9)}  {became}')
    print(f'\nwould flip to No: {len(flip)} of {len(rows)}   '
          f'Catch-all people freed: {extra["catch_all_people_freed"]} '
          f'(-> {extra["would_become_verified"]} Verified, '
          f'{extra["would_become_invalid"]} Invalid, '
          f'{extra["would_become_unknown"]} Unknown)')
    print(f'domains proven discriminating (garbage rejected AND a real address accepted): '
          f'{len(extra["domains_proven_discriminating"])} of {len(rows)}')
    arrived = len(stage._arrived)
    print(f'domains: arrived {arrived}  passed {len(stage._passed)}  '
          f'stopped {len(stage._stopped)}  '
          f'{"BALANCED" if arrived == len(stage._passed) + len(stage._stopped) else "UNBALANCED"}')
    print(f'spend ${budget.spent_usd:.4f} of ${args.cap_usd} cap   report {path}')
    return 0 if report['balanced'] else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
