import json,csv,re,hashlib
from collections import Counter,defaultdict
OUT='/Users/lukaeric/.superset/worktrees/nairon-gtm/beaded-seat-7a861ac3/tools/linkedin/runs/uae-network-2026-11-02/'
acc=json.load(open('accounts_resolved.json')); A={r['gid']:r for r in acc}
F=json.load(open('final_people.json'))
SHORT={'Allsopp & Allsopp':'Allsopp','Metropolitan Premium':'Metropolitan','Huspy Dubai':'Huspy','ENGEL & VÖLKERS Dubai':'Engel & Völkers','Savills Dubai':'Savills','Hamptons International':'Hamptons','Banke International':'Banke','Mira International':'Mira',"Dubai Sotheby's":"Sotheby's",'A X M Capital':'AX Capital','Christie’s International Real Estate Dubai':"Christie's",'Coldwell Banker - Swap':'Coldwell Banker Swap','Coldwell Banker - Mega Homes':'Coldwell Banker','Kirin Nova Real Estate L.l.c S.o.c':'Kirin Nova','Twenty Eighty Eight Real Estate L.l.c S.o.c':'2088','Hills And Bay':'Hills and Bay','18Bricks Real Estate Brokers LLC (Expo City Dubai Branch)':'18 Bricks','Elysian Real Estate - Palm Jumeirah Office':'Elysian','Eivan Properties L.l.c S.o.c':'Eivan','A B W Real Estate Buying & Selling Brokerage':'ABW','ELEVEN AND CO INTERNATIONAL REALTY - Dubai':'Eleven & Co','Urbanity Properties L.L.C  S.O.C':'Urbanity','Williams International':'Williams','Range International':'Range','Anarock Middle East':'Anarock','JOYA':'Joya','NAHY':'Nahy','Desea Global':'Desea','Housess Global':'Housess','E H':'Empire Heights','C B A':'CBA','A I Capital':'AI Capital','J A S Vision':'JAS Vision','The Luxury':'The Luxury Real Estate','Elite Property DXB':'Elite Property','fam':'fäm','EXP REAL ESTATE (Dubai Branch)':'eXp','Tuimaada Real Estate Buying & Selling Brokerage':'Tuimaada','K D K':'KDK','Blue  Crown':'Blue Crown','Apex Homes DXB':'Apex Homes','Forefront':'Forefront','SY Capital Estates':'SY Capital'}
def clean_company(n):
    n=re.sub(r'\s+',' ',n).strip()
    n=re.sub(r'\s*-\s*(Palm Jumeirah Office|Dubai)$','',n); n=re.sub(r'\s*\((Expo City Dubai Branch|Dubai Branch)\)','',n)
    if n.isupper(): n=' '.join(w if w in ('LLC','L.L.C','S.O.C','L.L.C.','LLC.','&','DXB','PSI','XO','DGS','D&B','CBB','ANW','MNR','OSUS','DNL','ALH','RTI','SNH','YHU','AQUA','WOW','NAHY','JOYA','OBG','DDA','KDK','EVA') or re.fullmatch(r'[A-Z]',w) else w.capitalize() for w in n.split())
    return n
def short(a): return SHORT.get(a['company_short_name'],a['company_short_name']).replace('  ',' ')
def cfn(u): return 'comp/'+hashlib.md5(u.encode()).hexdigest()+'.json'
def cprof(u):
    try: return (json.load(open(cfn(u.rstrip('/')))).get('result') or {}).get('element') or {}
    except Exception: return {}
def band(e):
    r=e.get('employeeCountRange') or {}
    if not r: return ''
    return f"{r.get('start')}-{r.get('end')}" if r.get('end') else f"{r.get('start')}+"
def dom_from(e):
    w=(e.get('website') or '').lower()
    m=re.search(r'https?://(?:www\.)?([^/]+)',w); return m.group(1) if m else ''
# ---- people
OLDLI_FIRMS={}  # non-PF firms from old list that pass
UNVERIFIABLE={'RDM Limited','Gargash Prime Real Estate','SellFast Properties LLC','IRM Property Management Services','BSG (Bin Suloom Group)','Seven Skies Commercial Brokers LLC','River Front Realty'}
SIZEFAIL={'Veritas Real Estate':'2-10','More Properties':'2-10'}
old_drop_extra=[]
people=[]
for p in F:
    if p['firm_key'].startswith('li:'):
        oc=p['old_company']
        if oc in UNVERIFIABLE: old_drop_extra.append((p,'drop: firm size unverifiable (not on Property Finder, no LinkedIn company page found)')); continue
        if oc in SIZEFAIL: old_drop_extra.append((p,f'drop: firm LinkedIn size {SIZEFAIL[oc]} (<11)')); continue
        e=cprof(p['old_company_li'].replace('ae.linkedin','www.linkedin'))
        firm=dict(company_name=oc,company_short_name=re.sub(r'\b(L\.?L\.?C\.?|Real Estate|Properties|Realty|Holiday Homes)\b','',oc).strip(' .') or oc,company_linkedin_url=p['old_company_li'].replace('ae.linkedin','www.linkedin'),company_domain=dom_from(e),agents_count='',rent_listings='',sale_listings='',company_size=band(e),pf_agency_url='',source='not on Property Finder; firm from earlier Exa pull, size from LinkedIn company page')
        OLDLI_FIRMS[oc]=firm
    else:
        a=A[p['gid']]; e=cprof(a['company_linkedin_url'])
        firm=dict(company_name=clean_company(a['company_name']),company_short_name=short(a),company_linkedin_url=a['company_linkedin_url'].rstrip('/'),company_domain=a['company_domain'] or dom_from(e),agents_count=a['agents_count'],rent_listings=a['rent_listings'],sale_listings=a['sale_listings'],company_size=band(e),pf_agency_url=a['pf_agency_url'])
    src=('Property Finder directory -> LinkedIn lead search (HarvestAPI via treg)' if 'lead search' in p['source'] else 'earlier Exa pull (leads_raw.csv), re-verified on fresh LinkedIn profile')
    people.append(dict(first_name=p['first_name'],last_name=p['last_name'],full_name=re.sub(r'\s+',' ',p['full_name']),title=p['title'],title_group=p['title_group'],linkedin_url=p['linkedin_url'].rstrip('/'),public_identifier=p['public_identifier'],location=p['location'],
        company_name=firm['company_name'],company_short_name=firm['company_short_name'],company_linkedin_url=firm['company_linkedin_url'],company_domain=firm['company_domain'],agents_count=firm['agents_count'],rent_listings=firm['rent_listings'],sale_listings=firm['sale_listings'],company_size=firm['company_size'],
        source=src,verified_current=p['how'],name_flag=p['name_flag'],linkedin_connections=p.get('conn','')))
GO={'top_exec':0,'leasing_lead':1,'director_other':2}
people.sort(key=lambda r:(-(r['agents_count'] or 0) if r['agents_count']!='' else 1, r['company_name'], GO[r['title_group']]))
cols=['first_name','last_name','full_name','title','title_group','linkedin_url','public_identifier','location','company_name','company_short_name','company_linkedin_url','company_domain','agents_count','rent_listings','sale_listings','company_size','source','verified_current','name_flag','linkedin_connections']
with open(OUT+'people.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows(people)
# ---- accounts
pc=Counter(r['company_name'] for r in people)
arows=[]
for a in sorted(acc,key=lambda r:-r['agents_count']):
    e=cprof(a['company_linkedin_url']) if a['company_linkedin_url'] else {}
    cn=clean_company(a['company_name'])
    arows.append(dict(company_name=cn,company_short_name=short(a),pf_agency_url=a['pf_agency_url'],agents_count=a['agents_count'],rent_listings=a['rent_listings'],sale_listings=a['sale_listings'],company_linkedin_url=a['company_linkedin_url'].rstrip('/'),company_domain=a['company_domain'] or dom_from(e),
        source='Property Finder Dubai broker directory (agents + listings, branches summed)'+(f"; LinkedIn page via {a['li_source']}" if a['company_linkedin_url'] else '; LinkedIn page not found'),
        company_size=band(e),pf_branch_records=a['pf_records'],pf_record_names=a['pf_names'],people_in_list=pc.get(cn,0)))
for oc,firm in OLDLI_FIRMS.items():
    arows.append(dict(company_name=oc,company_short_name=firm['company_short_name'],pf_agency_url='',agents_count='',rent_listings='',sale_listings='',company_linkedin_url=firm['company_linkedin_url'],company_domain=firm['company_domain'],source=firm['source'],company_size=firm['company_size'],pf_branch_records='',pf_record_names='',people_in_list=pc.get(oc,0)))
acols=['company_name','company_short_name','pf_agency_url','agents_count','rent_listings','sale_listings','company_linkedin_url','company_domain','source','company_size','pf_branch_records','pf_record_names','people_in_list']
with open(OUT+'accounts.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=acols); w.writeheader(); w.writerows(arows)
json.dump([dict(full_name=p['full_name'],title=p['title'],company=p['old_company'],verdict=v) for p,v in old_drop_extra],open('old_drop_extra.json','w'))
print('people',len(people),'firms',len(pc),'accounts rows',len(arows))
print(Counter(r['title_group'] for r in people)); print(Counter(r['source'][:20] for r in people))
print('name flags',sum(1 for r in people if r['name_flag']))
print('old extra drops',[(p['full_name'],v) for p,v in old_drop_extra])
