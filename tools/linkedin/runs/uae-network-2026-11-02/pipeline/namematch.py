import re,unicodedata
STOP={'real','estate','estates','broker','brokers','brokerage','llc','l','c','properties','property','the','and','&','co','group','international','realty','dubai','uae','fz','fze','soc','s','o','homes','home','capital','of','br','branch','luxury','global','by','limited','ltd','company','consultancy','management','vacation','holiday','rental','rentals','premium','division','private','office','agency','developments','development','investment','investments','in','al','a','re'}
def toks(s):
    s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()
    s=s.replace('&',' and ')
    t=re.findall(r'[a-z0-9]+',s)
    return [x for x in t if x not in STOP]
def match(a,b):
    ta,tb=set(toks(a)),set(toks(b))
    if not ta or not tb:
        # fallback compare full tokens
        fa=set(re.findall(r'[a-z0-9]+',a.lower())); fb=set(re.findall(r'[a-z0-9]+',b.lower()))
        return len(fa&fb)/max(1,min(len(fa),len(fb)))
    j=len(ta&tb)/min(len(ta),len(tb))
    if j==0:
        ja=''.join(sorted(ta)); jb=''.join(sorted(tb))
        sa=''.join(toks(a)); sb=''.join(toks(b))
        if sa and sb and (sa in sb or sb in sa): return 0.8
    return j
