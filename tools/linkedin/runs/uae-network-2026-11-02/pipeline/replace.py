import json,re,os,hashlib,concurrent.futures as cf
from collections import defaultdict
from tcall import tcall
from verify import *
P=json.load(open('people_parsed.json')); S={p['id'] for p in json.load(open('selected.json'))}
final=json.load(open('final_people.json'))
tried=set(S)
if os.path.exists('repl_tried.json'): tried|=set(json.load(open('repl_tried.json')))
have=defaultdict(list)
for f in final:
    if f['firm_key'].startswith('pf:'): have[int(f['firm_key'][3:])].append(f)
GO={'top_exec':0,'leasing_lead':1,'director_other':2}
UAE=re.compile(r'united arab emirates|dubai|abu dhabi|sharjah|ajman|ras al|fujairah|umm al|uae',re.I)
cands=defaultdict(list)
for p in P.values():
    if p.get('gid') is None or not p['cls'][0] or p['cls'][2]=='associate-tier' or p['id'] in tried: continue
    if not UAE.search(p.get('location') or ''): continue
    cands[p['gid']].append(p)
todo=[]
for g,cs in cands.items():
    h=have.get(g,[])
    if len(h)>=2: continue
    need=2-len(h)
    has_top=any(x['title_group']=='top_exec' for x in h); has_lease=any(x['title_group']=='leasing_lead' for x in h)
    cs.sort(key=lambda p:(GO[p['cls'][0]],p['cls'][1]))
    # prefer the missing group first
    pri=[c for c in cs if (not has_top and c['cls'][0]=='top_exec') or (not has_lease and c['cls'][0]=='leasing_lead')]
    rest=[c for c in cs if c not in pri]
    todo+=(pri+rest)[:need+1]
print('firms needing',sum(1 for g in cands if len(have.get(g,[]))<2),'candidates to fetch',len(todo))
def go(p):
    u=p['linkedinUrl']; f=fn(u)
    if not os.path.exists(f):
        d=tcall('harvestapi.linkedin.user.profile.main',query={'url':u,'main':'true'}); d['_url']=u; json.dump(d,open(f,'w'))
    return p
with cf.ThreadPoolExecutor(6) as ex: list(ex.map(go,todo))
out=open('repl_verified.jsonl','a'); n=0
for p in todo:
    e=prof(p['linkedinUrl']); a=acc[p['gid']]
    if not e: continue
    cps,exp=cur_positions(e)
    cid=next((c for cn,t,c in p['positions'] if cn==p.get('company_match_name') and c),None)
    t,cn,how=at_firm(cps,exp,a,cid=cid)
    if not t or (e.get('location') or {}).get('countryCode')!='AE': continue
    c=classify(t)
    if not c[0] or c[2]=='associate-tier':
        c2=classify(p['title'])
        if not c2[0]: continue
        t,c=p['title'],c2
    r=build(e,a,t,'harvestapi lead search (Sales Nav current company+title, UAE)',f'yes: Sales Nav current position + fresh profile {how} match, end date Present (2026-11-02)')
    r['title_group']=c[0]; r['prio']=c[1]; r['acw']=p['id']; r['conn']=e.get('connectionsCount') or 0
    out.write(json.dumps(r,ensure_ascii=False)+'\n'); n+=1
json.dump(sorted(tried|{p['id'] for p in todo}),open('repl_tried.json','w'))
print('verified replacements',n)
