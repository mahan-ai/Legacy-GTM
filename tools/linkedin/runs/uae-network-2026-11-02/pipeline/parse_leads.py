import json,glob,re
from collections import Counter,defaultdict
from classify import classify,AGENT
from resolve import strict
from namematch import match
acc={r['gid']:r for r in json.load(open('accounts_resolved.json'))}
bj=json.load(open('batches.json'))
people={}
for fn in sorted(glob.glob('leads/*_b*_p*.json')):
    p,b,_=re.match(r'leads/(\w)_b(\d+)_p(\d+)',fn).groups()
    d=json.load(open(fn)); r=d.get('result') or {}
    if r.get('status')!=200: continue
    firms=[acc[g] for g in bj['batches'][int(b)]]
    for e in r.get('elements') or []:
        pid=e['id']
        cps=[c for c in (e.get('currentPositions') or []) if c.get('current',True)]
        best=None
        for c in cps:
            cn=c.get('companyName') or ''
            for f in firms:
                names=f['pf_names'].split(' | ')+[f['company_name'],f.get('company_linkedin_name') or '']
                s=max(strict(names,cn), 0.7 if max(match(n,cn) for n in names)>=0.99 else 0)
                if s>=0.7 and (best is None or s>best[0]): best=(s,f,c)
        loc=e.get('location'); loc=loc.get('linkedinText') if isinstance(loc,dict) else loc
        rec=people.get(pid) or {'id':pid,'firstName':e.get('firstName'),'lastName':e.get('lastName'),'linkedinUrl':e.get('linkedinUrl'),'location':loc,'passes':set(),'positions':[(c.get('companyName'),c.get('title'),c.get('companyId')) for c in cps],'summary':e.get('summary'),'raw':e}
        rec['passes'].add(p)
        if best:
            f,c=best[1],best[2]
            # other current positions at same firm
            same=[x for x in cps if (x.get('companyId') and x.get('companyId')==c.get('companyId')) or x.get('companyName')==c.get('companyName')]
            rec['gid']=f['gid']; rec['firm_title_options']=[x.get('title') for x in same]; rec['company_match_name']=c.get('companyName')
        people[pid]=rec
# second pass: map unmatched via companyId learned from matched people
cid2gid={}
for p in people.values():
    if 'gid' in p:
        for cn,t,cid in p['positions']:
            if cid and cn==p.get('company_match_name'): cid2gid.setdefault(cid,p['gid'])
for p in people.values():
    if 'gid' in p: continue
    hits=[(cid2gid[cid],cn) for cn,t,cid in p['positions'] if cid and cid in cid2gid]
    if hits:
        g,cn=hits[0]; p['gid']=g; p['company_match_name']=cn; p['firm_title_options']=[t for c2,t,cid in p['positions'] if cid2gid.get(cid)==g]; p['mapped_by']='companyId'
print('unique people',len(people),'matched to firm',sum(1 for p in people.values() if 'gid' in p))
um=[p for p in people.values() if 'gid' not in p]
print('unmatched examples',[(p['positions'][:2]) for p in um[:15]])
# classify
cnt=Counter(); reasons=Counter()
for p in people.values():
    if 'gid' not in p: continue
    opts=p['firm_title_options']
    # if any title at firm is agent-type and none is top/lease -> agent
    cls=[(classify(t),t) for t in opts]
    good=[c for c in cls if c[0][0]]
    agentish=any(AGENT.search(t or '') and classify(t)[0] is None for t in opts)
    if good:
        g=min(good,key=lambda c:({'top_exec':0,'leasing_lead':1,'director_other':2}[c[0][0]],c[0][1]))
        if agentish and g[0][0]=='director_other': p['cls']=(None,99,'also-agent-title'); 
        else: p['cls']=g[0]; p['title']=g[1]
    else: p['cls']=cls[0][0] if cls else (None,99,'none'); p['title']=opts[0] if opts else ''
    cnt[p['cls'][0]]+=1; reasons[p['cls'][2]]+=1
print(cnt,reasons)
json.dump({k:{**v,'passes':sorted(v['passes'])} for k,v in people.items()},open('people_parsed.json','w'),default=str)
