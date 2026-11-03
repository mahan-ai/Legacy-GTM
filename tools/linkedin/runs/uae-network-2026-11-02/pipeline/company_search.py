import json,re,concurrent.futures as cf
from tcall import tcall
from namematch import match
rows=json.load(open('accounts_base.json')); cache=json.load(open('blitz_dom.json'))
BAD_DOM={'dacha-re.com','arabianestates.ae','vistarealestate.ae','mpd.ae'}
try: cs=json.load(open('cs_cache.json'))
except: cs={}
def need(r):
    d=r['company_domain']
    if not d or d in BAD_DOM: return True
    v=cache.get(d)
    return not (v and v.get('found'))
def qname(n):
    n=re.sub(r'\b(L\.?\s?L\.?\s?C\.?|LLC|S\.?O\.?C\.?|L\.LC\.)\b','',n,flags=re.I)
    n=re.sub(r'\b(Real Estate Brokers?|Real Estate Brokerage|Brokerage)\b','Real Estate',n,flags=re.I)
    return re.sub(r'\s+',' ',n).strip(' .,')
todo=[r for r in rows if need(r) and str(r['gid']) not in cs]
print('todo',len(todo))
def go(r):
    q=qname(r['company_name'])
    res=tcall('harvestapi.linkedin.company.search',query={'search':q,'location':'Dubai'})
    els=((res.get('result') or {}).get('elements')) or []
    if not els:
        res=tcall('harvestapi.linkedin.company.search',query={'search':q})
        els=((res.get('result') or {}).get('elements')) or []
    return r['gid'],q,els
with cf.ThreadPoolExecutor(4) as ex:
    for gid,q,els in ex.map(go,todo):
        cs[str(gid)]={'q':q,'els':[{k:e.get(k) for k in ('id','universalName','linkedinUrl','name','industry','location','followers')} for e in els[:10]]}
json.dump(cs,open('cs_cache.json','w'),indent=0)
hit=0
for r in rows:
    c=cs.get(str(r['gid']))
    if c is None: continue
    names=r['pf_names'].split(' | ')+[r['company_name']]
    best=max(c['els'],key=lambda e:max(match(n,e['name'] or '') for n in names),default=None)
    sc=max((match(n,best['name'] or '') for n in names),default=0) if best else 0
    if best and sc>=0.5: hit+=1
    print(round(sc,2),'|',r['company_name'],'|',best and best['name'],'|',best and best['linkedinUrl'],'|',best and (best.get('location') or {}).get('linkedinText'))
print('hit',hit,'of',len(cs))
