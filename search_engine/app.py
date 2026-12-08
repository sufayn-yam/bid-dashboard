"""Standalone procurement research application; shares only parent project data and environment."""
import json
from datetime import date,timedelta
import pandas as pd
import streamlit as st
from bid_search import index, sam_api, usaspending_api as usa
from bid_search import history
from bid_search import explore, theme
import plotly.express as px
import math
from pathlib import Path
from bid_search import research, offer_kpis
st.set_page_config(page_title='Procurement Intelligence',page_icon=':material/insights:',layout='wide',initial_sidebar_state='expanded')
st.markdown(theme.CSS,unsafe_allow_html=True)
st.markdown("""<style>
.block-container{max-width:1600px;padding-top:2rem;padding-bottom:3rem}
[data-testid="stSidebar"]{background:#10263d;min-width:250px} [data-testid="stSidebar"] *{color:#e7eef7!important}
[data-testid="stSidebarNav"] a{border-radius:6px;margin:4px 0;padding:10px 12px}
[data-testid="stSidebarNav"] a[aria-current="page"]{background:#254863!important}
.hero{background:#10263d;border-radius:8px;padding:24px 30px;border-left:5px solid #30b5aa}
.kpi{background:#fff;border:1px solid #dae2eb;border-radius:8px;padding:19px 20px;min-height:110px;box-shadow:0 2px 6px #10263d08}
.kpi .label{font-size:.78rem;letter-spacing:.035em;text-transform:uppercase}.kpi .value{color:#10263d;font-size:clamp(1.05rem,1.7vw,1.65rem);white-space:normal!important;overflow-wrap:anywhere;word-break:normal;max-width:100%;line-height:1.25}.kpi{min-width:0;height:auto;overflow:visible}.kpi .label{white-space:normal!important;overflow-wrap:anywhere}.section{font-size:1.18rem}.rec{border-radius:6px}
[data-testid="stAppViewContainer"]{background:#f3f6fa}.stButton button,.stFormSubmitButton button{border-radius:6px;font-weight:600}.stForm{background:white}
[data-testid="stVerticalBlockBorderWrapper"]{background:white;border-radius:8px}
</style>""",unsafe_allow_html=True)
with st.sidebar:
    st.markdown('### YAM TECH / INTELLIGENCE')
    st.caption('RESEARCH WORKSPACE · V1.6.1')
    current=st.session_state.get('search_result')
    st.write('Active research: '+(current[0] if current else 'No search yet'))
    st.caption('External requests run only on your explicit click.')

def require_search():
    if 'search_result' not in st.session_state:
        st.info('Start on USAspending to establish a research session.');st.stop()
    return st.session_state['search_result']
def bars(rows,label):
    if not rows: return
    df=pd.DataFrame(rows).sort_values('n')
    fig=px.bar(df,x='n',y='label',orientation='h',text='n',labels={'n':label,'label':''},color_discrete_sequence=['#1463ff'])
    st.plotly_chart(theme.style(fig,330),width='stretch')
def offer_panel(rows, key, ids=None):
    m=offer_kpis.metrics(rows)
    theme.section('Competition intelligence','Verified reported counts only · Missing values are not zero')
    cols=st.columns(4)
    for col,label,val,sub in zip(cols,['Offer coverage','Mean offers','Median offers','Single-offer awards'],[f"{m['coverage']:.1f}%",f"{m['mean']:.1f}" if m['mean'] is not None else 'N/A',str(m['median']) if m['median'] is not None else 'N/A',f"{m['single']:,}" if m['known'] else 'N/A'],[f"{m['known']:,} / {m['total']:,} known",'Known counts only','Typical reported competition',f"{m['missing']:,} missing counts"]):theme.kpi(col,label,val,sub)
    if m['known']:
        st.plotly_chart(theme.style(px.bar(pd.DataFrame(m['distribution']),x='Offers',y='Records',text='Records',color_discrete_sequence=['#167d8d']),260),width='stretch',key=key+'_distribution')
    if ids is not None:
        checked=offer_kpis.saved(); pending=[i for i in dict.fromkeys(ids) if i and str(i).startswith('CONT_') and i not in checked]
        st.caption(f'{len(pending):,} missing award IDs eligible for detail lookup. Up to 10 per click; saved permanently. Requests stop on service errors or throttling.')
        if st.button('Retrieve missing offer counts',key=key+'_enrich',disabled=not pending):
            try:
                with st.spinner('Checking award details…'):offer_kpis.enrich_batch(pending)
                st.session_state.pop('strategy_ready',None);st.rerun()
            except ValueError as e:st.error(str(e))

def details_saved():
    return {**st.session_state.get('offer_details',{}),**offer_kpis.saved()}

def usa_page():
    from bid_search import batch
    q,mode,start,end,_=st.session_state.get('search_result',('', 'Keyword',usa.five_year_start(date.today()),date.today(),{}))
    theme.hero('USAspending','Historical awards | Retrieve once, explore locally')
    with st.form('usa_external'):
        uq=st.text_input('Public search term',value=q,max_chars=250,key='usa_query')
        with st.expander('Search settings'):
            um=st.selectbox('Search type',usa.MODES,key='usa_mode')
            ue=st.date_input('Through',min(end,date.today()),min_value=usa.EARLIEST,max_value=date.today(),key='usa_end')
            uf=st.date_input('From',max(usa.EARLIEST,usa.five_year_start(min(end,date.today()))),min_value=usa.EARLIEST,max_value=date.today(),key='usa_start')
        st.caption('Clicking Check matches sends one public count request. No private data or SAM key.')
        ug=st.form_submit_button('Check matches',type='primary')
    sig=(uq,um,uf,ue)
    if ug:
        try:
            with st.spinner('Checking matching contracts…'):batch.count(sig)
            if st.session_state.get('usa_signature')!=sig:
                for k in ['sam_result','public_query','remote_mode','sam_endpoint','sam_confirm','rf','rt']: st.session_state.pop(k,None)
            st.session_state['search_result']=(uq,'Solicitation / PIID' if um==usa.MODES[1] else 'Keyword',uf,ue,{})
            st.session_state['usa_signature']=sig;st.session_state.pop('strategy_ready',None)
        except ValueError as e:st.error(str(e))
    if st.session_state.get('usa_signature')!=sig:
        st.info('Check matches to start or reopen a saved search.');return
    s=batch.state(sig)
    a,b,c=st.columns(3);theme.kpi(a,'Reported matches',f"{s['total']:,}" if s['total'] is not None else 'N/A');theme.kpi(b,'Saved unique IDs',f"{s['retrieved']:,}");theme.kpi(c,'Coverage',f"{min(100,s['retrieved']/s['total']*100):.1f}%" if s['total'] else '—')
    if s['total']:st.progress(min(1.,s['retrieved']/s['total']))
    complete=s['total'] is not None and s['retrieved']>=s['total']
    if s['stopped']:st.warning(s['stopped'])
    elif complete:st.success('Saved records reach the reported count. Results can change on the government server.')
    else:
        st.caption('Retrieve available matches up to the 10,000-record endpoint guard. One request at a time, paced; no fixed daily application cap. Stops on throttling or errors. Every page is saved; resume with the same button.')
        if st.button('Retrieve matching awards / resume',type='primary',disabled=s['total'] is None):
            progress=st.empty()
            try:
                with st.spinner('Retrieving public awards…'):
                    batch.retrieve(sig,progress=lambda x:progress.caption(f"Saved {x['retrieved']:,} of {x['total']:,} reported matches"))
                st.session_state.pop('strategy_ready',None)
                st.rerun()
            except ValueError as e:st.error(str(e));st.session_state.pop('strategy_ready',None)
    rows=batch.rows(sig);st.session_state.pop('usa_pages',None)
    if not rows:return
    st.caption('Browse saved results below. Filters and page navigation make no API requests.')
    rows=research.enriched(rows,details_saved())
    vals=research.stats(r.get('Award Amount') for r in rows); cols=st.columns(3);theme.kpi(cols[0],'Reported awardees',f"{len({r.get('Recipient Name') for r in rows if r.get('Recipient Name')}):,}");theme.kpi(cols[1],'Mean obligation',theme.money(vals['average']));theme.kpi(cols[2],'Median obligation',theme.money(vals['median']))
    offer_panel(rows,'usa',[r.get('generated_internal_id') for r in rows if research.offers(r.get('Offers received')) is None])
    frame=pd.DataFrame(rows)
    a,b=st.columns([2,1]); text=a.text_input('Find within results',key='usa_filter');sort=b.selectbox('Sort',['Newest','Highest value','Lowest value','Oldest'],key='usa_sort')
    if text:
        mask=frame[['Award ID','Recipient Name','Description','Awarding Agency']].fillna('').astype(str).apply(lambda col:col.str.contains(text,case=False,regex=False)).any(axis=1);frame=frame[mask]
    with st.expander('More filters'):
        agency=st.selectbox('Agency',['All']+sorted(frame['Awarding Agency'].dropna().astype(str).unique().tolist()),key='usa_agency')
        if agency!='All':frame=frame[frame['Awarding Agency']==agency]
    field='Award Amount' if 'value' in sort else 'Start Date'
    if field=='Award Amount':frame[field]=pd.to_numeric(frame[field],errors='coerce')
    frame=frame.sort_values(field,ascending=sort in ('Lowest value','Oldest'),na_position='last',kind='stable')
    n=len(frame);pages=max(1,math.ceil(n/50));pk='usa_browse_page'; signature=(sig,text,sort,agency,n)
    # Widget state can disappear when navigating to another Streamlit page.
    if pk not in st.session_state or st.session_state.get('usa_browse_signature')!=signature:
        st.session_state[pk]=1
        st.session_state['usa_browse_signature']=signature
    else:
        st.session_state[pk]=max(1,min(pages,st.session_state[pk]))
    def move(delta):st.session_state[pk]=max(1,min(pages,st.session_state.get(pk,1)+delta))
    x,y,z=st.columns([1,2,1]);x.button('← Previous',key='usa_prev',on_click=move,args=(-1,),disabled=st.session_state[pk]<=1);pg=y.number_input(f'Page of {pages:,}',min_value=1,max_value=pages,step=1,key=pk);z.button('Next →',key='usa_next',on_click=move,args=(1,),disabled=pg>=pages)
    st.caption(f'Showing {(pg-1)*50+1 if n else 0:,}–{min(pg*50,n):,} of {n:,} filtered saved records')
    visible=research.enriched(frame.iloc[(pg-1)*50:pg*50].to_dict('records'),details_saved())
    if visible:
        df=pd.DataFrame(visible);df['Offers received']=df['Offers received'].map(lambda v:str(int(v)) if pd.notna(v) else 'N/A')
        st.dataframe(df.drop(columns=['generated_internal_id']),hide_index=True,width='stretch',column_config={'Source link':st.column_config.LinkColumn('Source',display_text='Open'),'Award Amount':st.column_config.NumberColumn('Award amount',format='dollar')})
        st.download_button('Export current page',df.to_csv(index=False),file_name='usa_page.csv')
        with st.expander('Verify missing offer counts'):
            opts={r['generated_internal_id']:str(r.get('Award ID'))+' · '+str(r.get('Recipient Name')) for r in visible if r.get('generated_internal_id')}
            selected=st.selectbox('Award',list(opts),format_func=opts.get,key='usa_offer_select')
            if st.button('Retrieve selected offer count',disabled=not opts):
                try:
                    value,_=usa.award_offers(selected,confirmed=True);offer_kpis.store(selected,value);st.session_state.setdefault('offer_details',{})[selected]=value;st.session_state.pop('strategy_ready',None);st.rerun()
                except ValueError as e:st.error(str(e))
    st.caption('Pricing Strategy uses all saved records for this research, not the current page or display filters. Offer counts are not included in the search endpoint; missing counts remain N/A.')

def sam_display_date(value):
    if not value: return 'N/A'
    try: return date.fromisoformat(str(value)[:10]).strftime('%b %d, %Y')
    except ValueError: return str(value)

def sam_table(records):
    frame=pd.DataFrame(records)
    if frame.empty: return
    primary=['PIID','Recipient','Date signed','Exercised award value','Offers received','PSC','Description']
    config={k:st.column_config.NumberColumn(k,format='$%.2f') for k in ['Exercised award value','Total obligated','Action exercised value','Action obligation','Potential total value']}
    config['Recipient']=st.column_config.TextColumn('Winning contractor',width='large')
    config['Description']=st.column_config.TextColumn('Contract description',width='large')
    display=frame.copy()
    display['Date signed']=display['Date signed'].map(sam_display_date)
    st.dataframe(display[primary],hide_index=True,width='stretch',column_config={k:v for k,v in config.items() if k in primary})
    with st.expander('Full contract and financial details'):
        st.dataframe(display,hide_index=True,width='stretch',column_config=config)
        if len(records)==1:
            st.markdown('**Contract description**')
            st.text(str(records[0].get('Description') or 'N/A'))

def sam_page():
    q,mode,start,end,_=st.session_state.get('search_result',('','Award PIID',date.today()-timedelta(days=364),date.today(),{}))
    theme.hero('SAM.gov verification','Solicitation and award evidence | Authorized requests only')
    if True:
        st.header('03 · Verify with SAM.gov (optional)')
        enabled,key,cap=sam_api.settings(); st.caption(f'Local request attempts today (UTC): {sam_api.usage()} / {cap}. Shared account usage outside this app is not tracked.')
        if not enabled or not key: st.info('SAM.gov access disabled. You can continue to recommendations below. Configure C:/bid-dashboard/sam_search.local.env only after authorization.')
        else:
            with st.form('external_search'):
                endpoint=st.selectbox('Endpoint',['Contract awards','Opportunities'],key='sam_endpoint')
                public_q=st.text_input('Public query to send (no private company data)',value=q or '70Z08526P30025B00',max_chars=250,key='public_query')
                remote_mode=st.selectbox('API query type',['Keyword','Solicitation / PIID','Award PIID','NSN / Part number'],index=['Keyword','Solicitation / PIID','Award PIID','NSN / Part number'].index(mode),key='remote_mode')
                st.caption('Award lookup supports solicitation number, award PIID or free text. Opportunity lookup uses title or solicitation number, not award PIID.')
                aa,bb=st.columns(2); rf=aa.date_input('From (award signed / notice posted)',date.today()-timedelta(days=1826),key='rf15'); rt=bb.date_input('To (award signed / notice posted)',date.today(),key='rt15')
                st.caption('For Opportunities choose at most 365 inclusive days. Awards default to original awards only; keyword searches default to products.')
                aa,bb=st.columns(2); psc=aa.text_input('Award PSC (optional)',max_chars=4); naics=bb.text_input('Award NAICS (optional)',max_chars=6)
                confirmed=st.checkbox('I authorize one read-only SAM request for this public query; cached results may avoid a request.',key='sam_confirm')
                go=st.form_submit_button('Check SAM.gov')
            if go:
                st.session_state.pop('sam_result',None)
                try:
                    params=sam_api.make_params(endpoint,public_q,remote_mode,rf,rt,psc,naics)
                    payload,cached=sam_api.lookup(endpoint,params,confirmed=confirmed)
                    st.session_state['sam_result']=(payload,cached,endpoint,public_q);st.session_state['sam_mode15']=remote_mode;st.session_state['sam_params15']=params;st.session_state.pop('strategy_ready',None)
                except ValueError as e: st.error(str(e))
            if 'sam_result' in st.session_state:
                payload,cached,endpoint,term=st.session_state['sam_result']
                records=research.sam_rows(payload) if endpoint=='Contract awards' else []
                notices=(payload.get('opportunitiesData') or []) if endpoint=='Opportunities' and isinstance(payload,dict) else []
                total=payload.get('totalRecords') if isinstance(payload,dict) else None
                if total is None or not isinstance(payload,dict) or not isinstance(payload.get('awardSummary' if endpoint=='Contract awards' else 'opportunitiesData'),list):
                    st.warning('Response structure not recognized; inspect diagnostics.')
                else:
                    st.success('SAM.gov response received successfully · '+('Cached' if cached else 'Live')+' · '+term)
                c=st.columns(3);theme.kpi(c[0],'Reported matches',str(total) if total is not None else 'N/A');theme.kpi(c[1],'Rows retrieved',str(len(records) if endpoint=='Contract awards' else len(notices)));theme.kpi(c[2],'Source','Cache' if cached else 'Live')
                if records:
                    if len(records)==1:
                        r=records[0]
                        st.markdown('**Winning contractor**')
                        st.subheader(str(r['Recipient'] or 'N/A'))
                        c=st.columns(3)
                        value=r['Exercised award value'] if r['Exercised award value'] is not None else r['Action exercised value']
                        theme.kpi(c[0],'Exercised award value' if r['Exercised award value'] is not None else 'Action exercised value',f'${value:,.2f}' if value is not None else 'N/A')
                        theme.kpi(c[1],'Offers received',str(r['Offers received']) if r['Offers received'] is not None else 'N/A')
                        theme.kpi(c[2],'Date signed',sam_display_date(r['Date signed']))
                    verified=research.sam_verified(records,term,st.session_state.get('sam_mode15','Keyword'))
                    st.caption(f'{len(verified)} / {len(records)} rows verified against query and original-award identity. Only these enter analytics.')
                    if not verified: st.warning('No verified original award matches on this page. Do not use these results for pricing.')
                    if verified: offer_panel(verified,'sam')
                    st.caption('Coverage across retrieved rows: '+', '.join(f'{f}: {sum(r.get(f) is not None for r in records)}/{len(records)}' for f in ['Date signed','Offers received','Exercised award value','Description']))
                    sam_table(records)
                    st.caption('Action amounts and cumulative contract amounts are distinct. Missing source fields remain N/A; rows may include modifications.')
                    if not any(r['Exercised award value'] is not None or r['Action exercised value'] is not None for r in records):st.warning('No exercised value in the returned fields. Do not infer an award price.')
                    st.download_button('Download award table',pd.DataFrame(records).to_csv(index=False),file_name='sam_awards.csv',mime='text/csv')
                elif notices:
                    st.dataframe(pd.DataFrame([{'Solicitation':r.get('solicitationNumber'),'Title':r.get('title'),'Posted':r.get('postedDate'),'Deadline':r.get('responseDeadLine'),'Notice link':r.get('uiLink')} for r in notices]),hide_index=True,width='stretch')
                else: st.info('No displayable matching records. Check the search type and date range.')
                st.caption('First page only. Reported matches are server counts, not verified product matches. No additional API calls for this display.')
                with st.expander('Raw response for verification'):
                    st.json(st.session_state.get('sam_params15',{}));st.json(payload,expanded=False)
                st.download_button('Download external response',json.dumps(payload,indent=2),file_name='sam_response.json',mime='application/json')
def company_rows():
    from bid_search import company
    q,mode,start,end,_=require_search()
    return company.matching(q,mode,start.isoformat(),end.isoformat())

def company_page():
    q,mode,start,end,_=require_search()
    theme.hero('Our previous bids','Internal experience | Current processed company records')
    rows=company_rows()
    from collections import Counter
    counts=Counter(r['status'] or 'Unknown' for r in rows)
    c=st.columns(3);theme.kpi(c[0],'Matching submissions',str(len(rows)));theme.kpi(c[1],'Mean quoted total',theme.money(research.stats(r['amount'] for r in rows)['average']));theme.kpi(c[2],'Recorded wins',str(sum(n for k,n in counts.items() if k.lower()=='won')))
    if rows:st.dataframe(pd.DataFrame(rows)[['bid_id','sol','title','agent','event_date','amount','cost','status']],hide_index=True,width='stretch')
    else:st.info('No matching processed internal bids, or data/sam_bids.csv is unavailable.')
    st.caption('Previous submissions are not proof of completed contract performance.')

def strategy_page():
    from bid_search import batch
    from collections import Counter
    sam=st.session_state.get('sam_result')
    if 'search_result' not in st.session_state and not sam: require_search()
    q,mode,start,end,_=st.session_state.get('search_result',(sam[3] if sam else '', 'Award PIID',date.today(),date.today(),{}))
    theme.hero('Pricing & bid strategy','Historical evidence | No manual pricing inputs')
    sig=st.session_state.get('usa_signature'); coverage=batch.state(sig) if sig else None
    remote=research.enriched(batch.rows(sig),details_saved()) if sig else []
    sam=st.session_state.get('sam_result'); samdata=research.sam_verified(research.sam_rows(sam[0]),sam[3],st.session_state.get('sam_mode15','Keyword')) if sam and sam[2]=='Contract awards' else []
    st.caption(f"Research: {q} · USAspending saved awards: {len(remote):,}")
    if coverage and (coverage['total'] is None or coverage['retrieved']<coverage['total']):st.warning('Partial historical coverage. Strategy uses saved records only.')
    use_sam=st.checkbox('Include SAM award evidence separately',value=bool(samdata and sam[3].strip().casefold()==q.strip().casefold()),disabled=not samdata)
    if samdata and sam[3].strip().casefold()!=q.strip().casefold():st.caption('SAM query differs; include only after verifying relevance.')
    if st.button('Generate pricing strategy',type='primary'):st.session_state['strategy_ready']=(sig,use_sam)
    if st.session_state.get('strategy_ready')!=(sig,use_sam):return
    bids=company_rows() if 'search_result' in st.session_state else []; prices=research.stats(r.get('Award Amount') for r in remote); comp=offer_kpis.metrics(remote)
    names=Counter(str(r['Recipient Name']).strip().upper() for r in remote if r.get('Recipient Name'))
    c=st.columns(4);theme.kpi(c[0],'Historical awards',f'{len(remote):,}');theme.kpi(c[1],'Reported awardees',str(len(names)));theme.kpi(c[2],'Average obligation',theme.money(prices['average']));theme.kpi(c[3],'Median obligation',theme.money(prices['median']))
    c=st.columns(4);theme.kpi(c[0],'Lowest obligation',theme.money(prices['minimum']));theme.kpi(c[1],'Highest obligation',theme.money(prices['maximum']));theme.kpi(c[2],'Our previous bids',str(len(bids)));theme.kpi(c[3],'Our mean quote',theme.money(research.stats(r['amount'] for r in bids)['average']))
    st.caption('Positive reported obligations only; not unit prices or directly comparable quotations.')
    offer_panel(remote,'strategy')
    if names:bars([{'label':k,'n':v} for k,v in names.most_common(10)],'Historical awards')
    if use_sam and samdata:
        st.subheader('Supplementary SAM award evidence');
        sp=research.stats(r['Exercised award value'] for r in samdata); c=st.columns(3);theme.kpi(c[0],'SAM priced rows',str(sp['count']));theme.kpi(c[1],'SAM median exercised value',theme.money(sp['median'],short=False));theme.kpi(c[2],'SAM known offer counts',str(research.competition(samdata)['known']));sam_table(samdata);st.caption('SAM transactions may overlap USAspending awards; kept separate to avoid double counting.')
    theme.section('Recommended actions')
    theme.rec('Sourcing leads',', '.join(k for k,v in names.most_common(5)) if names else 'Refine product identifiers and obtain supplier quotes. Verify authorization and product fit.')
    theme.rec('Historical pricing',f"Median reported obligation {theme.money(prices['median'])}. Verify quantities, scope and current costs before setting a bid price.")
    theme.rec('Competition',f"{comp['known']} of {comp['total']} offer counts known; median {comp['median'] if comp['median'] is not None else 'N/A'}. Missing counts are not zero.")
    theme.rec('Decision · HOLD','Verify current supplier price, delivery, eligibility and technical compliance before bidding. Historical award totals alone do not support a final GO.','warn')
    st.download_button('Download strategy report',json.dumps({'query':q,'coverage':coverage,'prices':prices,'competition':comp,'previous_bids':len(bids),'sam_awards':samdata if use_sam else [],'decision':'HOLD'},indent=2),file_name='pricing_strategy.json',mime='application/json')

nav=st.navigation([st.Page(usa_page,title='USAspending',icon=':material/search:',default=True),st.Page(company_page,title='Our Previous Bids',icon=':material/history:'),st.Page(sam_page,title='SAM.gov',icon=':material/verified:'),st.Page(strategy_page,title='Pricing Strategy',icon=':material/insights:')]);nav.run()
