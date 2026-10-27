"""
Research CLI.

    python3 -m tools.research prepare identify --from context/strategy/data-hook-drafts-batch-4.json --label batch-4
    python3 -m tools.research prepare identify --run 2026-09-14-batch-4
    python3 -m tools.research ingest   identify tools/research/runs/2026-09-14-batch-4/responses/identify-01.json --run 2026-09-14-batch-4
    python3 -m tools.research ingest   identify tools/research/runs/RUN_ID/responses/identify-*.json --run RUN_ID
    # `ingest` takes one response FILE per batch (a shell glob works) — each
    # file holds ONE {"stage":...,"batch":n,"people":[...]} object, exactly
    # what `identify`/`write`/`judge`'s prompt asks the model to write, one
    # file per `prepare()`-generated prompt. A batch with no file supplied
    # is accounted for as that stage's own `..:unparseable_response` stop,
    # never a crash (see `_load_responses` below).
    python3 -m tools.research stamp    --run 2026-09-14-batch-4
    python3 -m tools.research stamp    --run 2026-09-14-batch-4 --apply
    python3 -m tools.research report   --run 2026-09-14-batch-4
    python3 -m tools.research acceptance --run 2026-09-14-batch-4 --against context/strategy/data-hook-drafts-batch-4.json
    python3 -m tools.research listings prepare --accounts FILE --label L    # listing researcher, listings.py
    python3 -m tools.research listings ingest RESPONSES... --run RUN_ID
    python3 -m tools.research openers prepare --facts FACTS.json --people FILE --label L [--copy FILE]
    python3 -m tools.research openers ingest RESPONSES... --run RUN_ID         # sales openers, openers.py
    python3 -m tools.research openers stamp --run RUN_ID [--apply]
    python3 -m tools.research hiring --cohort F [--cohort F ...] --label <L>-hiring [--cap-usd 0.05] [--apply]
                                                                               # hiring signal, hiring.py (treg, PAYG)

`prepare` is the only command that can start a fresh run (`--from`, no
`--run`): it runs intake then discover over the source file, then calls the
requested stage's `prepare()` — `identify` by default, since that's the
first model stage a fresh run needs prompts for. `prepare <stage> --run
RUN_ID` with no `--from` resumes an existing run and only prepares that one
stage — used to re-prepare a stage, or to move on to the next one once its
`ingest` has landed.

`identify`, `write` and `judge` are lazy-imported inside the branch that
actually needs them, so this CLI stays usable — `stamp`, `report`, and the
intake/discover half of `prepare` — before those units land. Nothing here
writes anywhere except `stamp --apply`; every other command is read-only by
construction (no `--apply` flag exists on it to pass).

`ingest identify` also runs the `tier` rule (tier.py) over every person it
just moved to 'identified', in the same command and the same ledger — tier
has no prompt/response of its own (reasons.RESEARCH_STAGES puts it right
after identify), and nothing else in this CLI ever calls it, so skipping this
step would leave every identified person stuck at status 'identified'
forever: `prepare write`'s eligibility filter is status 'tiered', and angle
assignment (angles.py) already happens inside `write.prepare()` itself, per
person, once a batch is chunked — there is no separate 'angle' CLI stage to
wire in.

`prepare <stage>` never prints nothing: it prints every prompt path it wrote,
or, when a stage's own eligibility filter leaves nobody to prepare, the
stage's stop table (every person's current status, and every stopped
person's reason) and exits 1 — a silent zero-prompt run is exactly the defect
that hid the missing tier step above.

`report` and `acceptance` follow the same rule: both print this run's stage
table (arrived/passed/stopped, summed across every report this run has
persisted so far) before anything else, and `acceptance` also prints its
verdict line and all four gate results — a bare "balanced: true" from an
empty ledger (report/acceptance run no stage themselves) is exactly as
silent a failure mode as `prepare`'s zero-prompt case.

`--batch-size` has no CLI-wide default (`None`): when the caller doesn't
pass it, each stage module's own `prepare()` default wins — identify
defaults to 5 (its prompt carries every evidence hit's full text and hit
81 KB for 10 people, silently dropping the last one), write and judge stay
at 10 (their prompts carry no evidence text and stayed under 3 KB for the
same people). See identify.py/write.py/judge.py's `prepare()` docstrings.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from ..ingest.attio import Attio
from ..ingest.report import now_iso, write_report
from .discover import discover
from .exa import Exa
from .intake import enrich_from_attio, intake, parse_source
from .reasons import ledger as new_ledger
from .state import find_run, open_run, slug


def _read_json(path: str):
    with open(path) as f:
        return json.load(f)


_BATCH_SUFFIX_RE = re.compile(r'-(\d+)\.json$')


def _batch_num_from_path(path: str) -> int | None:
    m = _BATCH_SUFFIX_RE.search(os.path.basename(path))
    return int(m.group(1)) if m else None


def _load_responses(paths: list[str], batch_count: int) -> list:
    """Assembles the `[batch 1 response, batch 2 response, ...]` list
    `identify.ingest` / `write.ingest` / `judge.ingest` expect (list index
    n-1 is batch n) out of one or more per-batch response FILES — the
    shape `prepare()` actually writes, one object per
    `run.response_path(stage, n)` (`<stage>-01.json`, `<stage>-02.json`,
    ...), each containing a single `{"stage":...,"batch":n,"people":[...]}`
    object, never a list of every batch. Handing that single object
    straight to a stage's `ingest()` is exactly the `KeyError: 0` this
    function exists to prevent.

    A file's batch number comes from its own `"batch"` field (what every
    stage's prompt schema asks the model to write) when that's a plain
    int, falling back to the `-NN.json` suffix in its filename. A batch
    with no file supplied at all lands as `None` in its slot — each
    stage's `ingest()` already turns a `None` response into that stage's
    own `..:unparseable_response` stop for every row in that batch, so a
    genuinely missing batch is accounted for on the ledger, never a
    crash."""
    by_batch: dict[int, dict] = {}
    for path in paths:
        data = _read_json(path)
        n = data.get('batch') if isinstance(data, dict) else None
        if not isinstance(n, int):
            n = _batch_num_from_path(path)
        if n is None:
            raise ValueError(
                f"can't tell which batch {path} is for "
                f"(no integer 'batch' field and no '-NN.json' name suffix)"
            )
        by_batch[n] = data
    return [by_batch.get(n) for n in range(1, batch_count + 1)]


def _summaries(state: dict) -> dict:
    """One line per status, plus the dig list — folded into the run
    report's `extra` on every command."""
    by_status: dict[str, int] = {}
    for entry in (state.get('people') or {}).values():
        status = entry.get('status', '')
        by_status[status] = by_status.get(status, 0) + 1
    return {'by_status': by_status, 'dig_list': state.get('dig_list', [])}


def _load_stage_module(name: str):
    if name == 'identify':
        from . import identify as mod
    elif name == 'write':
        from . import write as write_stage
        mod = write_stage
    elif name == 'judge':
        from . import judge as mod
    else:
        raise SystemExit(f"unknown stage '{name}' (expected identify, write or judge)")
    return mod


# The status `prepare <stage>` filters `state['people']` on — kept here, not
# re-derived from each module, so a zero-prompt run can explain itself
# without importing every stage module just to ask its docstring.
_PREPARE_ELIGIBLE_STATUS = {'identify': 'researched', 'write': 'tiered', 'judge': 'written'}


def _prepare_stop_table(stage_name: str, state: dict) -> str:
    """`prepare <stage>` must never print nothing (see module docstring): when
    a stage's eligibility filter matches zero people, this is what explains
    why, in the same shape `Ledger.render()` uses for a ledger's own stopped
    rows — one line per status this run's people are actually sitting at,
    plus a reason breakdown for anyone already `status: 'stopped'`."""
    required = _PREPARE_ELIGIBLE_STATUS.get(stage_name, '?')
    by_status: dict[str, int] = {}
    by_stop_reason: dict[str, int] = {}
    for entry in (state.get('people') or {}).values():
        status = entry.get('status', '')
        by_status[status] = by_status.get(status, 0) + 1
        if status == 'stopped':
            reason = (entry.get('stop') or {}).get('reason') or '(no reason recorded)'
            by_stop_reason[reason] = by_stop_reason.get(reason, 0) + 1

    lines = [f"prepare {stage_name}: 0 prompts written "
             f"(eligible status is '{required}') -- every person, by current status:"]
    if not by_status:
        lines.append("  (no people at all in this run)")
    else:
        for status, count in sorted(by_status.items()):
            lines.append(f"  {status or '(blank)'}: {count}")
    if by_stop_reason:
        lines.append("  -- stopped, by reason --")
        for reason, count in sorted(by_stop_reason.items()):
            lines.append(f"    {reason}: {count}")
    return "\n".join(lines)


def cmd_prepare(args) -> int:
    lg = new_ledger()
    started = now_iso()

    if args.run:
        run = find_run(args.run)
        state = run.load()
    else:
        if not args.from_:
            print('prepare: pass --from SOURCE for a new run, or --run RUN_ID to resume one')
            return 1
        label = args.label or slug(os.path.splitext(os.path.basename(args.from_))[0])
        run = open_run(label)
        state = run.load()
        state['label'] = run.label
        state['run_id'] = run.run_id
        state['source'] = args.from_

        raw = _read_json(args.from_)
        people = parse_source(raw)

        attio = None if args.no_attio else Attio(dry_run=True)
        people = enrich_from_attio(people, attio)

        passed = intake(people, lg.stage('intake'), state)

        exa = Exa(offline=args.offline, max_searches=args.max_searches,
                  max_chars=args.max_chars, num_results=args.contents_top_n)
        discover(passed, exa, run, lg.stage('discover'), state,
                 max_searches_per_person=args.max_searches_per_person,
                 exa_target_usd_per_person=args.exa_target_usd_per_person)
        # discover() already accumulated 'exa_searches'/'exa_usd' (and
        # 'exa_usd_by_person') call-by-call, using Exa's own costDollars.total
        # where the vendor reported it — nothing to recompute here. See
        # discover.py's docstring.

    # 'discover' is not a model stage with its own prepare()/ingest() — it
    # already ran unconditionally above as part of every fresh --from run.
    # `prepare discover` is the legitimate way to stop there (inspect the
    # intake+discover ledger, e.g. an offline dry run) without also
    # generating identify prompts for a stage the caller isn't ready for.
    if args.stage == 'discover':
        mod = None
        paths: list[str] = []
    else:
        mod = _load_stage_module(args.stage)
        # No CLI-wide default: an explicit --batch-size always wins, but
        # when the caller doesn't pass one, each stage's own prepare()
        # default applies (identify 5, write/judge 10 — see module
        # docstring above and each stage's prepare() docstring).
        if args.batch_size is not None:
            paths = mod.prepare(run, state, batch_size=args.batch_size)
        else:
            paths = mod.prepare(run, state)

    # Per-person average folded into the cost dict itself before it's
    # persisted, so a report.json reader gets the number without redoing
    # the division — 'exa_usd_by_person' is discover.py's exact,
    # call-by-call accounting (real costDollars.total where Exa reported
    # it, the flat estimate only where it didn't).
    by_person = state.get('cost', {}).get('exa_usd_by_person') or {}
    if by_person:
        state['cost']['exa_usd_avg_per_person'] = round(
            sum(by_person.values()) / len(by_person), 4)

    run.save(state)
    ended = now_iso()
    _, report = write_report(
        tool='research', label=f'{run.label}-prepare', ledger=lg,
        started=started, ended=ended, applied=None,
        cost=state.get('cost', {}), extra=_summaries(state),
    )

    # A stage that prepared prompts prints their paths; a stage that found
    # nobody eligible prints why (see _prepare_stop_table) and exits 1 rather
    # than looking indistinguishable from a clean, silent success.
    zero_prompts = mod is not None and not paths
    if zero_prompts:
        print(_prepare_stop_table(args.stage, state))
    else:
        for path in paths:
            print(path)

    ledger_text = lg.render()
    if ledger_text:
        print(ledger_text)

    # Exa cost, printed every prepare call (not just a fresh --from run) so
    # a resumed run's accumulated spend is always visible, never something
    # you have to go dig out of report.json yourself. Also states whether
    # discover()'s adaptive downshift (decisions.md 2026-09-15 21:13) fired
    # this run, and at which person, so a caller never has to go dig that
    # out of state['cost'] by hand either.
    cost = state.get('cost', {})
    if cost.get('exa_adapted'):
        adapted_note = f"adapted at person {cost.get('exa_adapted_at_person')}"
    else:
        adapted_note = 'not adapted'
    print(f"exa: ${cost.get('exa_usd', 0.0):.2f} total, "
          f"${cost.get('exa_usd_avg_per_person', 0.0):.3f}/person "
          f"(target ${args.exa_target_usd_per_person:.2f}), {adapted_note}")

    if zero_prompts:
        return 1
    return 0 if report['balanced'] else 1


def cmd_ingest(args) -> int:
    lg = new_ledger()
    started = now_iso()

    run = find_run(args.run)
    state = run.load()
    mod = _load_stage_module(args.stage)
    stage_obj = lg.stage(mod.STAGE)

    # A crash here (a bad path, a stage's ingest() raising) must still
    # leave a report behind — the ledger law persists the evidence of a
    # failure, it never lets the failure erase it (report.py's own
    # docstring; the run otherwise leaves no accounting at all).
    error: str | None = None
    try:
        batch_count = len(state.get('batches', {}).get(mod.STAGE, []))
        responses = _load_responses(args.responses, batch_count)
        mod.ingest(run, state, responses, stage_obj)
        if args.stage == 'identify':
            # tier immediately follows identify (reasons.RESEARCH_STAGES) and
            # nothing else in this CLI ever calls it — running it here, in
            # the same ledger, is what makes the chain complete instead of a
            # hidden manual step every identified person would otherwise
            # need before `prepare write` could ever find them.
            from . import tier as tier_mod
            tier_mod.tier(state, lg.stage(tier_mod.STAGE))
    except Exception as e:
        error = f'{type(e).__name__}: {e}'

    run.save(state)
    ended = now_iso()
    extra = _summaries(state)
    if error:
        extra['ingest_error'] = error
    _, report = write_report(
        tool='research', label=f'{run.label}-ingest', ledger=lg,
        started=started, ended=ended, applied=None,
        cost=state.get('cost', {}), extra=extra,
    )
    print(lg.render())
    if error:
        print(f'ingest: {error}', file=sys.stderr)
    return 0 if (report['balanced'] and not error) else 1


def cmd_stamp(args) -> int:
    from . import stamp as stamp_mod

    lg = new_ledger()
    started = now_iso()

    run = find_run(args.run)
    state = run.load()
    stage_obj = lg.stage(stamp_mod.STAGE)

    attio = Attio(dry_run=not args.apply)
    stamp_mod.stamp(run, state, attio, stage_obj, apply=args.apply)
    if not args.apply:
        print(f'DRY RUN — {attio.writes_skipped} Attio writes suppressed')

    if args.snapshot:
        stamp_mod.snapshot(state, args.snapshot)

    # A dry run is a preview: it must not persist 'stamped', or the --apply
    # run that follows finds nobody 'judged' and writes nothing to Attio
    # (2026-10-06, run 2026-10-06-into-hooks: dry then apply stamped 0).
    if args.apply:
        run.save(state)
    ended = now_iso()
    _, report = write_report(
        tool='research', label=f'{run.label}-stamp', ledger=lg,
        started=started, ended=ended, applied=args.apply,
        cost=state.get('cost', {}), extra=_summaries(state),
    )
    print(lg.render())
    return 0 if report['balanced'] else 1


def cmd_report(args) -> int:
    from . import acceptance

    lg = new_ledger()
    started = now_iso()

    run = find_run(args.run)
    state = run.load()

    ended = now_iso()
    _, report = write_report(
        tool='research', label=f'{run.label}-report', ledger=lg,
        started=started, ended=ended, applied=None,
        cost=state.get('cost', {}), extra=_summaries(state),
    )

    # `report` runs no stage of its own, so `lg.render()` alone is always
    # silent (an empty ledger). The actual per-stage picture comes from
    # every report this run has already persisted (prepare/ingest/stamp) —
    # see acceptance.stage_totals's docstring and __main__'s module
    # docstring ("report and acceptance never print nothing").
    print(acceptance.render_stage_table(acceptance.stage_totals(acceptance.stage_history(run))))

    return 0 if report['balanced'] else 1


def cmd_acceptance(args) -> int:
    from . import acceptance

    lg = new_ledger()
    started = now_iso()

    run = find_run(args.run)
    state = run.load()
    result = acceptance.run_acceptance(run, state, args.against)
    run.save(state)

    ended = now_iso()
    _, report = write_report(
        tool='research', label=f'{run.label}-acceptance', ledger=lg,
        started=started, ended=ended, applied=None,
        cost=state.get('cost', {}), extra={**_summaries(state), 'acceptance': result},
    )

    # Never silent (see __main__'s module docstring): the stage table, the
    # four gate results, and the verdict line, every time — a bare
    # "balanced: true" from this command's own empty ledger tells a caller
    # nothing about whether the RUN passed.
    print(acceptance.render_stage_table(result.get('stage_totals', {})))
    gates = result.get('gates', {})
    print(f"Stages balanced: {'PASS' if gates.get('stages_balanced') else 'FAIL'}")
    if not gates.get('stages_balanced'):
        print(f"  unbalanced reports: {', '.join(gates.get('unbalanced_reports', []))}")
    print("Judge pass (every person who reached judge ended judged/stamped): "
          f"{'PASS' if gates.get('judge_pass') else 'FAIL'}")
    if not gates.get('judge_pass'):
        print(f"  did not end judged/stamped: {', '.join(gates.get('judge_failures', []))}")
    print(f"Distinct openers: {'PASS' if gates.get('distinct_openers') else 'FAIL'}")
    print(f"No company named: {'PASS' if gates.get('no_company_named') else 'FAIL'}")
    print(f"Verdict: {'PASS' if result.get('passed') else 'FAILED'}")

    if not report['balanced']:
        print(lg.render())
    return 0 if result.get('passed') else 1


def cmd_listings(args) -> int:
    """`listings prepare` / `listings ingest` (listings.py, spec 16 R5). The
    module writes its own run dir, report and facts file; this only prints."""
    from . import listings

    if args.action == 'prepare':
        result = listings.prepare(args.accounts, args.label, args.today,
                                  batch_size=args.batch_size, config_path=args.config)
    else:
        result = listings.ingest(args.run, args.responses)
    text, code = listings.render(result, args.action)
    print(text)
    return code


def cmd_openers(args) -> int:
    """`openers prepare` / `ingest` / `stamp` (openers.py). The module writes
    its own run dir, report and openers file; this only prints."""
    from . import openers

    apply = bool(getattr(args, 'apply', False))
    if args.action == 'prepare':
        result = openers.prepare(args.facts, args.people, args.label, args.today,
                                 copy_path=args.copy, batch_size=args.batch_size)
    elif args.action == 'ingest':
        result = openers.ingest(args.run, args.responses)
    else:
        result = openers.stamp(args.run, apply=apply)
    text, code = openers.render(result, args.action, apply=apply)
    print(text)
    return code


def cmd_email1(args) -> int:
    """`email1 prepare` / `ingest` (email1.py) and `verify-prepare` /
    `verify-ingest` (email1_verify.py). The modules write their own run dir,
    report and verified file; this only prints. No model is called here."""
    from . import email1

    if args.action == 'prepare':
        result = email1.prepare(args.plan, batch=args.batch, facts=args.facts,
                                config_path=args.config, label=args.label, today=args.today,
                                batch_size=args.batch_size)
    elif args.action == 'ingest':
        result = email1.ingest(args.run, args.responses)
    else:
        from . import email1_verify
        if args.action == 'verify-prepare':
            result = email1_verify.verify_prepare(args.run, batch_size=args.batch_size)
        else:
            result = email1_verify.verify_ingest(args.run, args.responses)
    text, code = email1.render(result, args.action)
    print(text)
    return code


def cmd_hiring(args) -> int:
    """`hiring` (hiring.py, SIG-H2): the hiring signal through treg. Dry by
    default (the estimate line, nothing spent); `--apply` spends up to
    `--cap-usd`. The module writes its own facts file and report."""
    from . import hiring

    return hiring.cmd(args)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='python3 -m tools.research')
    sub = p.add_subparsers(dest='command', required=True)

    pp = sub.add_parser('prepare')
    pp.add_argument('stage', nargs='?', default='identify')
    pp.add_argument('--from', dest='from_', default=None)
    pp.add_argument('--label', default=None)
    pp.add_argument('--run', default=None)
    pp.add_argument('--batch-size', type=int, default=None)
    pp.add_argument('--max-searches', type=int, default=200)
    pp.add_argument('--max-searches-per-person', type=int, default=3)
    pp.add_argument('--max-chars', type=int, default=900)
    pp.add_argument('--contents-top-n', type=int, default=3)
    pp.add_argument('--exa-target-usd-per-person', type=float, default=0.20)
    pp.add_argument('--offline', action='store_true')
    pp.add_argument('--no-attio', action='store_true')
    pp.set_defaults(func=cmd_prepare)

    pi = sub.add_parser('ingest')
    pi.add_argument('stage')
    pi.add_argument('responses', nargs='+')
    pi.add_argument('--run', required=True)
    pi.set_defaults(func=cmd_ingest)

    ps = sub.add_parser('stamp')
    ps.add_argument('--run', required=True)
    ps.add_argument('--apply', action='store_true')
    ps.add_argument('--snapshot', default=None)
    ps.set_defaults(func=cmd_stamp)

    pr = sub.add_parser('report')
    pr.add_argument('--run', required=True)
    pr.set_defaults(func=cmd_report)

    pa = sub.add_parser('acceptance')
    pa.add_argument('--run', required=True)
    pa.add_argument('--against', required=True)
    pa.set_defaults(func=cmd_acceptance)

    pl = sub.add_parser('listings')
    lsub = pl.add_subparsers(dest='action', required=True)
    lp = lsub.add_parser('prepare')
    lp.add_argument('--accounts', required=True,
                    help='CSV (record_id, company_domain, name), plan JSON, or facts-needed JSON')
    lp.add_argument('--label', default=None)
    lp.add_argument('--today', default=None, help='YYYY-MM-DD, default today (rehearsals only)')
    lp.add_argument('--batch-size', type=int, default=5)
    lp.add_argument('--config', default=None,
                    help='outreach copy YAML for the days window (default: OUTREACH_COPY_PATH, '
                         'else context/strategy/outreach-copy.yaml; none readable = 30/70)')
    li = lsub.add_parser('ingest')
    li.add_argument('responses', nargs='+')
    li.add_argument('--run', required=True)
    pl.set_defaults(func=cmd_listings)

    po = sub.add_parser('openers')
    osub = po.add_subparsers(dest='action', required=True)
    op = osub.add_parser('prepare')
    op.add_argument('--facts', required=True, action='append',
                    help='R1 facts file (listings ingest); repeat for several')
    op.add_argument('--people', required=True,
                    help='planner plan JSON ("picks") or CSV (record_id, account_id, first_name, ...)')
    op.add_argument('--label', default=None)
    op.add_argument('--today', default=None, help='YYYY-MM-DD, default today (rehearsals only)')
    op.add_argument('--batch-size', type=int, default=10)
    op.add_argument('--copy', default=None,
                    help='JSON {use_case or campaign id: fixed Step 1 body after the opener}')
    oi = osub.add_parser('ingest')
    oi.add_argument('responses', nargs='+')
    oi.add_argument('--run', required=True)
    ost = osub.add_parser('stamp')
    ost.add_argument('--run', required=True)
    ost.add_argument('--apply', action='store_true')
    po.set_defaults(func=cmd_openers)

    pe = sub.add_parser('email1')
    esub = pe.add_subparsers(dest='action', required=True)
    ep = esub.add_parser('prepare')
    ep.add_argument('--plan', required=True, help='the final plan JSON (tools/planner/runs/...)')
    ep.add_argument('--batch', default=None,
                    help='the batch label (required: a missing one stops everyone email1:bad_input)')
    ep.add_argument('--facts', action='append', default=None,
                    help="a facts file; must be one of the final plan's facts_paths (repeatable)")
    ep.add_argument('--config', default=None, help='outreach copy YAML (default: the committed one)')
    ep.add_argument('--label', default=None, help='run label (default: <batch>-email1)')
    ep.add_argument('--today', default=None, help='YYYY-MM-DD, default today (rehearsals only)')
    ep.add_argument('--batch-size', type=int, default=10)
    ei = esub.add_parser('ingest')
    ei.add_argument('responses', nargs='+')
    ei.add_argument('--run', required=True)
    evp = esub.add_parser('verify-prepare')
    evp.add_argument('--run', required=True)
    evp.add_argument('--batch-size', type=int, default=10)
    evi = esub.add_parser('verify-ingest')
    evi.add_argument('responses', nargs='+')
    evi.add_argument('--run', required=True)
    pe.set_defaults(func=cmd_email1)

    # inline like the others, so only `hiring` itself imports hiring.py (and treg)
    ph = sub.add_parser('hiring', help='hiring signal facts through treg (dry unless --apply)')
    ph.add_argument('--cohort', action='append', required=True,
                    help="pick's cohort file(s): <record_id>\\t<domain>... per line (repeatable)")
    ph.add_argument('--label', required=True, help='run label, e.g. <round label>-hiring')
    ph.add_argument('--cap-usd', type=float, default=None, dest='cap_usd',
                    help='hard spend cap for this run (default $0.05, the per-batch price: hiring.DEFAULT_CAP_USD)')
    ph.add_argument('--today', default=None, help='YYYY-MM-DD (rehearsals and fixture replays)')
    ph.add_argument('--config', default=None,
                    help='outreach copy YAML (default: --fixtures DIR/outreach-copy.yaml, else the committed one)')
    ph.add_argument('--fixtures', default=None, help='replay recorded treg and Attio answers: zero network')
    ph.add_argument('--apply', action='store_true', help='spend: without it nothing is read or written')
    ph.set_defaults(func=cmd_hiring)

    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='research'))
