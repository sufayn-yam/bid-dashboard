"""Manual public award search. No credentials, retries, or background calls."""
import hashlib, json, sqlite3, urllib.request, urllib.error, ssl, socket, gzip
from datetime import date, datetime, timezone
from .index import ROOT
from .tls import secure_https_handler
from .sam_api import NoRedirect
URL='https://api.usaspending.gov/api/v2/search/spending_by_award/'
STATE=ROOT/'data'/'bid_search'/'usa_api_state.sqlite3'
FIELDS=['Award ID','Recipient Name','Recipient UEI','Start Date','End Date','Award Amount','Awarding Agency','Awarding Sub Agency','Description','NAICS','PSC','generated_internal_id']
MODES=['Keyword / NSN / part number','Exact award PIID']
EARLIEST=date(2007,10,1)
MAX_PAGES=100
DAILY_CAP=None

def five_year_start(end):
    try:return end.replace(year=end.year-5)
    except ValueError:return end.replace(year=end.year-5,day=28)

def make_body(query,mode,start,end,page=1,limit=50):
    q=query.strip()
    if not q or len(q)>250:raise ValueError('Enter a public search term of 1–250 characters.')
    if mode not in MODES:raise ValueError('Invalid USAspending search mode.')
    if start<EARLIEST:raise ValueError("USAspending search starts October 1, 2007. Earlier data requires the bulk download service.")
    if not five_year_start(end)<=start<=end<=date.today():raise ValueError('Choose a valid date range of up to five years, ending no later than today.')
    if not isinstance(page,int) or not 1<=page<=MAX_PAGES:raise ValueError('Page outside pilot limit.')
    filters={'award_type_codes':['A','B','C','D'],'time_period':[{'start_date':start.isoformat(),'end_date':end.isoformat()}]}
    if mode==MODES[1]:
        if '"' in q:raise ValueError('Enter the PIID without quotation marks.')
        filters['award_ids']=['"'+q+'"']
    else:filters['keywords']=[q]
    if limit not in (50,100):raise ValueError('Invalid batch size.')
    return {'filters':filters,'fields':FIELDS.copy(),'limit':limit,'page':page,'sort':'Start Date','order':'desc','subawards':False}

def lookup(query,mode,start,end,page=1,confirmed=False,path=STATE,transport=None,limit=50,count_only=False):
    if not confirmed:raise ValueError('Explicit authorization required.')
    body=make_body(query,mode,start,end,page,limit);
    if count_only:body={'filters':body['filters'],'subawards':False}
    signature=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
    path.parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(path,timeout=30)
    try:
        c.executescript('CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,stamp REAL,body TEXT); CREATE TABLE IF NOT EXISTS usage(day TEXT,stamp REAL,outcome TEXT);')
        now=datetime.now(timezone.utc); stamp=now.timestamp(); day=now.date().isoformat()
        c.execute('BEGIN IMMEDIATE'); hit=c.execute('SELECT stamp,body FROM cache WHERE key=?',(signature,)).fetchone()
        if hit and stamp-hit[0]<86400:c.commit(); return json.loads(hit[1]),True
        if c.execute("SELECT 1 FROM usage WHERE (day=? AND outcome='429') OR (outcome='started' AND stamp>?)",(day,stamp-180)).fetchone():raise ValueError('USAspending rate limited or request in progress.')
        rid=c.execute('INSERT INTO usage VALUES (?,?,?)',(day,stamp,'started')).lastrowid;c.commit(); outcome='error'
        try:
            if transport is None:
                req=urllib.request.Request(URL.replace('spending_by_award/','spending_by_award_count/') if count_only else URL,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Accept':'application/json','User-Agent':'BidSearchPilot/1.0'},method='POST')
                with urllib.request.build_opener(NoRedirect(), secure_https_handler()).open(req,timeout=60) as resp:
                    raw=resp.read(5_000_001)
                    if resp.headers.get('Content-Encoding','').lower()=='gzip':
                        import io
                        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream: raw=stream.read(5_000_001)
                if len(raw)>5_000_000:raise ValueError('Response too large.')
                payload=json.loads(raw)
            else:payload=transport(body)
            if count_only:
                if not isinstance(payload,dict) or not isinstance(payload.get('results'),dict):raise ValueError('Unexpected response schema.')
                outcome='ok';c.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',(signature,stamp,json.dumps(payload)));return payload,False
            if not isinstance(payload,dict) or not isinstance(payload.get('results'),list) or not isinstance(payload.get('page_metadata'),dict):raise ValueError('Unexpected response schema.')
            if any(not isinstance(r,dict) for r in payload['results']):raise ValueError('Unexpected award row.')
            outcome='ok';c.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',(signature,stamp,json.dumps(payload)));return payload,False
        except urllib.error.HTTPError as e:
            outcome=str(e.code)
            hint={400:'Check query and date range.',403:'Access denied; check network policy.',429:'Local requests paused for the UTC day.',502:'Service gateway error.',503:'Service unavailable.',504:'Gateway timed out.'}.get(e.code,'Check service availability.')
            raise ValueError(f'USAspending returned HTTP {e.code}. {hint} No automatic retry.') from None
        except urllib.error.URLError as e:
            reason=e.reason
            if isinstance(reason,ssl.SSLError): msg='TLS certificate verification failed. Check Windows/Python trusted certificates or ask IT about your corporate proxy. Do not disable certificate verification.'
            elif isinstance(reason,(TimeoutError,socket.timeout)): msg='Connection timed out. Try a shorter date range or more specific keyword.'
            elif isinstance(reason,socket.gaierror): msg='DNS lookup failed. Check internet or corporate DNS.'
            else: msg='Network connection failed ('+type(reason).__name__+'). Check firewall, proxy and internet access.'
            raise ValueError('USAspending: '+msg+' No automatic retry.') from None
        except (TimeoutError,socket.timeout):raise ValueError('USAspending timed out after waiting for the server. Try a shorter date range. No automatic retry.') from None
        except ssl.SSLError:raise ValueError('USAspending TLS verification failed. Contact IT; certificate checks remain enabled.') from None
        except (json.JSONDecodeError,UnicodeError):raise ValueError('USAspending returned non-JSON content. A proxy or service outage may be responsible. No automatic retry.') from None
        except ValueError as e:
            msg=str(e) if str(e) in {'Response too large.','Unexpected response schema.','Unexpected award row.'} else 'Invalid response content.'
            raise ValueError('USAspending: '+msg+' No automatic retry.') from None
        except Exception as e:raise ValueError('USAspending request failed ('+type(e).__name__+'); no automatic retry.') from None
        finally:c.execute('UPDATE usage SET outcome=? WHERE rowid=?',(outcome,rid));c.commit()
    finally:c.close()

def display_rows(payload):
    from urllib.parse import quote
    result=[]
    for r in payload['results']:
        row={k:r.get(k) for k in FIELDS}; uid=r.get('generated_internal_id')
        for field in ('NAICS','PSC'):
            value=row.pop(field,None)
            if isinstance(value,dict):
                row[field+' Code']=str(value.get('code') or '')
                row[field+' Description']=str(value.get('description') or '')
            else:
                row[field+' Code']=str(value or '')
                row[field+' Description']='' 
        row['Source link']='https://www.usaspending.gov/award/'+quote(str(uid),safe='')+'/' if uid else ''
        row['Offers received']=None;result.append(row)
    return result


def readable_messages(payload):
    messages=payload.get('messages') or []
    if isinstance(messages,dict): messages=list(messages.values())
    if isinstance(messages,str): messages=[messages]
    return [m for m in messages if isinstance(m,str) and m.strip()] if isinstance(messages,list) else []

def award_offers(uid, confirmed=False, path=STATE, transport=None):
    """One explicit detail request, same throttling protection and cache as search."""
    import re
    from urllib.parse import quote
    from .research import offers
    if not confirmed: raise ValueError('Explicit authorization required.')
    if not isinstance(uid,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,300}',uid):raise ValueError('Invalid award identifier.')
    path.parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(path,timeout=30)
    try:
        c.executescript('CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,stamp REAL,body TEXT); CREATE TABLE IF NOT EXISTS usage(day TEXT,stamp REAL,outcome TEXT);')
        now=datetime.now(timezone.utc); stamp=now.timestamp(); day=now.date().isoformat(); sig='detail:'+uid
        c.execute('BEGIN IMMEDIATE'); hit=c.execute('SELECT stamp,body FROM cache WHERE key=?',(sig,)).fetchone()
        if hit and stamp-hit[0]<86400:c.commit();return json.loads(hit[1]),True
        if c.execute("SELECT 1 FROM usage WHERE (day=? AND outcome='429') OR (outcome='started' AND stamp>?)",(day,stamp-180)).fetchone():raise ValueError('USAspending rate limited or request in progress.')
        rid=c.execute('INSERT INTO usage VALUES (?,?,?)',(day,stamp,'started')).lastrowid;c.commit();outcome='error'
        try:
            if transport: payload=transport(uid)
            else:
                req=urllib.request.Request('https://api.usaspending.gov/api/v2/awards/'+quote(uid,safe='')+'/',headers={'Accept':'application/json','User-Agent':'BidSearchPilot/1.0'})
                with urllib.request.build_opener(NoRedirect(),secure_https_handler()).open(req,timeout=60) as resp: raw=resp.read(5_000_001)
                if len(raw)>5_000_000:raise ValueError('Response too large.')
                payload=json.loads(raw)
            if not isinstance(payload,dict):raise ValueError('Unexpected detail response.')
            value=offers((payload.get('latest_transaction_contract_data') or {}).get('number_of_offers_received'))
            c.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',(sig,stamp,json.dumps(value)));outcome='ok';return value,False
        except urllib.error.HTTPError as e:outcome=str(e.code);raise ValueError(f'USAspending detail HTTP {e.code}; no automatic retry.') from None
        except Exception as e:raise ValueError('USAspending detail failed ('+type(e).__name__+'); no automatic retry.') from None
        finally:c.execute('UPDATE usage SET outcome=? WHERE rowid=?',(outcome,rid));c.commit()
    finally:c.close()
