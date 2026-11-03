import json,sys,os,re
from tcall import tcall
PASS=sys.argv[1]; only=[int(x) for x in sys.argv[2].split(',')] if len(sys.argv)>2 else None
acc={r['gid']:r for r in json.load(open('accounts_resolved.json'))}
bj=json.load(open('batches.json'))
EXT="Property Consultant,Real Estate Consultant,Property Advisor,Real Estate Agent,Real Estate Broker,Property Specialist,Real Estate Specialist,Sales Consultant,Leasing Consultant,Investment Consultant,Real Estate Advisor,Sales Agent,Property Agent,Leasing Agent,Off Plan Consultant,Senior Property Consultant"
LEASE="Head of Leasing,Leasing Director,Director of Leasing,Head of Property Management,Property Management Director,Director of Property Management,Head of Rentals,Rentals Director,Head of Lettings,Lettings Director,Director of Lettings,General Manager,Head of Leasing and Property Management,Leasing and Property Management Director"
base={'geoIds':'104305776'}
if PASS=='A': base.update({'seniorityLevelIds':'220,300,310,320','excludeFunctionIds':'1,3,12,13,15','excludeCurrentJobTitles':EXT})
else: base.update({'currentJobTitles':LEASE,'excludeCurrentJobTitles':EXT})
for bi,gids in enumerate(bj['batches']):
    if only is not None and bi not in only: continue
    page=1
    while True:
        fn=f'leads/{PASS}_b{bi}_p{page}.json'
        if os.path.exists(fn) and (json.load(open(fn)).get('result') or {}).get('status')==200: d=json.load(open(fn))
        else:
            urls=[u.rstrip('/') for g in gids for u in [acc[g]['company_linkedin_url']]+acc[g].get('extra_li_urls',[]) if u and u.rstrip('/') not in bj['bad']]
            d=tcall('harvestapi.linkedin.leads.search',query=dict(base,currentCompanies=','.join(urls),page=page))
            r=d.get('result') or {}
            if r.get('status')==400:
                m=re.search(r'not found by slug: ([^.\s]+)',json.dumps(r.get('error')))
                if m:
                    slug=m.group(1); bad=[u for u in urls if u.split('/company/')[1]==slug]
                    print('bad slug',slug,bad,flush=True); bj['bad']+=bad or [slug]; json.dump(bj,open('batches.json','w')); continue
            json.dump(d,open(fn,'w'))
        r=d.get('result') or {}; pg=r.get('pagination') or {}; n=len(r.get('elements') or [])
        print(PASS,'b',bi,'p',page,'n',n,'total',pg.get('totalElements'),'pages',pg.get('totalPages'),'charged',(d.get('_treg') or {}).get('charged_micro'),r.get('status'),flush=True)
        if not n or page>=(pg.get('totalPages') or 0) or page>=40: break
        page+=1
