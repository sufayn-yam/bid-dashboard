from pathlib import Path
import re
import pandas as pd

FILES={'YAM TECH':'yam_competitors.csv','AMAFHH':'amafhh_competitors.csv'}
COLS=['winner','Beat_us','Award_total','Median_gap','Agencies','Top_agency','Top_NAICS','Agents']
def name_key(x):
    return re.sub(r'[^A-Z0-9]', '', str(x).upper())
def load(folder, companies):
    frames=[]
    for company in companies:
        d=pd.read_csv(Path(folder)/FILES[company],dtype={'Top_NAICS':str})
        missing=set(COLS)-set(d.columns)
        if missing: raise ValueError(f'{FILES[company]} missing columns: {sorted(missing)}')
        d=d[COLS].copy(); d['Company']=company
        for c in ['Beat_us','Award_total','Median_gap','Agencies']:
            d[c]=pd.to_numeric(d[c],errors='coerce')
        if d.winner.isna().any() or d.Beat_us.isna().any() or (d.Beat_us<1).any() or (d.Beat_us%1!=0).any():
            raise ValueError(f'Invalid name or loss count in {FILES[company]}')
        d['Key']=d.winner.map(name_key)
        if d.Key.eq('').any(): raise ValueError('Empty normalized name')
        if d.winner.duplicated().any(): raise ValueError('Duplicate winner rows: review export before analysis')
        d['Top_agency']=d.Top_agency.fillna('Unknown'); d['Top_NAICS']=d.Top_NAICS.fillna('Unknown'); d['Agents']=d.Agents.fillna('')
        frames.append(d)
    d=pd.concat(frames,ignore_index=True)
    d['Gap status']='Within review band'
    d.loc[d.Median_gap.isna(),'Gap status']='Missing'
    d.loc[d.Median_gap.abs()>100,'Gap status']='Extreme: review'
    return d

def rollup(d):
    g=d.groupby('Key',sort=False).agg(Competitor=('winner','first'),Losses=('Beat_us','sum'),Reported_value=('Award_total',lambda s:s.sum(min_count=1)),Companies=('Company','nunique'),Name_variants=('winner','nunique')).reset_index()
    return g.sort_values(['Losses','Competitor'],ascending=[False,True]).reset_index(drop=True)

def overlap(d):
    a=set(d.loc[d.Company=='YAM TECH','Key']); b=set(d.loc[d.Company=='AMAFHH','Key'])
    return len(a-b),len(a&b),len(b-a)

def agent_exposure(d):
    a=d.assign(Agent=d.Agents.str.split(',')).explode('Agent');a['Agent']=a.Agent.str.strip(); a=a[a.Agent.ne('')]
    return a.groupby(['Company','Agent']).Key.nunique().rename('Competitors').reset_index().sort_values('Competitors',ascending=False)
