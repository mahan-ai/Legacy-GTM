import json,os,hashlib,concurrent.futures as cf
from tcall import tcall
F=json.load(open('final_people.json')); acc={r['gid']:r for r in json.load(open('accounts_resolved.json'))}
urls=set()
for p in F:
    if p['firm_key'].startswith('pf:'): urls.add(acc[p['gid']]['company_linkedin_url'].rstrip('/'))
    elif p.get('old_company_li'): urls.add(p['old_company_li'].replace('ae.linkedin','www.linkedin').rstrip('/'))
def fn(u): return 'comp/'+hashlib.md5(u.encode()).hexdigest()+'.json'
todo=[u for u in urls if u and not os.path.exists(fn(u))]
print('todo',len(todo))
def go(u):
    d=tcall('harvestapi.linkedin.company.profile',query={'url':u}); d['_url']=u; json.dump(d,open(fn(u),'w')); return (d.get('result') or {}).get('status')
from collections import Counter
with cf.ThreadPoolExecutor(6) as ex: print(Counter(ex.map(go,todo)))
