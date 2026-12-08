"""Read-only paginated searches over existing v0.2+ index; no schema changes."""
import re,csv,io
from contextlib import closing
from . import index
KINDS=('SAM','Award','Our bid')
SORTS={'Relevance':None,'Newest':'r.event_date DESC','Oldest':'r.event_date ASC','Highest value':'r.amount DESC NULLS LAST','Lowest value':'r.amount ASC NULLS LAST'}
def scope(q,mode,start,end,kind,agency='',recipient='',status='',text='',minimum=None,maximum=None):
    if kind not in KINDS or not q.strip() or len(q)>250: raise ValueError('Invalid search')
    tokens=re.findall(r'\w+',q); k=index.norm(q)
    if not tokens: raise ValueError('Enter a searchable word or identifier')
    if mode=='Solicitation / PIID':
        base=' FROM records r WHERE (sol_key=? OR piid_key=?)'; p=[k,k]; rank='r.event_date DESC'
    else:
        expr='identifiers : "'+k+'"' if mode=='NSN / Part number' else ' AND '.join('"'+t+'"' for t in tokens)
        base=' FROM search_text JOIN records r ON r.id=search_text.rowid WHERE search_text MATCH ?'; p=[expr]; rank='bm25(search_text), r.event_date DESC'
    base+=" AND r.kind=? AND (r.event_date BETWEEN ? AND ? OR r.event_date='')";p.extend([kind,start,end])
    for col,val in [('agency',agency),('recipient',recipient),('status',status)]:
        if val: base+=f' AND r.{col}=?';p.append(val)
    if text:
        base+=" AND (instr(lower(coalesce(r.title,'')),lower(?))>0 OR instr(lower(coalesce(r.description,'')),lower(?))>0 OR instr(lower(coalesce(r.sol,'')),lower(?))>0 OR instr(lower(coalesce(r.piid,'')),lower(?))>0 OR instr(lower(coalesce(r.recipient,'')),lower(?))>0 OR instr(lower(coalesce(r.agent,'')),lower(?))>0)";p.extend([text]*6)
    for op,val in [('>=',minimum),('<=',maximum)]:
        if val is not None:base+=' AND r.amount '+op+' ?';p.append(val)
    return base,p,rank

def summary(q,mode,start,end,kind,filters=None,db=index.DB):
    base,p,_=scope(q,mode,start,end,kind,**(filters or {}))
    with closing(index.connect(db)) as c:
        s=dict(c.execute("SELECT count(*) AS count, count(DISTINCT nullif(r.sol_key,'')) AS solicitations, count(DISTINCT nullif(r.recipient,'')) AS recipients, count(r.offers) AS offers_known, avg(r.offers) AS avg_offers, count(r.amount) AS amounts_known, sum(r.amount) AS amount_sum, avg(r.amount) AS avg_amount"+base,p).fetchone())
        for key,col in [('top_recipients','recipient'),('statuses','status'),('agencies','agency'),('years','event_date')]:
            expr="substr(r.event_date,1,4)" if key=='years' else f"coalesce(nullif(r.{col},''),'Unknown')"
            s[key]=[dict(x) for x in c.execute(f'SELECT {expr} AS label,count(*) AS n'+base+' GROUP BY 1 ORDER BY n DESC,label LIMIT '+('100' if key=='statuses' else '20'),p)]
        return s

def page(q,mode,start,end,kind,filters=None,sort='Relevance',size=50,offset=0,db=index.DB):
    base,p,rank=scope(q,mode,start,end,kind,**(filters or {})); order=SORTS[sort] or rank
    with closing(index.connect(db)) as c:
        return [dict(x) for x in c.execute('SELECT r.*'+base+' ORDER BY '+order+',r.id LIMIT ? OFFSET ?',p+[min(max(1,int(size)),200),max(0,int(offset))])]

def export(q,mode,start,end,kind,filters=None,sort='Relevance',db=index.DB):
    base,p,rank=scope(q,mode,start,end,kind,**(filters or {}));order=SORTS[sort] or rank
    out=io.StringIO()
    with closing(index.connect(db)) as c:
        cur=c.execute('SELECT r.*'+base+' ORDER BY '+order+',r.id',p);w=csv.writer(out);w.writerow([x[0] for x in cur.description])
        for row in cur: w.writerow([("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for v in row])
    return out.getvalue().encode('utf-8-sig')
