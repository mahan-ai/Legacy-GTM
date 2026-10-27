"""
Makes `podcast-payload.json`, the TEST-1 chain's check 9 golden: the payload
TODAY's dispatch (origin/main, before any sales-magnet code) builds for the
chain's podcast pick. Two steps, two checkouts, no network:

  1. On the sales-magnet branch (this file's own checkout), dump the podcast
     pick exactly as the chain hands it to dispatch (after review render and
     approve):
         PYTHONPATH=. python3 tools/ingest/fixtures/e2e/podcast_golden.py --dump /tmp/pod-state.json
  2. In a worktree of origin/main (`git worktree add /tmp/oc-main origin/main`),
     run THAT checkout's dispatch dry run on it and write the golden:
         PYTHONPATH=/tmp/oc-main python3 tools/ingest/fixtures/e2e/podcast_golden.py \\
             --make /tmp/pod-state.json tools/ingest/fixtures/e2e/podcast-payload.json --sha <origin/main sha>

Step 2 imports only `tools.ingest.dispatch` and `tools.ingest.test_ingest`
(its fakes) from the checkout on PYTHONPATH, so the payload is built by that
checkout's code alone. Regenerate only when today's podcast payload
legitimately changes on main.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile


def dump(out_path: str) -> int:
    from tools.ingest import test_sales_chain as T
    with tempfile.TemporaryDirectory() as tmp, T.no_network():
        T.S['tmp'] = tmp
        for name in ('check_1_yaml', 'check_2_prepare', 'check_3_writer_verifier', 'check_4_review_render',
                     'check_5_edit_and_approve'):
            T.CURRENT[0] = name
            getattr(T, name)()
        if T.FAILURES:
            print('\n'.join(T.FAILURES))
            return 1
        pod = T.W['podcast']
        attio = T.S['attio']
        state = {'person': attio.record('people', pod['record_id']),
                 'company': attio.record('companies', pod['account_id']),
                 'routing': T.routing_for(T.S['plan'], attio, [pod['record_id']]),
                 'campaigns': {T.W['campaigns']['podcast']['id']:
                               T.S['provider_campaigns'][T.W['campaigns']['podcast']['id']]}}
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=1, ensure_ascii=False)
    print(f'dumped {out_path}')
    return 0


def make(in_path: str, out_path: str, sha: str) -> int:
    from tools.ingest import dispatch
    from tools.ingest.test_ingest import _ICP, _FakeAttio, _FakeInstantly

    with open(in_path, encoding='utf-8') as f:
        state = json.load(f)

    class Capture(_FakeInstantly):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.name = 'smartlead'
            self.payloads = []

        def add_lead(self, cid, lead):
            self.payloads.append((cid, copy.deepcopy(lead)))
            return super().add_lead(cid, lead)

    attio = _FakeAttio([state['person']], [state['company']], [], dry_run=True)
    provider = Capture(state['campaigns'], dry_run=True)
    d = dispatch.Dispatcher(attio, provider, icp=_ICP)
    d.sleep = lambda s: None
    d.execute(state['routing'], write_run_report=False, label='podcast-golden')
    if len(provider.payloads) != 1:
        print(f'expected 1 podcast push, got {len(provider.payloads)}')
        return 1
    cid, payload = provider.payloads[0]
    doc = {'about': "TEST-1 check 9: the chain's podcast pick as origin/main's dispatch (no sales-magnet "
                    "code) builds it, dry run. Made by tools/ingest/fixtures/e2e/podcast_golden.py.",
           'made_from': sha, 'campaign_id': cid, 'payload': payload}
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
        f.write('\n')
    print(f'wrote {out_path} from {sha}')
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='podcast_golden.py')
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--dump', metavar='OUT')
    g.add_argument('--make', nargs=2, metavar=('IN', 'OUT'))
    p.add_argument('--sha', default='origin/main')
    args = p.parse_args(argv)
    return dump(args.dump) if args.dump else make(args.make[0], args.make[1], args.sha)


if __name__ == '__main__':
    sys.exit(main())
