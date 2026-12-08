"""Offline safeguards. Never substitute a current cumulative value for an original award."""
import re
import numpy as np
import pandas as pd

def text(v):
    return '' if pd.isna(v) else str(v).strip()
def key(v):
    return re.sub(r'[^A-Z0-9]','',text(v).upper())
def num(v):
    return pd.to_numeric(v,errors='coerce')
def date(v):
    return pd.to_datetime(v,errors='coerce')
def load_awards(folder):
    p=folder/'usa_awards.csv'
    if not p.exists(): return {}
    a=pd.read_csv(p,dtype=str)
    return {str(k):g for k,g in a.groupby('bid_id')} if 'bid_id' in a else {}

def conflict(b,r,a):
    """Only inferred links: contradiction is grounds to withhold, not proof of no award."""
    if text(r.get('match_method'))=='Solicitation #': return ''
    reasons=[]
    ad=date(r.get('award_date'))
    for col,label in [('first_posted','first solicitation posting'),('bid_date','recorded bid date')]:
        d=date(b.get(col))
        if pd.notna(ad) and pd.notna(d) and ad.normalize()<d.normalize()-pd.Timedelta(days=1): reasons.append('Award predates '+label)
    if a is not None and not a.empty:
        sk=key(b.get('sol_no'))
        sols={key(x) for x in a.get('sol_id',[]) if key(x)}
        if sk and sols and sols!={sk}: reasons.append('Conflicting explicit solicitation identifier')
        psc=key(b.get('psc')); ps={key(x) for x in a.get('psc',[]) if key(x)}
        if len(psc)==4 and ps and psc not in ps: reasons.append('PSC mismatch')
        nsn = re.compile(r'\b(\d{4})-?(\d{2})-?(\d{3})-?(\d{4})\b')
        ours={''.join(x) for x in nsn.findall(text(b.get('item'))+' '+text(b.get('title')))}
        theirs={''.join(x) for desc in a.get('description',[]) for x in nsn.findall(text(desc))}
        if ours and theirs and ours.isdisjoint(theirs): reasons.append('Different explicit NSNs')
    return '; '.join(reasons)

def corroborated(b,r,a):
    """Conservative price-evidence screen, not proof of identical quantity or specifications."""
    if text(r.get('match_method'))=='Solicitation #': return True
    if a is None or a.empty: return False
    nsn=re.compile(r'\b(\d{4})-?(\d{2})-?(\d{3})-?(\d{4})\b')
    item=text(b.get('item'))+' '+text(b.get('title'))
    other=' '.join(text(x) for x in a.get('description',[]))
    ours={''.join(x) for x in nsn.findall(item)}; theirs={''.join(x) for x in nsn.findall(other)}
    if ours & theirs: return True
    # A matching explicit part token can corroborate a candidate. Exclude procurement IDs.
    part=re.compile(r'\b(?=[A-Z0-9-]*[0-9])(?=[A-Z0-9-]*[A-Z])[A-Z0-9-]{5,}\b')
    p1=set(part.findall(item.upper())); p2=set(part.findall(other.upper()))
    excluded={key(b.get('sol_no')),key(r.get('award_piid'))}
    if any(key(x) not in excluded for x in p1 & p2): return True
    stop=set('ITEM ITEMS PROCUREMENT AWARD CONTRACT ORDER PURCHASE REQUEST SUPPLY SUPPLIES SERVICE SERVICES PROVIDE REQUIRED REQUIREMENT DELIVERY NUMBER PART BRAND NAME EQUAL SYSTEM UNITED STATES DEPARTMENT OFFICE QUANTITY WITH FROM THIS THAT WILL SHALL'.split())
    words=lambda x:set(re.findall(r'[A-Z]{4,}',x.upper()))-stop
    common=words(item)&words(other)
    psc=key(b.get('psc')); naics=key(b.get('naics'))
    codes=(len(psc)==4 and psc in {key(x) for x in a.get('psc',[])}) or (len(naics)==6 and naics in {key(x) for x in a.get('naics',[])})
    return bool(codes and len(common)>=2)

def blocking_conflict(reason):
    return ('first solicitation posting' in reason and ('PSC mismatch' in reason or 'Different explicit NSNs' in reason)) or ('Conflicting explicit solicitation' in reason and 'Different explicit NSNs' in reason)

def match_confidence(b):
    src=b['award_source'].fillna('').astype(str)
    outcome=b.status.astype(str).isin(['Won','Lost'])
    out=pd.Series('Unresolved',index=b.index)
    out.loc[outcome]='Inferred'
    out.loc[outcome & src.str.contains('Solicitation #|SAM.gov award notice|our_awards.csv',regex=True) & ~src.str.contains('Award # from solicitation #',case=False)]='Confirmed identifier'
    out.loc[outcome & src.str.contains('Corroborated',case=False)]='Corroborated'
    out.loc[outcome & b['award_quality'].fillna('').str.contains('predates|mismatch|Conflicting explicit|Different explicit',case=False)]='Inferred / conflicting evidence'
    return out

def financial(r,a):
    """Return usable original amount and audit reason; ambiguous historical totals stay blank."""
    value=num(r.get('winning_price'))
    if a is None or a.empty: return (value,'Award amount lacks detailed transaction evidence') if pd.notna(value) and value>0 else (np.nan,'Award price unavailable')
    if 'award_key' not in a or a.award_key.fillna('').eq('').any(): return np.nan,'Missing unique award identity'
    amounts=[]
    for _,g in a.groupby('award_key'):
        v=pd.to_numeric(g['award_amount'],errors='coerce').dropna().unique()
        if len(v)!=1 or v[0]<=0: return np.nan,'Missing or conflicting award amounts'
        # An old original total larger than the current value can be a duplicate or a real reduction.
        cv=pd.to_numeric(g.get('current_value',pd.Series(index=g.index,dtype=float)),errors='coerce').dropna()
        verified='award_amount_basis' in g and g.award_amount_basis.fillna('').eq('Deduplicated original action obligation').all()
        if not verified and len(cv) and cv.max()>0 and v[0]>cv.max()+0.01:
            return np.nan,'Original exceeds current award value; verify transactions'
        amounts.append(v[0])
    return sum(amounts),''

def price_screen(b):
    b=b.copy()
    gap=pd.to_numeric(b['price_gap_pct'],errors='coerce')
    multi=pd.to_numeric(b['winner_count'],errors='coerce').gt(1)|b['winners'].fillna('').str.contains(';')
    # Price scope is not established by a matching identifier alone.
    bad=b.status.eq('Lost') & (multi|gap.le(-60)|gap.gt(100))
    quality=b.get('award_quality',pd.Series('',index=b.index)).fillna('').ne('')
    current=b.get('amount_source',pd.Series('',index=b.index)).fillna('').str.contains('current exercised',case=False)
    date_warning=b.status.eq('Lost') & pd.to_datetime(b['award_date'],errors='coerce').lt(pd.to_datetime(b['bid_date'],errors='coerce').dt.normalize()-pd.Timedelta(days=1))
    b['raw_price_gap_pct']=gap
    b['price_review']=np.where(bad,'Multiple awardees or extreme price difference; scope review required','')
    b.loc[b.status.eq('Lost') & quality,'price_review']='Award evidence or financial conflict; review required'
    b.loc[b.status.eq('Lost') & current,'price_review']='Current exercised value is not the original award price'
    b.loc[date_warning,'price_review']='Award predates recorded bid date; review required'
    bad |= b.status.eq('Lost') & (quality|current|date_warning)
    b.loc[bad,['price_gap','price_gap_pct']]=np.nan
    return b

def dedup_transactions(t):
    """Consolidate overlapping snapshots by full award identity, modification and action date.
    Conflicting amounts for the same transaction are not arbitrarily selected."""
    t=t.copy()
    t['mod']=t['mod'].fillna('').astype(str).str.strip().str.upper()
    t.loc[t['mod'].isin(['00','000','0000']),'mod']='0'
    # Missing modification IDs are not proof of an original transaction.
    keys=['award_key','mod','action_date']
    t['financial_conflict']=t.get('missing_award_key',pd.Series(False,index=t.index)).astype(bool)
    known=t['mod'].ne('') & t['action_date'].notna() & t['award_key'].ne('')
    good=t.loc[known].copy()
    if len(good):
        g=good.groupby(keys,dropna=False,sort=False)
        good['financial_conflict'] |= g['obligation'].transform('nunique').gt(1)
        if 'transaction_key' in good:
            # Normalize blank keys once; use pandas' built-in group reduction.
            tx_keys = good['transaction_key'].replace('', pd.NA)
            counts = tx_keys.groupby([good[k] for k in keys], dropna=False, sort=False).transform('nunique')
            good['financial_conflict'] |= counts.gt(1)
        # Preserve nonempty metadata and the latest available current value within a duplicate group.
        flags=good.groupby(keys,dropna=False,sort=False)['financial_conflict'].any().rename('_flag')
        good=good.replace('',pd.NA).groupby(keys,dropna=False,sort=False,as_index=False).last()
        good=good.merge(flags.reset_index(),on=keys,how='left')
        good['financial_conflict']=good.pop('_flag')
    rest=t.loc[~known].drop_duplicates(subset=[c for c in t if c not in ('source_file','financial_conflict')]).copy()
    rest['financial_conflict']=True
    return pd.concat([good,rest],ignore_index=True)

def competitor_amounts(w, evidence):
    """Per-winner award values, deduped separately from bid counts. Never allocate a shared total.
    For multiple distinct awards to the same winner on a bid, keep amount unavailable
    rather than assigning an ambiguous aggregate to a single price comparison.
    """
    w=w.copy()
    w['winner_value']=np.nan; w['financial_key']=''; w['financial_note']=''
    for i,r in w.iterrows():
        a=evidence.get(str(r.get('bid_id')))
        shared=';' in text(r.get('winners')) or (pd.notna(num(r.get('winner_count'))) and num(r.get('winner_count'))>1)
        src=text(r.get('award_source'))
        amount=num(r.get('award_total'))
        quality=text(r.get('award_quality'))
        if ('Award predates' in quality or 'PSC mismatch' in quality or 'Different explicit NSNs' in quality or 'Conflicting explicit solicitation' in quality or 'No independent product corroboration' in quality):
            w.at[i,'financial_note']='Attribution review: '+quality; continue
        if src.startswith(('USAspending:', 'Local USAspending CSV:')) and (a is None or a.empty):
            w.at[i,'financial_note']='Missing detailed award evidence'; continue
        if src.startswith(('USAspending:', 'Local USAspending CSV:')) and a is not None and not a.empty:
            g=a[a.recipient.map(key).eq(key(r.get('winner')))]
            if g.empty or 'award_key' not in g or g.award_key.nunique()!=1:
                w.at[i,'financial_note']='Missing or multiple contract identities for this winner'; continue
            v,why=financial({'winning_price':amount},g)
            if pd.notna(v) and v>0:
                # Do not resurrect an upstream blocked amount for a single award.
                if not shared and (pd.isna(amount) or amount<=0):
                    w.at[i,'financial_note']=text(r.get('award_quality')) or 'Amount withheld upstream'; continue
                w.at[i,'winner_value']=v
                w.at[i,'financial_key']=text(g.award_key.iloc[0])
            else: w.at[i,'financial_note']=why
        elif not shared and pd.notna(amount) and amount>0:
            link=text(r.get('award_link'))
            if 'usaspending.gov/award/' in link:
                w.at[i,'financial_key']=link.split('usaspending.gov/award/',1)[1].strip('/').split('?')[0]
            elif text(r.get('award_piid')) and ';' not in text(r.get('award_piid')):
                # Scoped fallback for SAM notices; not a globally unique contract key.
                w.at[i,'financial_key']='SAM|'+key(r.get('office_code'))+'|'+key(r.get('award_piid'))
            else:
                w.at[i,'financial_note']='No deduplication key; amount omitted from totals'; continue
            w.at[i,'winner_value']=amount
        else: w.at[i,'financial_note']='Shared or unavailable amount'
    w['counted_award_value']=w['winner_value']
    # Conflicting amounts for the same identity are withheld rather than arbitrarily selected.
    for _,g in w[w.financial_key.ne('')].groupby('financial_key'):
        if g.winner_value.dropna().nunique()>1 or g.winner.map(key).nunique()>1:
            w.loc[g.index,['winner_value','counted_award_value']]=np.nan
            w.loc[g.index,'financial_note']='Conflicting values or recipients for the same contract'
        else:
            w.loc[g.index[1:],'counted_award_value']=np.nan
    return w
