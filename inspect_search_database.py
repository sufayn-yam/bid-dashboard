"""Read-only local inventory. No row-level company or award data exported."""
import sqlite3, json, sys, time, os
from pathlib import Path
from datetime import datetime

def inspect(root, out):
    db = root/'data'/'bid_search'/'search.sqlite3'
    if not db.is_file(): raise FileNotFoundError(str(db))
    with out.open('w',encoding='utf-8') as f:
        def log(s):
            print(s,flush=True); f.write(str(s)+'\n'); f.flush()
        log('SEARCH DATABASE DIAGNOSTIC — '+datetime.now().isoformat(timespec='seconds'))
        log(f'Database bytes: {db.stat().st_size:,}; SQLite runtime: {sqlite3.sqlite_version}')
        c=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)
        try:
            c.execute('PRAGMA query_only=ON')
            c.execute('BEGIN')
            def query(label,sql,args=(),seconds=90):
                log('\n'+label); start=time.monotonic()
                c.set_progress_handler(lambda: int(time.monotonic()-start>seconds),10000)
                try:
                    cur=c.execute(sql,args)
                    for row in cur: log(json.dumps(row,ensure_ascii=False,default=str))
                except sqlite3.Error as e: log('CHECK INCOMPLETE: '+str(e))
                finally: c.set_progress_handler(None,0)
            query('Schema (table names and definitions, no data rows)',"SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type IN ('table','index','view') ORDER BY type,name")
            query('Record counts and date coverage by kind', 'SELECT kind,count(*),min(event_date),max(event_date) FROM records GROUP BY kind')
            query('Public record field coverage (nonblank counts)', "SELECT kind,count(*),sum(CASE WHEN sol_key IS NOT NULL AND sol_key<>'' THEN 1 ELSE 0 END),sum(CASE WHEN piid_key IS NOT NULL AND piid_key<>'' THEN 1 ELSE 0 END),sum(CASE WHEN amount IS NOT NULL THEN 1 ELSE 0 END),sum(CASE WHEN recipient IS NOT NULL AND recipient<>'' THEN 1 ELSE 0 END),sum(CASE WHEN description IS NOT NULL AND description<>'' THEN 1 ELSE 0 END) FROM records WHERE kind IN ('SAM','Award') GROUP BY kind")
            log('Field coverage order: kind, total, solicitation, PIID, amount, recipient, description')
            query('Public archive coverage (source paths, counts, dates)',"SELECT kind,source,rows_read,rows_indexable,min_date,max_date FROM coverage WHERE kind IN ('SAM','Award') ORDER BY kind,source")
            log('\nArchive manifest comparison (size and modification time; not content hashes)')
            try:
                old=json.loads(c.execute("SELECT value FROM meta WHERE key='manifest'").fetchone()[0]); old={k.replace('\\','/'):v for k,v in old.items() if k.replace('\\','/').lower().startswith(('data/input/sam/','data/input/usaspending/'))}
                now={p.relative_to(root).as_posix():[p.stat().st_size,p.stat().st_mtime_ns] for folder in ('sam','usaspending') for p in (root/'data'/'input'/folder).rglob('*.csv')}
                for k in sorted(old.keys()|now.keys()): log(('NEW' if k not in old else 'REMOVED' if k not in now else 'UNCHANGED' if old[k]==now[k] else 'CHANGED')+' '+k)
            except (sqlite3.Error,ValueError,TypeError,IndexError) as e: log('Manifest check unavailable: '+str(e))
            query('Lookup query plan: solicitation',"EXPLAIN QUERY PLAN SELECT id FROM records WHERE sol_key=? AND kind='Award'",('DIAGNOSTIC',))
            query('Lookup query plan: PIID',"EXPLAIN QUERY PLAN SELECT id FROM records WHERE piid_key=? AND kind='Award'",('DIAGNOSTIC',))
            query('SQLite quick integrity check (time limited, not full integrity_check)','PRAGMA quick_check(1)',180)
            log('\nDiagnostic finished. No database or dashboard changes requested. Incomplete checks are not passes.')
        finally: c.close()

if __name__=='__main__':
    root=Path(sys.argv[1]).resolve(); out=root/'Search_Database_Diagnostic.txt'
    try: inspect(root,out)
    except Exception as e:
        print('Diagnostic failed:',e,flush=True); sys.exit(1)
