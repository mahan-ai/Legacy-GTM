import json,re,unicodedata
from namematch import match
UAE_RE=re.compile(r'dubai|duabi|uae|emirates|abu dhabi|sharjah|ajman|business bay|marina|jlt|barsha|deira|jumeirah|motor city|al quoz|qusais|safa|sufouh|downtown|media city|international city|meydan|silicon oasis|dip\b|ras al khaimah|tecom|difc',re.I)
def norm(s):
    s=unicodedata.normalize('NFKD',s or '').encode('ascii','ignore').decode().lower().replace('&',' and ').replace('.','')
    s=re.sub(r'\b(l\s?l\s?c|s\s?o\s?c|real estate|brokers?|brokerage|buying and selling|properties|property|realty|group|international|dubai|uae|the|inc|limited|ltd|co)\b',' ',s)
    return re.sub(r'[^a-z0-9]','',s)
def strict(pfnames,liname):
    a=[norm(n) for n in pfnames]; b=norm(liname)
    if not b: return 0
    best=0
    for x in a:
        if not x: continue
        if x==b: return 1.0
        if (x in b or b in x) and min(len(x),len(b))>=4: best=max(best,0.85)
    return best
def accept(pfnames,el):
    loc=((el.get('location') or {}).get('linkedinText') or '') if isinstance(el.get('location'),dict) else (el.get('location') or '')
    s=strict(pfnames,el.get('name') or '')
    if s>=0.85 and UAE_RE.search(loc): return s,'name+uae'
    if s==1.0 and not loc: return s,'exact-name,no-location'
    return 0,''
