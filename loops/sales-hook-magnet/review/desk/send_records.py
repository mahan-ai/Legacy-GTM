"""READ-ONLY. The exact sales sequence every lead of batch B will get: one
record per sales (magnet, per-lead) pick, read live from Attio and Smartlead.

The text is what dispatch pushes, built by dispatch's own function:
dispatch.lead_payload(person, company, send_vars=dispatch.send_vars_for(person,
campaign), per_lead=True)['custom_variables'], i.e. subject + email 1 from the
person's review_email (Luka's text if he edited it) and emails 2-3 from the
person's send_vars. Who is in the batch comes from sales_send.review_report(B).
Never the review report's own text, never send_vars.subject_1/email_1.

Run from the repo root with .env sourced:

    python3 loops/sales-hook-magnet/review/desk/send_records.py <B> [--out FILE] [--full]
    python3 loops/sales-hook-magnet/review/desk/send_records.py <B> --compare SNAPSHOT
        # the gate right before approve_drafts --apply

SNAPSHOT is the snapshots/<B>-<set hash>.json extract.py wrote for the page
Luka reviewed (a --out file or the desk's data.json also work). --compare prints
'fingerprints: <n> same · <k> changed · <a> added · <r> removed' and exits 1
when anything differs: a lead's own text/campaign/address moved, a lead was
added or removed, a campaign's own step copy changed, or the snapshot file
itself was hand-edited (its stored set hash no longer matches its records).
0 = identical, 2 = could not run at all -- no report for this batch, a file
for another batch, or an Attio/Smartlead client error (AttioError,
SmartleadError, including a missing ATTIO_API_KEY/SMARTLEAD_API_KEY): one
line on stderr, never a traceback, never exit 1.

Nothing here writes: Attio(dry_run=True).by_ids and Smartlead GETs only.

Fingerprint (unchanged from the set Luka reviewed on 2026-10-28, 5d05be33abfa):
sha256 of json.dumps([subject, email_1, email_2, email_3], ensure_ascii=False,
sort_keys=True), the 4 pushed fields as plain text.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)             # the gtm-hub repo root, from any cwd
from tools.ingest.attio import Attio as A, AttioError            # noqa: E402
from tools.ingest import dispatch, review, sales_send as ss     # noqa: E402
from tools.ingest.smartlead import SmartleadError                # noqa: E402

PUSHED = ('subject_1', 'email_1', 'email_2', 'email_3')          # the 4 custom variables
LEVEL_ORDER = {'L4': 0, 'L3': 1, 'L2': 2, 'L1': 3}
DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']


class CannotRun(RuntimeError):
    pass


def sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def fingerprint(cv: dict | None, review_email=None, send_vars=None) -> str:
    """sha256 of [subject, email_1, email_2, email_3] exactly as pushed (plain
    text; Smartlead's HTML copy is a pure function of it). A review_email that
    does not parse has no pushed text (dispatch holds it per_lead_invalid);
    it is fingerprinted from the raw field so any edit to it still shows."""
    if cv is not None:
        return sha([str(cv.get(k) or '') for k in PUSHED])
    sv = send_vars or {}
    return sha(['UNPARSED', str(review_email or ''), str(sv.get('email_2') or ''), str(sv.get('email_3') or '')])


def set_hash(records) -> str:
    """One hash over the whole batch: who, which campaign, which address, which text."""
    lines = sorted(f"{r['record_id']} {r['campaign_id']} {r['email']} {r['fingerprint']}" for r in records)
    return hashlib.sha256('\n'.join(lines).encode()).hexdigest()


def days_label(days) -> str:
    d = sorted(int(x) for x in days or ())
    if d == [1, 2, 3, 4, 5]:
        return 'Mon-Fri'
    return ', '.join(DOW[x] for x in d if 0 <= x < 7) or '?'


def campaign_info(provider, cid) -> dict:
    """What the campaign itself holds (never per lead): its steps as templates,
    the day each step goes out, the window, and the mailbox pool. Only named
    fields are copied: the raw account rows carry credentials."""
    c = provider.campaign(cid)
    if c is None:
        return {'id': str(cid), 'missing': True}
    days, day = [], 0
    for st in c.steps:
        days.append(day)
        day += int(st.delay_after_days or 0)
    steps = [{'step': i + 1, 'day': days[i],
              'variants': [{'subject': v.subject or '', 'body': v.body or ''} for v in st.variants if not v.disabled]}
             for i, st in enumerate(c.steps)]
    accts = (c.raw or {}).get('email_accounts') or []
    sched = c.schedule
    return {
        'id': c.id, 'name': c.name, 'status': c.status,
        'plain_text': c.text_only, 'open_tracking': c.open_tracking, 'link_tracking': c.link_tracking,
        'sender_pool': {
            'from_names': sorted({(a.get('from_name') or '').strip() for a in accts} - {''}),
            'mailboxes': len(c.senders),
            'domains': len({s.split('@')[-1] for s in c.senders}),
            'ai_esp_matching': bool((c.raw or {}).get('enable_ai_esp_matching')),
            'signatures': sum(1 for a in accts if (a.get('signature') or '').strip()),
        },
        'schedule': {'timezone': sched.timezone if sched else None,
                     'days': days_label(sched.days) if sched else None,
                     'start': sched.start if sched else None, 'end': sched.end if sched else None,
                     'step_days': days},
        'steps': steps,
        'copy_hash': sha(steps),
    }


def lead_steps(camp: dict, payload: dict | None) -> list[dict]:
    """Each campaign step filled for this lead the way Smartlead fills it
    (review.fill over the exact push payload). A follow-up with a blank
    subject goes as a reply in the same thread: Smartlead sends it as
    'RE: <email 1 subject>' from the same mailbox (dev sends 2026-10-27/28)."""
    out, first_subject = [], ''
    for st in camp.get('steps') or []:
        for vi, v in enumerate(st['variants']):
            subj_t, body_t = v['subject'], v['body']
            subj, u1 = review.fill(subj_t, payload) if payload and subj_t else (subj_t, [])
            body, u2 = review.fill(body_t, payload) if payload else (body_t, [])
            threaded = st['step'] > 1 and not subj_t.strip()
            if st['step'] == 1 and vi == 0:
                first_subject = subj
            out.append({'step': st['step'], 'variant': 'ABCDEFGH'[vi] if len(st['variants']) > 1 else '',
                        'day': st['day'], 'threaded': threaded,
                        'subject': f'RE: {first_subject}' if threaded else subj,
                        'body': body, 'unfilled': list(dict.fromkeys(u1 + u2))})
    return out


def problems(sv, review_email, cv) -> list[str]:
    """per_lead_hold's content checks 5-7 (hidden behind 'not approved' until
    the flip) plus braces left in subject / email 1. Display only."""
    out = [f'blank {k}' for k in ('_hook_id', '_magnet_id', '_config_version') if not str(sv.get(k) or '').strip()]
    if ss.parse_review_email(review_email) is None:
        out.append('review_email does not parse (no Subject line, empty subject or empty body)')
    for k in ('email_2', 'email_3'):
        out += [f'{k}: {p}' for p in ss.followup_problems(sv.get(k))]
    for k in ('subject_1', 'email_1'):
        t = str((cv or {}).get(k) or '')
        if '{{' in t or '}}' in t:
            out.append(f'{k}: braces left')
    return out


def build(batch: str, provider=None, attio=None) -> dict:
    """Every sales pick of `batch`, its exact pushed text and its sequence."""
    path, rep, problem = ss.review_report(batch)          # report.newest('review', B), applied only
    if problem:
        raise CannotRun(f'{batch}: review report {problem} ({path})')
    rv = rep['report']['review']
    renders = rv['renders']
    sales = [r for r in renders if ss.is_magnet_campaign(r.get('campaign_name'))]
    others = [{k: r.get(k) for k in ('record_id', 'campaign_name', 'campaign_id', 'outcome')}
              for r in renders if not ss.is_magnet_campaign(r.get('campaign_name'))]
    rendered = ss.rendered_ids(rep)
    if provider is None:
        from tools.ingest.smartlead import SmartleadProvider
        provider = SmartleadProvider(dry_run=True)
    a = attio or A(dry_run=True)
    people = a.by_ids('people', [r['record_id'] for r in sales]) if sales else {}
    comp_ids = {rid: ((p.get('values') or {}).get('company') or [{}])[0].get('target_record_id')
                for rid, p in people.items()}
    companies = a.by_ids('companies', sorted({c for c in comp_ids.values() if c})) if comp_ids else {}
    camps = {}
    records = []
    for r in sales:
        rid, camp_name, cid = r['record_id'], r.get('campaign_name'), str(r.get('campaign_id') or '')
        if cid not in camps:
            camps[cid] = campaign_info(provider, cid)
        info = camps[cid]
        if info.get('missing'):
            # provider.campaign(cid) came back None: a 404 (deleted/wrong id)
            # or SMARTLEAD_API_KEY unset (SmartleadProvider.campaign returns
            # None, not an error, when there is no key). `info` then has no
            # 'name'/'copy_hash', and letting it flow into `records`/`campaigns`
            # would make compare() misreport this as a changed campaign and
            # then crash indexing ['name'] -- a bare traceback, exit 1, lying
            # that the reviewed set moved. Fail closed here instead: exit 2,
            # one line, the real cause.
            raise CannotRun(f'{batch}: campaign {cid} not found in Smartlead '
                             '(deleted, wrong id, or SMARTLEAD_API_KEY not set)')
        person = people.get(rid) or {}
        company = companies.get(comp_ids.get(rid))
        sv = dispatch.send_vars_for(person, camp_name)          # Attio now, not the report's copy
        review_email = A.value(person, 'review_email') if person else None
        payload, cv, parse_error = None, None, None
        try:
            payload = dispatch.lead_payload(person, company, send_vars=sv, per_lead=True)   # the exact push body
            cv = payload['custom_variables']
        except ValueError as e:                                  # review_email does not parse
            parse_error = str(e)
        except Exception as e:                                   # noqa: BLE001 (missing person etc.)
            parse_error = f'{type(e).__name__}: {e}'
        hold = ss.per_lead_hold(person, sv, camp_name, batch=batch, rendered_ids=rendered) if person else (
            'missing', 'person not readable in Attio')
        first, last = dispatch._names(person) if person else ('', '')
        records.append({
            'record_id': rid,
            'name': ' '.join(x for x in (first, last) if x),
            'first_name': first, 'last_name': last,
            'title': A.value(person, 'job_title') if person else None,
            'firm': (payload or {}).get('company_name') or (A.value(company, 'name') if company else None),
            'level': review.draft_level(camp_name),
            'email': dispatch._email(person) if person else None,
            'campaign_name': camp_name, 'campaign_id': cid,
            'hook_id': sv.get('_hook_id'), 'magnet_id': sv.get('_magnet_id'),
            'config_version': sv.get('_config_version'),
            'subject': (cv or {}).get('subject_1'), 'email_1': (cv or {}).get('email_1'),
            'email_2': (cv or {}).get('email_2', sv.get('email_2')), 'email_3': (cv or {}).get('email_3', sv.get('email_3')),
            'sender_pool': info.get('sender_pool'),
            'schedule': info.get('schedule'),
            'steps': lead_steps(info, payload),
            'fingerprint': fingerprint(cv, review_email, sv),
            'parse_error': parse_error,
            'hook_status': A.value(person, 'hook_status') if person else None,
            'luka_edit': review.luka_edited(review_email, sv),
            'would_push': hold is None, 'hold': list(hold) if hold else None,
            'problems': problems(sv, review_email, cv),
            'report_outcome': r.get('outcome'),
        })
    records.sort(key=lambda x: (LEVEL_ORDER.get(x['level'], 9), x['campaign_name'] or '', x['name'] or '', x['record_id']))
    by_reason = rv.get('by_reason') or {}
    h = set_hash(records)
    return {
        'batch': batch,
        'built_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
        'review_report': os.path.relpath(path, ROOT),
        'review_started': rep.get('started'),
        'review': {'picks': rv.get('picks'), 'rendered': rv.get('rendered'),
                   'written': rv.get('written'), 'by_reason': by_reason,
                   'over_cap': by_reason.get('review:over_cap', 0),
                   'cap': getattr(review, 'MAX_DRAFTS', None)},
        'archived': ss.archive_refusal([batch]),
        'campaigns': camps,
        'records': records,
        'others': others,
        'set_hash': h,
        'set_hash_short': h[:12],
    }


# ------------------------------------------------------------------ compare

def _batch_from_file(path: str, batch: str) -> dict:
    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    if isinstance(d, dict) and 'records' in d and d.get('batch') == batch:
        return d                                             # a --out file
    for b in (d.get('batches') or []) if isinstance(d, dict) else []:
        if b.get('batch') == batch:
            return b                                         # the desk's data.json
    raise CannotRun(f'{path}: no records for batch {batch}')


def compare(old: dict, new: dict) -> tuple[int, list[str]]:
    """(exit code, lines). A record is changed when its text fingerprint,
    campaign or address moved; the campaign's own step copy is checked too."""
    o = {r['record_id']: r for r in old['records']}
    n = {r['record_id']: r for r in new['records']}
    same, changed = [], []
    for rid in o.keys() & n.keys():
        a, b = o[rid], n[rid]
        what = [k for k in PUSHED if (a.get('subject' if k == 'subject_1' else k) or '') != (b.get('subject' if k == 'subject_1' else k) or '')]
        if a['fingerprint'] != b['fingerprint'] and not what:
            what = ['text']
        if a['campaign_id'] != b['campaign_id']:
            what.append(f"campaign {a['campaign_name']} -> {b['campaign_name']}")
        if (a.get('email') or '') != (b.get('email') or ''):
            what.append('email address')
        (changed if what else same).append((b, what))
    added = [n[r] for r in n.keys() - o.keys()]
    removed = [o[r] for r in o.keys() - n.keys()]
    copy_moved = [cid for cid, c in (new.get('campaigns') or {}).items()
                  if cid in (old.get('campaigns') or {}) and old['campaigns'][cid].get('copy_hash') != c.get('copy_hash')]
    lines = [f'fingerprints: {len(same)} same · {len(changed)} changed · {len(added)} added · {len(removed)} removed']
    lines += [f"  changed: {b['name']} ({b['firm']}, {b['level']}): {', '.join(w)}" for b, w in changed]
    lines += [f"  added:   {r['name']} ({r['firm']}, {r['level']})" for r in added]
    lines += [f"  removed: {r['name']} ({r['firm']}, {r['level']})" for r in removed]
    lines += [f"  campaign copy changed: {new['campaigns'][c]['name']} ({c})" for c in copy_moved]
    old_set = set_hash(old['records'])                  # recomputed, never trusted from the file
    lines.append(f"set: reviewed {old_set[:12]} (built {old.get('built_at')}) · now {new['set_hash_short']}")
    edited = old.get('set_hash') and old['set_hash'] != old_set
    if edited:
        lines.append(f"  the file's stored set hash {str(old['set_hash'])[:12]} does not match its records: it was edited")
    bad = changed or added or removed or copy_moved or edited
    return (1 if bad else 0), lines


def header(b: dict) -> str:
    return f"Batch {b['batch']} · {len(b['records'])} leads · built {b['built_at']} · fingerprint set {b['set_hash_short']}"


def main(argv) -> int:
    if not argv or argv[0].startswith('-'):
        print(__doc__)
        return 2
    batch = argv[0]
    for flag in ('--compare', '--out'):
        if flag in argv and argv.index(flag) + 1 >= len(argv):
            print(f'CANNOT RUN: {flag} needs a file', file=sys.stderr)
            return 2
    try:
        old = _batch_from_file(argv[argv.index('--compare') + 1], batch) if '--compare' in argv else None
        new = build(batch)
    except (CannotRun, OSError, ValueError, AttioError, SmartleadError) as e:
        # Attio/Smartlead client errors (a timeout, a 500, a missing
        # ATTIO_API_KEY/SMARTLEAD_API_KEY -- both raise with "... is not
        # set") land here too: one line, never a traceback, never exit 1
        # (exit 1 means "the reviewed set moved", not "could not check").
        print(f'CANNOT RUN: {e}', file=sys.stderr)
        return 2
    if old is not None:
        code, lines = compare(old, new)
        print(header(new))
        print('\n'.join(lines))
        print('SAME: safe to approve this exact set' if code == 0 else 'DIFFERENT: rebuild the desk and have Luka re-review before approve_drafts --apply')
        return code
    if '--out' in argv:
        out = argv[argv.index('--out') + 1]
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(new, f, indent=1, ensure_ascii=False)
        print('wrote', out)
    print(header(new))
    if new['archived']:
        print(new['archived'])
    for x in new['records']:
        state = 'would push' if x['would_push'] else f"held {x['hold'][0]}"
        print(f"  {x['level']} · {x['name']} · {x['firm']} · {x['email']} · {x['hook_id']}x{x['magnet_id']} "
              f"· fp {x['fingerprint'][:10]} · {state}{' · PROBLEMS ' + '; '.join(x['problems']) if x['problems'] else ''}")
        if '--full' in argv:
            for st in x['steps']:
                print(f"    -- step {st['step']}{st['variant']} · day {st['day']} · {st['subject']}\n" +
                      '\n'.join('       ' + l for l in st['body'].split('\n')))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
