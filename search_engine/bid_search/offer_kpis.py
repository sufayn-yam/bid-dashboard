"""Persistent offer evidence and bounded, explicitly requested enrichment."""
import sqlite3,json,time
from contextlib import closing
from . import usaspending_api as usa
from .research import offers, competition
from .index import ROOT
DB=ROOT/'data'/'bid_search'/'offer_evidence.sqlite3'
def saved(path=DB):
    if not path.exists():return {}
    with closing(sqlite3.connect(path)) as c:
        return dict(c.execute('SELECT uid,n FROM evidence'))
def store(uid,n,path=DB):
    path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path)) as c,c:
        c.execute('CREATE TABLE IF NOT EXISTS evidence(uid TEXT PRIMARY KEY,n INTEGER,checked REAL)')
        c.execute('INSERT OR REPLACE INTO evidence VALUES (?,?,?)',(uid,offers(n),time.time()))
def enrich_batch(ids,lookup=usa.award_offers,path=DB,limit=10,delay=1):
    existing=saved(path); done=0
    for uid in dict.fromkeys(ids):
        if not uid or not str(uid).startswith('CONT_') or uid in existing:continue
        if done>=limit:break
        n,_=lookup(uid,confirmed=True);store(uid,n,path);done+=1
        if delay:time.sleep(delay)
    return done
def metrics(rows):
    out=competition(rows); vals=[n for r in rows if (n:=offers(r.get('Offers received'))) is not None]
    out.update(missing=out['total']-out['known'],coverage=100*out['known']/out['total'] if out['total'] else 0,single=sum(n==1 for n in vals),minimum=min(vals,default=None),maximum=max(vals,default=None))
    out['distribution']=[{'Offers':label,'Records':sum(lo<=n<=hi for n in vals)} for label,lo,hi in [('0',0,0),('1',1,1),('2–5',2,5),('6–10',6,10),('11–20',11,20),('21+',21,float('inf'))]]
    return out
