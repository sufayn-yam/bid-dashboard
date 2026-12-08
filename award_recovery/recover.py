"""YAM recovery pilot: read-only evidence, no production status changes."""
import argparse,csv,json,re,sqlite3,sys,hashlib,time,os
from pathlib import Path
from datetime import date,datetime,timezone,timedelta
from collections import defaultdict
from contextlib import closing
from urllib.parse import quote
ROOT=Path(__file__).resolve().parent.parent
csv.field_size_limit(100_000_000)

def key(v): return re.sub('[^A-Z0-9]','',str(v or '').upper())
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def indexed(rs,col):
    d=defaultdict(list)
    for r in rs:d[key(r.get(col))].append(r)
    return d

def variants(sol):
    if re.fullmatch(r'[A-Z0-9]{6}\d{2}[QRTBU][A-Z0-9]{4,}',sol):return [sol[:8]+c+sol[9:] for c in 'PCFDK']
    return []

def lookup(c,sol):
    out=[]
    for idx,col,terms in [('sol_idx','sol_key',[sol]),('piid_idx','piid_key',[sol]+variants(sol))]:
        for term in terms:
            if not term:continue
            q=f'SELECT kind,uid,sol,piid,title,description,agency,recipient,event_date,amount,offers,source,link FROM records INDEXED BY {idx} WHERE {col}=? AND kind IN (\'Award\',\'SAM\') LIMIT 501'
            found=list(c.execute(q,(term,)))
            if len(found)>500:raise ValueError('Candidate limit exceeded; no completeness claim')
            for r in found:out.append(dict(r))
    return list({(r['kind'],r['uid']):r for r in out}.values())

def evidence(source,sol,piid,recipient,amount,day,description,link,identity='',amount_type='',explicit=False):
    return dict(source=source,solicitation=sol or '',piid=piid or '',recipient=recipient or '',amount=amount,reported_date=day or '',description=description or '',link=link or '',identity=identity or '',amount_type=amount_type,explicit=explicit)

def local(b,notices,awards,c):
    sol=key(b['sol_no']); out=[]
    if not sol:return out
    for r in notices.get(sol,[]):
        if 'award' in r.get('notice_type','').lower() and r.get('award_number') and r.get('awardee'):
            out.append(evidence('Local SAM award notice',r['sol_no'],r['award_number'],r['awardee'],r['award_amount'],r['award_date'],r['title'],r['link'],r['notice_id'],'Notice award amount',True))
    for r in awards.get(key(b['bid_id']),[]):
        out.append(evidence('Previous USAspending candidate',r['sol_id'],r['piid'],r['recipient'],r['current_value'],r['award_date'],r['description'],r['link'],r['award_key'],'Reported current value',key(r['sol_id'])==sol))
    if c:
        for r in lookup(c,sol):
            if r['kind']=='Award':out.append(evidence('Indexed USAspending',r['sol'],r['piid'],r['recipient'],r['amount'],r['event_date'],r['description'],r['link'],r['uid'],'Indexed current value; date is action date',key(r['sol'])==sol))
            elif r['piid'] and r['recipient']:out.append(evidence('Indexed SAM candidate',r['sol'],r['piid'],r['recipient'],r['amount'],r['event_date'],r['title'],r['link'],r['uid'],'Indexed notice amount; notice type not retained',False))
    return out

def assess(b,es,posted):
    sol=key(b['sol_no']); strong=[]
    for e in es:
        if not e['explicit'] or key(e['solicitation'])!=sol or not e['piid'] or not e['recipient'] or not e['link']:continue
        d=e['reported_date'][:10]
        if posted and d and d<posted:continue
        strong.append(e)
    # Exact link establishes evidence of an award, not completeness of all awardees.
    if strong:return 'Award linked — outcome not yet verified',strong
    return ('Candidate only' if es else 'No evidence found'),[]

def write_csv(p,rs,fields):
    tmp=p.with_suffix('.tmp');
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')) else v) for k,v in r.items()} for r in rs)
    os.replace(tmp,p)

def run(args):
    root=Path(args.root).resolve(); data=root/'data'; out=data/'award_recovery';out.mkdir(parents=True,exist_ok=True)
    inp=Path(args.input) if args.input else data/'sam_bids_award_status_unknown.csv'
    bids=rows(inp); assert {'bid_id','sol_no','status'}<=set(bids[0]),'Wrong export columns'
    bids=[b for b in bids if b['status'].strip()=='Award Status Unknown']; assert bids,'No Unknown rows'
    bids.sort(key=lambda b:b.get('deadline') or '9999')
    notices=indexed(rows(data/'sam_records.csv'),'sol_no'); awards=indexed(rows(data/'usa_awards.csv'),'bid_id')
    db=data/'bid_search'/'search.sqlite3'; c=None
    if not args.csv_only:
        if not db.exists():raise FileNotFoundError('Search database missing; use --csv-only for limited audit')
        c=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=10);c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON')
    state=sqlite3.connect(out/'recovery.sqlite3');state.execute('CREATE TABLE IF NOT EXISTS results(signature TEXT PRIMARY KEY, body TEXT)');state.execute('CREATE TABLE IF NOT EXISTS live_cache(signature TEXT PRIMARY KEY, stamp REAL, body TEXT)');state.commit()
    sig=hashlib.sha256(json.dumps([(str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in [inp,data/'sam_records.csv',data/'usa_awards.csv']+([db] if c else [])]).encode()).hexdigest()
    summary=[]; detail=[]; budget=args.live_limit; sam_budget=args.sam_limit; checked_sam={}; checked_usa=set()
    try:
        if args.live:
            sys.path.insert(0,str(root/'search_engine'));from bid_search import usaspending_api as usa
        if args.sam:
            sys.path.insert(0,str(root/'search_engine'));from bid_search import sam_api, research
        for i,b in enumerate(bids,1):
            sol=key(b['sol_no']); sk=hashlib.sha256(json.dumps([sig,b['bid_id'],sol,'v1']).encode()).hexdigest();hit=state.execute('SELECT body FROM results WHERE signature=?',(sk,)).fetchone()
            if hit:es=json.loads(hit[0])
            else:
                es=local(b,notices,awards,c);state.execute('INSERT OR REPLACE INTO results VALUES (?,?)',(sk,json.dumps(es)));state.commit()
            live_note='Not requested'
            if args.sam and sol and not sol.isdigit():
                cached_sam=state.execute('SELECT stamp,body FROM live_cache WHERE signature=?',('sam:'+sol,)).fetchone()
                if cached_sam and time.time()-cached_sam[0]<86400:checked_sam[sol]=json.loads(cached_sam[1])
                if sol not in checked_sam and sam_budget>0:
                    sam_budget-=1
                    try:
                        params=sam_api.make_params('Contract awards',b['sol_no'].strip(),'Solicitation / PIID',date(2025,10,1),date.today())
                        payload,_=sam_api.lookup('Contract awards',params,confirmed=True)
                        checked_sam[sol]=research.sam_rows(payload)
                        state.execute('INSERT OR REPLACE INTO live_cache VALUES (?,?,?)',('sam:'+sol,time.time(),json.dumps(checked_sam[sol])));state.commit()
                    except Exception as exc:
                        print('SAM lookup stopped:',type(exc).__name__,flush=True);sam_budget=0
                if sol in checked_sam:
                    live_note='SAM exact solicitation search; first page only'
                    for r in checked_sam[sol]:
                        if key(r.get('Solicitation'))!=sol or str(r.get('Modification'))!='0':continue
                        piid=r.get('PIID') or ''; ident='|'.join(str(r.get(k) or '') for k in ('Subtier code','PIID','Referenced IDV'))
                        es.append(evidence('Live SAM contract award',r.get('Solicitation'),piid,r.get('Recipient'),r.get('Exercised award value'),r.get('Date signed'),r.get('Description'),'https://sam.gov/search/?index=contract-awards&keywords='+quote(piid),ident,'SAM exercised award value',True))
            if args.live:
                live_note='No eligible PIID or budget remaining'
                fresh_this_bid=False
                for term in variants(sol):
                    lk='usa:'+term; hit=state.execute('SELECT stamp,body FROM live_cache WHERE signature=?',(lk,)).fetchone()
                    if hit and time.time()-hit[0]<86400: payload=json.loads(hit[1]);live_note='Cached live search'
                    elif budget>0 and not fresh_this_bid and sol not in checked_usa:
                        budget-=1;fresh_this_bid=True;checked_usa.add(sol)
                        try:
                            payload,_=usa.lookup(term,'Exact award PIID',date(2025,10,1),date.today(),confirmed=True)
                            state.execute('INSERT OR REPLACE INTO live_cache VALUES (?,?,?)',(lk,time.time(),json.dumps(payload)));state.commit();live_note='Live PIID search; first page only'
                        except Exception as exc:
                            print('Live lookup stopped:',type(exc).__name__,flush=True);budget=0;live_note='Live lookup failed or quota exhausted';break
                    else:continue
                    for r in payload.get('results',[]):
                        if key(r.get('Award ID'))!=term:continue
                        uid=r.get('generated_internal_id') or ''
                        es.append(evidence('Live USAspending PIID candidate','',r.get('Award ID'),r.get('Recipient Name'),r.get('Award Amount'),r.get('Start Date'),r.get('Description'),'https://www.usaspending.gov/award/'+quote(uid,safe='')+'/' if uid else '',uid,'API reported award amount; not quote',False))
            posted=min((r['posted_date'][:10] for r in notices.get(sol,[]) if r.get('posted_date')),default='')
            status,strong=assess(b,es,posted)
            summary.append(dict(bid_id=b['bid_id'],sol_no=b['sol_no'],item=b.get('item',''),original_status=b['status'],recovery_status=status,candidates=len(es),explicit_links=len(strong),live_note=live_note,checked_utc=datetime.now(timezone.utc).isoformat(),sam_search='https://sam.gov/search/?index=opp&keywords='+quote(b['sol_no']),web_search='https://www.google.com/search?q='+quote('"'+b['sol_no']+'" award'),dla_search='https://www.dibbs.bsm.dla.mil/' if sol.startswith('SP') else ''))
            for e in es:detail.append(dict(bid_id=b['bid_id'],submitted_sol=b['sol_no'],**e))
            if i%25==0 or i==len(bids):
                write_csv(out/'recovery_summary.csv',summary,list(summary[0]));write_csv(out/'candidate_evidence.csv',detail,['bid_id','submitted_sol','source','solicitation','piid','recipient','amount','reported_date','description','link','identity','amount_type','explicit']);print(f'{i}/{len(bids)} bids checked; {sum(x["explicit_links"]>0 for x in summary)} with explicit award links',flush=True)
    finally:
        state.close()
        if c:c.close()
    print('Reports saved in',out,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',default=str(ROOT));p.add_argument('--input');p.add_argument('--csv-only',action='store_true');p.add_argument('--live',action='store_true');p.add_argument('--sam',action='store_true');p.add_argument('--sam-limit',type=int,choices=range(1,6),default=5);p.add_argument('--live-limit',type=int,choices=range(1,31),default=10);run(p.parse_args())
