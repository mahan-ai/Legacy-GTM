import json,concurrent.futures as cf
from tcall import tcall
from resolve import accept
rows=json.load(open('accounts_base.json')); cs=json.load(open('cs_cache.json'))
OVR={'Huspy Dubai':'Huspy','Barnes International Realty':'Barnes Dubai','Christie’s International Real Estate Dubai':"Christie's International Real Estate Dubai",'EXP REAL ESTATE (Dubai Branch)':'eXp Dubai','EQUITY REAL ESTATES L.L.C':'Equity Real Estate','Springfield Real Estate':'Springfield Properties','K D K REAL ESTATE L.L.C':'KDK Real Estate','House Hunters Real Estate':'House Hunters Dubai','Foot Print Real Estate':'Footprint Real Estate','Kotto Capital Real Estate':'Kotto Capital','Dream Oshan Properties':'Dream Oshan','Royal Home Real Estate':'Royal Home Real Estate Dubai','Fairy Homes Real Estate':'Fairy Homes','Cogent Real Estate':'Cogent Real Estate Dubai','IHOME REAL ESTATE BROKERAGE L.L.C':'iHome Real Estate Dubai','PARADISE LIFE REAL ESTATE BROKERS L.L.C':'Paradise Life Real Estate','AGENCY EIGHT REAL ESTATE L.L.C':'Agency Eight','SORENTO REAL ESTATE L.L.C':'Sorento Real Estate','J AND A REAL ESTATE BROKERAGE L.L.C':'J and A Real Estate','HOME LIGA REAL ESTATE':'Home Liga','Hatimi Properties':'Hatimi'}
todo=[]
for r in rows:
    c=cs.get(str(r['gid']))
    if c is None or 'retry' in c: continue
    names=r['pf_names'].split(' | ')+[r['company_name']]
    if any(accept(names,e)[0] for e in c['els']): continue
    if r['company_name'] in OVR: todo.append((r,OVR[r['company_name']]))
print('retry',len(todo))
def go(a):
    r,q=a
    res=tcall('harvestapi.linkedin.company.search',query={'search':q})
    return r,q,((res.get('result') or {}).get('elements')) or []
with cf.ThreadPoolExecutor(4) as ex:
    for r,q,els in ex.map(go,todo):
        c=cs[str(r['gid'])]; c['retry']=q
        c['els']+= [{k:e.get(k) for k in ('id','universalName','linkedinUrl','name','industry','location','followers')} for e in els[:10]]
json.dump(cs,open('cs_cache.json','w'),indent=0)
ok=0;rej=[]
for r in rows:
    c=cs.get(str(r['gid']))
    if c is None: continue
    names=r['pf_names'].split(' | ')+[r['company_name']]+([c['retry']] if c.get('retry') else [])
    acc=[(accept(names,e),e) for e in c['els']]; acc=[a for a in acc if a[0][0]]
    if acc: ok+=1
    else: rej.append((r['company_name'],[(e['name'],(e.get('location') or {}).get('linkedinText') if isinstance(e.get('location'),dict) else None) for e in c['els'][:3]]))
print('accepted',ok); 
for x in rej: print(x)
