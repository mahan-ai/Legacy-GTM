import re
AGENT=re.compile(r'\b(consultant|agent|advisor|adviser|specialist|broker\b|negotiator|associate(?! director| partner)|executive\b(?! director| officer)|coordinator|assistant|intern|trainee|photographer|driver|chauffeur|accountant|analyst|recruit|talent|designer|developer\b|engineer|admin|receptionist|secretary|\bpa\b|personal assistant|telesales|team lead|team leader|account manager|relationship manager|business development manager|bdm|sales manager|leasing manager|property manager|community manager|listing|valuer|surveyor|mortgage)\b',re.I)
EXCL_FUNC=re.compile(r'\b(marketing|brand|hr\b|human resources?|people|talent|recruitment|finance|financial|cfo|cto|cmo|chief financial|chief technology|chief marketing|technology|it director|legal|compliance|design|creative|communications?|pr\b|public relations|content|digital|media|data|product|growth|procurement|accounts?|accounting|training|learning|quality|customer experience|cx\b|events?|social)\b',re.I)
TOP=[(r'\b(ceo|chief executive)\b',1),(r'\b(co-?\s?founder|founder|founding partner)\b',1),(r'\bowner\b',1),(r'\bmanaging director\b',2),(r'\bmanaging partner\b',3),(r'\bpresident\b(?!.*vice)',4)]
LEASE=[r'head of (leasing|lettings|rentals?|property management|residential leasing)',r'(leasing|lettings|rentals?|property management)( & | and |/| )?(\w+ )?director',r'director of (leasing|lettings|rentals?|property management)',r'leasing (and|&) (property management|sales) director',r'sales (and|&) leasing director',r'director.{0,25}(leasing|lettings|rental|property management)',r'head of.{0,25}(leasing|lettings|rental|property management)']
OTHER=[(r'\b(coo|chief operating officer)\b',5),(r'\bgeneral manager\b',6),(r'^(senior )?partner\b|\bpartner$|\| partner|, partner|equity partner|senior partner',9),(r'\b(operations director|director of operations|sales director|director of sales|managing broker|executive director|regional director|branch director|commercial director|director)\b',8)]
XL={'总经理':'general manager','首席执行官':'ceo','основатель':'founder','合伙人':'partner','партнёр':'partner','партнер':'partner','销售总监':'sales director','صاحب العمل':'owner','генеральный директор':'ceo','创始人':'founder','董事长':'chairman'}
def classify(title):
    t=re.sub(r'\s+',' ',(title or '').strip()); tl=t.lower()
    for k,v in XL.items():
        if k in tl: tl=tl.replace(k,v)
    tl=tl.replace('chief operations officer','chief operating officer')
    if re.search(r'\bdriver\b|chauffeur|investment property owner|property owner|\bdeputy\b|\bvice\b',tl) and not re.search(r'founder',tl): return None,99,'driver-investor-deputy-vp'
    if re.search(r'personal assistant|assistant to|\bpa to\b|executive assistant|owner relations|owners? relations|owner services|secretary',tl) and not re.search(r'founder',tl): return None,99,'assistant-or-owner-relations'
    if not t: return None,99,'empty'
    if re.search(r'\b(vice president|vp)\b',tl) and not re.search(r'leasing|sales|operations',tl): pass
    lease=any(re.search(p,tl) for p in LEASE)
    top=[p for p,_ in TOP if re.search(p,tl)]
    if top:
        pr=min(r for p,r in TOP if re.search(p,tl))
        founderish=re.search(r'founder|owner',tl)
        if not founderish and re.search(r'assistant|associate managing|deputy|vice president|executive assistant|pa to|office of the ceo|ea to|office manager|chief of staff|secretary',tl): return None,99,'assistant-to-exec'
        if founderish: pr=1
        return 'top_exec',pr,'ok'
    if lease and not re.search(r'assistant|coordinator|executive\b|agent|consultant',tl): return 'leasing_lead',0,'ok'
    if EXCL_FUNC.search(tl) and not re.search(r'sales|leasing|operations',tl): return None,99,'excluded-function'
    if re.search(r'\bassociate (director|partner)\b',tl): 
        if AGENT.search(re.sub(r'associate (director|partner)','',tl)): return None,99,'agent'
        return 'director_other',12,'associate-tier'
    if AGENT.search(tl) and not re.search(r'\b(director|coo|general manager|chief)\b',tl): return None,99,'agent'
    for p,r in OTHER:
        if re.search(p,tl):
            if r==9 and AGENT.search(tl): return None,99,'agent-partner'
            if r==8 and EXCL_FUNC.search(tl) and not re.search(r'sales|leasing|operations',tl): return None,99,'excluded-function'
            return 'director_other',r,'ok'
    if re.search(r'chairman|chairwoman|chairperson',tl): return None,99,'chairman-not-in-list'
    return None,99,'no-title-match'
