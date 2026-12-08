import uuid
import pandas as pd
import streamlit as st
from core import ui, data, live_awards as api
from company_config import identity

ui.hero('Award Intelligence','Local results first · Public USAspending research only · No SAM.gov API')
b=st.session_state['bids_all']; legal,_,uei=identity()
st.caption('Research covers all company bids, regardless of sidebar filters. All pages load offline. Use Continue research only if needed (up to five USAspending requests).')
a,c,d,e=st.columns(4)
ui.kpi(a,'Won bids',str(b.status.eq('Won').sum()))
ui.kpi(c,'Wins missing value',str((b.status.eq('Won') & (b.award_total.isna() | b.award_total.eq(0))).sum()))
ui.kpi(d,'Unresolved',str(b.status.eq('Award Status Unknown').sum()))
ui.kpi(e,'Session API calls',str(api.count(st.session_state['research_session'])))
ui.section('Local and saved evidence')
cols=['bid_id','sol_no','status','winners','award_piid','award_total','award_source','amount_source','amount_missing_reason','live_exercised','live_obligation','live_ceiling','live_checked','live_evidence','live_search_note','unknown_category','pending_reason']
st.dataframe(b.loc[b.status.isin(['Won','Award Status Unknown']),cols],hide_index=True,column_config={**ui.table_config(),'live_evidence':st.column_config.LinkColumn('USAspending evidence'),'live_obligation':st.column_config.NumberColumn('Obligations (not price)',format='$%.2f'),'live_ceiling':st.column_config.NumberColumn('Potential ceiling',format='$%.2f'),'live_exercised':st.column_config.NumberColumn('Current exercised value',format='$%.2f')})
st.caption('Current exercised value is not necessarily the original winning price. Obligations and potential ceiling are separate. Missing values remain blank. Duplicate bid rows are not unique contracts.')
from core.import_awards import read as read_imports
imported, reports=read_imports()
ui.section('Downloaded award evidence')
st.caption('Place original USAspending CSV or XLSX exports in data/amafhh/input/awards. Run scan_company_awards.bat to enrich from shared archives. No API required.')
if reports: st.dataframe(pd.DataFrame(reports),hide_index=True)
else: st.info('No downloaded award CSV detected.')
ui.section('Supplementary USAspending research','Up to five external requests per run, including one retry for HTTP 502/503/504. Company discovery covers FY2025 onward with 25 results per page. Successful responses are reused. No SAM.gov API calls.')
portfolio=api.company_register(b,st.session_state['notices'])
st.metric('Verified public company awards discovered',len(portfolio))
if not portfolio.empty:
    st.dataframe(portfolio,hide_index=True,column_config={'Evidence':st.column_config.LinkColumn('Public evidence'),'Obligations':st.column_config.NumberColumn('Obligations (not award price)',format='$%.2f'),'Exercised value':st.column_config.NumberColumn('Current exercised value',format='$%.2f')})
    st.download_button('Export public award register',portfolio.to_csv(index=False),'AMAFHH_public_awards.csv','text/csv')
st.caption('Company portfolio is separate from submitted-bid wins. Not every public contract necessarily belongs to a submitted solicitation.')
if st.session_state.get('research_report'):
    report=st.session_state['research_report']
    if 'Batch stopped' in report: st.warning(report)
    else: st.info(report)
    st.caption('A successful empty search is not proof of no award. A failed request is never cached as an empty result.')
manual=st.button('Continue research (up to 5 calls)')
auto=False
if not st.session_state.get('auto_research_checked'):
    st.session_state['auto_research_checked']=True
    auto=False  # offline-first: only explicit Continue research sends a request
if manual or auto:
    with st.spinner('Researching company awards and missing financial details…'):
        sent,notes=api.run_batch(b,st.session_state['research_session'])
    st.session_state['research_report']=f'{sent} external requests attempted. '+ ' | '.join(notes)
    data.load.clear(); st.rerun()
with st.expander('Request history (current session)'):
    with api.db() as c: history=c.execute('SELECT stamp,outcome FROM calls WHERE session=? ORDER BY id DESC',(st.session_state['research_session'],)).fetchall()
    st.dataframe(pd.DataFrame([{'UTC':pd.to_datetime(t,unit='s',utc=True),'Outcome':o} for t,o in history]),hide_index=True)

ui.section('Review unresolved competitor award evidence')
review=b.loc[b.status.eq('Award Status Unknown') & b.live_evidence.notna() & b.live_candidate.notna()].copy()
review=review[~review.live_candidate.fillna('').str.contains(';',regex=False)]
if not review.empty:
    ri=st.selectbox('Bid to review',review.index.tolist(),format_func=lambda i:f"{review.at[i,'sol_no']} — {review.at[i,'live_candidate']}")
    rr=review.loc[ri]
    st.markdown(f"[Open public award evidence]({rr.live_evidence})")
    st.caption('Confirm only if the award is for this procurement, the bid was submitted, the scope is comparable, and there is evidence AMAFHH did not receive a split award. A candidate alone is insufficient.')
    with st.form('review_live',clear_on_submit=True):
        verified=st.checkbox('I have verified these conditions and the competitor outcome.')
        confirm=st.form_submit_button('Confirm loss')
    if confirm and verified:
        data.save_decisions({(rr.bid_id,str(rr.live_candidate)):'Confirm'}); st.rerun()
    elif confirm: st.warning('Review confirmation required.')
