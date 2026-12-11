"""Independent, persistent SQLite/FTS5 index. Never writes existing dashboard data."""
import csv, sqlite3, re, os, json, argparse
from pathlib import Path
from datetime import date, datetime
ROOT=Path(__file__).resolve().parents[2]  # shared parent project; keep existing index and API state
DB=ROOT/'data'/'bid_search'/'search.sqlite3'
FIELDS='kind uid sol piid title description agency recipient event_date amount offers source link agent status cost bid_id'.split()
def norm(s): return re.sub('[^A-Z0-9]','',str(s or '').upper())
def pick(r,*keys): return next((r[k].strip() for k in keys if r.get(k) and r[k].strip()),'')
def iso(s):
    for fmt in ('%Y-%m-%d','%m/%d/%Y','%Y%m%d','%Y-%m-%d %H:%M:%S'):
        try: return datetime.strptime(s[:19] if fmt.endswith('%S') else s[:10],fmt).date().isoformat()
        except ValueError: pass
    return ''
def number(s):
    try:
        x=float(s.replace(',','').replace('$','')); return x if __import__('math').isfinite(x) else None
    except (ValueError,AttributeError): return None
def identifiers(text):
    # Candidate identifiers only: mixed letters/digits or 13-digit NSNs, including common hyphenation.
    for t in re.findall(r'\b[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)*\b',text):
        k=norm(t)
        if len(k)>=4 and ((any(c.isalpha() for c in k) and any(c.isdigit() for c in k)) or (k.isdigit() and len(k)==13)):
            yield k

def sources(root):
    data=root/'data'; inp=data/'input'
    return [(k,p) for k,folder in [('SAM',inp/'sam'),('Award',inp/'usaspending')] for p in sorted(folder.rglob('*.csv'))]+[('Our bid',data/'sam_bids.csv')] if (data/'sam_bids.csv').exists() else [(k,p) for k,folder in [('SAM',inp/'sam'),('Award',inp/'usaspending')] for p in sorted(folder.rglob('*.csv'))]
def fingerprint(root):
    paths=[p for _,p in sources(root)]; p=root/'data'/'bid_results.csv'
    if p.exists(): paths.append(p)
    return {str(p.relative_to(root)):[p.stat().st_size,p.stat().st_mtime_ns] for p in paths}
def read_rows(p):
    csv.field_size_limit(100_000_000)
    with p.open(encoding='utf-8-sig',errors='replace',newline='') as f:
        reader=csv.DictReader(f); reader.fieldnames=[x.strip().lower() for x in (reader.fieldnames or [])]
        if not reader.fieldnames: raise ValueError(f'Empty header: {p.name}')
        yield from reader

def record(kind,r,source,seq,statuses):
    g=lambda *k:pick(r,*k)
    d=dict.fromkeys(FIELDS,''); d.update(kind=kind,source=source)
    if kind=='SAM':
        d.update(uid=g('noticeid'),sol=g('sol#'),piid=g('awardnumber'),title=g('title'),description=g('description'),agency=g('department/ind.agency','sub-tier'),recipient=g('awardee'),event_date=iso(g('posteddate')),amount=number(g('award$')),link=g('link'))
        if not d['uid']: return None
        if not d['link']: d['link']='https://sam.gov/workspace/contract/opp/'+d['uid']+'/view'
    elif kind=='Award':
        d.update(uid=g('contract_award_unique_key'),sol=g('solicitation_identifier'),piid=g('award_id_piid'),title=g('prime_award_base_transaction_description','transaction_description'),description=g('transaction_description'),agency=g('awarding_agency_name'),recipient=g('recipient_name','recipient_name_raw'),event_date=iso(g('action_date')),amount=number(g('current_total_value_of_award','base_and_exercised_options_value')),offers=number(g('number_of_offers_received')),link=g('usaspending_permalink'))
        # No PIID-only dedup: PIIDs can collide across agencies or IDVs.
        if not d['uid']: return None
    else:
        bid=g('bid_id'); d.update(uid=bid or str(seq),bid_id=bid,sol=g('sol_no'),title=g('item'),event_date=iso(g('bid_date')),amount=number(g('gross_sales')),cost=number(g('cost')),agent=g('agent'),status=statuses.get(bid,''))
    return d

def _full_build(root=ROOT,db=DB):
    files=sources(root)
    if not files: raise ValueError('No source CSVs found; keep data folder and run original update first.')
    before=fingerprint(root); db.parent.mkdir(parents=True,exist_ok=True); tmp=db.with_suffix('.building')
    # exclusive lock prevents two builders from replacing each other
    lock=db.with_suffix('.lock'); fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY); os.close(fd)
    try:
        tmp.unlink(missing_ok=True); c=sqlite3.connect(tmp)
        try:
            c.executescript('''PRAGMA journal_mode=DELETE; CREATE TABLE records(id INTEGER PRIMARY KEY,kind TEXT,uid TEXT,sol TEXT,piid TEXT,title TEXT,description TEXT,agency TEXT,recipient TEXT,event_date TEXT,amount REAL,offers REAL,source TEXT,link TEXT,agent TEXT,status TEXT,cost REAL,bid_id TEXT,sol_key TEXT,piid_key TEXT, UNIQUE(kind,uid)); CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE coverage(kind TEXT,source TEXT,rows_read INTEGER,rows_indexable INTEGER,min_date TEXT,max_date TEXT);''')
            statuses={}; p=root/'data'/'bid_results.csv'
            if p.exists(): statuses={pick(r,'bid_id'):pick(r,'result','status') for r in read_rows(p)}
            cols=FIELDS+['sol_key','piid_key']; update=','.join(f'{x}=excluded.{x}' for x in cols if x not in ('kind','uid'))
            sql=f"INSERT INTO records({','.join(cols)}) VALUES ({','.join('?' for _ in cols)}) ON CONFLICT(kind,uid) DO UPDATE SET {update} WHERE excluded.event_date>=records.event_date"
            for kind,p in files:
                batch=[]; n=valid=0; lo=hi=''; source=str(p.relative_to(root)); print('Indexing',source,flush=True)
                for n,r in enumerate(read_rows(p),1):
                    d=record(kind,r,source,n,statuses)
                    if d is None: continue
                    valid+=1; day=d['event_date']; lo=min(lo,day) if lo and day else lo or day; hi=max(hi,day)
                    batch.append([d[x] for x in FIELDS]+[norm(d['sol']),norm(d['piid'])])
                    if len(batch)>=5000: c.executemany(sql,batch); c.commit(); batch=[]
                if batch:c.executemany(sql,batch)
                if n and not valid: raise ValueError(f'No indexable rows: {source}; check schema.')
                c.execute('INSERT INTO coverage VALUES (?,?,?,?,?,?)',(kind,source,n,valid,lo,hi)); c.commit()
            c.executescript('''CREATE INDEX sol_idx ON records(sol_key); CREATE INDEX piid_idx ON records(piid_key); CREATE INDEX date_idx ON records(kind,event_date); CREATE VIRTUAL TABLE search_text USING fts5(title,description,recipient,agency,identifiers, tokenize='unicode61');''')
            reader=c.execute('SELECT id,title,description,recipient,agency FROM records'); batch=[]
            for i,t,d,r,a in reader:
                batch.append((i,t,d,r,a,' '.join(sorted(set(identifiers(t+' '+d))))))
                if len(batch)>=2000:c.executemany('INSERT INTO search_text(rowid,title,description,recipient,agency,identifiers) VALUES (?,?,?,?,?,?)',batch); batch=[]
            if batch:c.executemany('INSERT INTO search_text(rowid,title,description,recipient,agency,identifiers) VALUES (?,?,?,?,?,?)',batch)
            if before!=fingerprint(root): raise RuntimeError('Inputs changed during indexing. Re-run after updates finish.')
            c.execute('INSERT INTO meta VALUES (?,?)',('manifest',json.dumps(before))); c.commit()
        finally:c.close()
        os.replace(tmp,db); print('Search index ready:',db,flush=True)
    finally:
        tmp.unlink(missing_ok=True); lock.unlink(missing_ok=True)

def connect(db=DB):
    c=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True); c.row_factory=sqlite3.Row; return c

def search(query,mode='Keyword',start='0001-01-01',end='9999-12-31',limit=50,db=DB):
    if not query.strip() or len(query)>250: raise ValueError('Enter 1–250 characters.')
    k=norm(query); tokens=re.findall(r'\w+',query,flags=re.UNICODE)
    if not tokens: raise ValueError('Enter a searchable word or identifier.')
    c=connect(db); result={}
    try:
        for kind in ('SAM','Award','Our bid'):
            if mode=='Solicitation / PIID':
                base='FROM records r WHERE (sol_key=? OR piid_key=?)'; params=[k,k]; order='r.event_date DESC'
            else:
                expr='identifiers : "'+k+'"' if mode=='NSN / Part number' else ' AND '.join('"'+t+'"' for t in tokens)
                base='FROM search_text JOIN records r ON r.id=search_text.rowid WHERE search_text MATCH ?'; params=[expr]; order='bm25(search_text), r.event_date DESC'
            base+=' AND r.kind=? AND (r.event_date BETWEEN ? AND ? OR r.event_date=\'\')'; params += [kind,start,end]
            count=c.execute('SELECT count(*) '+base,params).fetchone()[0]
            rows=[dict(x) for x in c.execute('SELECT r.* '+base+' ORDER BY '+order+' LIMIT ?',params+[min(max(1,limit),500)])]
            result[kind]={'count':count,'rows':rows}
        return result
    finally:c.close()

def coverage(db=DB):
    c=connect(db)
    try:return [dict(x) for x in c.execute('SELECT * FROM coverage')],json.loads(c.execute("SELECT value FROM meta WHERE key='manifest'").fetchone()[0])
    finally:c.close()
def _is_bidfile(k):
    p=Path(k.replace('\\','/')); return p.parent.name=='data' and p.name in ('sam_bids.csv','bid_results.csv')

def build(root=ROOT,db=DB,full=False):
    """Loads only what is new. Every run:
      - new SAM / USAspending CSV files are appended (already-loaded files are skipped);
      - our bids (sam_bids.csv) and their statuses (bid_results.csv) are refreshed in place: they change every
        time update_data.bat runs, and re-loading them takes seconds, so this never forces a full rebuild;
      - only a SAM / USAspending file that was CHANGED or REMOVED after loading forces a full rebuild
        (its old rows cannot be told apart from rows of other files any other way).
    python -m bid_search.index --full   always rebuilds everything."""
    if full or not db.exists(): return _full_build(root,db)
    try: _,old=coverage(db)
    except (sqlite3.Error,TypeError,ValueError): return _full_build(root,db)
    before=fingerprint(root)
    if old==before:
        print('Search index: no new files; nothing to load.',flush=True); return
    src_old={k:v for k,v in old.items() if not _is_bidfile(k)}
    changed=[k for k,v in src_old.items() if before.get(k)!=v]
    if changed:
        print(f'Search index: {len(changed)} already-loaded file(s) changed or removed ({", ".join(changed[:3])}'
              f'{" ..." if len(changed)>3 else ""}); full rebuild needed.',flush=True)
        return _full_build(root,db)
    added=[(k,p) for k,p in sources(root) if k!='Our bid' and str(p.relative_to(root)) not in old]
    bids_changed=any(before.get(k)!=old.get(k) for k in set(before)|set(old) if _is_bidfile(k))
    ours=[(k,p) for k,p in sources(root) if k=='Our bid']
    print(f'Search index: {len(src_old)} file(s) already loaded and skipped, {len(added)} new file(s) to load'
          f'{", our bids/statuses refreshed" if bids_changed and ours else ""}.',flush=True)
    lock=db.with_suffix('.lock'); fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd)
    try:
        c=sqlite3.connect(db,timeout=30)
        try:
            c.execute('BEGIN IMMEDIATE')
            if json.loads(c.execute("SELECT value FROM meta WHERE key='manifest'").fetchone()[0])!=old:raise RuntimeError('Index changed; retry after other build finishes.')
            statuses={}; p=root/'data'/'bid_results.csv'
            if p.exists():statuses={pick(r,'bid_id'):pick(r,'result','status') for r in read_rows(p)}
            cols=FIELDS+['sol_key','piid_key']; update=','.join(f'{x}=excluded.{x}' for x in cols if x not in ('kind','uid'))
            sql=f"INSERT INTO records({','.join(cols)}) VALUES ({','.join('?' for _ in cols)}) ON CONFLICT(kind,uid) DO UPDATE SET {update} WHERE excluded.event_date>records.event_date OR (excluded.event_date=records.event_date AND excluded.source>=records.source)"
            c.execute('CREATE TEMP TABLE touched(kind TEXT,uid TEXT,PRIMARY KEY(kind,uid)) WITHOUT ROWID')
            def flush(batch):
                c.executemany(sql,batch);c.executemany('INSERT OR IGNORE INTO touched VALUES (?,?)',[(x[0],x[1]) for x in batch])
            todo=list(added)
            if bids_changed and ours:
                c.execute("DELETE FROM search_text WHERE rowid IN (SELECT id FROM records WHERE kind='Our bid')")
                c.execute("DELETE FROM records WHERE kind='Our bid'")
                c.execute("DELETE FROM coverage WHERE kind='Our bid'")
                todo+=ours
            for kind,p in todo:
                batch=[];n=valid=0;lo=hi='';source=str(p.relative_to(root))
                print(('Refreshing ' if kind=='Our bid' else 'Loading new file ')+source,flush=True)
                for n,r in enumerate(read_rows(p),1):
                    d=record(kind,r,source,n,statuses)
                    if d is None:continue
                    valid+=1;day=d['event_date'];lo=min(lo,day) if lo and day else lo or day;hi=max(hi,day)
                    batch.append([d[x] for x in FIELDS]+[norm(d['sol']),norm(d['piid'])])
                    if len(batch)>=5000:flush(batch);batch=[]
                if batch:flush(batch)
                if n and not valid:raise ValueError(f'No indexable rows: {source}; check schema.')
                c.execute('INSERT INTO coverage VALUES (?,?,?,?,?,?)',(kind,source,n,valid,lo,hi))
                print(f'  {valid:,} rows' + (f', dates {lo} to {hi}' if lo else ''),flush=True)
            join=' FROM touched t JOIN records r ON t.kind=r.kind AND t.uid=r.uid'
            c.execute('DELETE FROM search_text WHERE rowid IN (SELECT r.id'+join+')')
            reader=c.execute('SELECT r.id,r.title,r.description,r.recipient,r.agency'+join);batch=[]
            for i,t,d,r,a in reader:
                batch.append((i,t,d,r,a,' '.join(sorted(set(identifiers(t+' '+d))))))
                if len(batch)>=2000:c.executemany('INSERT INTO search_text(rowid,title,description,recipient,agency,identifiers) VALUES (?,?,?,?,?,?)',batch);batch=[]
            if batch:c.executemany('INSERT INTO search_text(rowid,title,description,recipient,agency,identifiers) VALUES (?,?,?,?,?,?)',batch)
            if before!=fingerprint(root):raise RuntimeError('Inputs changed during indexing. Re-run after updates finish.')
            c.execute("UPDATE meta SET value=? WHERE key='manifest'",(json.dumps(before),));c.commit();print('Search index updated.',flush=True)
        except BaseException:c.rollback();raise
        finally:c.close()
    finally:lock.unlink(missing_ok=True)

def source_version(db=DB):
    """Fingerprint of the SAM / USAspending files in the index only (not our bids). It changes only when
    award / notice files are added, so find_awards searches old bids again only when there is new award data."""
    try:_,m=coverage(db)
    except Exception:return ''
    import hashlib
    return hashlib.sha1(json.dumps(sorted((k,v) for k,v in m.items() if not _is_bidfile(k))).encode()).hexdigest()[:16]

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--full',action='store_true');args=parser.parse_args();build(full=args.full)
