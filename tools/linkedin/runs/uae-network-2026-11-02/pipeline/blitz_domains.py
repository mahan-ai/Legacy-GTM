import json,concurrent.futures as cf
from tcall import tcall
rows=json.load(open('accounts_base.json'))
cache={}
try: cache=json.load(open('blitz_dom.json'))
except: pass
todo=[r['company_domain'] for r in rows if r['company_domain'] and r['company_domain'] not in cache]
def go(d): return d,tcall('blitzapi.companies.domain-to-linkedin',data={'domain':d},method='POST')
with cf.ThreadPoolExecutor(6) as ex:
    for d,res in ex.map(go,todo): cache[d]=res.get('result')
json.dump(cache,open('blitz_dom.json','w'),indent=0)
found=sum(1 for v in cache.values() if v and v.get('found'))
print('domains',len(cache),'found',found)
