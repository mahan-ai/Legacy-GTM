"""
Sales email 1, the verifier (loops/sales-hook-magnet CONTEXT.md §3.8,
engineering spec WV-2; PRD F11.5 to F11.8).

A fresh agent, never the writer, reads each finished email 1 as the person
it goes to and passes it, fixes the hook line itself, or holds the person.
Code then re-checks the final line (`email1.check_email1`) and stops any
email that still breaks a rule. Python never calls a model.

    python3 -m tools.research email1 verify-prepare --run RUN [--batch-size 10]
        one prompt per chunk of up to 10 written people at
        prompts/verify1-NN.md, each naming responses/verify1-NN.json.
    python3 -m tools.research email1 verify-ingest RESPONSES... --run RUN
        verdicts -> tools/research/runs/<RUN>-email1-verified.json (always
        written, `people: {}` when nothing passed): the only per-lead input
        `review render --vars` takes. Top-level `batch` is prepare's
        `--batch`; person rows carry no batch (F11.10).

The run balances end to end (F11.7): the report has stage `email1` (every
arrival; prepare and ingest stops carried with their codes) and stage
`verify1` (every written person; verified or stopped), so arrived =
verified + stopped.
"""
from __future__ import annotations

import json
import os

from ..ingest.report import now_iso, write_report
from .email1 import (STAGE as EMAIL1, SKILLS_LINE, arriving, assemble, check_email1, chunk_fate,
                     email1_path, fact_line, firm_line, quote, read_responses)
from .openers import _collect, _run_label, _text
from .reasons import ledger as new_ledger
from .state import RunDir, find_run

STAGE = 'verify1'
DEFAULT_BATCH_SIZE = 10
VERDICTS = ('pass', 'fix', 'hold')
NOTE_MAX = 200
# The verified row, exactly (CONTEXT §3.8): review render's whole input.
VERIFIED_KEYS = ('campaign_id', 'campaign_name', 'subject_1', 'email_1', 'email_2_template',
                 'email_3_template', 'values', 'hook_id', 'magnet_id', 'config_version',
                 'pair_label', 'verifier_note')
# Flags verify-ingest may carry from the code re-check.
_RECHECK_FLAGS = ('email1:long_email', 'email1:company_shortened')

VERIFIER_TASK = """You are the last reader before Luka, and you did not write these emails. Read each one as the person it goes to, in their own inbox, and judge:

1. Who is writing and why they are writing to me is clear by the end of the hook line.
2. Renter or job-applicant confusion: 6 of 19 past sales repliers took us for a renter, and a hiring hook can read as someone applying for the job. If it could, fix it.
3. It reads as one email: grammar, tense, "I" throughout, no idea said twice, no second ask, and the subject fits.
4. True and fair: every claim is in the facts, no dig at their team, never explaining their business to them.
5. Luka would send it from his own account.

Every required fix listed for a person must be fixed. Your verdict per person:
- "pass": the email goes as it is. Never pass while a required fix is still open.
- "fix": rewrite ONLY the hook line and put the new line in "hook_line". The subject, the greeting, the magnet line and the sign-off never change. The new line keeps every hook-line rule: one or two sentences, 25 words at most, no question mark and no ask, never "ai" in any form, no em or en dashes, no discovery verbs or AI tells, only the listed facts and their numbers, the short firm name only, no greeting or sign-off, it names the signal, and it ends with a full stop.
- "hold": the person gets no email.

Always give your reasons, also on a pass. Leave "hook_line" empty on a pass or a hold."""

_SCHEMA = ('{"stage": "verify1", "prompt_n": __N__, "people": [{"record_id": "", "verdict": "pass", '
           '"reasons": [""], "hook_line": ""}]}')


# ----------------------------------------------------------------- prompt

def _written(state: dict) -> list[str]:
    """Written people, in plan order (the state's own order)."""
    return [rid for rid, p in state.get('people', {}).items() if p.get('writer_line')]


def person_block(p: dict) -> str:
    hook, magnet = p['hook'], p['magnet']
    fixes = p.get('required_fixes') or []
    lines = [
        f"### {p['record_id']}",
        f"- recipient: {p['name'] or '(unknown)'} · {p['job_title'] or '(title unknown)'} · "
        f"level {p['level']} · persona {p['persona'] or '?'}",
        firm_line(p),
        f"- hook {p['hook_id']} · {hook['name']} (signal: {hook['signal']}): {hook['how_to_write']}",
        "- facts:" if p['facts'] else "- facts: none (this hook needs no research fact)",
    ]
    lines += [fact_line(n, p['facts'][n]) for n in sorted(p['facts'])]
    lines += [
        f"- magnet {p['magnet_id']} · {magnet['name']} · what they get: {magnet['what_they_get']}",
        f"- the writer's facts_used: {', '.join(p.get('facts_used') or []) or 'none'}",
        "- required fixes:" if fixes else "- required fixes: none",
    ]
    lines += [f"  - {f['code']}: {f['detail']}" for f in fixes]
    lines += ["- the email exactly as it will arrive:", "",
              quote(arriving(p, p.get('written_line') or p['hook_line'])), ""]
    return '\n'.join(lines)


def build_prompt(run: RunDir, n: int, total: int, chunk: list[dict]) -> str:
    ids = [p['record_id'] for p in chunk]
    parts = [SKILLS_LINE, '', f'# Sales email 1 · verifier · prompt {n} of {total} · run {run.run_id}', '',
             VERIFIER_TASK, '', '## The emails', '']
    parts += [person_block(p) for p in chunk]
    parts += [
        f'This prompt has {len(chunk)} people; your people array must have exactly {len(chunk)} '
        f"entries with these record_ids: {', '.join(ids)}.",
        '',
        'Respond with JSON matching this schema exactly:',
        '```json',
        _SCHEMA.replace('__N__', str(n)),
        '```',
        '',
        f'Write the JSON to: {run.response_path(STAGE, n)}',
        'Write that JSON file and nothing else.',
        '',
    ]
    return '\n'.join(parts)


def verify_prepare(run, *, root: str | None = None, batch_size: int = DEFAULT_BATCH_SIZE) -> dict:
    """Written people -> one verifier prompt per chunk. Returns
    {run, prompts, report_path, report, ledger, error}."""
    started = now_iso()
    if not isinstance(run, RunDir):
        run = find_run(run, root=root)
    state = run.load()
    if state.get('kind') != EMAIL1:
        raise ValueError(f'{run.run_id} is not an email1 run (no email1 state.json)')
    lg = new_ledger()
    stage = lg.stage(STAGE)
    prompts: list[str] = []
    error = None
    chunks: list[list[str]] = []
    try:
        people = state['people']
        written = _written(state)
        stage.arrive(written)
        chunks = [written[i:i + batch_size] for i in range(0, len(written), batch_size)]
        for n, chunk in enumerate(chunks, start=1):
            path = run.prompt_path(STAGE, n)
            with open(path, 'w') as f:
                f.write(build_prompt(run, n, len(chunks), [people[r] for r in chunk]))
            prompts.append(path)
            for rid in chunk:
                people[rid]['verify_prompt_n'] = n
                stage.pass_on(rid)
    except Exception as e:  # the report must survive the failure it describes
        error = f'{type(e).__name__}: {e}'
        chunks, prompts = [], []
    state.setdefault('batches', {})[STAGE] = chunks
    state['verify_prepared_at'] = now_iso()
    run.save(state)
    extra = {'run_id': run.run_id, 'batch': state.get('batch'), 'prompts': prompts}
    if error:
        extra['prepare_error'] = error
    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-verify-prepare', ledger=lg,
        started=started, ended=now_iso(), applied=None, extra=extra,
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'prompts': prompts, 'report_path': report_path, 'report': report,
            'ledger': lg, 'error': error}


# ----------------------------------------------------------------- ingest

def verifier_note(verdict: str, reasons) -> str:
    """One line (F11.8): the verdict, then the reasons joined with '; ',
    every newline collapsed to a space, at most NOTE_MAX characters. It sits
    in the review_email header, so it can never break that parse (F13.9)."""
    parts = [_text(r) for r in reasons or [] if _text(r)]
    note = verdict + (': ' + '; '.join(parts) if parts else '')
    return ' '.join(note.split())[:NOTE_MAX].rstrip()


def verifier_row_error(row) -> str | None:
    if not isinstance(row, dict):
        return f'entry is {type(row).__name__}, not an object'
    if row.get('verdict') not in VERDICTS:
        return f"verdict {row.get('verdict')!r} is not one of {list(VERDICTS)}"
    reasons = row.get('reasons')
    if not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons):
        return 'reasons is not a list of strings'
    if not isinstance(row.get('hook_line', ''), str):
        return 'hook_line is not a string'
    if row['verdict'] == 'fix' and not _text(row.get('hook_line')):
        return 'a fix with no hook_line'
    return None


def verified_row(person: dict) -> dict:
    return {k: person[k] for k in VERIFIED_KEYS}


def _carry_email1(stage, state: dict) -> None:
    """Stage email1 replayed from the state: every arrival, its prepare or
    ingest stop with the same code, and a pass for every written person."""
    people = state.get('people', {})
    for s in state.get('skipped', []):
        stage.arrive(s['id'])
        stage.stop(s['id'], s['reason'], s['detail'] + ' (carried from prepare)')
    for rid, p in people.items():
        stage.arrive(rid)
        stop = p.get('stop') or {}
        if p.get('writer_line'):
            stage.pass_on(rid)
        elif stop.get('stage') == EMAIL1:
            stage.stop(rid, stop['reason'], stop.get('detail', '') + ' (carried from ingest)')
        else:
            stage.stop(rid, 'email1:no_response', 'no writer response was ingested')


def verify_ingest(run, responses: list[str], *, root: str | None = None) -> dict:
    """Verifier responses -> the verified file + state + run report. Never
    raises on bad responses (ledger stops); a crash lands in the report.
    Returns {run, verified, verified_path, report_path, report, ledger, error}."""
    started = now_iso()
    if not isinstance(run, RunDir):
        run = find_run(run, root=root)
    state = run.load()
    if state.get('kind') != EMAIL1:
        raise ValueError(f'{run.run_id} is not an email1 run (no email1 state.json)')
    lg = new_ledger()
    e1 = lg.stage(EMAIL1)
    stage = lg.stage(STAGE)
    people: dict = state.get('people', {})
    chunks: list = state.get('batches', {}).get(STAGE, [])
    verified: dict = {}
    extra: dict = {'run_id': run.run_id, 'batch': state.get('batch')}
    error = out_path = None

    def stop(rid: str, reason: str, detail: str) -> None:
        stage.stop(rid, reason, detail)
        people[rid]['status'] = 'stopped'
        people[rid]['stop'] = {'stage': STAGE, 'reason': reason, 'detail': detail}

    try:
        _carry_email1(e1, state)
        written = _written(state)
        stage.arrive(written)
        in_chunks = {rid for c in chunks for rid in c}
        for rid in written:
            if rid not in in_chunks:
                stop(rid, 'verify1:no_response', 'never sent to a verifier (run verify-prepare)')
        by_id, _bad, _errs = _collect(responses)
        by_n, file_errors = read_responses(responses)
        for n, chunk in enumerate(chunks, start=1):
            chunk = [rid for rid in chunk if rid in written]
            fate = chunk_fate(n, chunk, by_n)
            if fate:
                for rid in chunk:
                    stop(rid, f'verify1:{fate[0]}', fate[1])
                continue
            for rid in chunk:
                person = people[rid]
                rows = by_id.get(rid) or []
                if not rows:
                    stop(rid, 'verify1:no_response', 'in no verify response file')
                    continue
                if len({json.dumps(r, sort_keys=True) for r in rows}) > 1:
                    stop(rid, 'verify1:bad_shape', f'{len(rows)} conflicting answers')
                    continue
                row = rows[0]
                err = verifier_row_error(row)
                if err:
                    stop(rid, 'verify1:bad_shape', err)
                    continue
                verdict, reasons = row['verdict'], row['reasons']
                if verdict == 'hold':
                    stop(rid, 'verify1:hold', '; '.join(reasons) or 'held, no reason given')
                    continue
                written_line = person.get('written_line') or person['hook_line']
                final = row['hook_line'].strip() if verdict == 'fix' else written_line
                line, findings, notes = check_email1(final, person)
                if findings:
                    stop(rid, 'verify1:fix_failed', ', '.join(c for c, _ in findings))
                    person['verdict'] = verdict
                    continue
                for code, detail in notes:
                    if code in _RECHECK_FLAGS:
                        stage.flag(rid, code, detail)
                if line != written_line:
                    stage.flag(rid, 'verify1:fixed', f'{written_line!r} -> {line!r}')
                person.update({'status': 'verified', 'stop': None, 'verdict': verdict,
                               'hook_line': line, 'email_1': assemble(person, line),
                               'verifier_note': verifier_note(verdict, reasons)})
                stage.pass_on(rid)
                verified[rid] = verified_row(person)
        counts = {'arrived': e1.to_dict()['arrived'], 'verified': len(verified),
                  'stopped': len(e1.to_dict()['stopped']) + len(stage.to_dict()['stopped']),
                  'balanced': lg.balanced()}
        doc = {'run_id': run.run_id, 'batch': str(state.get('batch') or ''),
               'config_version': state.get('config_version') or '', 'counts': counts,
               'people': verified}
        out_path = email1_path(run)
        tmp = f'{out_path}.tmp'
        with open(tmp, 'w') as f:
            f.write(json.dumps(doc, indent=1, ensure_ascii=False))
            f.write('\n')
        os.replace(tmp, out_path)
        extra.update({'verified_path': out_path, 'counts': counts, 'file_errors': file_errors,
                      'unknown_record_ids': sorted(set(by_id) - set(people))})
    except Exception as e:  # the report must survive the failure it describes
        error = f'{type(e).__name__}: {e}'
        extra['ingest_error'] = error

    state['verified_at'] = now_iso()
    run.save(state)
    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-verify-ingest', ledger=lg,
        started=started, ended=now_iso(), applied=None, extra=extra,
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'verified': verified, 'verified_path': out_path, 'report_path': report_path,
            'report': report, 'ledger': lg, 'error': error}
