import json,re,csv
from collections import defaultdict,Counter
rows=json.load(open('pf_all.json'))
byid={r['id']:r for r in rows}
GENERIC={'gmail.com','hotmail.com','yahoo.com','outlook.com','icloud.com','live.com','aol.com','protonmail.com','yahoo.co.in','hotmail.co.uk','msn.com','mail.com','ymail.com','me.com','yandex.ru','mail.ru','gmx.com','rediffmail.com','googlemail.com','yahoo.co.uk','proton.me','eim.ae','emirates.net.ae','du.ae','etisalat.ae','yahoo.ae','hotmail.ae','outlook.ae','qq.com','163.com','126.com','zoho.com','zohomail.com'}
def dom(r):
    e=(r.get('email') or '').strip().lower()
    if '@' not in e: return ''
    d=e.split('@')[1]
    return '' if d in GENERIC else d
# union-find
par={}
def f(x):
    while par.setdefault(x,x)!=x: x=par[x]
    return x
def u(a,b): par[f(a)]=f(b)
for r in rows:
    f(r['id'])
    if r['parentId'] and r['parentId'] in byid: u(r['id'],r['parentId'])
bydom=defaultdict(list)
for r in rows:
    d=dom(r)
    if d: bydom[d].append(r['id'])
for d,ids in bydom.items():
    for i in ids[1:]: u(i,ids[0])
groups=defaultdict(list)
for r in rows: groups[f(r['id'])].append(r)
print('groups',len(groups))
out=[]
for g,rs in groups.items():
    # head = main branch / no parent / most agents
    pc=Counter(r['parentId'] for r in rs if r['parentId'])
    ids={r['id'] for r in rs}
    def hk(r): return (-(pc.get(r['id'],0)), r['parentId']!=0, not r['isMainBranch'], bool(re.search(r'branch|holiday|vacation|hotel|commercial|private office|division|off plan|- ',r['name'],re.I)), -r['totalAgents'])
    head=sorted(rs,key=hk)[0]
    types=Counter(r['clientType'] for r in rs)
    agents=sum(r['totalAgents'] for r in rs)
    rent=sum(r['propertiesResidentialForRentCount']+r['propertiesCommercialForRentCount'] for r in rs)
    sale=sum(r['propertiesResidentialForSaleCount']+r['propertiesCommercialForSaleCount'] for r in rs)
    doms=Counter(dom(r) for r in rs if dom(r))
    out.append(dict(gid=g,head=head,n_records=len(rs),agents=agents,rent=rent,sale=sale,types=dict(types),domain=doms.most_common(1)[0][0] if doms else '',names=[r['name'] for r in rs]))
json.dump(out,open('pf_groups.json','w'),default=str)
c=Counter()
for o in out:
    t=max(o['types'],key=o['types'].get)
    c[(t, o['agents']>=10)]+=1
print(sorted(c.items()))
print('agents==0 groups', sum(1 for o in out if o['agents']==0))
for o in sorted(out,key=lambda o:-o['agents'])[:15]: print(o['agents'],o['n_records'],o['head']['name'],o['domain'],o['types'])
