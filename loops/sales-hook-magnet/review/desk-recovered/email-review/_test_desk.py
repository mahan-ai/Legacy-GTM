"""Offline proof (in-memory edits of real Attio reads; nothing written):
1. Luka edits email 1 in Attio  -> the record shows HIS text, not send_vars.email_1,
   and --compare flags it 'changed: email_1'.
2. set-magnet rewrites email 2   -> the record shows the new email 2; compare flags it.
3. a broken review_email          -> parse_error, would not push, fingerprint still moves.
Run from gtm-hub-live with .env sourced:  python3 <dir>/_test_desk.py
"""
import os, sys, json, copy
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import send_records as srm
from tools.ingest.attio import Attio as A
from tools.ingest import dispatch

B = 'sm-s1-b1'
base = srm.build(B)
victims = [r['record_id'] for r in base['records'][:3]]
EDIT = 'Hi {first},\n\nLUKA EDIT: shorter hook. I can call your leasing line at 8pm as a renter.\n\nBest,\nLuka'


class EditingAttio:
    """Real read-only Attio reads, then in-memory edits, as if Luka / set-magnet had written."""
    def __init__(self):
        self.real = A(dry_run=True)

    def by_ids(self, obj, ids):
        out = self.real.by_ids(obj, ids)
        if obj != 'people':
            return out
        out = copy.deepcopy(out)
        p0, p1, p2 = (out[v] for v in victims)
        first = dispatch._names(p0)[0]
        p0['values']['review_email'][0]['value'] = f'Campaign: x\nPair: y\nVerifier: z\n\nSubject: edited subject\n\n' + EDIT.format(first=first)
        sv = json.loads(A.value(p1, 'send_vars'))
        sv['email_2'] = 'SET-MAGNET email 2 for ' + dispatch._names(p1)[0]
        p1['values']['send_vars'][0]['value'] = json.dumps(sv)
        p2['values']['review_email'][0]['value'] = 'no subject line here'
        return out


new = srm.build(B, attio=EditingAttio())
n = {r['record_id']: r for r in new['records']}
r0, r1, r2 = (n[v] for v in victims)
sv0 = json.loads(A.value(A(dry_run=True).by_ids('people', [victims[0]])[victims[0]], 'send_vars'))
ok = []
ok.append(('edited subject shown', r0['subject'] == 'edited subject' and r0['steps'][0]['subject'] == 'edited subject'))
ok.append(('edited email 1 shown, not send_vars.email_1', 'LUKA EDIT' in r0['email_1'] and r0['email_1'] != sv0['email_1'] and r0['steps'][0]['body'] == r0['email_1']))
ok.append(('follow-ups thread under the edited subject', r0['steps'][1]['subject'] == 'RE: edited subject'))
ok.append(('luka_edit flag', r0['luka_edit'] is True))
ok.append(('set-magnet email 2 shown', r1['email_2'].startswith('SET-MAGNET') and r1['steps'][1]['body'] == r1['email_2']))
ok.append(('broken review_email -> parse_error, no push', bool(r2['parse_error']) and r2['would_push'] is False and r2['subject'] is None))
code, lines = srm.compare(base, new)
print('\n'.join(lines))
ok.append(('compare exit 1', code == 1))
ok.append(('compare names all 3', all(any(r['name'] in l for l in lines) for r in (r0, r1, r2))))
code2, _ = srm.compare(base, base)
ok.append(('compare same -> exit 0', code2 == 0))
for k, v in ok:
    print('PASS' if v else 'FAIL', k)
sys.exit(0 if all(v for _, v in ok) else 1)
