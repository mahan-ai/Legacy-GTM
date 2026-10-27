"""Cursor round v3: dispatch a round's batches after Luka's approval, and the
writeback hand-off. round.py imports this lazily inside its commands.

    dispatch(rs, save, batches, apply, approval, root) -> int   # 0 ok, 1 refused/stopped
    writeback(rs, save, apply, root) -> int

Why code and not the agent: dispatch is the one step that sends email, and on
10-12/10-13 the gate between the dry run and the real push was read by eye.
Here the gate is evaluated from the dry-run report's fields, every batch goes
one at a time, a failed check stops this batch and every later one, and a
re-run skips what is already dispatched (dispatch itself is idempotent too:
already-enrolled people are skipped). The shared scripts in
context/process/workflows/batch/ are called exactly as the Claude Code system
calls them.

Per batch (apply): approve_drafts.py --apply, then the gate (DRY_ONLY=1
dispatch.sh, report checked in code), then dispatch.sh, which takes that
gate dry run as the batch's one dry run and goes straight to the push (its
pre-flight still checks everyone before every push). Without apply:
approve_drafts.py only (would-approve counts printed); the gate is not
previewed, it runs once per batch in the apply run, right before that
batch's push, and a failed gate there stops that batch and every later one.
One dry run per batch since 2026-10-16 (cursor-oct15a ran three: a preview,
the gate, and dispatch.sh's own). DISPATCH_ONE_DRY_RUN=0 restores the
preview's gate and dispatch.sh's own dry run.

The planner sheet's Batches tab shows where dispatch stands (batch_log.py
reads the round state's approval and dispatch[b].status: dry -> gate ->
dispatching -> done, or stopped / failed). So at the approval, after
approve_drafts.py --apply (its <T>-<B>-approved.json marker) and at every
status change, the round state and the batch's run files are saved, committed
and pushed FIRST, then the tab is synced (sync_point; --min-interval-s 120,
batch_log.py runs one trailing sync for a call it skips; a stop is
--min-interval-s 0, synced at once). The sync runs detached in the background
(output in the round log), so approved drafts never wait on the sheet or
Attio. A failed sync or commit never changes the dispatch's result.

The approval is one structured line Grok Bot relays and the agent passes
verbatim, naming the round and exactly the batches Luka approved:

    Luka approved round <L>, batches b1,b2,b4: "<his exact words>"

The batches dispatched must be exactly that list, and words that hold or
negate anything (not, hold, except, wait...) refuse it: a partial or unclear
approval stops and asks Luka, it never sends a batch he held. The one "no"
that approves ("approved, no changes" / "no edits") is not a hold.

Before Luka approves, the runbook's hard rule-breakers (listing gone or not
theirs, a listing-hook email whose listing is past its pair's listing_days
max, an opener's listing over 70 days, senior/nonprofit housing, person left
the firm; round_report.rule_breakers) get hook_status=rejected:
reject_rule_breakers, run by round.py when it drafts the round report, and
again by dispatch --apply if that did not finish. It writes that one field,
draft -> rejected, for those people only, and logs every change to
tools/ingest/runs/<T>-<L>-rule-rejects.json.
"""
from __future__ import annotations

import ast
import contextlib
import fcntl
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
W = 'context/process/workflows/batch'
RUNS = 'tools/planner/runs'
MAX_PER_COMPANY = 4
# Holds that are Luka's own call, never a surprise. A rejected hook is held
# earlier as gate:hook_not_approved (preflight), before push:review_rejected
# can fire; that hold counts here when the stop records Attio hook_status
# rejected (rejected_hook_ids). A draft or blank hook does not.
# Rev 5 (F23.3, CONTEXT SS3.14): push:per_lead_invalid (Luka's edit broke an
# approved per-lead email's Subject split) and push:readback_paused (a
# per-push read-back mismatch) are LISTED Luka holds: the gate passes and
# lists them; he fixes them, never the agent (a fixed per_lead_invalid goes
# out on `round.py dispatch --rerun`, a paused lead on `unpush --fix
# --resume`). Both are approved in Attio when they fire (per_lead_hold
# reaches per_lead_invalid only after hook_status == approved; a read-back
# pause comes after the push), so approve_drafts.py's read-back counts them
# in `approved`: the push count is approved minus these.
LISTED_LUKA_HOLDS = ('push:per_lead_invalid', 'push:readback_paused')
LUKA_HOLDS = ('push:review_rejected',) + LISTED_LUKA_HOLDS
_HOOK_REJECTED = re.compile(r"""hook_status is ['"]rejected['"]""")
# How an earlier applied run's pushes read on a later dry run of the same
# batch: dispatch._remove_entry drops a pushed person's queue entry, so most
# come back dispatch:not_in_queue; one whose entry is still queued reads
# push:already_enrolled.
PUSHED_BEFORE = ('push:already_enrolled', 'dispatch:not_in_queue')
# Before approve_drafts --apply, every draft is held one of these two ways.
APPROVAL_HOLDS = ('push:review_pending', 'gate:hook_not_approved')
# Review stops that still go out (content: template copy) or go elsewhere
# (LinkedIn: the engine). Every other review stop is a person Luka never saw,
# so dispatch holding them is expected.
REVIEW_PASS_THROUGH = ('review:not_personalized',)
# Rev 5 (F23, CONTEXT SS3.14): always expected, always listed (never a
# surprise) -- a magnet already sent to that person, or an Email push the
# RETIRED_SALES_CAMPAIGNS fence caught. push:per_lead_stale joins this list
# only in its cross-batch form (sv `_batch` != B): a same-batch stale pick
# (picked into B but missing from B's own review report) is never expected,
# and fails the gate instead (CONTEXT: "a same-batch stale pick ... fails
# the gate"). For the push count: a magnet repeat is approved in Attio
# (per_lead_hold checks it after the approved check); a retired-campaign
# push ("approved or not") and a cross-batch stale pick (stale comes before
# the approved check) may or may not be, so each widens the expected count
# by one rather than being guessed.
EXPECTED_PER_LEAD_HOLDS = ('push:magnet_already_sent', 'push:campaign_retired')
APPROVED_EXPECTED_HOLDS = ('push:magnet_already_sent',)
_CROSS_BATCH_STALE = re.compile(r'send_vars _batch is ')


def cross_batch_stale(detail: str) -> bool:
    """True for the expected push:per_lead_stale kind (send_vars `_batch` is
    some OTHER batch, sales_send.per_lead_hold's first stale branch); False
    for the same-batch kind (picked into this batch but missing from its own
    review report, per_lead_hold's second stale branch), which the gate
    never excuses."""
    return bool(_CROSS_BATCH_STALE.search(detail or ''))

_BATCH = None


def batch_mod(root: str | None = None):
    """batch.py, loaded by path (it is a script, not a package), rooted where
    round.py says the repo is (they differ only under round.py's tests)."""
    global _BATCH
    if _BATCH is None:
        spec = importlib.util.spec_from_file_location('batch_cursor_batch', os.path.join(HERE, 'batch.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _BATCH = mod
    if root and hasattr(_BATCH, 'ROOT'):
        _BATCH.ROOT = os.path.abspath(root)
    return _BATCH


def now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def run(cmd: list[str], root: str, extra_env: dict | None = None, timeout: float | None = None) -> tuple[int, str]:
    """One shared script from the repo root, with batch.py's environment
    (Cursor secrets, PYTHONPATH). Tests replace this."""
    e = batch_mod(root).env()
    e.update(extra_env or {})
    p = subprocess.run(cmd, cwd=root, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       timeout=timeout)
    return p.returncode, p.stdout


def tail(out: str, n: int = 25) -> str:
    return '\n'.join((out or '').strip().splitlines()[-n:])


@contextlib.contextmanager
def dispatch_lock():
    """Never two dispatches at once on this machine (coexistence rule 3): a
    second `round.py dispatch` while one runs is refused, not queued."""
    path = os.environ.get('DISPATCH_LOCK_PATH', '/tmp/gtm-hub-dispatch.flock')
    fh = open(path, 'a+')
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
    finally:
        fh.close()


# ------------------------------------------------------------------ files

def readj(root: str, p: str | None, default=None):
    if not p:
        return default
    full = p if os.path.isabs(p) else os.path.join(root, p)
    try:
        with open(full) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def newest_since(root: str, pattern: str, since: float, *, dry: bool | None = None) -> str | None:
    """The newest report matching pattern written at or after `since` (a
    report from an earlier run must never pass for this one's)."""
    hits = [h for h in glob.glob(os.path.join(root, pattern)) if os.path.getmtime(h) >= since - 1]
    if dry is not None:
        hits = [h for h in hits if ('dry' in os.path.basename(h)) == dry]
    return os.path.relpath(max(hits, key=os.path.getmtime), root) if hits else None


def batch_state(rs: dict, root: str, b: str) -> dict:
    D, L = rs['plan_date'], rs['label']
    return readj(root, (rs.get('state_paths') or {}).get(b) or f'{RUNS}/{D}-{L}-{b}-cursor-state.json', {}) or {}


def in_review(s: dict) -> bool:
    return ((s.get('stages') or {}).get('finish') or {}).get('status') == 'done' and s.get('next') is None


def review_report(root: str, B: str) -> dict:
    """The newest APPLIED review report for B (report.newest: ordered by the
    report's own `started`, never by file mtime), or {}."""
    path = report_mod().newest('review', B, directory=ingest_runs_dir(root))
    return readj(root, path, {}) if path else {}


def review_report_problem(root: str, B: str) -> str | None:
    """None, 'missing' or 'partial' (F23.11): the same classification
    approve_drafts.py's own Pass 1 uses, so the Cursor gate fails exactly
    when it would have refused (sales_send.review_report)."""
    try:
        _, _, problem = sales_send_mod().review_report(B, directory=ingest_runs_dir(root))
        return problem
    except Exception as e:  # noqa: BLE001 - unreadable is as bad as missing
        return f'unreadable ({type(e).__name__})'


# ------------------------------------------------------------------ hard rule-breakers

CODE_ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
HOOK_STATUS, REVIEW_EMAIL = 'hook_status', 'review_email'      # tools/ingest/dispatch.py
DRAFT, APPROVED, REJECTED = 'draft', 'approved', 'rejected'
_REPORT = None


def round_report_mod():
    """round_report.py, loaded by path like batch.py."""
    global _REPORT
    if _REPORT is None:
        spec = importlib.util.spec_from_file_location('batch_cursor_round_report', os.path.join(HERE, 'round_report.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _REPORT = mod
    return _REPORT


def report_mod():
    """tools.ingest.report: the one place a batch's review or dispatch
    report is found (report.newest / report.all), never by file mtime --
    Cursor's reports arrive by git pull, and '-10' sorts before '-9'
    (CONTEXT SS8)."""
    if CODE_ROOT not in sys.path:
        sys.path.insert(0, CODE_ROOT)
    from tools.ingest import report as _report
    return _report


def sales_send_mod():
    """tools.ingest.sales_send: archive_refusal (F24) and the per-lead
    vocabulary (SV_BATCH etc), shared with approve_drafts.py so round_dispatch
    never re-implements that check."""
    if CODE_ROOT not in sys.path:
        sys.path.insert(0, CODE_ROOT)
    from tools.ingest import sales_send as _ss
    return _ss


def ingest_runs_dir(root: str) -> str:
    return os.path.join(root, 'tools/ingest/runs')


def attio_client(root: str, dry_run: bool):
    """tools.ingest.attio with the key batch.py's environment holds (Cursor
    secrets or .env). Tests replace this."""
    if CODE_ROOT not in sys.path:
        sys.path.insert(0, CODE_ROOT)
    from tools.ingest.attio import Attio
    return Attio(api_key=batch_mod(root).env().get('ATTIO_API_KEY'), dry_run=dry_run)


def attio_value(record: dict | None, slug: str):
    """tools.ingest.attio.Attio.value: the first value of an attribute."""
    entries = ((record or {}).get('values') or {}).get(slug) or []
    first = entries[0] if entries and isinstance(entries[0], dict) else {}
    return (first.get('value') or (first.get('option') or {}).get('title') or first.get('full_name')
            or first.get('domain') or first.get('email_address'))


def reject_rule_breakers(rs: dict, root: str, apply: bool = True, as_of=None) -> dict:
    """Runbook steps 6-7 in code: before Luka approves, every hard-rule hit
    round_report finds (rule_breakers: listing gone or not theirs, listing
    past its pair's window, senior/nonprofit housing, person left the firm) whose
    email draft is in his Attio review gets hook_status=rejected. Only that
    field, only draft -> rejected: an approved one (Luka's own click) is
    left and listed, an already rejected one skipped, and nothing else in
    Attio is touched. Read back after the write. approve_drafts.py then
    never flips them and dispatch holds them as push:review_rejected
    (LUKA_HOLDS). Every run is appended to
    tools/ingest/runs/<T>-<L>-rule-rejects.json. Returns (and sets)
    rs['rule_rejects']: status done | dry | failed. Never raises; the caller
    saves the round state."""
    L = rs['label']
    rec = {'status': 'failed', 'at': now(), 'applied': apply, 'hits': 0, 'drafts': 0, 'by_id': {}, 'log': None,
           'error': None}
    changes: list[dict] = []
    hits: list[dict] = []
    try:
        hits = round_report_mod().rule_breakers(rs, root, as_of)
        drafts = list({h['record_id']: h for h in hits if h.get('draft')}.values())
        rec.update(hits=len(hits), drafts=len(drafts))
        ok = True
        if drafts:
            reader, writer = attio_client(root, True), attio_client(root, not apply)
            before = reader.by_ids('people', [h['record_id'] for h in drafts])
            flipped = []
            for h in drafts:
                rid, r = h['record_id'], before.get(h['record_id'])
                st = attio_value(r, HOOK_STATUS)
                if r is None:
                    out = 'no such Attio person'
                elif st == REJECTED:
                    out = 'already rejected in Attio'
                elif st == APPROVED:
                    out = 'approved in Attio by Luka: left as is, Luka decides'
                elif not attio_value(r, REVIEW_EMAIL):
                    out = 'no review email in Attio: nothing to reject'
                else:
                    writer.merge('people', rid, {HOOK_STATUS: REJECTED})
                    flipped.append(rid)
                    out = 'would reject (dry run)' if not apply else None
                rec['by_id'][rid] = out
                changes.append({'record_id': rid, 'name': h.get('name'), 'batch': h.get('B'), 'rule': h.get('rule'),
                                'evidence': h.get('evidence'), 'before': st})
            if apply and flipped:
                after = reader.by_ids('people', flipped)
                for rid in flipped:
                    got = attio_value(after.get(rid), HOOK_STATUS)
                    rec['by_id'][rid] = ('rejected in Attio (hook_status draft -> rejected)' if got == REJECTED
                                         else f'NOT rejected: read back hook_status {got!r}; reject it in Attio')
                    ok = ok and got == REJECTED
            for c in changes:
                c['outcome'] = rec['by_id'][c['record_id']]
        rec['status'] = ('done' if ok else 'failed') if apply else 'dry'
    except Exception as e:  # noqa: BLE001 - recorded: the report says so and dispatch --apply refuses
        rec['error'] = f'{type(e).__name__}: {str(e)[:300]}'
    if hits and apply:
        rec['log'] = rule_log(root, L, {'at': rec['at'], 'status': rec['status'], 'error': rec['error'],
                                        'hits': hits, 'changes': changes})
    rs['rule_rejects'] = rec
    return rec


def rule_log(root: str, L: str, run_rec: dict) -> str | None:
    """Append this run to tools/ingest/runs/<T>-<L>-rule-rejects.json (read
    first, then replaced whole by a temp file: never a truncating write)."""
    rel = f'tools/ingest/runs/{now()[:10]}-{L}-rule-rejects.json'
    path = os.path.join(root, rel)
    try:
        doc = readj(root, rel, {}) or {}
        doc = {'label': L, 'what': 'hard rule-breakers set to hook_status=rejected before approval '
                                   '(round_dispatch.reject_rule_breakers)', 'runs': list(doc.get('runs') or []) + [run_rec]}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w') as f:
            json.dump(doc, f, indent=1, default=str)
        os.replace(path + '.tmp', path)
        return rel
    except OSError as e:
        print(f'rule-rejects log not written ({type(e).__name__}: {e})')
        return None


# ------------------------------------------------------------------ approval

APPROVAL_LINE = re.compile(
    r'^\s*Luka approved round\s+[`\'"]?(?P<label>[\w.-]+?)[`\'"]?\s*,\s*batches\s+[`\'"]?(?P<batches>[\w\s,-]+?)'
    r'[`\'"]?\s*:\s*[“"](?P<words>.*)[”"]', re.I | re.S)
# Words that hold or negate: fail closed and ask for a clean approval.
NEGATION = re.compile(r"\b(not|no|never|hold|holding|wait|except|exclude|excluding|skip|stop|cancel|pause|"
                      r"don'?t|dont)\b|n['’]t\b", re.I)
# A "no" that approves: "approved, no changes" (10-15 parity audit: it was
# refused). Only "no" + one of these nouns is lifted out before the negation
# scan, so "no, changes needed", "no changes to b1, hold b2" and "not
# approved" are still refused by the words around them.
APPROVING_NO = re.compile(r"\bno\s+(?:further\s+|more\s+|other\s+)?(?:changes?|edits?|notes?|comments?|tweaks?|"
                          r"corrections?|fixes|issues?|problems?|concerns?|objections?|feedback)\b(?:\s+(?:needed|"
                          r"required|from me))?", re.I)


def approval_batches(text: str | None, L: str) -> list[str] | None:
    """The batch names the approval line lists ('b2' or '<L>-b2'), or None."""
    m = APPROVAL_LINE.match(text or '')
    if not m:
        return None
    out = []
    for x in re.split(r'[\s,]+', m.group('batches').strip()):
        if x:
            out.append(x[len(L) + 1:] if x.lower().startswith(L.lower() + '-') else x)
    return out


def refuse_approval(text: str | None, L: str, batches: list[str] | None = None) -> str | None:
    """Why this text is not Luka's approval of these batches of round L, or
    None. It must be the structured relay line (module docstring), name L
    exactly (cursor-r1 is not cursor-r10), list exactly `batches`, and hold
    no negation or hold word anywhere: 'approved, but hold b3' never sends."""
    t = (text or '').strip()
    if not t:
        return 'no approval text'
    m = APPROVAL_LINE.match(t)
    if not m:
        return ('the approval is not the relay line \'Luka approved round <L>, batches b1,b2: "<his words>"\'; '
                'ask Grok Bot to relay it in that form')
    if m.group('label').lower() != L.lower():
        return f'the approval names round {m.group("label")}, not {L}'
    named = approval_batches(t, L) or []
    if not named:
        return 'the approval names no batches'
    if batches is not None and sorted(set(batches)) != sorted(set(named)):
        return (f"--batches {','.join(batches)} is not the list Luka approved ({','.join(named)}); "
                f"pass exactly that list")
    hit = NEGATION.search(APPROVING_NO.sub(' ', t[m.end('label'):]))
    if hit:
        return (f'his words contain "{hit.group(0)}": a hold or a negation is not a clean approval; '
                'ask Luka which batches go')
    return None


def parse_approved(out: str, B: str) -> tuple[int | None, int]:
    """(approved after this run, flipped by it) from approve_drafts.py's line
    '<B> approved now N | read-back {...}' (dry: 'would approve N'). In a dry
    run nothing flips, so the approved count is what Attio holds now."""
    m = re.search(rf'^{re.escape(B)} (approved now|would approve) (\d+) \| read-back (\{{.*\}})\s*$', out or '', re.M)
    if not m:
        return None, 0
    try:
        back = ast.literal_eval(m.group(3))
    except (ValueError, SyntaxError):
        return None, int(m.group(2))
    return int(back.get('approved', 0)), int(m.group(2))


# ------------------------------------------------------------------ the gate

def holds(rep: dict) -> list[tuple[str, str]]:
    """(person id, reason) for everyone of this batch dispatch did not push.
    See `holds_detailed` for the (id, reason, detail) triples the per-lead
    classes need."""
    return [(pid, reason) for pid, reason, _ in holds_detailed(rep)]


def holds_detailed(rep: dict) -> list[tuple[str, str, str]]:
    """(person id, reason, detail): detail distinguishes the two
    push:per_lead_stale cases (cross_batch_stale)."""
    out = [(x.get('id'), x.get('reason'), x.get('detail') or '') for st in rep.get('stages') or []
           for x in st.get('stopped') or [] if x.get('reason') != 'dispatch:not_in_batch']
    out += [(i, 'dispatch:not_in_queue', '') for i in (rep.get('report') or {}).get('picks_not_in_queue') or []]
    return out


def rejected_hook_ids(rep: dict) -> set[str]:
    """People held gate:hook_not_approved because Attio hook_status is rejected.

    Preflight writes that status into the stop detail and the lead-failure
    reason (`hook_status is 'rejected', must be 'approved' ...`). A draft,
    blank, or missing status is not Luka's rejection."""
    ids: set[str] = set()

    def take(pid, text: str) -> None:
        if pid and _HOOK_REJECTED.search(text or ''):
            ids.add(pid)

    for st in rep.get('stages') or []:
        for x in st.get('stopped') or []:
            if x.get('reason') == 'gate:hook_not_approved':
                take(x.get('id'), x.get('detail') or '')
    fails = (((rep.get('report') or {}).get('preflight') or {}).get('leads') or {}).get('failures') or []
    for f in fails:
        if isinstance(f, dict) and f.get('code') == 'hook_not_approved':
            take(f.get('record_id'), f.get('reason') or '')
    return ids


def would_push(rep: dict) -> int:
    """Dry: what passed the push stage. Applied: what the provider accepted."""
    if rep.get('applied'):
        return int((rep.get('report') or {}).get('pushed') or 0)
    for st in rep.get('stages') or []:
        if st.get('name') == 'push':
            return int(st.get('passed') or 0)
    return int((rep.get('report') or {}).get('routed') or 0)


def gate(rep: dict, *, plan: dict, routing: dict, review: dict, approved: int | None,
         before_approval: bool, provider_env: str | None, resumed: bool = False,
         review_problem: str | None = None, prior: dict | None = None) -> dict:
    """Every Claude Code gate check that the dry-run report (plus the frozen
    plan, routing and review files) can answer. ok is False when any check
    fails; `manual` lists what only the agent can confirm. `resumed`: a lost
    run already got into dispatch.sh and wrote no report, so people it
    pushed read as push:already_enrolled holds; they count as pushed, not as
    surprises. `review_problem` ('missing' or 'partial', from
    sales_send.review_report): a per-lead batch's own review report is
    incomplete, which fails the gate exactly as approve_drafts.py would
    refuse it (F23.11). `prior` (prior_runs: report.all('dispatch', B)):
    who earlier applied runs of this batch pushed and read-back paused, by
    id. On a rerun (F23.3/F23.9) those pushes read as already_enrolled or
    not_in_queue holds; each counts once, as pushed, and an earlier paused
    lead stays a listed Luka hold."""
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({'check': name, 'ok': bool(ok), 'detail': detail})

    if review_problem:
        add('review report complete', False,
            f"this batch's review report is {review_problem}: re-run review render --apply "
            f"(sales_send.review_report)")
    body = rep.get('report') or {}
    add('balanced', rep.get('balanced') is True,
        f"balanced {rep.get('balanced')}" + (f"; {'; '.join(map(str, rep.get('unbalanced') or []))[:300]}"
                                              if rep.get('unbalanced') else ''))
    prov = body.get('provider')
    if prov == 'redacted':
        # Cursor's secret scanner rewrites a secret's value in run files; the
        # environment still says which provider dispatch used.
        add('provider smartlead', provider_env == 'smartlead',
            f'report says redacted; SENDING_PROVIDER in the environment is {provider_env!r}')
    else:
        add('provider smartlead', prov == 'smartlead', f'provider {prov!r}')

    picks = {p.get('record_id'): p for p in plan.get('picks') or [] if isinstance(p, dict)}
    people = [str(x) for x in routing.get('people') or []]
    pinned = routing.get('person_campaign') if isinstance(routing.get('person_campaign'), dict) else {}
    used = sorted({str(v) for k, v in pinned.items() if isinstance(v, str) and v and (not people or k in people)})
    if not used:            # an older routing file: every segment's campaigns
        used = sorted({str(c) for v in routing.values() if isinstance(v, dict) for c in v.get('campaigns') or []})
    camps = ((body.get('preflight') or {}).get('campaigns')) or {}
    bad, drafts = [], []
    for cid in used:
        c = camps.get(cid)
        status = str((c or {}).get('status') or '').lower()
        if c is None:
            bad.append(f'{cid} not judged by pre-flight')
        elif c.get('failures') or c.get('blocking_codes'):
            bad.append(f"{cid} {c.get('name')}: {c.get('status_name') or c.get('status')}, "
                       f"failures {c.get('failures') or c.get('blocking_codes')}")
        elif status == 'draft' and 'preflight:draft_needs_activation' in (c.get('flags') or []):
            # The Claude Code order, not a fault: leads go into a Draft, THEN
            # it is activated (a platform refuses to activate an empty one),
            # and dispatch never activates (preflight.judge_campaign,
            # tools/ingest/CLAUDE.md). 10-14: this check failed b1 on three
            # Draft LinkedIn campaigns that 10-09 b19 had pushed into.
            drafts.append(f"{c.get('name') or cid}")
        elif status != 'active':
            bad.append(f"{cid} {c.get('name')}: {c.get('status_name') or c.get('status')}")
    add('every routed campaign active', not bad and bool(used),
        '; '.join(bad) if bad else (f'{len(used)} campaigns, all active or Draft awaiting activation'
                                     if used else 'no routed campaign'))

    # Without the `people` allowlist dispatch sweeps the whole queue (791
    # people on one batch, 2026-09-15), so its absence fails the gate.
    add('routing bounded to this batch', bool(people), f'{len(people)} people on the allowlist')
    unpinned = [p for p in people if p not in pinned]
    multi = [r for r, p in picks.items() if r in people and len(p.get('campaign_ids') or []) > 1]
    dupes = [p for p, n in Counter(people).items() if n > 1]
    add('one campaign per person', not (unpinned or multi or dupes),
        f'{len(people)} people, each pinned to one campaign' if not (unpinned or multi or dupes) else
        f'unpinned {len(unpinned)}, several campaign ids {len(multi)}, listed twice {len(dupes)}')

    per = Counter((picks.get(p) or {}).get('account_id') or (picks.get(p) or {}).get('company_domain') or '?'
                  for p in people)
    over = {a: n for a, n in per.items() if n > MAX_PER_COMPANY}
    add(f'at most {MAX_PER_COMPANY} people per company', not over,
        f'max {max(per.values(), default=0)} at one company' if not over else f'over: {over}')

    stops = [x for st in review.get('stages') or [] for x in st.get('stopped') or []]
    unseen = {x.get('id'): x.get('reason') for x in stops if x.get('reason') not in REVIEW_PASS_THROUGH}
    rendered = {r.get('record_id') for r in ((review.get('report') or {}).get('review') or {}).get('renders') or []}
    surprise, luka, waiting, expected = [], [], 0, 0
    listed_luka: list[str] = []       # LISTED_LUKA_HOLDS: approved in Attio, listed for Luka
    listed: list[str] = []            # EXPECTED_PER_LEAD_HOLDS and cross-batch stale
    minus_sure = minus_maybe = 0      # listed holds approve_drafts counts in `approved` (surely / maybe)
    holds_full = holds_detailed(rep)
    prior_pushed = set((prior or {}).get('pushed') or ())
    prior_paused = set((prior or {}).get('paused') or ())
    earlier = {pid for pid, r, _ in holds_full if pid in prior_pushed and r in PUSHED_BEFORE}
    enrolled = {pid for pid, r, _ in holds_full
                if resumed and r == 'push:already_enrolled' and pid not in earlier}
    rejected_hooks = rejected_hook_ids(rep)

    def who(pid: str) -> str:
        return (picks.get(pid) or {}).get('name') or pid

    for pid, reason, detail in holds_full:
        if pid in earlier or pid in enrolled:
            pass                      # pushed before (an earlier run, or the lost run): counted once, below
        elif pid in unseen:
            expected += 1
        elif reason in LISTED_LUKA_HOLDS or (pid in prior_paused and reason in PUSHED_BEFORE):
            listed_luka.append(f"{who(pid)} {reason if reason in LISTED_LUKA_HOLDS else 'push:readback_paused'}"
                               + ('' if reason in LISTED_LUKA_HOLDS else ' (an earlier run)'))
            minus_sure += 1
        elif reason in LUKA_HOLDS or (reason == 'gate:hook_not_approved' and pid in rejected_hooks):
            luka.append(pid)
        elif reason in EXPECTED_PER_LEAD_HOLDS or (reason == 'push:per_lead_stale' and cross_batch_stale(detail)):
            listed.append(f'{who(pid)} {reason}')
            if reason in APPROVED_EXPECTED_HOLDS:
                minus_sure += 1
            else:
                minus_maybe += 1
        elif before_approval and reason in APPROVAL_HOLDS and pid in rendered:
            waiting += 1
        else:
            surprise.append(f'{who(pid)} {reason}')
    add('no unexpected holds', not surprise,
        (f'unexpected: {"; ".join(surprise)[:600]}' if surprise else 'none unexpected')
        + f' ({expected} held as the review already stopped them, {len(luka)} rejected by Luka'
        + (f', {waiting} drafts awaiting approval' if before_approval else '')
        + (f', {len(listed_luka)} listed for Luka: {"; ".join(listed_luka)[:300]}' if listed_luka else '')
        + (f', {len(listed)} expected per-lead holds (magnet repeat, retired campaign, a cross-batch stale '
           f'pick): {"; ".join(listed)[:300]}' if listed else '')
        + (f', {len(earlier)} pushed by an earlier run of this batch' if earlier else '')
        + (f', {len(enrolled)} already pushed by the lost run' if enrolled else '') + ')')

    # Everyone on the allowlist is either held (a stage stop, or not in the
    # queue) or pushed (this run, or before it), so the pushes split by
    # channel exactly; the email side must be the approved drafts, minus the
    # listed holds approve_drafts.py still counts as approved, plus the
    # content picks.
    content = sum(1 for x in stops if x.get('reason') == 'review:not_personalized')
    chan = routing.get('person_channel') if isinstance(routing.get('person_channel'), dict) else {}
    pushed_before = earlier | enrolled
    held_ids = {pid for pid, _, _ in holds_full} - pushed_before
    is_li = {p: (chan.get(p) or (picks.get(p) or {}).get('channel')) == 'LinkedIn' for p in set(people)}
    email_push = sum(1 for p, li in is_li.items() if not li and p not in held_ids)
    li_push = sum(1 for p, li in is_li.items() if li and p not in held_ids)
    li_total = sum(is_li.values())
    n = would_push(rep) + len(pushed_before)
    if approved is None:
        add('push count = approved + content picks', False,
            f'would push {n}; the approved count is not readable from approve_drafts.py output')
    else:
        hi = approved - minus_sure + content
        lo = hi - minus_maybe
        ok = lo <= email_push <= hi and email_push + li_push == n
        add('push count = approved + content picks', ok,
            f'would push {n}: email {email_push}'
            + (f' ({len(pushed_before)} of them pushed before this run)' if pushed_before else '')
            + f' vs approved {approved}' + (f' - {minus_sure} listed holds' if minus_sure else '')
            + (f' (- up to {minus_maybe} more, approved or not)' if minus_maybe else '')
            + f' + content {content}'
            + (f', LinkedIn {li_push}' if li_total else '')
            + ('' if email_push + li_push == n else f'; the report pushes {n}, not {email_push + li_push}'))
    manual = [f'{content} content picks go out with this push: if Luka said to hold the content lane, stop']
    if listed_luka:
        manual.append(f'{len(listed_luka)} held for Luka, list each in the dispatch message: per_lead_invalid = '
                      f'his edit broke the Subject line; once he fixes it in Attio and says so, '
                      f'`round.py dispatch --rerun` sends it. readback_paused = Smartlead holds other text; '
                      f'`sales_campaigns unpush --fix --resume` on his word, never a rerun')
    if drafts:
        manual.append(f'Draft campaigns: their leads wait until activated, and dispatch never activates. '
                      f'Tell Luka they need his go to activate: {", ".join(drafts)}')
    if li_total:
        manual.insert(0, f'{li_push} of {li_total} LinkedIn picks go to the engine: confirm they are the ones '
                         f'linkedin_approve_queue.py queued (the judge passed them)')
    return {'ok': all(c['ok'] for c in checks), 'checks': checks, 'would_push': n, 'manual': manual,
            'holds': dict(Counter(r for _, r in holds(rep))), 'drafts': drafts, 'listed_luka': listed_luka}


def print_gate(B: str, g: dict, report: str | None) -> None:
    print(f"== {B} gate: {'PASS' if g['ok'] else 'FAIL'} ({report or 'no dry-run report'})")
    for c in g['checks']:
        print(f"  [{'ok' if c['ok'] else 'FAIL'}] {c['check']}: {c['detail']}")
    for m in g.get('manual') or []:
        print(f'  [agent] {m}')


def prior_runs(root: str, B: str, people: list[str]) -> dict:
    """Who the earlier applied dispatch runs of B pushed and read-back
    paused, by person id (report.all('dispatch', B): applied runs only, in
    `started` order; never a dry check). A run pushed everyone on the
    allowlist it did not hold; a person it held push:readback_paused was
    pushed and then paused, so is listed for Luka, never counted as a push.
    Someone one run pushed stays pushed when a later run reads them as
    already_enrolled or not_in_queue. Every dispatch of B gates with this
    (empty before the first run), so an earlier push is counted exactly
    once (F23.3, F23.9)."""
    pushed: set[str] = set()
    paused: set[str] = set()
    reports = list(report_mod().all('dispatch', B, directory=ingest_runs_dir(root)))
    for p in reports:
        held = {pid: r for pid, r, _ in holds_detailed(readj(root, p, {}) or {})}
        paused |= {pid for pid, r in held.items() if r == 'push:readback_paused'}
        pushed |= {pid for pid in people if pid not in held}
    return {'pushed': pushed - paused, 'paused': paused, 'reports': reports}


def gate_for(rs: dict, root: str, b: str, *, approved: int | None, before_approval: bool,
             resumed: bool = False) -> tuple[dict, str | None]:
    """DRY_ONLY=1 dispatch.sh for one batch, then the gate on its report.
    In the apply run this is the batch's one dry run: dispatch.sh, called
    right after a passing gate, reuses its report rather than dry-running
    again (DISPATCH_ONE_DRY_RUN=0: it dry-runs again). The gate always
    reads the batch's earlier applied dispatch runs (prior_runs): none on a
    first dispatch; on a --rerun, the people they pushed count once (F23.3)."""
    D, L = rs['plan_date'], rs['label']
    B = f'{L}-{b}'
    s = batch_state(rs, root, b)
    fin = s.get('final') or {}
    t0 = time.time()
    code, out = run(['bash', f'{W}/dispatch.sh', D, B], root, {'DRY_ONLY': '1'})
    path = report_mod().newest('dispatch', B, dry=True, since=t0 - 1, directory=ingest_runs_dir(root))
    if not path:
        return {'ok': False, 'checks': [{'check': 'dry-run report', 'ok': False,
                                         'detail': f'no dry-run report written (exit {code}): {tail(out, 8)}'}],
                'would_push': None, 'manual': [], 'holds': {}}, None
    routing = readj(root, fin.get('routing') or f'{RUNS}/{D}-{B}-final-routing.json', {}) or {}
    g = gate(readj(root, path, {}) or {},
             plan=readj(root, fin.get('plan') or f'{RUNS}/{D}-{B}-final-plan.json', {}) or {},
             routing=routing, review=review_report(root, B), approved=approved, before_approval=before_approval,
             provider_env=batch_mod(root).env().get('SENDING_PROVIDER'), resumed=resumed,
             review_problem=review_report_problem(root, B),
             prior=prior_runs(root, B, [str(x) for x in routing.get('people') or []]))
    return g, path


# ------------------------------------------------------------------ dispatch

def wanted(rs: dict, batches: list[str] | None) -> tuple[list[str], list[str]]:
    """(batches in round order, unknown names). 'b2' and '<L>-b2' both work."""
    L = rs['label']
    names = [x[len(L) + 1:] if x.startswith(L + '-') else x for x in (batches or rs.get('batches') or [])]
    unknown = [x for x in names if x not in (rs.get('batches') or [])]
    return [b for b in rs.get('batches') or [] if b in names], unknown


def already_done(rs: dict, root: str, b: str) -> bool:
    d = (rs.get('dispatch') or {}).get(b) or {}
    return d.get('status') == 'done' and bool(d.get('report')) and os.path.exists(os.path.join(root, d['report']))


def dispatched_before(rs: dict, root: str, b: str) -> bool:
    """Done, or a rerun of it stopped or failed after an earlier applied run
    (dispatch[b].runs): --rerun may name it again."""
    return already_done(rs, root, b) or bool(((rs.get('dispatch') or {}).get(b) or {}).get('runs'))


def dispatch(rs: dict, save, batches: list[str], apply: bool, approval: str | None, root: str,
            rerun: bool = False) -> int:
    """Refuse without Luka's approval for this round or with a batch not in
    review; else dry-run every batch, or (apply) dispatch them one at a
    time. `rerun` (F23.3): Luka fixed a straggler after an earlier dispatch
    and wants that batch run again; without it an already-done batch is
    skipped, never re-pushed."""
    L, D = rs['label'], rs['plan_date']
    if not batches:
        print('REFUSED: no batches named; pass exactly the batches Luka approved')
        return 1
    order, unknown = wanted(rs, batches)
    if unknown:
        print(f"REFUSED: not batches of round {L}: {', '.join(unknown)}")
        return 1
    # F24.1: archived, before any Attio or Smartlead call -- even before the
    # Attio writes reject_rule_breakers makes below. A call naming several
    # batches is refused whole.
    arch = sales_send_mod().archive_refusal([f'{L}-{b}' for b in order])
    if arch:
        print(arch)
        return 2
    why = refuse_approval(approval, L, order)
    if why:
        print(f'REFUSED: {why}. Dispatch needs Luka\'s approval of round {L}, relayed by Grok Bot.')
        return 1
    todo = [b for b in order if rerun or not already_done(rs, root, b)]
    if rerun and not any(dispatched_before(rs, root, b) for b in order):
        print('REFUSED: --rerun names no batch that was already dispatched; drop --rerun for a first run')
        return 1
    not_ready = [b for b in todo if not in_review(batch_state(rs, root, b))]
    if not_ready:
        print(f"REFUSED: not in review yet: {', '.join(f'{L}-{b}' for b in not_ready)}")
        return 1
    with dispatch_lock() as got:
        if not got:
            print('REFUSED: another dispatch is running on this machine; wait for it to finish')
            return 1
        if apply and (rs.get('rule_rejects') or {}).get('status') != 'done':
            # Normally done when the report was drafted; a failed or missing run is
            # retried here, before approve_drafts.py can flip a rule-breaker.
            rr = reject_rule_breakers(rs, root)
            save(rs)
            if rr['status'] != 'done':
                print(f"REFUSED: the hard rule-breakers are not all rejected in Attio ({rr.get('error') or 'see '}"
                      f"{rr.get('log') or ''}): reject them in Attio, then run dispatch again")
                return 1
            print(f"hard rule-breakers: {rr['hits']} found, {rr['drafts']} with a draft, all rejected or left "
                  f"for Luka" + (f" ({rr['log']})" if rr.get('log') else ''))
        # Every approval line is kept; the batches approved so far are their
        # union (Luka can approve b3 later, in its own line).
        ap = rs.get('approval') or {}
        texts = list(ap.get('texts') or ([ap['text']] if ap.get('text') else []))
        if approval not in texts:
            texts.append(approval)
        rs['approval'] = {'text': ap.get('text') or approval, 'at': ap.get('at') or now(), 'texts': texts,
                          'batches': [b for b in rs.get('batches') or []
                                      if b in set(ap.get('batches') or []) | set(order)]}
        rs.setdefault('dispatch', {})
        if rs['approval'] != ap:
            sync_point(rs, save, root, order, f'{L} (cursor round): approval for {", ".join(order)}')
        else:
            save(rs)
        for b in order:
            if b not in todo:
                d = rs['dispatch'][b]
                print(f"== {L}-{b}: already dispatched, skipped (pushed {d.get('pushed')}, held {d.get('held')}, "
                      f"{d.get('report')})")
        if not apply:
            return dry_run(rs, save, root, todo, rerun=rerun)
        for b in todo:
            if not dispatch_one(rs, save, root, b, rerun=rerun):
                return 1
        n = sum(1 for b in order if already_done(rs, root, b))
        print(f'DISPATCHED {n} batches ({len(todo)} this run, {n - len(todo)} already done)')
        return 0


def one_dry_run(root: str) -> bool:
    """One dispatch dry run per batch (2026-10-16, the default): the gate's,
    right before the push. False (DISPATCH_ONE_DRY_RUN=0 in batch.py's
    environment, which dispatch.sh reads too) restores the old three: the
    preview's gate, the apply's gate and dispatch.sh's own dry run."""
    return str(batch_mod(root).env().get('DISPATCH_ONE_DRY_RUN', '1')).strip() != '0'


def dry_run(rs: dict, save, root: str, todo: list[str], rerun: bool = False) -> int:
    """Preview only: approve_drafts.py (and, with DISPATCH_ONE_DRY_RUN=0,
    DRY_ONLY dispatch.sh) write nothing. By default the gate is not
    previewed: the apply run evaluates it once per batch, on the dry run
    right before that batch's push, and stops there on a failure."""
    D, L = rs['plan_date'], rs['label']
    gate_here = not one_dry_run(root)
    passed = 0
    for b in todo:
        B = f'{L}-{b}'
        code, out = run([sys.executable, f'{W}/approve_drafts.py', D, B], root)
        print(f'== {B} approve (dry): exit {code}\n{tail(out, 6)}')
        approved, pending = parse_approved(out, B) if code == 0 else (None, 0)
        if gate_here:
            g, path = gate_for(rs, root, b, approved=approved, before_approval=True)
            print_gate(B, g, path)
            if pending:
                print(f'  [note] {pending} drafts would be approved; the apply run re-checks the gate after approving')
            passed += g['ok']
            rs['dispatch'][b] = {'status': 'dry', 'gate': g, 'report': path, 'at': now()}
        else:
            ok = code == 0 and approved is not None
            print(f'== {B} gate: not previewed (one dry run per batch); the --apply run checks it right '
                  f'before this batch\'s push and stops there if it fails')
            if not ok:
                print(f'  [FAIL] approve_drafts.py dry run: exit {code}, approved count '
                      f'{"unreadable" if approved is None else approved}')
            if pending:
                print(f'  [note] {pending} drafts would be approved by the --apply run')
            passed += ok
            rs['dispatch'][b] = {'status': 'dry', 'gate': None, 'report': None, 'at': now()}
        sync_point(rs, save, root, b, f'{L} (cursor round): {B} dispatch dry run')
    if gate_here:
        print(f"DRY RUN: gate passed for {passed} of {len(todo)} batches; nothing was approved or sent")
    else:
        print(f"DRY RUN: {passed} of {len(todo)} batches ready; each batch's gate runs in the --apply run, "
              f"right before its push; nothing was approved or sent")
    return 0 if passed == len(todo) else 1


def dispatch_one(rs: dict, save, root: str, b: str, rerun: bool = False) -> bool:
    """approve -> gate -> dispatch -> commit for one batch. False stops the round's dispatch.
    `rerun` (F23.3): an explicit re-run of an already-dispatched batch (a
    straggler Luka fixed). The gate counts the people earlier applied runs
    pushed once, by id (prior_runs), so only the fixed straggler is new;
    `resumed` stays for a lost run alone."""
    D, L = rs['plan_date'], rs['label']
    B = f'{L}-{b}'
    d = rs['dispatch'].setdefault(b, {})
    if rerun and d.get('status') == 'done':
        d['status'] = 'rerun'        # re-enters the pipeline; 'done' would short-circuit already_done elsewhere

    def stop(status: str, reason: str) -> bool:
        d.update(status=status, error=reason[:2000], at=now())
        # the agent stops here: synced at once (min 0), never left to a trailing sync
        sync_point(rs, save, root, b, f'{L} (cursor round): {B} dispatch {status}', min_s=0)
        print(f'STOPPED at {B}: {reason}\nNothing more was dispatched; later batches were not touched.')
        return False

    if d.get('status') == 'dispatching':
        # A lost run got as far as dispatch.sh: adopt the report it wrote
        # rather than gate again (the people it pushed would read as holds).
        path = report_mod().newest('dispatch', B, since=(d.get('dispatch_started') or 0) - 1,
                                   directory=ingest_runs_dir(root))
        if path and (readj(root, path, {}) or {}).get('applied'):
            print(f'== {B}: adopting the dispatch report a lost run wrote ({path})')
            return record_done(rs, save, root, b, path)
        d['resumed'] = True          # killed inside dispatch.sh, no report: some people may be pushed already
    code, out = run([sys.executable, f'{W}/approve_drafts.py', D, B, '--apply'], root)
    print(f'== {B} approve: exit {code}\n{tail(out, 6)}')
    if code != 0:
        return stop('failed', f'approve_drafts.py exited {code}: {tail(out, 8)}')
    approved, flipped = parse_approved(out, B)
    d.update(approved=approved, flipped=flipped, approved_at=now())
    # approve_drafts.py --apply wrote <T>-<B>-approved.json: on GitHub before the sheet says Sending
    sync_point(rs, save, root, b, f'{L} (cursor round): {B} drafts approved')
    g, path = gate_for(rs, root, b, approved=approved, before_approval=False, resumed=bool(d.get('resumed')))
    print_gate(B, g, path)
    d.update(status='gate', gate=g, dry_report=path, at=now())
    sync_point(rs, save, root, b, f'{L} (cursor round): {B} dispatch gate')
    if not g['ok']:
        failed = '; '.join(f"{c['check']}: {c['detail']}" for c in g['checks'] if not c['ok'])
        return stop('stopped', f'gate failed: {failed}')

    t1 = time.time()
    d.update(status='dispatching', dispatch_started=t1, at=now())
    sync_point(rs, save, root, b, f'{L} (cursor round): {B} dispatching')
    code, out = run(['bash', f'{W}/dispatch.sh', D, B], root)
    print(f'== {B} dispatch: exit {code}\n{tail(out, 12)}')
    path = report_mod().newest('dispatch', B, since=t1 - 1, directory=ingest_runs_dir(root))
    if not path or not (readj(root, path, {}) or {}).get('applied'):
        return stop('failed', f'dispatch.sh wrote no applied report (see /tmp/gtm-disp-{B}.log): {tail(out, 8)}')
    return record_done(rs, save, root, b, path, day=date.today().isoformat())


def record_done(rs: dict, save, root: str, b: str, path: str, day: str | None = None) -> bool:
    """Record a dispatched batch from its applied report, then commit its
    files. `runs` (CONTEXT SS3.14): the first dispatch is runs[0]; a rerun
    (or an adopted lost run) appends rather than overwrites."""
    L = rs['label']
    B = f'{L}-{b}'
    d = rs['dispatch'].setdefault(b, {})
    rep = readj(root, path, {}) or {}
    if not day:
        end = rep.get('ended') or now()
        day = datetime.fromisoformat(end.replace('Z', '+00:00')).astimezone().date().isoformat()
    hb = dict(Counter(r for _, r in holds(rep)))
    at = now()
    runs = list(d.get('runs') or [])
    if not runs or runs[-1].get('report') != path:
        runs.append({'at': at, 'report': path})
    # dispatch.py stamps enrolled_date with the machine's local date
    # (date.today()), and writeback counts by that date.
    d.update(status='done', report=path, runs=runs, pushed=would_push(rep), held=len(holds(rep)),
             held_by_reason=hb, balanced=rep.get('balanced'), day=day or date.today().isoformat(), at=at,
             error=None)
    print(f"{B}: pushed {d['pushed']}, held {d['held']}" + (f" {hb}" if hb else '') + f' ({path})'
          + (f' [run {len(runs)}]' if len(runs) > 1 else ''))
    d['commit'] = sync_point(rs, save, root, b, f'{L} (cursor round): {B} dispatched')
    save(rs)
    return True


LOG_SYNC_MIN_S = 120          # batch_log.py schedules one trailing sync for a call it skips


def spawn(cmd: list[str], root: str, log: str) -> int:
    """Detached (its own session, no stdin), from the repo root with batch.py's
    environment, output appended to `log` (repo-relative). Tests replace this."""
    path = os.path.join(root, log)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a') as f:
        f.write(f'\n$ {" ".join(cmd)}   [{now()}]\n')
        f.flush()
        p = subprocess.Popen(cmd, cwd=root, env=batch_mod(root).env(), stdin=subprocess.DEVNULL, stdout=f,
                             stderr=subprocess.STDOUT, start_new_session=True)
    return p.pid


def log_sync(rs: dict, root: str, min_s: int = LOG_SYNC_MIN_S) -> None:
    """The planner sheet's Batches tab, in the background like round.py's and
    batch.py's: dispatch never waits on the sheet or Attio (a full sync under
    Attio 429s can take minutes). Output goes to the round log. One line out;
    a failure never changes the dispatch's result."""
    try:
        spawn([sys.executable, '-u', f'{W}/batch_log.py', 'sync', '--apply', '--quiet', '--min-interval-s',
               str(min_s)], root, f"{RUNS}/{rs['plan_date']}-{rs['label']}-round.log")
        print('batch_log: sync started')
    except Exception as e:  # noqa: BLE001
        print(f'batch_log: sync not run ({type(e).__name__}: {e})')


def sync_point(rs: dict, save, root: str, b: str | list[str], title: str, min_s: int = LOG_SYNC_MIN_S) -> str:
    """Save the round state, commit and push it with these batches' run files
    (the approved marker among them), THEN sync the Batches tab: what the sheet
    shows is on GitHub first, so a laptop's sync agrees with it."""
    save(rs)
    out = commit(rs, root, b, title)
    print(f'commit: {out}')
    log_sync(rs, root, min_s)
    return out


def commit(rs: dict, root: str, b: str | list[str], title: str) -> str:
    """These batches' run files (batch_files, which hold the round state too:
    never `git add -A`), under the git lock."""
    bm = batch_mod(root)
    states = [x for x in (batch_state(rs, root, y) for y in ([b] if isinstance(b, str) else b)) if x]
    s = states[0] if states else {}
    try:
        files = sorted({f for x in states for f in bm.batch_files(x)})
        if not files:
            return 'nothing to commit'
        target = 'main' if s.get('push_main', True) else \
            subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=root, text=True,
                           capture_output=True).stdout.strip() or 'main'
        return bm.commit_and_push(files, title, 'Run files only, written by '
                                  'context/process/workflows/batch-cursor/round_dispatch.py.',
                                  push=not s.get('no_push'), target=target)
    except Exception as e:  # noqa: BLE001 - a failed commit never undoes a dispatch; it is reported
        return f'commit failed: {type(e).__name__}: {e}'[:500]


# ------------------------------------------------------------------ writeback

def writeback(rs: dict, save, apply: bool, root: str) -> int:
    """writeback.py for every day a batch of this round was dispatched on:
    it syncs the Batches tab and verifies the month tab's E (SUMIFS formulas
    over that tab since 2026-10-15; it never writes an E value). Refused before any
    dispatch, and --apply refused where no sheet helper exists. A Cursor VM
    with the GSHEETS_* oauth secrets has one (batch.env() points GSHEETS_BIN
    at gsheets_oauth.py), so there --apply writes the live sheet; without
    them the box or the laptop runs it."""
    done = {b: d for b, d in (rs.get('dispatch') or {}).items() if d.get('status') == 'done'}
    if not done:
        print('REFUSED: no batch of this round is dispatched yet; writeback comes after dispatch')
        return 1
    e = batch_mod(root).env()
    real = os.path.exists(e.get('GSHEETS_BIN') or os.path.expanduser('~/bin/gsheets'))
    if not days(rs):
        print('REFUSED: the dispatched batches carry no dispatch day')
        return 1
    if apply and not real:
        print('REFUSED: writeback --apply writes the planner sheet and this machine has no gsheets helper; '
              f"run it on the box or the laptop: python3 {W}/writeback.py {sorted(days(rs))[0]} --apply")
        return 1
    rc = 0
    tails = []
    for day in sorted(days(rs)):
        code, out = run([sys.executable, f'{W}/writeback.py', day] + (['--apply'] if apply else []), root)
        print(f'== writeback {day}{"" if apply else " (dry)"}: exit {code}\n{tail(out, 12)}')
        tails.append(tail(out, 12))
        rc = rc or (1 if code else 0)
    rs['writeback'] = {'status': ('written' if apply else 'dry') if rc == 0 else 'failed',
                       'day': ','.join(sorted(days(rs))), 'tail': '\n'.join(tails)[-3000:], 'at': now()}
    save(rs)
    return rc


def days(rs: dict) -> set[str]:
    """The enrolled_date of every dispatched batch: recorded at dispatch, else
    the local date of its report's end (dispatch stamps the local date)."""
    out = set()
    for d in (rs.get('dispatch') or {}).values():
        if d.get('status') != 'done':
            continue
        if d.get('day'):
            out.add(d['day'])
        elif d.get('at'):
            out.add(datetime.fromisoformat(d['at'].replace('Z', '+00:00')).astimezone().date().isoformat())
    return out
