"""Persistent, bounded public retrieval. No calls from browsing or pricing."""
import json, sqlite3, hashlib, time
from contextlib import closing
from . import usaspending_api as usa
from .index import ROOT
DB=ROOT/'data'/'bid_search'/'usa_research.sqlite3'
LIMIT=100
MAX_BATCH=100

def key(sig):
    return hashlib.sha256(json.dumps([str(x) for x in sig]).encode()).hexdigest()

def connect(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(path,timeout=30)
    c.executescript('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, total INTEGER, next_page INTEGER NOT NULL DEFAULT 1, stopped TEXT); CREATE TABLE IF NOT EXISTS awards (job TEXT, uid TEXT, page INTEGER, body TEXT, PRIMARY KEY(job,uid));')
    return c

def state(sig,path=DB):
    with closing(connect(path)) as c:
        k=key(sig); row=c.execute('SELECT total,next_page,stopped FROM jobs WHERE id=?',(k,)).fetchone()
        n=c.execute('SELECT count(*) FROM awards WHERE job=?',(k,)).fetchone()[0]
    return dict(total=row[0] if row else None,next_page=row[1] if row else 1,stopped=row[2] if row else None,retrieved=n)

def count(sig,path=DB,lookup=usa.lookup):
    payload,_=lookup(*sig,confirmed=True,count_only=True)
    n=payload['results'].get('contracts')
    if type(n) is not int or n<0:raise ValueError('Contract count unavailable from API.')
    with closing(connect(path)) as c,c:
        c.execute('INSERT INTO jobs(id,total) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET total=excluded.total',(key(sig),n))
    return n

def rows(sig,path=DB):
    with closing(connect(path)) as c:
        return [json.loads(r[0]) for r in c.execute('SELECT body FROM awards WHERE job=? ORDER BY page,uid',(key(sig),))]

def retrieve(sig,path=DB,lookup=usa.lookup,progress=lambda s:None,delay=1.0):
    k=key(sig)
    for _ in range(MAX_BATCH):
        s=state(sig,path); page=s['next_page']
        if s['total'] is None:raise ValueError('Check total matches first.')
        if s['stopped'] or s['retrieved']>=s['total']:break
        if page>usa.MAX_PAGES:
            with closing(connect(path)) as c,c:c.execute('UPDATE jobs SET stopped=? WHERE id=?',('API paging boundary; refine the search or use official bulk download.',k))
            break
        payload,_=lookup(*sig,page=page,confirmed=True,limit=LIMIT)
        data=usa.display_rows(payload)
        with closing(connect(path)) as c,c:
            for r in data:
                uid=r.get('generated_internal_id')
                if uid:c.execute('INSERT OR IGNORE INTO awards VALUES (?,?,?,?)',(k,str(uid),page,json.dumps(r)))
            n=c.execute('SELECT count(*) FROM awards WHERE job=?',(k,)).fetchone()[0]
            reason=None
            if n<s['total'] and (not payload['page_metadata'].get('hasNext') or n==s['retrieved']):reason='API ended or repeated records before reaching reported count; coverage incomplete. Refine the search.'
            c.execute('UPDATE jobs SET next_page=?,stopped=? WHERE id=?',(page+1,reason,k))
        progress(state(sig,path))
        if delay:time.sleep(delay)
    return state(sig,path)
