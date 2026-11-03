import json,re
out=json.load(open('pf_groups.json'))
q=[o for o in out if o['agents']>=10 and not ({'developer','business_center','hotel'} & set(o['types']))]
def clean_name(n):
    n=n.strip()
    n=re.sub(r'\s*-\s*(Branch\s*\d+|Leasing|Business Bay|Motor City|Dubai Marina|T\d|Primary.*|Hessa St|Town Square|71|ND|JLT Branch|Meydan|Dubai Land Branch|Marina Branch|Commercial|Off Plan|Secondary.*|L\d|S\d+)\s*$','',n,flags=re.I)
    n=re.sub(r'\s*\((?:Br|Branch|DSO)[^)]*\)\s*',' ',n,flags=re.I).strip()
    n=re.sub(r'\s+(?:Branch|\(Branch\))$','',n,flags=re.I)
    return n.strip()
def short(n):
    s=clean_name(n)
    s=re.sub(r'\b(L\.?\s?L\.?\s?C\.?|LLC|L\.LC\.|FZ-?LLC|FZE|FZCO|Co\.?)\s*$','',s,flags=re.I).strip(' .,')
    s=re.sub(r'\b(Real Estate Brokers?(?: Llc)?|Real Estate Brokerage|Real Estate Broker|Real Estates?|Realty|Properties|Property Broker|Property Brokers|Properties Brokers|International Realty|Property)\s*$','',s,flags=re.I).strip(' .,-')
    s=re.sub(r'\b(L\.?\s?L\.?\s?C\.?|LLC)\s*$','',s,flags=re.I).strip(' .,')
    s=re.sub(r'\b(Real Estate|Properties)\s*$','',s,flags=re.I).strip(' .,-')
    if not s: s=clean_name(n)
    # Title-case ALL-CAPS names
    if s.isupper() and len(s)>4: s=' '.join(w if len(w)<=3 and w.isalpha() and w in ('PSI','XO','DGS','AX','KDK','EVA','D&B','MPD','CBB','KW') else w.capitalize() for w in s.split())
    return s
rows=[]
for o in q:
    h=o['head']
    rows.append(dict(gid=o['gid'],company_name=clean_name(h['name']),company_short_name=short(h['name']),pf_agency_url=f"https://www.propertyfinder.ae/en/broker/{h['urlSlug']}",agents_count=o['agents'],rent_listings=o['rent'],sale_listings=o['sale'],company_domain=o['domain'],pf_records=o['n_records'],pf_types='/'.join(sorted(o['types'])),pf_names=' | '.join(o['names'][:8]),rera_license=h.get('licenseNumber','')))
rows.sort(key=lambda r:-r['agents_count'])
json.dump(rows,open('accounts_base.json','w'),ensure_ascii=False,indent=0)
print(len(rows))
for r in rows: print(r['agents_count'],'|',r['company_name'],'=>',r['company_short_name'])
