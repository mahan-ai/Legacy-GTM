import json
from collections import defaultdict,Counter
from verify import prof
acc={r['gid']:r for r in json.load(open('accounts_resolved.json'))}
S={p['id']:p for p in json.load(open('selected.json'))}
S.update({p['id']:p for p in json.load(open('people_parsed.json')).values()})
NV=json.load(open('new_verified.json'))+[json.loads(l) for l in open('repl_verified.jsonl')] if __import__('os').path.exists('repl_verified.jsonl') else json.load(open('new_verified.json'))
OV=json.load(open('old_verified.json'))
GO={'top_exec':0,'leasing_lead':1,'director_other':2}
pool=[];shell=[]
for v in NV:
    e=prof(S[v['acw']]['linkedinUrl']) if v['acw'] in S else None
    conn=v.get('conn') if 'conn' in v else (e.get('connectionsCount') or 0)
    v['conn']=conn
    if conn<10: shell.append(v); continue
    v['firm_key']=f"pf:{v['gid']}"; pool.append(v)
seen={v['public_identifier'].lower() for v in pool}
old_dupe=0
for v in OV:
    if v['public_identifier'].lower() in seen: old_dupe+=1; continue
    v['firm_key']=f"pf:{v['gid']}" if v['gid'] is not None else 'li:'+v['old_company']
    pool.append(v); seen.add(v['public_identifier'].lower())
import re as _re
from verify import greet
# re-derive greeting names with the current rules
for v in pool:
    fn0=v['full_name'][:len(v['full_name'])-len(v['last_name'])].strip() if v['last_name'] and v['full_name'].endswith(v['last_name']) else v['full_name'].split(' ')[0]
    v['first_name'],v['name_flag']=greet(fn0,v['last_name'])
# same person with two profiles at one firm: keep the one with more connections
best={}
for v in pool:
    k=(v['firm_key'],_re.sub(r'[^a-z]','',v['full_name'].lower()))
    if k not in best or (v.get('conn') or 0)>(best[k].get('conn') or 0): best[k]=v
dup_profiles=len(pool)-len(best); pool=list(best.values())
print('duplicate profiles removed',dup_profiles)
by=defaultdict(list)
for v in pool: by[v['firm_key']].append(v)
final=[];over=0
for k,ps in by.items():
    ps.sort(key=lambda p:(GO[p['title_group']],p['prio'],-(p.get('conn') or 0)))
    tops=[p for p in ps if p['title_group']=='top_exec']; leases=[p for p in ps if p['title_group']=='leasing_lead']
    pick=[]
    if tops: pick.append(tops[0])
    if leases: pick.append(leases[0])
    for p in ps:
        if len(pick)>=2: break
        if p not in pick: pick.append(p)
    final+=pick[:2]; over+=len(ps)-len(pick[:2])
json.dump(final,open('final_people.json','w'),ensure_ascii=False,indent=0)
json.dump(shell,open('shells.json','w'),ensure_ascii=False,indent=0)
print('pool',len(pool),'shells',len(shell),'old dupes of new',old_dupe,'final',len(final),'firms',len(by),'over2',over)
print(Counter(p['title_group'] for p in final))
