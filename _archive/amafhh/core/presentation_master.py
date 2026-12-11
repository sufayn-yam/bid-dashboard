"""Read-only presentation cohort and explicit evidence supplement."""
import pandas as pd
import numpy as np

CODES = ['PRICE','COMPLIANCE','ELIGIBILITY','INCUMBENT','VENDOR','UNKNOWN']
EXTRA = ['bid_id','loss_code','loss_evidence','vendor_quotes','brand','product_type','incumbent_held','reviewed_by','review_evidence']

def build(bids, supplement=None):
    b=bids.copy().reset_index(drop=True)
    def text(c):
        return b.get(c,pd.Series('',index=b.index)).fillna('').astype(str).str.strip()
    def num(c):
        return pd.to_numeric(b.get(c,pd.Series(np.nan,index=b.index)),errors='coerce')
    def dt(c):
        return pd.to_datetime(b.get(c,pd.Series(pd.NaT,index=b.index)),errors='coerce',utc=True).dt.tz_convert(None).dt.normalize()
    for c in ['bid_id','sol_no','agent','approved_by','status','agency','naics','set_aside','office','winners','award_piid','match_confidence','award_source','amount_source','award_quality','price_review','loss_reason','link','award_link','item','data_flag']:
        b[c]=text(c)
    if b.bid_id.eq('').any() or b.bid_id.duplicated().any():
        raise ValueError('Missing or duplicate technical bid IDs: rebuild AMAFHH data before attaching supplements.')
    for c in ['agent','approved_by','agency','naics','set_aside','office','winners']:
        b[c]=b[c].replace({'':'Unknown','nan':'Unknown','None':'Unknown','N/A':'Unknown'})
    for c in ['gross_sales','gross_profit','cost','award_total','offers_received','price_gap_pct']:
        b[c]=num(c)
    for c in ['bid_date','deadline','first_posted','award_date']:
        b[c]=dt(c)
    for c in EXTRA[1:]: b[c]=''
    if supplement is not None and len(supplement):
        s=supplement.copy().fillna(''); s['bid_id']=s.bid_id.astype(str).str.strip()
        if s.bid_id.duplicated().any(): raise ValueError('Supplement contains duplicate bid IDs.')
        s=s.set_index('bid_id')
        for c in EXTRA[1:]:
            if c in s: b[c]=b.bid_id.map(s[c]).fillna('').astype(str).str.strip()
    b['loss_code']=b.loss_code.str.upper().where(b.loss_code.str.upper().isin(CODES)&b.loss_evidence.ne(''),'UNKNOWN')
    b.loc[b.status.ne('Lost'),'loss_code']=''
    b['vendor_quotes']=pd.to_numeric(b.vendor_quotes,errors='coerce'); b.loc[~(b.vendor_quotes.ge(0)&b.vendor_quotes.mod(1).eq(0)),'vendor_quotes']=np.nan
    for c in ['brand','product_type']: b[c]=b[c].replace('','Unknown')
    b['incumbent_held']=b.incumbent_held.str.upper().where(b.incumbent_held.str.upper().isin(['YES','NO']),'Unknown')
    b['days_early']=(b.deadline-b.bid_date).dt.days
    b['response_days']=(b.deadline-b.first_posted).dt.days.where(b.deadline.ge(b.first_posted))
    b['days_to_award']=(b.award_date-b.bid_date).dt.days.where(b.award_date.ge(b.bid_date))
    b['margin_pct']=100*b.gross_profit.div(b.gross_sales.where(b.gross_sales.gt(0)))
    def band(x,edges,labels): return pd.cut(x,edges,labels=labels).astype(object).fillna('Unknown')
    b['value_band']=band(b.gross_sales,[0,10000,50000,250000,1000000,np.inf],['≤$10k','$10–50k','$50–250k','$250k–1m','>$1m'])
    o=b.offers_received.where(b.offers_received.mod(1).eq(0))
    b['competition_band']=band(o,[0,3,6,np.inf],['Low (1–3)','Medium (4–6)','High (7+)'])
    b['response_band']=band(b.response_days,[-1,7,14,30,np.inf],['0–7','8–14','15–30','31+'])
    b['quote_band']=band(b.vendor_quotes,[-1,0,1,3,np.inf],['0','1','2–3','4+'])
    b['decided']=b.status.isin(['Won','Lost']); b['won']=b.status.eq('Won'); b['lost']=b.status.eq('Lost')
    b['gap_eligible']=b.lost & b.price_gap_pct.notna() & b.price_review.eq('') & b.award_quality.eq('') & b.gross_sales.gt(0)&b.award_total.gt(0)
    b['near_miss']=b.gap_eligible & b.price_gap_pct.ge(0)&b.price_gap_pct.lt(5)
    # Bid-level quoted value of wins is additive; award totals may repeat across submissions.
    b['won_bid_value']=b.gross_sales.where(b.won)
    # Only uniquely attributable, non-conflicting award IDs; do not double count across bidders.
    award_ok=b.won & b.award_piid.ne('') & ~b.award_piid.str.contains(';') & ~b.winners.str.contains(';') & b.award_total.gt(0) & b.award_quality.eq('') & ~b.amount_source.str.contains('current|ceiling',case=False,regex=True)
    counts=b.loc[award_ok,'award_piid'].value_counts()
    b['known_award_value']=b.award_total.where(award_ok & b.award_piid.map(counts).eq(1))
    b['month']=b.bid_date.dt.strftime('%Y-%m').fillna('Unknown')
    return b

def summary(b):
    n=int(b.decided.sum()); w=int(b.won.sum()); l=int(b.lost.sum())
    return dict(bids=len(b),wins=w,losses=l,decided=n,win_rate=100*w/n if n else np.nan,near_misses=int(b.near_miss.sum()),bid_value=b.gross_sales.sum(min_count=1),won_value=b.won_bid_value.sum(min_count=1),price_n=int(b.gap_eligible.sum()),known_award_value=b.known_award_value.sum(min_count=1))

def grouped(b, col):
    rows=[]
    for k,g in b.groupby(col,dropna=False):
        x=summary(g); x[col]=str(k); x['main_loss']=g.loc[g.lost,'loss_code'].value_counts().index[0] if g.lost.any() else '—'; rows.append(x)
    return pd.DataFrame(rows,columns=[col,'bids','wins','losses','decided','win_rate','near_misses','bid_value','won_value','price_n','known_award_value','main_loss'])

def eligible(b):
    g=grouped(b,'agent'); return g[(g.decided>=20)&g.agent.ne('Unknown')]
