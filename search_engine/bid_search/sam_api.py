"""Explicit single-request, read-only SAM lookup. No automatic retries or redirects."""
import os, sqlite3, json, hashlib, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, date
from pathlib import Path
from .index import ROOT
from .tls import secure_https_handler
STATE=ROOT/'data'/'bid_search'/'api_state.sqlite3'
URLS={'Opportunities':'https://api.sam.gov/opportunities/v2/search','Contract awards':'https://api.sam.gov/contract-awards/v1/search'}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def settings():
    # Environment variables take precedence. Separate local file; never imported into original app.
    values={}; p=ROOT/'sam_search.local.env'
    if p.exists():
        for line in p.read_text(encoding='utf-8-sig').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k,v=line.split('=',1); values[k.strip()]=v.strip()
    get=lambda k,d='':os.environ.get(k,values.get(k,d))
    try: cap=max(0,min(5,int(get('SAM_SEARCH_DAILY_LIMIT','5'))))
    except ValueError: cap=0
    return get('SAM_SEARCH_ENABLED')=='1',get('SAM_API_KEY'),cap

def make_params(endpoint,query,mode,start,end,psc="",naics="",products=True):
    q=query.strip()
    if not q or len(q)>250: raise ValueError('Invalid search term.')
    if endpoint=='Contract awards':
        field={'Solicitation / PIID':'solicitationID','Award PIID':'piid','Keyword':'q','NSN / Part number':'q'}.get(mode)
        if not field: raise ValueError('Choose a supported award search type.')
        if start>end: raise ValueError('Start date must precede end date.')
        params={field:q,'limit':25,'offset':0,'modificationNumber':'0','awardOrIDV':'Award','dateSigned':f'[{start:%m/%d/%Y},{end:%m/%d/%Y}]'}
        # No section projection: request the full public record, including financial details.
        if products and mode in ('Keyword','NSN / Part number'): params['productOrServiceType']='PRODUCT'
        if psc.strip():
            if not __import__('re').fullmatch(r'[A-Za-z0-9]{4}',psc.strip()): raise ValueError('PSC must be four characters.')
            params['productOrServiceCode']=psc.strip().upper()
        if naics.strip():
            if not __import__('re').fullmatch(r'[0-9]{6}',naics.strip()): raise ValueError('NAICS must be six digits.')
            params['naicsCode']=naics.strip()
        return params
    if endpoint!='Opportunities': raise ValueError('Unknown endpoint.')
    if mode=='Award PIID': raise ValueError('Use Contract awards for PIID searches.')
    if mode=='NSN / Part number': raise ValueError('Use keyword mode for title search; SAM opportunities has no dedicated NSN/part filter.')
    if start>end or (end-start).days>364: raise ValueError('Choose an opportunity date range of at most 365 inclusive days.')
    return {'postedFrom':start.strftime('%m/%d/%Y'),'postedTo':end.strftime('%m/%d/%Y'),'limit':25,'offset':0,('solnum' if mode=='Solicitation / PIID' else 'title'):q}

def dbconnect(path):
    path.parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(path,timeout=30)
    c.executescript('CREATE TABLE IF NOT EXISTS usage(day TEXT, stamp REAL, endpoint TEXT, outcome TEXT); CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, stamp REAL, body TEXT);'); return c

def lookup(endpoint,params,confirmed=False,path=STATE,transport=None,config=None):
    if not confirmed: raise ValueError('Explicit confirmation required.')
    enabled,key,cap=config if config is not None else settings()
    if not enabled or not key or cap<=0: raise ValueError('Live search disabled or not configured.')
    if endpoint not in URLS: raise ValueError('Invalid endpoint.')
    # Never accept arbitrary URLs or credential fields from the UI.
    allowed={'postedFrom','postedTo','title','solnum','limit','offset'} if endpoint=='Opportunities' else {'solicitationID','piid','q','limit','offset','dateSigned','modificationNumber','awardOrIDV','productOrServiceType','productOrServiceCode','naicsCode'}
    if set(params)-allowed: raise ValueError('Unsupported API parameter.')
    now=datetime.now(timezone.utc); day=now.date().isoformat(); signature=hashlib.sha256(json.dumps([endpoint,params],sort_keys=True).encode()).hexdigest()
    c=dbconnect(path)
    try:
        c.execute('BEGIN IMMEDIATE'); hit=c.execute('SELECT stamp,body FROM cache WHERE key=?',(signature,)).fetchone()
        if hit and now.timestamp()-hit[0]<86400: c.commit(); return json.loads(hit[1]),True
        count=c.execute('SELECT count(*) FROM usage WHERE day=?',(day,)).fetchone()[0]
        blocked=c.execute("SELECT 1 FROM usage WHERE day=? AND outcome='429'",(day,)).fetchone()
        busy=c.execute("SELECT 1 FROM usage WHERE outcome='started' AND stamp>?",((now.timestamp()-60),)).fetchone()
        if blocked or count>=cap or busy: raise ValueError('Local daily allowance exhausted, rate limited, or another request in progress.')
        cursor=c.execute('INSERT INTO usage VALUES (?,?,?,?)',(day,now.timestamp(),endpoint,'started')); rid=cursor.lastrowid; c.commit()
        outcome='error'
        try:
            if transport is None:
                url=URLS[endpoint]+'?'+urllib.parse.urlencode(dict(params,api_key=key))
                opener=urllib.request.build_opener(NoRedirect(), secure_https_handler()); request=urllib.request.Request(url,headers={'Accept':'application/json','User-Agent':'BidSearchPilot/1.0'})
                with opener.open(request,timeout=20) as response:
                    raw=response.read(5_000_001)
                if len(raw)>5_000_000: raise ValueError('Response too large.')
                payload=json.loads(raw)
            else: payload=transport(endpoint,params)
            # Strip secrets even if the API echoes them in nested URLs.
            def clean(x):
                if isinstance(x,str): return x.replace(key,'[REDACTED]').replace(urllib.parse.quote(key,safe=''),'[REDACTED]')
                if isinstance(x,list): return [clean(y) for y in x]
                if isinstance(x,dict): return {k:clean(v) for k,v in x.items() if k.lower() not in ('api_key','apikey','token')}
                return x
            payload=clean(payload); outcome='ok'; c.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',(signature,now.timestamp(),json.dumps(payload))); return payload,False
        except urllib.error.HTTPError as e:
            outcome=str(e.code); raise ValueError(f'SAM returned HTTP {e.code}; no automatic retry.') from None
        except Exception:
            raise ValueError('SAM request failed; no automatic retry. Check configuration or connectivity.') from None
        finally:
            c.execute('UPDATE usage SET outcome=? WHERE rowid=?',(outcome,rid)); c.commit()
    finally:c.close()

def usage(path=STATE):
    if not path.exists(): return 0
    c=dbconnect(path)
    try:return c.execute('SELECT count(*) FROM usage WHERE day=?',(datetime.now(timezone.utc).date().isoformat(),)).fetchone()[0]
    finally:c.close()
