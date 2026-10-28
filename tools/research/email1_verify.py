"""
Sales email 1, the verifier (loops/sales-hook-magnet CONTEXT.md §3.8,
engineering spec WV-2; PRD F11.5 to F11.8), NEAR-VERBATIM since Luka's
2026-10-28 ruling (see email1.py).

A fresh agent, never the writer, gets each person's sheet texts (the hook's
Example, the magnet's Copy), the writer's final texts and its `changes`
list. It rejects every change whose reason (facts, grammar, logic) is not
true, reads the email as the person it goes to, and passes it, fixes it, or
holds the person. A fix returns the whole final hook and magnet texts and
the whole change list from the sheet text; the verifier may itself only make
grammar or logic changes (a facts change of its own stops
`verify1:fix_not_allowed`). Code then re-checks the final texts
(`email1.verbatim_problems` + `email1.check_text`) and stops any email that
still breaks a rule (`verify1:fix_failed`). Python never calls a model.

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
from .email1 import (STAGE as EMAIL1, SKILLS_LINE, arriving, chunk_fate, changes_error, check_text,
                     email1_path, fact_line, firm_line, fixed_changes, quote, read_responses, set_texts,
                     sheet_lines, verbatim_problems)
from .openers import _collect, _run_label, _text
from .reasons import ledger as new_ledger
from .state import RunDir, find_run

STAGE = 'verify1'
DEFAULT_BATCH_SIZE = 10
VERDICTS = ('pass', 'fix', 'hold')
# The only reasons the verifier's OWN changes may give.
VERIFIER_REASONS = ('grammar', 'logic')
NOTE_MAX = 200
# The verified row, exactly (CONTEXT §3.8): review render's whole input.
VERIFIED_KEYS = ('campaign_id', 'campaign_name', 'subject_1', 'email_1', 'email_2_template',
                 'email_3_template', 'values', 'hook_id', 'magnet_id', 'config_version',
                 'pair_label', 'verifier_note')
# Flags verify-ingest may carry from the code re-check.
_RECHECK_FLAGS = ('email1:company_shortened',)

VERIFIER_TASK = """You are the last reader before Luka, and you did not write these emails. Each email was built from Luka's own words in the sheet (the hook's Example and the magnet's Copy, both shown) plus a list of changes the writer made. Luka's rule: "I don't want it to change much about the example unless there is a grammatical or logical reason to change it." A word may change only for:
- facts: the facts the hook's "how to write it" names, for THIS person, from the facts listed (the listing's name, the month it went up, the firm's short name, the role they hire for);
- grammar: a real typo or grammar slip in the sheet text, or an em or en dash;
- logic: the hook and the magnet do not connect as one email without it (e.g. "That's why" after a hook that gives no reason; "property managers" -> "leasing agents" after a hiring hook; the audience word for this person's level), fixed with the smallest change.

First check every listed change: is its reason true, and is it the smallest change that reason needs? Reject every change whose reason is not true: put Luka's words back. Then read the email as the person it goes to, in their own inbox, and judge:

1. Who is writing and why they are writing to me is clear.
2. Renter or job-applicant confusion: 6 of 19 past sales repliers took us for a renter, and a hiring hook can read as someone applying for the job.
3. It reads as one email: grammar, tense, "I" throughout, no idea said twice, the hook leads into the magnet, and the subject fits.
4. True and fair: every fact is this person's listed fact (no sample fact from the Example left in), no dig at their team, never explaining their business to them.
5. Luka would send it from his own account.

Every required fix listed for a person must be fixed. Your verdict per person:
- "pass": the email goes as it is, every listed change is true. Never pass while a required fix is still open or a change is untrue.
- "fix": return the WHOLE final "hook_text" and "magnet_text" (paragraph breaks exactly as the sheet has them, as \\n\\n) and the WHOLE "changes" list from the sheet text to your final text: keep the writer's true changes, drop each rejected one (its words back as the sheet has them), and add your own changes ONLY for grammar or logic (never a facts change of your own), each with from, to, reason and why. Code checks your texts against the sheet word by word, exactly as it checked the writer's.
- "hold": the person gets no email (a wrong fact you may not fix, the wrong person, or an email that cannot be made right this way).

Always give your reasons, also on a pass; name each rejected change. Leave "hook_text", "magnet_text" and "changes" empty on a pass or a hold."""

_SCHEMA = ('{"stage": "verify1", "prompt_n": __N__, "people": [{"record_id": "", "verdict": "pass", '
           '"reasons": [""], "hook_text": "", "magnet_text": "", '
           '"changes": [{"from": "", "to": "", "reason": "grammar", "why": ""}]}]}')


# ----------------------------------------------------------------- prompt

def _written(state: dict) -> list[str]:
    """Written people, in plan order (the state's own order)."""
    return [rid for rid, p in state.get('people', {}).items() if p.get('writer_line')]


def change_line(c: dict) -> str:
    return f"  - \"{c['from']}\" -> \"{c['to']}\" · {c['reason'] or '(no reason)'} · {c['why'] or '(no why)'}"


def person_block(p: dict) -> str:
    hook, magnet = p['hook'], p['magnet']
    written = p.get('written') or {}
    changes = written.get('changes', p.get('changes') or [])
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
    lines += [f"- magnet {p['magnet_id']} · {magnet['name']} · what they get: {magnet['what_they_get']}",
              f"- the writer's facts_used: {', '.join(p.get('facts_used') or []) or 'none'}"]
    lines += sheet_lines(p)
    lines += ["- the writer's changes (from -> to · reason · why):" if changes
              else "- the writer's changes: none (the sheet text as typed)"]
    lines += [change_line(c) for c in changes]
    lines += ["- required fixes:" if fixes else "- required fixes: none"]
    lines += [f"  - {f['code']}: {f['detail']}" for f in fixes]
    lines += ["- the email exactly as it will arrive:", "",
              quote(arriving(p, written.get('hook_text', p['hook_line']),
                             written.get('magnet_text', p['magnet_line']))), ""]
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
    for key in ('hook_text', 'magnet_text'):
        if not isinstance(row.get(key, ''), str):
            return f'{key} is not a string'
        if row['verdict'] == 'fix' and not _text(row.get(key)):
            return f'a fix with no {key}'
    return changes_error(row.get('changes', [])) if row['verdict'] == 'fix' else None


def own_changes(final: list[dict], writer: list[dict]) -> list[dict]:
    """The verifier's own changes: those in its final list that the writer
    never listed (matched on from and to)."""
    had = {(c['from'], c['to']) for c in writer}
    return [c for c in final if (c['from'], c['to']) not in had]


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
                was = person.get('written') or {'hook_text': person['hook_line'],
                                                'magnet_text': person['magnet_line'],
                                                'changes': person.get('changes') or []}
                person['verdict'] = verdict
                if verdict == 'fix':
                    hook_in, magnet_in = row['hook_text'], row['magnet_text']
                    changes = fixed_changes(row.get('changes', []), person.get('company_full') or '')
                    wrong = [c for c in own_changes(changes, was['changes'])
                             if c['reason'] not in VERIFIER_REASONS]
                    if wrong:
                        stop(rid, 'verify1:fix_not_allowed', '; '.join(
                            f"\"{c['from']}\" -> \"{c['to']}\" is {c['reason'] or 'unreasoned'}, "
                            'the verifier may only fix grammar or logic' for c in wrong))
                        continue
                else:
                    hook_in, magnet_in, changes = was['hook_text'], was['magnet_text'], was['changes']
                hook, magnet, findings, notes = check_text(person, hook_in, magnet_in)
                broken = verbatim_problems(person, hook, magnet, changes) + findings
                if broken:
                    stop(rid, 'verify1:fix_failed', ', '.join(dict.fromkeys(c for c, _ in broken)))
                    continue
                for code, detail in notes:
                    if code in _RECHECK_FLAGS:
                        stage.flag(rid, code, detail)
                if (hook, magnet) != (was['hook_text'], was['magnet_text']):
                    stage.flag(rid, 'verify1:fixed', f"{len(own_changes(changes, was['changes']))} own "
                               f"change(s), {len(own_changes(was['changes'], changes))} writer change(s) dropped")
                set_texts(person, hook, magnet, changes)
                person.update({'status': 'verified', 'stop': None,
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
