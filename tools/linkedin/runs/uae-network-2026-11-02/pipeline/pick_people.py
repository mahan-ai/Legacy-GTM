import json,re
from collections import defaultdict,Counter
P=json.load(open('people_parsed.json')); acc={r['gid']:r for r in json.load(open('accounts_resolved.json'))}
UAE=re.compile(r'united arab emirates|dubai|abu dhabi|sharjah|ajman|ras al|fujairah|umm al|uae',re.I)
by=defaultdict(list); dropped=Counter()
for p in P.values():
    if p.get('gid') is None: dropped['no-firm-match']+=1; continue
    if not p['cls'][0]: dropped['title:'+p['cls'][2]]+=1; continue
    if not UAE.search(p.get('location') or ''): dropped['location-not-uae']+=1; continue
    if p['cls'][2]=='associate-tier': dropped['title:associate-tier']+=1; continue
    pos=[x for x in p['positions'] if x[0]==p.get('company_match_name')]
    if not any(x[2] for x in pos):
        from resolve import strict
        a=acc[p['gid']]
        if strict(a['pf_names'].split(' | ')+[a['company_name'],a.get('company_linkedin_name') or ''],p.get('company_match_name') or '')<0.85: dropped['weak-company-match(no id)']+=1; continue
    by[p['gid']].append(p)
GO={'top_exec':0,'leasing_lead':1,'director_other':2}
sel=[]
for g,ps in by.items():
    ps.sort(key=lambda p:(GO[p['cls'][0]],p['cls'][1],(p.get('lastName') or '')))
    tops=[p for p in ps if p['cls'][0]=='top_exec']; leases=[p for p in ps if p['cls'][0]=='leasing_lead']
    pick=[]
    if tops: pick.append(tops[0])
    if leases: pick.append(leases[0])
    for p in ps:
        if len(pick)>=2: break
        if p not in pick: pick.append(p)
    pick=pick[:2]
    for p in pick: sel.append(p)
    dropped['over-2-per-firm']+=len(ps)-len(pick)
print('selected',len(sel),'firms',len({p['gid'] for p in sel}))
print(Counter(p['cls'][0] for p in sel))
print(dropped)
json.dump(sel,open('selected.json','w'),default=str)
