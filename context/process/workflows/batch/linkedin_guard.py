"""Dispatch guard (Luka 2026-10-19, bug P6): warn when a batch's LinkedIn
picks were never queued. dispatch.sh runs it per batch; it never blocks
dispatch and never queues anything itself.

    python3 context/process/workflows/batch/linkedin_guard.py <plan_date> <batch>

WHY: dispatch only hands LinkedIn picks to the engine once
linkedin_approve_queue.py --apply has put them on the Campaign queue. The
Cursor system runs that step in code; the Claude Code system runs it by hand
(runbook step 5). On 10-12 loop-oct12-b21's 8 LinkedIn picks were never
queued and the dispatch report showed them only as a count
(`picks_not_in_queue`). An applied queue step leaves the marker
tools/ingest/runs/<date>-<batch>-linkedin-queued.json; no marker for a batch
with LinkedIn picks = the step was never applied.

Prints one `WARNING linkedin-not-queued:` line, or nothing. Always exits 0
(read-only, local files only; a file it can't read prints nothing).
"""
import glob, json, os, re, sys


def linkedin_picks(plan_date: str, batch: str, root: str = '.') -> int:
    """LinkedIn picks in the batch's frozen final plan (0 when there is none)."""
    try:
        with open(os.path.join(root, f'tools/planner/runs/{plan_date}-{batch}-final-plan.json')) as f:
            picks = json.load(f).get('picks') or []
    except Exception:  # noqa: BLE001
        return 0
    return sum(1 for p in picks if p.get('channel') == 'LinkedIn')


def queued_marker(batch: str, root: str = '.') -> 'str | None':
    """The newest linkedin-queued marker for exactly this batch (b2 never matches b21)."""
    rx = re.compile(r'\d{4}-\d{2}-\d{2}-' + re.escape(batch) + r'-linkedin-queued\.json')
    found = [p for p in glob.glob(os.path.join(root, 'tools/ingest/runs', f'*-{batch}-linkedin-queued.json'))
             if rx.fullmatch(os.path.basename(p))]
    return max(found, key=os.path.getmtime) if found else None


def warning(plan_date: str, batch: str, root: str = '.') -> 'str | None':
    n = linkedin_picks(plan_date, batch, root)
    if not n or queued_marker(batch, root):
        return None
    return (f'WARNING linkedin-not-queued: {batch} has {n} LinkedIn pick{"s" if n != 1 else ""} but '
            f'linkedin_approve_queue.py was never applied for it (no tools/ingest/runs/*-{batch}-linkedin-queued.json). '
            f'They will NOT reach the engine. Put this at the top of the batch report; to queue them: '
            f'python3 context/process/workflows/batch/linkedin_approve_queue.py {plan_date} {batch} --apply')


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) >= 2:
        w = warning(argv[0], argv[1])
        if w:
            print(w)
    return 0


if __name__ == '__main__':
    sys.exit(main())
