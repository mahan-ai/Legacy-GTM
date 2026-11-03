import json,hashlib,re,os
from collections import Counter
from classify import classify
from resolve import strict
from namematch import match
def fn(u): return 'prof/'+hashlib.md5(u.encode()).hexdigest()+'.json'
acc={r['gid']:r for r in json.load(open('accounts_resolved.json'))}
def prof(u):
    d=json.load(open(fn(u))); return (d.get('result') or {}).get('element') or {}
def cur_positions(e):
    cps=e.get('currentPosition') or []
    exp=[x for x in (e.get('experience') or []) if ((x.get('endDate') or {}).get('text')=='Present')]
    return cps,exp
PART={'al','el','bin','ibn','abu','abdul','abdel','de','da','van','von','le','la','di','del','dos','ul','ur'}
def greet(fn_raw,ln_raw):
    flags=[]
    f=(fn_raw or '').strip()
    m=re.search(r'\s*[\(\"“”\'‘’]([^\)\"“”\'‘’]{2,})[\)\"“”\'‘’]\s*',f)
    if m: flags.append(f'nickname "{m.group(1)}" on profile'); f=(f[:m.start()]+' '+f[m.end():]).strip()
    f2=re.sub(r'[^\w\s\-\'\.]','',f,flags=re.UNICODE).strip()   # strip emoji/symbols
    if f2!=f: flags.append('symbols/emoji removed')
    f=f2
    f3=re.sub(r'^(dr|mr|mrs|ms|eng|engr|sheikh|h\.?e)\.?\s+','',f,flags=re.I)
    if f3!=f: flags.append('honorific removed'); f=f3
    toks=f.split()
    if len(toks)>=2 and toks[-1].lower().strip('.') in PART:
        flags.append(f'trailing particle "{toks[-1]}" removed (from "{f}")'); toks=toks[:-1]; f=' '.join(toks)
    strip=[]
    while len(toks)>=2 and re.fullmatch(r'[A-Za-z]\.?',toks[-1]): strip.insert(0,toks.pop())
    if strip: flags.append(f'trailing initial "{" ".join(strip)}" removed (from "{f}")'); f=' '.join(toks)
    if len(toks)>=2: flags.append('multi-word first name; check greeting')
    if re.fullmatch(r'[A-Za-z]\.?',f or ''): flags.append('initial only')
    if not f: flags.append('empty first name')
    if f and (f.isupper() and len(f)>2 or f.islower()):
        flags.append(f'case normalized from "{f}"'); f=' '.join(w.capitalize() for w in f.split())
    if re.search(r'\d',f): flags.append('digits in name')
    if not re.fullmatch(r"[A-Za-zÀ-ÿ\-\' \.]+",f or 'x'): flags.append('non-latin characters')
    return f,'; '.join(flags)
def firm_names(a): return a['pf_names'].split(' | ')+[a['company_name'],a.get('company_linkedin_name') or '']
def at_firm(cps,exp,a=None,cid=None,cname=None,cslug=None):
    # returns matching current position dict (position title, company)
    for x in cps:
        if cid and str(x.get('companyId'))==str(cid): return x.get('position'),x.get('companyName'),'companyId'
        if cslug and x.get('companyUniversalName') and x.get('companyUniversalName').lower()==cslug.lower(): return x.get('position'),x.get('companyName'),'company-url'
    names=firm_names(a) if a else [cname]
    for x in cps+exp:
        n=x.get('companyName') or ''
        if strict(names,n)>=0.85 or max(match(m,n) for m in names if m)>=0.99: return x.get('position'),n,'company-name'
    return None,None,None
def build(e,a,title,src,how_found,lead_title=None):
    f,flag=greet(e.get('firstName'),e.get('lastName'))
    loc=e.get('location') or {}
    return dict(first_name=f,last_name=(e.get('lastName') or '').strip(),full_name=f"{(e.get('firstName') or '').strip()} {(e.get('lastName') or '').strip()}".strip(),title=re.sub(r'\s+',' ',title or '').strip(),
        linkedin_url=e.get('linkedinUrl') or '',public_identifier=e.get('publicIdentifier') or '',location=loc.get('linkedinText') or '',country=loc.get('countryCode') or '',name_flag=flag,gid=a['gid'] if a else None,source=src,how=how_found)
