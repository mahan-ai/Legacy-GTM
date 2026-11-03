import json,os,hashlib,concurrent.futures as cf
from tcall import tcall
os.makedirs('prof',exist_ok=True)
S=json.load(open('selected.json')); old=json.load(open('old_pre.json'))
urls=[p['linkedinUrl'] for p in S]+[('https://www.'+r['linkedin_url'].split('://',1)[1].split('linkedin.com',1)[0].replace('ae.','').replace('www.','')+'linkedin.com'+r['linkedin_url'].split('linkedin.com',1)[1]) for r in old if r['pre'].startswith('check')]
def fn(u): return 'prof/'+hashlib.md5(u.encode()).hexdigest()+'.json'
todo=[u for u in dict.fromkeys(urls) if not (os.path.exists(fn(u)) and ((json.load(open(fn(u))).get('result') or {}).get('status')==200))]
print('todo',len(todo),flush=True)
def go(u):
    d=tcall('harvestapi.linkedin.user.profile.main',query={'url':u,'main':'true'})
    d['_url']=u; json.dump(d,open(fn(u),'w')); return (d.get('result') or {}).get('status'),(d.get('_treg') or {}).get('charged_micro')
from collections import Counter
c=Counter()
with cf.ThreadPoolExecutor(6) as ex:
    for st,ch in ex.map(go,todo): c[(st,ch)]+=1
print(c)
