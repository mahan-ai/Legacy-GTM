import json,subprocess,os,time
LEDGER=os.path.join(os.path.dirname(os.path.abspath(__file__)),'spend_ledger.jsonl')
def tcall(endpoint,data=None,query=None,method=None,headers=None):
    cmd=['treg','--json','call',endpoint]
    if method: cmd+=['--method',method]
    if data is not None: cmd+=['--data',json.dumps(data)]
    for k,v in (query or {}).items(): cmd+=['--query',f'{k}={v}']
    for k,v in (headers or {}).items(): cmd+=['--header',f'{k}: {v}']
    for attempt in range(3):
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=180)
        try:
            d=json.loads(p.stdout)
        except Exception:
            d={'result':None,'_treg':{'http_status':-1,'charged_micro':0},'raw':p.stdout[:500]+p.stderr[:500]}
        t=d.get('_treg') or {}
        with open(LEDGER,'a') as f: f.write(json.dumps({'ts':time.time(),'endpoint':endpoint,'status':t.get('http_status'),'charged_micro':t.get('charged_micro') or 0,'call_id':t.get('call_id')})+'\n')
        if t.get('http_status') in (429,500,502,503,504,-1) and attempt<2:
            time.sleep(3); continue
        return d
    return d
