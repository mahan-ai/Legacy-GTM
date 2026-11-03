import json,csv,re
from collections import Counter
from classify import classify
from resolve import strict
from namematch import match
OLD='/Users/lukaeric/.superset/worktrees/nairon-gtm/beaded-seat-7a861ac3/tools/linkedin/runs/uae-network-2026-11-02/leads_raw.csv'
old=list(csv.DictReader(open(OLD)))
acc=json.load(open('accounts_resolved.json')); groups=json.load(open('pf_groups.json'))
def slug(u): 
    m=re.search(r'/company/([^/?#]+)',u or ''); return m.group(1).lower().rstrip('/') if m else ''
acc_by_slug={}
for a in acc:
    for u in [a['company_linkedin_url']]+a.get('extra_li_urls',[]):
        if u: acc_by_slug[slug(u)]=a
def find_acc(r):
    s=slug(r['company_linkedin_url'])
    if s and s in acc_by_slug: return acc_by_slug[s],'li-url'
    for a in acc:
        if strict(a['pf_names'].split(' | ')+[a['company_name'],a.get('company_linkedin_name') or ''],r['company_name'])>=0.85: return a,'name'
    return None,None
def find_pf_small(r):
    for g in groups:
        if g['agents']>=10: continue
        if strict(g['names'],r['company_name'])>=1.0: return g
    return None
def size_ok(s):
    m=re.match(r'(\d+)',s or '')
    return bool(m) and int(m.group(1))>=10
out=[];reasons=Counter()
for r in old:
    cls=classify(r['title'])
    a,how=find_acc(r)
    rec=dict(r); rec['old_cls']=cls[0]; rec['acc_gid']=a['gid'] if a else None; rec['acc_how']=how
    if not cls[0]: rec['pre']='drop: title not in list ('+cls[2]+')'
    elif a: rec['pre']='check'
    else:
        small=find_pf_small(r)
        if small: rec['pre']=f"drop: firm on Property Finder with {small['agents']} agents (<10)"
        elif r['emirate']!='Dubai': rec['pre']=f"drop: firm not in Dubai ({r['emirate']})"
        elif not size_ok(r['company_size']): rec['pre']=f"drop: firm not on PF and LinkedIn size {r['company_size']} (<11)"
        else: rec['pre']='check-linkedin-size'
    reasons[rec['pre'] if not rec['pre'].startswith('drop: firm on Property Finder') else 'drop: firm on PF with <10 agents']+=1
    out.append(rec)
json.dump(out,open('old_pre.json','w'),indent=0)
for k,v in reasons.most_common(): print(v,k)
print([ (r['full_name'],r['title'],r['company_name'],r['company_size']) for r in out if r['pre']=='check-linkedin-size'])
