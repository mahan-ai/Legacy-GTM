import re,json,time,urllib.request,os,sys
OUT=os.path.dirname(os.path.abspath(__file__))+'/pf'
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
allrows=[]
for p in range(1,159):
    fn=f'{OUT}/p{p:03d}.json'
    if os.path.exists(fn):
        allrows+=json.load(open(fn)); continue
    for attempt in range(3):
        try:
            req=urllib.request.Request(f'https://www.propertyfinder.ae/en/find-broker/search?location_id=1&page={p}',headers={'User-Agent':UA,'Accept-Language':'en-US,en;q=0.9'})
            h=urllib.request.urlopen(req,timeout=30).read().decode()
            d=json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',h,re.S).group(1))
            rows=d['props']['pageProps']['brokers']['data']
            for r in rows: r.pop('logo',None); r.pop('description',None)
            json.dump(rows,open(fn,'w'))
            allrows+=rows
            break
        except Exception as e:
            print('err',p,e,flush=True); time.sleep(5)
    time.sleep(1.2)
    if p%20==0: print('page',p,len(allrows),flush=True)
json.dump(allrows,open(OUT+'/../pf_all.json','w'))
print('done',len(allrows))
