"""Presentation of verified company contracts, independently of bid-row attribution."""
import pandas as pd
from core import live_awards


def portfolio(bids, notices):
    p = live_awards.company_register(bids, notices).copy()
    if p.empty:
        return p
    for col in ['Exercised value','SAM notice award amount','Offers']:
        if col not in p: p[col] = float('nan')
        p[col] = pd.to_numeric(p[col], errors='coerce')
    p['Award value'] = p['Exercised value'].combine_first(p['SAM notice award amount'])
    for i, row in p.iterrows():
        ids = {x.strip() for x in str(row.get('Won bid IDs sharing PIID','')).split(';') if x.strip()}
        linked = bids[bids.bid_id.astype(str).isin(ids) & bids.status.eq('Won')]
        if not linked.empty:
            p.at[i,'Agents'] = '; '.join(sorted(set(linked.agent.dropna().astype(str))))
            for source, dest in [('item','Submitted item'),('sol_no','Submitted solicitation'),('gross_sales','Submitted price(s)'),('cost','Submitted cost(s)'),('gross_profit','Submitted profit(s)'),('margin_pct','Submitted margin(s) %'),('bid_date','Submitted date(s)'),('win_reason','Win evidence / reasons'),('note','Bid notes'),('competition','Competition'),('set_aside','Set aside')]:
                if source in linked:
                    p.at[i,dest] = '; '.join(dict.fromkeys(str(v) for v in linked[source].dropna() if str(v).strip()))
        if 'Agents' not in p or pd.isna(p.at[i,'Agents']): p.at[i,'Agents'] = 'Not verified'
    return p
