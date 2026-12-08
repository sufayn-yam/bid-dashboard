import pandas as pd
from analytics import load, COLS
from bid_detail import fetch

def summarize(detail):
    def top(s):
        s=s.dropna().astype(str); s=s[s.str.strip().ne('')]
        return s.value_counts().index[0] if len(s) else 'Unknown'
    def agents(s):
        return ', '.join(sorted(set(s.dropna().astype(str)) - {''}))
    # Preserve existing loss counts; do not revise the upstream matching policy.
    rows=[]
    for (company,winner),q in detail.groupby(['Company','winner']):
        rows.append(dict(Company=company,winner=winner,Beat_us=len(q),Award_total=q['Reported award'].sum(min_count=1),Median_gap=pd.to_numeric(q.price_gap_pct,errors='coerce').median(),Agencies=q.agency.nunique(),Top_agency=top(q.agency),Top_NAICS=top(q.naics),Agents=agents(q.agent),Key=q.Key.iloc[0]))
    d=pd.DataFrame(rows,columns=['Company',*COLS,'Key'])
    d['Gap status']='Within review band';d.loc[d.Median_gap.isna(),'Gap status']='Missing';d.loc[d.Median_gap.abs()>100,'Gap status']='Extreme: review'
    return d

def refresh(root,companies):
    # All-or-nothing refresh for selected scope.
    return {c:fetch(root,c) for c in companies}
