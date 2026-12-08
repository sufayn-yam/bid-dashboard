"""Historical totals only: no quantity is stored in the current index."""
import math, statistics

def positive(value):
    try:
        n=float(value)
        return n if math.isfinite(n) and n>0 else None
    except (TypeError,ValueError): return None

def remote_stats(rows):
    unique={}
    for row in rows:
        key=row.get('generated_internal_id')
        if key: unique.setdefault(str(key),row)
    values=[v for r in unique.values() if (v:=positive(r.get('Award Amount'))) is not None]
    return dict(count=len(values),average=statistics.mean(values) if values else None,median=statistics.median(values) if values else None,minimum=min(values,default=None),maximum=max(values,default=None))

def local_stats(q,mode,start,end,kind,filters=None,db=None):
    from . import explore,index
    from contextlib import closing
    base,p,_=explore.scope(q,mode,start,end,kind,**(filters or {}))
    with closing(index.connect(db or index.DB)) as c:
        return dict(c.execute('SELECT count(*) AS count, avg(r.amount) AS average, min(r.amount) AS minimum, max(r.amount) AS maximum'+base+' AND r.amount>0',p).fetchone())
