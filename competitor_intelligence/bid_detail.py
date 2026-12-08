"""Read dashboard-classified losses in isolated processes; no API research."""
from pathlib import Path
import subprocess, sys, tempfile
import pandas as pd
from analytics import name_key

FIELDS=['bid_id','sol_no','item','agent','bid_date','agency','naics','gross_sales','award_total','price_gap_pct','award_piid','award_date','award_source','award_link','winner_count','winners']

def expand(b):
    required={'status','winners','bid_id','gross_sales','award_total'}
    if not required.issubset(b): raise ValueError('Missing dashboard fields: '+str(required-set(b)))
    d=b.loc[b.status.eq('Lost')].reindex(columns=FIELDS).copy()
    d['winner']=d.winners.fillna('').str.split('; ')
    d=d.explode('winner'); d['Key']=d.winner.map(name_key);d=d[d.Key.ne('')].copy()
    d['Shared award amount']=d.winners.fillna('').str.contains(';') | pd.to_numeric(d.winner_count,errors='coerce').gt(1)
    d['Our quote']=pd.to_numeric(d.gross_sales,errors='coerce').where(lambda s:s.gt(0))
    d['Reported award']=pd.to_numeric(d.award_total,errors='coerce').where(lambda s:s.gt(0))
    # Do not attribute a solicitation total to each winner in multi-award cases.
    d['Winner value']=d['Reported award'].where(~d['Shared award amount'])
    d['Gap %']=(d['Our quote']/d['Winner value']-1)*100
    return d

def fetch(root,company):
    root=Path(root).resolve(); app=root if company=='YAM TECH' else root/'amafhh'
    worker=Path(__file__).with_name('detail_worker.py').resolve()
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/'losses.csv'
        p=subprocess.run([sys.executable,str(worker),str(app),str(out)],cwd=app,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
        if p.returncode or not out.exists(): raise RuntimeError((p.stderr or p.stdout or 'Loader failed')[-1800:])
        d=pd.read_csv(out,dtype={'bid_id':str,'sol_no':str,'Key':str,'naics':str});d['Company']=company
        return d
