"""Opt-in public USAspending only. Persistent request/evidence ledger; no network on import/load."""
import json, sqlite3, time, re, ssl, urllib.request, urllib.parse, urllib.error
from datetime import date, datetime, timezone
import pandas as pd
from company_config import DATA, identity, own_recipient, normalized

BASE='https://api.usaspending.gov/api/v2/'
FIELDS=['Award ID','Recipient Name','Recipient UEI','Awarding Agency','Awarding Sub Agency','Award Amount','Description','Start Date','generated_internal_id']
TTL=86400

def db():
    p=DATA/'research'; p.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(p/'usa.sqlite3',timeout=10)
    c.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, stamp REAL, body TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, stamp REAL, session TEXT, outcome TEXT)')
    c.commit(); return c

def count(session):
    with db() as c: return c.execute('SELECT count(*) FROM calls WHERE session=?',(session,)).fetchone()[0]

def key_for(path,body): return json.dumps([path,body],sort_keys=True,separators=(',',':'))

def cached(path,body=None,fresh=False):
    with db() as c: r=c.execute('SELECT stamp,body FROM cache WHERE key=?',(key_for(path,body),)).fetchone()
    return json.loads(r[1]) if r and (not fresh or time.time()-r[0]<TTL) else None

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

class RequestFailure(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status

def request(path,body,session,authorized=False,transport=None,refresh=False):
    if not authorized: raise ValueError('Explicit authorization required.')
    if path!='search/spending_by_award/' and not re.fullmatch(r'awards/[A-Za-z0-9_.-]{1,300}/',path): raise ValueError('Invalid endpoint.')
    if (path.startswith('search/') and not isinstance(body,dict)) or (path.startswith('awards/') and body is not None): raise ValueError('Invalid request.')
    key=key_for(path,body); now=time.time()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        hit=c.execute('SELECT stamp,body FROM cache WHERE key=?',(key,)).fetchone()
        if hit and (not refresh or now-hit[0]<TTL): return json.loads(hit[1]),True
        if c.execute("SELECT 1 FROM calls WHERE (outcome='started' AND stamp>?) OR (outcome='429' AND stamp>?) OR stamp>?",(now-180,now-86400,now-2)).fetchone(): raise ValueError('Request in progress, pacing interval, or rate-limit cooldown. No request sent.')
        rid=c.execute('INSERT INTO calls(stamp,session,outcome) VALUES(?,?,?)',(now,session,'started')).lastrowid
    outcome='error'
    try:
        if transport: obj=transport(path,body)
        else:
            try:
                import truststore
                ctx=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            except ImportError: ctx=ssl.create_default_context()
            req=urllib.request.Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json','Accept':'application/json','User-Agent':'AMAFHH-Research/2.0'})
            with urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ctx)).open(req,timeout=45) as res: raw=res.read(8_000_001)
            if len(raw)>8_000_000: raise ValueError('Response too large')
            obj=json.loads(raw)
        if not isinstance(obj,dict): raise ValueError('Unexpected response')
        if body is not None:
            if not isinstance(obj.get('results'),list) or not isinstance(obj.get('page_metadata',{}).get('hasNext'),bool): raise ValueError('Unexpected search schema')
            if any(not isinstance(r,dict) for r in obj['results']): raise ValueError('Unexpected search row')
        elif not obj.get('piid') or not isinstance(obj.get('recipient'),dict) or obj.get('category') not in ('contract','contracts','idv','idvs'): raise ValueError('Unexpected contract detail schema')
        with db() as c: c.execute('INSERT OR REPLACE INTO cache VALUES(?,?,?)',(key,time.time(),json.dumps(obj)))
        outcome='ok'; return obj,False
    except urllib.error.HTTPError as e:
        outcome=str(e.code); raise RequestFailure(e.code, f'HTTP {e.code} at {path}; no response cached.') from None
    except Exception as e: raise ValueError(f'USAspending request failed ({type(e).__name__}); no automatic retry.') from None
    finally:
        with db() as c: c.execute('UPDATE calls SET outcome=? WHERE id=?',(outcome,rid))

def search_body(filters,page=1):
    return dict(filters={'award_type_codes':['A','B','C','D'],**filters},fields=FIELDS,page=page,limit=25,sort='Award ID',order='asc',subawards=False)

def company_filters():
    legal,_,uei=identity(); return {'recipient_search_text':[uei or legal], 'time_period':[{'start_date':'2024-10-01','end_date':date.today().isoformat()}]}

def bid_filters(r):
    ids=[x.strip() for x in str(r.get('award_piid') or '').split(';') if x.strip() and x!='nan']; sol=str(r.get('sol_key') or '')
    if not ids:
        ids=[sol]
        if len(sol)>9 and sol[8] in 'QRB': ids.extend(sol[:8]+x+sol[9:] for x in 'PCFD')
    return {'award_ids':['"'+x+'"' for x in ids if x]}

def detail_path(uid):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,300}',str(uid)): raise ValueError('Invalid generated award ID')
    return 'awards/'+str(uid)+'/'

def entries():
    with db() as c: rows=c.execute('SELECT key,stamp,body FROM cache ORDER BY stamp').fetchall()
    return [(json.loads(k),s,json.loads(v)) for k,s,v in rows]

def candidates():
    result={}
    for (path,body),stamp,obj in entries():
        if path.startswith('search/'):
            for r in obj['results']:
                uid=r.get('generated_internal_id') or r.get('internal_id')
                if uid and re.fullmatch(r'[A-Za-z0-9_.-]{1,300}',str(uid)): result[str(uid)]=r
    return result

def details():
    return [(path.split('/')[1],stamp,obj) for (path,body),stamp,obj in entries() if path.startswith('awards/')]

def val(x):
    v=pd.to_numeric(x,errors='coerce'); return float(v) if pd.notna(v) else None

def overlay(b,n,decisions):
    """Only exact solicitation or existing official PIID linkage; competitor candidates do not auto-lose."""
    b=b.copy()
    b['amount_source']=b['award_source'].where(b['award_total'].notna(),'')
    b['amount_source']=b['amount_source'].str.replace(r'^USAspending:', 'Local USAspending CSV:',regex=True)
    for col in ['live_obligation','live_ceiling','live_exercised','live_checked','live_evidence','live_candidate','live_search_note']:
        b[col]=None
    if not (DATA/'research'/'usa.sqlite3').exists(): return b
    ds=details()
    public=candidates()
    searches={key_for(path,body):(stamp,obj) for (path,body),stamp,obj in entries() if path.startswith("search/")}
    for i,r in b.iterrows():
        sk=normalized(r.get('sol_key')); known=set(normalized(x) for x in str(r.get('award_piid') or '').split(';') if x.strip() and x!='nan')
        sam=n[(n.sol_key==r.get('sol_key')) & n.is_award & ~n.title.fillna('').str.contains('CANCELLATION OF AWARD',case=False)]
        known.update(normalized(x) for x in sam.award_number.dropna() if str(x).strip())
        hits=[]
        for uid,stamp,d in ds:
            tx=d.get('latest_transaction_contract_data') or {}; pk=normalized(d.get('piid')); sol=normalized(tx.get('solicitation_identifier'))
            # Conflicting explicit solicitation linkage is never overridden by a PIID guess.
            if not sk or not ((sol==sk) or (not sol and pk in known)): continue
            signed=pd.to_datetime(d.get('date_signed'),errors='coerce')
            bid_date=pd.to_datetime(r.get('bid_date'),errors='coerce')
            if pd.notna(signed) and pd.notna(bid_date) and signed < bid_date.normalize(): continue
            if decisions.get((r['bid_id'],str(d['piid'])))=='Reject': continue
            rec=d['recipient']; name=rec.get('recipient_name') or ''; uei=rec.get('recipient_uei') or ''
            if not name or name.upper().startswith('REDACTED'): continue
            hits.append((uid,stamp,d,own_recipient(name,uei)))
        lookup=searches.get(key_for('search/spending_by_award/',search_body(bid_filters(r)))) if sk else None
        if lookup:
            stamp,payload=lookup
            b.at[i,'live_search_note']=('USAspending PIID candidate search on '+datetime.fromtimestamp(stamp,timezone.utc).date().isoformat()+': '+str(len(payload['results']))+' rows on first page; '+('additional pages available.' if payload['page_metadata']['hasNext'] else 'no further pages reported.')+' This is not a comprehensive solicitation search.')
        if not hits:
            # Search summaries prove recipient identity, but not a solicitation by themselves.
            # Only supplement a bid already linked to a single official PIID.
            matches=[(uid,x) for uid,x in public.items() if normalized(x.get('Award ID')) in known and own_recipient(x.get('Recipient Name'),x.get('Recipient UEI'))]
            if len(known)==1 and len(matches)==1 and r['status']=='Won':
                uid,x=matches[0]
                b.at[i,'live_obligation']=val(x.get('Award Amount'))
                b.at[i,'live_evidence']='https://www.usaspending.gov/award/'+uid+'/'
            continue
        b.at[i,'live_candidate']='; '.join(str(x[2]['piid']) for x in hits)
        own=[x for x in hits if x[3]]
        chosen=own if own else hits
        if len(chosen)!=1 or (own and len(hits)>1):
            b.at[i,'live_evidence']='Multiple award candidates; review scope and totals separately.'; continue
        uid,stamp,d,is_own=chosen[0]; rec=d['recipient']; tx=d.get('latest_transaction_contract_data') or {}
        b.at[i,'live_checked']=datetime.fromtimestamp(stamp,timezone.utc).isoformat()
        b.at[i,'live_evidence']='https://www.usaspending.gov/award/'+uid+'/'
        b.at[i,'live_obligation']=val(d.get('total_obligation')); b.at[i,'live_ceiling']=val(d.get('base_and_all_options')); b.at[i,'live_exercised']=val(d.get('base_exercised_options'))
        if r['status']=='Cancelled': continue
        if not is_own:
            confirmed=decisions.get((r['bid_id'],str(d['piid'])))=='Confirm' and r['status']=='Award Status Unknown'
            if not confirmed and (r['status']!='Lost' or normalized(d['piid']) not in known or val(r.get('winner_count'))!=1): continue
            if confirmed:
                b.at[i,'status']='Lost'; b.at[i,'winners']=rec.get('recipient_name'); b.at[i,'winner_count']=1
                b.at[i,'award_total']=float('nan'); b.at[i,'amount_source']=''
        if is_own and r['status']=='Won' and known and normalized(d['piid']) not in known: continue
        if is_own and r['status']!='Won':
            b.at[i,'status']='Won'; b.at[i,'winners']=rec.get('recipient_name'); b.at[i,'winner_count']=1
            b.at[i,'award_total']=float('nan'); b.at[i,'amount_source']=''
        b.at[i,'award_piid']=d['piid']; b.at[i,'award_source']='USAspending API — verified award detail'; b.at[i,'award_link']=b.at[i,'live_evidence']
        signed=pd.to_datetime(d.get('date_signed'),errors='coerce')
        if pd.notna(signed): b.at[i,'award_date']=signed
        amount=val(d.get('base_exercised_options'))
        if (pd.isna(b.at[i,'award_total']) or b.at[i,'award_total']==0) and amount is not None and amount>0:
            b.at[i,'award_total']=amount; b.at[i,'amount_source']='USAspending API — current exercised value (not original price)'
        offers=val(tx.get('number_of_offers_received'))
        if offers is not None and offers>0 and offers.is_integer(): b.at[i,'usa_offers']=offers
    return b


def company_register(b, n=None):
    """Independent public portfolio, not the submitted-bid win count."""
    rows=[]
    saved={uid:d for uid,_,d in details()}
    for uid,r in candidates().items():
        if not own_recipient(r.get('Recipient Name'),r.get('Recipient UEI')): continue
        d=saved.get(uid,{})
        tx=d.get('latest_transaction_contract_data') or {}
        piid=r.get('Award ID')
        linked=b[b['award_piid'].fillna('').map(lambda x: normalized(piid) in {normalized(y) for y in str(x).split(';')}) & b.status.eq('Won')] if piid else b.iloc[:0]
        rows.append({'Public ID':uid,'PIID':piid,'Recipient':r.get('Recipient Name'),'Agency':r.get('Awarding Agency'),'Sub agency':r.get('Awarding Sub Agency'),'Description':r.get('Description'),'Start date':r.get('Start Date'),'Solicitation':tx.get('solicitation_identifier'),'Obligations':val(d.get('total_obligation')) if d else val(r.get('Award Amount')),'Exercised value':val(d.get('base_exercised_options')),'Won bid IDs sharing PIID':'; '.join(linked.bid_id.astype(str)),'Source':'USAspending API detail' if d else 'USAspending API search','Evidence':'https://www.usaspending.gov/award/'+uid+'/'})
    from core.import_awards import register
    imported=register(b,n)
    live=pd.DataFrame(rows)
    if imported.empty: return live
    if live.empty: return imported
    # Prefer downloaded records; retain additional API awards. Match by PIID only when unique on both sides.
    counts=imported.PIID.map(normalized).value_counts()
    lc=live.PIID.map(normalized).value_counts()
    keep=live.PIID.map(lambda x: not (counts.get(normalized(x),0)==1 and lc.get(normalized(x),0)==1))
    return pd.concat([imported,live[keep]],ignore_index=True)


def run_batch(b, session, transport=None, pause=time.sleep):
    """At most five attempted external calls; one transient retry per batch; cache hits are free."""
    start=count(session); messages=[]; path='search/spending_by_award/'
    retried=False
    def get(p,body):
        if count(session)-start>=5: return None
        if count(session)>start: pause(2.2)
        nonlocal retried
        try:
            obj, reused=request(p,body,session,True,transport,refresh=True)
        except RequestFailure as exc:
            if exc.status not in (502,503,504) or retried or count(session)-start>=5:
                raise
            retried=True
            messages.append(str(exc)+' Retrying once after 5 seconds.')
            pause(5)
            obj, reused=request(p,body,session,True,transport,refresh=True)
        messages.append(('Cached successful response' if reused else 'Retrieved')+' '+p+(': '+str(len(obj['results']))+' rows' if 'results' in obj else ''))
        return obj
    try:
        # UEI first, legal-name fallback only if first page empty. Explicit date range.
        f=company_filters(); legal,_,uei=identity()
        for variant in [f,dict(f,recipient_search_text=[legal])] if uei else [f]:
            for page in range(1,101):
                body=search_body(variant,page); obj=get(path,body)
                if obj is None: break
                if not obj['page_metadata']['hasNext']: break
            if obj is None or obj['results'] or count(session)-start>=5: break
        rows=candidates(); done={x[0] for x in details()}
        known={normalized(x) for cell in b.loc[b.status.eq('Won') & (b.award_total.isna() | b.award_total.eq(0)),'award_piid'].dropna() for x in str(cell).split(';') if x}
        order=sorted((uid for uid,r in rows.items() if uid not in done and own_recipient(r.get('Recipient Name'),r.get('Recipient UEI'))),key=lambda uid:(normalized(rows[uid].get('Award ID')) not in known,uid))
        for uid in order:
            if count(session)-start>=5: break
            get(detail_path(uid),None)
        # Once company details have been exhausted, spend remaining calls on known PIIDs
        # and unresolved solicitations. Guesses are only candidates, never confirmed losses.
        pending=b[b.status.isin(['Won','Award Status Unknown'])].copy()
        pending=pending[pending['sol_key'].fillna('').ne('')].drop_duplicates('sol_key') if 'sol_key' in pending else pending.iloc[:0]
        pending=pending[pending.status.ne('Won') | pending.award_total.isna() | pending.award_total.eq(0)]
        pending=pending.assign(priority=pending.status.ne('Won')).sort_values('priority')
        for _,r in pending.iterrows():
            if count(session)-start>=5: break
            filters=bid_filters(r)
            if not filters['award_ids']: continue
            body=search_body(filters)
            if cached(path,body,fresh=True) is not None: continue
            get(path,body)
    except ValueError as exc: messages.append(str(exc)+' Batch stopped; existing local results preserved.')
    return count(session)-start,messages


def claim_auto_run():
    # Persist startup claim across tabs/restarts. Manual resume remains available.
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS auto_run (id INTEGER PRIMARY KEY, stamp REAL)')
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT stamp FROM auto_run WHERE id=1').fetchone()
        if row and time.time()-row[0]<86400: return False
        c.execute('INSERT OR REPLACE INTO auto_run VALUES(1,?)',(time.time(),))
        return True
