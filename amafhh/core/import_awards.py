"""Read company-specific public USAspending CSV exports, never write inputs."""
import pandas as pd
import re
from company_config import DATA, own_recipient, normalized

def folder(): return DATA/'input'/'awards'
def files():
    paths=sorted(p for p in folder().rglob('*') if p.suffix.lower() in ('.csv','.xlsx')) if folder().exists() else []
    local=DATA/'research'/'local_company_awards.csv'
    return paths+([local] if local.exists() else [])
def text(v): return '' if pd.isna(v) else str(v).strip()
def key(v): return normalized(text(v))
def number(v):
    x=pd.to_numeric(text(v).replace('$','').replace(',',''),errors='coerce')
    return float(x) if pd.notna(x) else None

def read():
    rows=[]; reports=[]
    for p in files():
        try:
            df=pd.read_excel(p,dtype=str,keep_default_na=False) if p.suffix.lower()=='.xlsx' else pd.read_csv(p,dtype=str,keep_default_na=False,encoding='utf-8-sig')
            df.columns=[re.sub(r'[^a-z0-9]+','_',x.lower()).strip('_') for x in df.columns]
            def get(r,*names): return next((text(r.get(n)) for n in names if text(r.get(n))), '')
            accepted=0
            for _,r in df.iterrows():
                piid=get(r,'award_id_piid','award_id','piid','award_number','contract_award_id','contract_number'); name=get(r,'recipient_name','recipient_name_raw','awardee','recipient','awardee_name','vendor_name'); uei=get(r,'recipient_uei','uei','unique_entity_id')
                if not piid or not own_recipient(name,uei): continue
                uid=get(r,'contract_award_unique_key','generated_internal_id','generated_unique_award_id','public_id'); agency=get(r,'awarding_agency_name','awarding_agency','agency'); sub=get(r,'awarding_sub_agency_name','awarding_sub_agency','sub_agency')
                signed=get(r,'award_date','date_signed','initial_date_signed','period_of_performance_start_date','award_start_date','start_date','award_signed_date'); action=get(r,'action_date'); mod=get(r,'modification_number'); sol=get(r,'solicitation_identifier','solicitation_number','solicitation_id','solicitation')
                rows.append(dict(uid=uid,piid=piid,name=name,uei=uei,agency=agency,sub=sub,sol=sol,signed=signed,action=action,mod=mod,description=get(r,'prime_award_base_transaction_description','award_description','description','transaction_description'),exercised=number(get(r,'current_total_value_of_award','base_and_exercised_options_value','exercised_value')),obligation=number(get(r,'total_dollars_obligated','total_obligation','award_amount','obligations')),ceiling=number(get(r,'potential_total_value_of_award','base_and_all_options_value')),offers=number(get(r,'number_of_offers_received','offers_received')),notice_amount=number(get(r,'notice_award_amount')),link=get(r,'usaspending_permalink','award_link','evidence'),source=get(r,'evidence_source') or 'USAspending downloaded file: '+p.name))
                accepted+=1
            reports.append({'File':p.name,'Rows':len(df),'Identity-matched rows':accepted,'Status':'Loaded' if accepted else 'No identity-matched rows; verify headers and recipient'})
        except Exception as e: reports.append({'File':p.name,'Status':f'Import failed: {e}'})
    # Deduplicate transaction rows using award key, or agency + PIID if key absent. Never sum cumulative amounts.
    grouped={}
    # Reconcile summary exports without a generated award key to an unambiguous archive PIID.
    for r in rows:
        if r['uid']: grouped.setdefault(r['uid'],[]).append(r)
    for r in rows:
        if r['uid']: continue
        candidates=[u for u,rs in grouped.items() if key(rs[0]['piid'])==key(r['piid']) and (not r['agency'] or not rs[0]['agency'] or key(r['agency'])==key(rs[0]['agency']))]
        uid=candidates[0] if len(candidates)==1 else key(r['agency'] or r['sub'])+'|'+key(r['piid'])
        grouped.setdefault(uid,[]).append(r)
    out=[]
    for uid,rs in grouped.items():
        rs.sort(key=lambda r:r['action'] or r['signed']); r=rs[-1].copy(); r['uid']=uid
        base=[x for x in rs if x['mod'] in ('0','0000','000000') and x['action']]
        if base: r['signed']=base[0]['action']
        for f in ['name','uei','agency','sub','sol','signed','description','link','offers','exercised','obligation','ceiling','notice_amount']:
            if r[f] is None or r[f]=='': r[f]=next((x[f] for x in reversed(rs) if x[f] is not None and x[f]!=''),r[f])
        if len({key(x['sol']) for x in rs if x['sol']})>1: r['sol']=''; r['conflict']=True
        r['amount_source']=next((x['source'] for x in reversed(rs) if x['exercised'] is not None and x['exercised']==r['exercised']), '')
        r['source']='; '.join(sorted({x['source'] for x in rs}))
        out.append(r)
    return out,reports

def matches(r,b,n=None):
    sol=key(r['sol']); piid=key(r['piid'])
    if r.get('conflict'): return b.iloc[:0]
    exact=b['sol_key'].fillna('').map(key).eq(sol) if sol else pd.Series(False,index=b.index)
    known=b['award_piid'].fillna('').map(lambda x:piid in {key(y) for y in str(x).split(';')}) if piid else pd.Series(False,index=b.index)
    if not sol and n is not None and piid:
        ns=n[n['is_award'] & n['award_number'].fillna('').map(key).eq(piid) & ~n['title'].fillna('').str.contains('CANCELLATION OF AWARD',case=False)]
        known=known | b['sol_key'].isin(ns['sol_key'])
    hit=b[exact if sol else known]
    signed=pd.to_datetime(r['signed'],errors='coerce')
    if pd.notna(signed) and 'bid_date' in hit:
        dates=pd.to_datetime(hit['bid_date'],errors='coerce'); hit=hit[dates.isna() | dates.le(signed)]
    return hit

def overlay(b,n,decisions):
    rows,_=read(); b=b.copy(); hits={}
    for r in rows:
        for i in matches(r,b,n).index:
            if decisions.get((b.at[i,'bid_id'],r['piid']))!='Reject': hits.setdefault(i,[]).append(r)
    for i,rs in hits.items():
        if len(rs)!=1: continue
        r=rs[0]
        if b.at[i,'status']=='Cancelled': continue
        old=b.at[i,'status']; known={key(x) for x in str(b.at[i,'award_piid']).split(';')}
        if old=='Won' and known-{ '', 'NAN','NONE'} and key(r['piid']) not in known: continue
        if old!='Won': b.at[i,'award_total']=float('nan'); b.at[i,'amount_source']=''
        b.at[i,'status']='Won'; b.at[i,'winners']=r['name']; b.at[i,'winner_count']=1; b.at[i,'award_piid']=r['piid']; b.at[i,'award_source']=r['source']; b.at[i,'award_link']=r['link']
        dt=pd.to_datetime(r['signed'],errors='coerce')
        if pd.notna(dt): b.at[i,'award_date']=dt
        for col,field in [('live_obligation','obligation'),('live_exercised','exercised'),('live_ceiling','ceiling')]:
            if r[field] is not None: b.at[i,col]=r[field]
        if (pd.isna(b.at[i,'award_total']) or b.at[i,'award_total']==0) and r['exercised'] is not None and r['exercised']>0:
            b.at[i,'award_total']=r['exercised']; b.at[i,'amount_source']=r['amount_source']+' — current exercised value'
        if r['offers'] is not None and r['offers']>0 and r['offers'].is_integer(): b.at[i,'usa_offers']=r['offers']
    return b

def register(b,n=None):
    rows,_=read(); out=[]
    for r in rows:
        linked=matches(r,b,n); dt=pd.to_datetime(r['signed'],errors='coerce'); fy=dt.year+(dt.month>=10) if pd.notna(dt) else None
        confirmed=linked[linked.status.eq('Won') & linked.award_piid.fillna('').map(lambda x:key(r['piid']) in {key(y) for y in str(x).split(';')})]
        status='Matched submitted bid' if len(confirmed) else 'Potential link — review required' if len(linked) else 'FY2025 or earlier — outside submitted dataset' if fy and fy<2026 else 'No verified submitted-bid link'
        suggested=potential_links(r,b) if linked.empty else b.iloc[:0]
        out.append({'Review candidates (not verified)':'; '.join(f"{x.bid_id} / {x.sol_key} / {x.agent}" for x in suggested.itertuples()),'Public ID':r['uid'],'PIID':r['piid'],'Recipient':r['name'],'Agency':r['agency'],'Sub agency':r['sub'],'Description':r['description'],'Award/start date':r['signed'],'Fiscal year':fy,'Solicitation':r['sol'] or ('; '.join(sorted(set(linked.sol_key.astype(str)))) if len(linked) else ''),'Obligations':r['obligation'],'Exercised value':r['exercised'],'SAM notice award amount':r['notice_amount'],'Financial source':r['amount_source'],'Offers':r['offers'],'Won bid IDs sharing PIID':'; '.join(confirmed.bid_id.astype(str)),'Agents':'; '.join(sorted(set(confirmed.agent.dropna().astype(str)))) if len(confirmed) and 'agent' in confirmed else 'Not verified', 'Candidate bid IDs':'; '.join(linked.bid_id.astype(str)), 'Reconciliation':status,'Source':r['source'],'Evidence':r['link']})
    return pd.DataFrame(out)


def downloaded_transactions():
    """Preserve the downloaded transaction grain separately from unique contracts."""
    result=[]
    for p in files():
        if p.parent == DATA/'research': continue
        try:
            d=pd.read_excel(p,dtype=str,keep_default_na=False) if p.suffix.lower()=='.xlsx' else pd.read_csv(p,dtype=str,keep_default_na=False,encoding='utf-8-sig')
            d.columns=[re.sub(r'[^a-z0-9]+','_',x.lower()).strip('_') for x in d.columns]
            if not {'contract_transaction_unique_key','award_id_piid','recipient_name'}.issubset(d.columns): continue
            for _,r in d.iterrows():
                if not own_recipient(r.get('recipient_name',''),r.get('recipient_uei','')): continue
                result.append({'Transaction ID':r['contract_transaction_unique_key'],'Contract ID':r.get('contract_award_unique_key',''),'PIID':r['award_id_piid'],'Modification':r.get('modification_number',''),'Action date':r.get('action_date',''),'Action FY':r.get('action_date_fiscal_year',''),'Solicitation':r.get('solicitation_identifier',''),'Recipient':r['recipient_name'],'Action obligation':number(r.get('federal_action_obligation')),'Current exercised value':number(r.get('current_total_value_of_award')),'Offers':number(r.get('number_of_offers_received')),'Source':p.name,'Evidence':r.get('usaspending_permalink','')})
        except Exception: continue  # read() reports import errors separately
    return pd.DataFrame(result).drop_duplicates('Transaction ID') if result else pd.DataFrame()


def potential_links(r,b):
    """Suggest review candidates only: office/FY prefix, earlier bid and shared descriptive words."""
    if r['sol'] or r.get('conflict'): return b.iloc[:0]
    piid=key(r['piid']); signed=pd.to_datetime(r['signed'],errors='coerce')
    if len(piid)<9 or pd.isna(signed) or 'item' not in b: return b.iloc[:0]
    # Six-character office + two-character fiscal year, common DoD PIID format.
    if not re.fullmatch(r'[A-Z0-9]{6}\d{2}[A-Z][A-Z0-9]+',piid): return b.iloc[:0]
    dates=pd.to_datetime(b['bid_date'],errors='coerce')
    eligible=b[b.sol_key.fillna('').map(key).str.startswith(piid[:8]) & dates.le(signed) & dates.ge(signed-pd.Timedelta(days=365))]
    words=set(re.findall(r'[A-Z0-9]{5,}',str(r['description']).upper()))-{'BRAND','SPECIFIC','COMMERCIAL','PROCUREMENT','EQUIPMENT','SYSTEM','SUPPORTING','AWARD','SUPPLIES'}
    return eligible[eligible.item.fillna('').map(lambda t:bool(words & set(re.findall(r'[A-Z0-9]{5,}',str(t).upper()))))]
