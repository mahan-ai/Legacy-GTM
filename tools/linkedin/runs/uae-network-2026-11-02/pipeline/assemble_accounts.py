import json
from namematch import match
from resolve import strict,accept
rows=json.load(open('accounts_base.json')); cache=json.load(open('blitz_dom.json')); cs=json.load(open('cs_cache.json'))
BAD={'dacha-re.com','arabianestates.ae','vistarealestate.ae','mpd.ae'}
MANUAL={'Kotto Capital Real Estate':('https://www.linkedin.com/company/','Kotto Capital'),'A B W REAL ESTATE BUYING & SELLING BROKERAGE L.L.C':(None,'A B W Real Estate Buying & Selling Brokerages L.L.C'),'J AND A REAL ESTATE BROKERAGE L.L.C':(None,'jarealestate.dxb')}
REJECT_SEARCH={'Hatimi Properties'}
for r in rows:
    names=r['pf_names'].split(' | ')+[r['company_name']]
    r['company_linkedin_url']='';r['company_linkedin_name']='';r['li_source']='';r['li_location']=''
    d=r['company_domain']; v=cache.get(d) if d else None
    if v and v.get('found') and d not in BAD:
        cands=[(v['company_linkedin_url'],v['company_name'])]+[(o['company_linkedin_url'],o['company_name']) for o in v.get('other',[])]
        best=max(cands,key=lambda c:(strict(names,c[1]),max(match(n,c[1]) for n in names)))
        r['company_linkedin_url'],r['company_linkedin_name'],r['li_source']=best[0],best[1],'blitz domain-to-linkedin (domain from PF email)'
        continue
    c=cs.get(str(r['gid']))
    if not c or r['company_name'] in REJECT_SEARCH: continue
    nm=names+([c['retry']] if c.get('retry') else [])
    acc=sorted([(accept(nm,e),e) for e in c['els'] if accept(nm,e)[0]],key=lambda a:-a[0][0])
    pick=acc[0][1] if acc else None
    if not pick and r['company_name'] in MANUAL:
        want=MANUAL[r['company_name']][1]
        pick=next((e for e in c['els'] if e['name']==want),None)
    if pick:
        r['company_linkedin_url']=pick['linkedinUrl'].rstrip('/'); r['company_linkedin_name']=pick['name']
        r['li_source']='harvestapi company search'+(' (manual accept)' if not acc else '')
        loc=pick.get('location'); r['li_location']=(loc or {}).get('linkedinText','') if isinstance(loc,dict) else (loc or '')
        r['li_company_id']=pick.get('id')
json.dump(rows,open('accounts_resolved.json','w'),ensure_ascii=False,indent=0)
print('firms',len(rows),'with linkedin',sum(1 for r in rows if r['company_linkedin_url']))
print([r['company_name'] for r in rows if not r['company_linkedin_url']])
