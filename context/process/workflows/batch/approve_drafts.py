"""After Luka says "approved": flip every drafted email of the given batches to
approved, then read the status back.

    python3 context/process/workflows/batch/approve_drafts.py <plan_date> loop-oct09-b17 loop-oct09-b18 ... [--apply]

Only Email picks with a rendered review email whose hook_status is still the
draft value are touched; anything Luka edited or held keeps its status. With
--apply each batch with at least one approved email (read back) then gets the
marker tools/ingest/runs/<today>-<batch>-approved.json ({"batch", "at" (UTC
ISO), "approved": read-back approved, "of": rendered review emails}; counts
only, commit it with the batch's files), which the planner sheet's Batches tab
reads as Sending, and the tab is synced (batch_log.py). A batch with none
approved gets no marker (it would show Sending, then Stalled, with nothing to
send). A marker that can't be written prints one line and never fails the step.

    ... approve_drafts.py <plan_date> <L>-b21 <L>-b22 --apply \
        --approval 'Luka approved round <L>, batches b21,b22: "<his exact words>"'

Sales hook x magnet (F23.1, F23.11, F24.1; 2026-10-26): per-lead magnet
drafts flip with everything else, but never a stale one: a per-lead pick
(an Email pick on a `.../magnet` row) flips only when its send_vars `_batch`
is this batch AND the person is in the batch's newest applied review report
(`report.newest('review', B)` renders). A second line follows the read-back
line: `per-lead: approved fresh, not enrolled <n> · rejected <r> · stale <s>`.
Refusals, nothing written: an archived batch (archived-batches.json; the
whole call, before anything is read): `REFUSED: <B> is archived (<reason>);
nothing read or sent`, exit 2; a batch with per-lead drafts of its own
`_batch` and no complete applied review report (missing or `partial`):
`REFUSED: <B> has per-lead drafts but no matching review report: re-run
review render --apply`, exit 2.

--approval: the same check Cursor's dispatch runs (batch-cursor/round_dispatch.py
refuse_approval), before anything is read from or written to Attio. The line
must name round <L> (the batches' shared label) and exactly the batches given,
and his words must hold no hold or negation word ("approved, but hold b22"
never flips b22). Refused, it prints REFUSED and exits 1 with nothing touched;
a check that can't load refuses too. Without --approval nothing changes.
"""
import collections, importlib.util, json, os, subprocess, sys
from datetime import date, datetime, timezone
from tools.ingest.attio import Attio
from tools.ingest import dispatch
from tools.ingest import sales_send as ss

ROUND_DISPATCH_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'batch-cursor', 'round_dispatch.py')
RELAY = 'Luka approved round <L>, batches b1,b2: "<his exact words>"'


def log_sync() -> None:
    """Refresh the planner sheet's Batches tab (batch_log.py) after this step
    changed a batch. Throttled to one sync per 120 s (a skipped call leaves one
    trailing sync behind, so the last change still shows). Fault tolerant: a
    failed sync prints one line and never changes this step's exit code (the
    log must never stop a batch)."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(x for x in (root, os.environ.get('PYTHONPATH')) if x))
    if not os.path.exists(os.path.join(here, 'batch_log.py')):
        print('batch_log: batch_log.py not found, Batches tab not synced')
        return
    sys.stdout.flush()           # this step's own lines first, then the sync's
    try:
        subprocess.run([sys.executable, os.path.join(here, 'batch_log.py'), 'sync', '--apply', '--quiet',
                        '--min-interval-s', '120'],
                       cwd=root, env=env, timeout=900)
    except Exception as e:  # noqa: BLE001
        print(f'batch_log: sync not run ({type(e).__name__}: {e})')


def write_marker(batch: str, approved: int, rendered: int) -> 'str | None':
    """The approved marker (counts only, no names): written after the flip.
    Fault tolerant: a failed write prints one line and returns None (the flip
    already happened; the marker must never fail the step)."""
    path = f'tools/ingest/runs/{date.today().isoformat()}-{batch}-approved.json'
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            json.dump({'batch': batch, 'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                       'approved': approved, 'of': rendered}, f, indent=1)
    except Exception as e:  # noqa: BLE001
        print(f'batch_log: marker not written ({type(e).__name__}: {e})')
        return None
    return path


def refuse_approval(text: str, batches: list) -> 'str | None':
    """Why `text` is not Luka's approval of exactly these batches, or None:
    Cursor's own check (round_dispatch.refuse_approval) with L = the round
    label every batch shares (<L>-bN). Fails closed: batches of no single
    round, or a check that can't load, refuse."""
    rounds = {b.rsplit('-', 1)[0] for b in batches}
    if not batches or len(rounds) != 1 or any('-' not in b for b in batches):
        return f"the batches ({' '.join(batches) or 'none'}) are not one round's <L>-bN batches; run one round at a time"
    L = rounds.pop()
    try:
        spec = importlib.util.spec_from_file_location('batch_cursor_round_dispatch', os.path.abspath(ROUND_DISPATCH_PY))
        rd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rd)
        return rd.refuse_approval(text, L, [b[len(L) + 1:] for b in batches])
    except Exception as e:  # noqa: BLE001 - no check, no approval
        return f'the approval check could not run ({type(e).__name__}: {e})'[:300]


def row_names(plan: dict) -> dict:
    """{campaign_row: row name} from the final plan's allocation rows."""
    out = {}
    for g in (plan.get('allocation') or {}).get('groups') or []:
        for row in g.get('rows') or []:
            if row.get('row') is not None:
                out[row['row']] = row.get('name')
    return out


def is_per_lead_pick(pick: dict, names: dict) -> bool:
    """A sales hook x magnet pick: an Email pick on a `.../magnet` row."""
    if pick.get('channel') != 'Email':
        return False
    return (pick.get('use_case') == ss.MAGNET_TOKEN
            or ss.is_magnet_campaign(names.get(pick.get('campaign_row'))))


def enrolled_in(rows: list, campaign_name: str) -> bool:
    """An enrollment in that campaign that claims a send (Never sent excepted)."""
    return any(Attio.value(e, 'campaign_name') == campaign_name
               and Attio.value(e, 'outcome') != ss.NEVER_SENT for e in rows)


def decide(b: str, plan: dict, recs: dict, *, review=None) -> dict:
    """Pass 1 for one batch, nothing written: who flips, and the per-lead
    classes. A per-lead draft flips only when fresh: send_vars `_batch` is
    this batch AND the person is in the batch's newest applied review report
    (`rendered_ids`). Rejected stays rejected, approved stays approved.
    `review` = (path, doc, problem) from `sales_send.review_report(b)`."""
    names = row_names(plan)
    picks = plan['picks']
    ids = [p['record_id'] for p in picks if p['channel'] == 'Email']
    per_lead_ids = {p['record_id'] for p in picks if is_per_lead_pick(p, names)}
    path, doc, problem = review or (None, None, 'missing')
    rendered = ss.rendered_ids(doc) if (doc is not None and not problem) else set()
    out = {'ids': ids, 'flip': [], 'fresh': {}, 'rejected': [], 'stale': [],
           'same_batch_drafts': 0, 'review_problem': problem}
    for rid in ids:
        rec = recs.get(rid) or {}
        status = Attio.value(rec, dispatch.HOOK_STATUS)
        has_email = bool(Attio.value(rec, dispatch.REVIEW_EMAIL))
        if rid not in per_lead_ids:
            if has_email and status == dispatch.DRAFT:
                out['flip'].append(rid)
            continue
        sv = dispatch.read_send_vars(rec)
        per_lead = ss.uses_per_lead_copy(sv)
        if not has_email and not per_lead:
            continue                      # render stopped them: nothing to approve
        if status == dispatch.REJECTED:
            out['rejected'].append(rid)
            continue
        if per_lead and status == dispatch.DRAFT and sv.get(ss.SV_BATCH) == b:
            out['same_batch_drafts'] += 1
        if not per_lead or sv.get(ss.SV_BATCH) != b or rid not in rendered:
            out['stale'].append(rid)       # never flipped (F23.5)
            continue
        out['fresh'][rid] = sv.get(ss.SV_CAMPAIGN) or ''
        if has_email and status == dispatch.DRAFT:
            out['flip'].append(rid)
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    approval = None
    for i, a in enumerate(argv):
        if a == '--approval' or a.startswith('--approval='):
            approval = a.split('=', 1)[1] if '=' in a else (argv[i + 1] if i + 1 < len(argv) else '')
            argv = argv[:i] + argv[i + (1 if '=' in a else 2):]
            break
    plan_date, batches = argv[0], [a for a in argv[1:] if not a.startswith('--')]
    apply = '--apply' in argv
    # F24.1: an archived batch is refused before anything is read (the whole call).
    refusal = ss.archive_refusal(batches)
    if refusal:
        print(refusal)
        return 2
    if approval is not None:
        why = refuse_approval(approval, batches)
        if why:
            print(f'REFUSED: {why}. Nothing approved' + ('' if 'relay line' in why else f'; the relay line is {RELAY}'))
            return 1
    w, r = Attio(dry_run=not apply), Attio(dry_run=True)
    # Pass 1, every batch, nothing written: a batch with per-lead drafts of its
    # own `_batch` and no complete applied review report refuses the call
    # (F23.11): it must never read as "every sales email stale".
    work, refused = [], []
    for b in batches:
        plan = json.load(open(f'tools/planner/runs/{plan_date}-{b}-final-plan.json'))
        ids = [p['record_id'] for p in plan['picks'] if p['channel'] == 'Email']
        recs = r.by_ids('people', ids)
        names = row_names(plan)
        review = ss.review_report(b) if any(is_per_lead_pick(p, names) for p in plan['picks']) else None
        dec = decide(b, plan, recs, review=review)
        if dec['same_batch_drafts'] and dec['review_problem']:
            refused.append(ss.REVIEW_REFUSAL.format(batch=b))
        work.append((b, dec))
    if refused:
        for line in refused:
            print(line)
        return 2
    tot = collections.Counter()
    for b, dec in work:
        ids = dec['ids']
        for rid in dec['flip']:
            w.merge('people', rid, {dispatch.HOOK_STATUS: dispatch.APPROVED})
        n = len(dec['flip'])
        after = r.by_ids('people', ids)
        c = collections.Counter(Attio.value(after[i], dispatch.HOOK_STATUS) or 'none'
                                for i in ids if Attio.value(after.get(i) or {}, dispatch.REVIEW_EMAIL))
        tot.update(c)
        # round_dispatch.py (Cursor) parses this exact line: keep its shape
        print(b, 'approved now' if apply else 'would approve', n, '| read-back', dict(c))
        fresh = dec['fresh']
        approved = [rid for rid in fresh
                    if (Attio.value(after.get(rid) or {}, dispatch.HOOK_STATUS) == dispatch.APPROVED
                        or (not apply and rid in dec['flip']))]
        rows = r.referencing('campaign_enrollments', 'person', approved) if approved else []
        by_person = collections.defaultdict(list)
        for e in rows:
            ref = (e.get('values') or {}).get('person') or []
            if ref:
                by_person[ref[0].get('target_record_id')].append(e)
        n_fresh = sum(1 for rid in approved if not enrolled_in(by_person.get(rid, []), fresh[rid]))
        print(f"per-lead: approved fresh, not enrolled {n_fresh} · rejected {len(dec['rejected'])} "
              f"· stale {len(dec['stale'])}")
        if apply and c.get(dispatch.APPROVED, 0) > 0:     # none approved: no marker (nothing to send)
            write_marker(b, c.get(dispatch.APPROVED, 0), sum(c.values()))
    print('TOTAL', dict(tot))
    if apply:
        log_sync()           # after the markers: the batches show as Sending
    return 0


if __name__ == '__main__':
    sys.exit(main())
