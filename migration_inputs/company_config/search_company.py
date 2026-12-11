"""Read current processed internal bids, independent of historical index."""
import re
from . import index
from .research import stats

def matching(query,mode,start,end,root=None):
    root=root or index.ROOT
    p=root/'data'/'sam_bids.csv'; status=root/'data'/'bid_results.csv'
    if not p.exists():return []
    statuses={index.pick(r,'bid_id'):index.pick(r,'result','status') for r in index.read_rows(status)} if status.exists() else {}
    result=[]; q=query.strip().casefold(); tokens=re.findall(r'\w+',q)
    for i,r in enumerate(index.read_rows(p)):
        d=index.record('Our bid',r,'sam_bids.csv',i,statuses)
        if d['event_date'] and not start<=d['event_date']<=end:continue
        text=d['title']+' '+d['sol']
        if mode=='Solicitation / PIID': match=index.norm(d['sol'])==index.norm(q)
        elif mode=='NSN / Part number': match=index.norm(q) in set(index.identifiers(text))
        else: match=bool(tokens) and all(t in text.casefold() for t in tokens)
        if match:result.append(d)
    return result
