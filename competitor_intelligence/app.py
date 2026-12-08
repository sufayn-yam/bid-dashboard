from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from analytics import load,rollup,overlap,agent_exposure,FILES

st.set_page_config(page_title='Competitive Intelligence | CMI',page_icon='📊',layout='wide')
ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'data'/'competitor_intelligence'/'input'
BLUE='#2163a6'; TEAL='#00897b'; ORANGE='#d48a26'; RED='#c75252'; COLORS={'YAM TECH':BLUE,'AMAFHH':TEAL}
st.markdown('''<style>
.block-container{padding-top:1.7rem;max-width:1500px} [data-testid="stMetric"]{background:white;border:1px solid #dce4ed;border-radius:9px;padding:15px 17px;border-top:3px solid #2163a6;box-shadow:0 2px 6px #223b5510} [data-testid="stMetricValue"]{font-size:1.9rem;font-weight:700;color:#173c60} h1,h2,h3{color:#173c60} [data-testid="stSidebar"]{border-right:1px solid #dce4ed} </style>''',unsafe_allow_html=True)
st.sidebar.title('CMI / v1.3')
st.sidebar.caption('LOCAL • COMPETITIVE MARKET INTELLIGENCE')
allow=st.sidebar.checkbox('Authorized cross-company comparison',value=False,help='Enable only if management permits combining both companies’ internal competitor exports.')
scopes=['YAM TECH','AMAFHH']+(['Both companies'] if allow else [])
scope=st.sidebar.radio('Company scope',scopes)
companies=list(FILES) if scope=='Both companies' else [scope]
from refresh import refresh, summarize
from datetime import datetime
if st.sidebar.button('Refresh Competitor Data',type='primary'):
    try:
        with st.spinner('Reading local classified bids...'):
            fresh=refresh(ROOT,companies)
            summaries={c:summarize(v) for c,v in fresh.items()}
            for c in companies:
                st.session_state['cmi_detail_'+c]=fresh[c]
                st.session_state['cmi_summary_'+c]=summaries[c]
                st.session_state['cmi_time_'+c]=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    except Exception as e: st.error(f'Refresh failed; previous data retained: {e}')
try:
    local=all('cmi_summary_'+c in st.session_state for c in companies)
    raw=pd.concat([st.session_state['cmi_summary_'+c] for c in companies],ignore_index=True) if local else load(DATA,companies)
except Exception as e: st.error(f'Cannot load competitor data: {e}');st.code(str(DATA));st.stop()
if local:
    for c in companies: st.sidebar.caption(c+' refreshed: '+st.session_state['cmi_time_'+c])
else: st.sidebar.caption('Saved CSV fallback — refresh to synchronize local bids.')
if raw.empty: st.info('No classified competitor losses in selected scope.');st.stop()
page=st.sidebar.radio('Analysis',['Executive overview','Competitor 360°','Pricing intelligence','Market exposure','Data quality'])
search=st.sidebar.text_input('Competitor search')
agencies=st.sidebar.multiselect('Reported top agency',sorted(raw.Top_agency.unique()))
naics=st.sidebar.multiselect('Reported top NAICS',sorted(raw.Top_NAICS.unique()))
minimum=st.sidebar.number_input('Minimum losses per export row',min_value=1,max_value=max(1,int(raw.Beat_us.max())),value=1)
d=raw[raw.Beat_us.ge(minimum)].copy()
if search: d=d[d.winner.str.contains(search,case=False,regex=False)]
if agencies: d=d[d.Top_agency.isin(agencies)]
if naics: d=d[d.Top_NAICS.isin(naics)]
st.sidebar.caption('Local refresh • 0 API calls • No archive scans')
st.title(page);st.caption(f'{scope}  /  Competitor analysis  /  {len(d):,} selected rows')
if d.empty: st.warning('No rows match these filters. Adjust the sidebar.');st.stop()
g=rollup(d); total=int(g.Losses.sum()); n=len(g)
def money(x):
    if pd.isna(x): return 'N/A'
    return f'${x/1e6:,.2f}M' if abs(x)>=1e6 else f'${x:,.0f}'
def kpis(items):
    for c,(label,value) in zip(st.columns(len(items)),items): c.metric(label,value)
def chart(fig):
    fig.update_layout(template='plotly_white',font=dict(family='Arial',size=12,color='#263e55'),margin=dict(l=12,r=16,t=35,b=20),paper_bgcolor='white',plot_bgcolor='white',height=355,legend_title_text='')
    st.plotly_chart(fig,width="stretch",config={'displaylogo':False,'displayModeBar':False})
def bar(frame,x,y,color=BLUE,fmt=None):
    f=px.bar(frame,x=x,y=y,orientation='h',color_discrete_sequence=[color],text=x)
    f.update_yaxes(categoryorder='total ascending',title=None);f.update_xaxes(title=None)
    f.update_traces(texttemplate=fmt or '%{x:,.0f}',textposition='auto');return f
def heading(t): st.subheader(t)
def export(frame,name): st.download_button('Download filtered CSV',frame.to_csv(index=False).encode('utf-8-sig'),name,mime='text/csv')
if page=='Executive overview':
    kpis([('Competitor names',f'{n:,}'),('Recorded losses',f'{total:,}'),('Reported award sum',money(g.Reported_value.sum(min_count=1))),('Repeat competitors',f'{g.Losses.gt(1).sum():,}'),('Top 10 loss share',f'{100*g.head(10).Losses.sum()/total:.1f}%')])
    st.caption('Award sum is the export-reported value, not deduplicated revenue or lost profit. Names are normalized, not UEI verified.')
    a,b=st.columns(2)
    with a:
        heading('Top 15 competitors by losses')
        chart(bar(g.head(15),'Losses','Competitor'))
    with b:
        heading('Loss concentration / Pareto')
        p=g.copy();p['Rank']=range(1,n+1);p['Cumulative share']=p.Losses.cumsum()/total*100
        f=px.line(p,x='Rank',y='Cumulative share',color_discrete_sequence=[TEAL],hover_data=['Competitor','Losses']);f.add_hline(y=80,line_dash='dot',annotation_text='80%');f.update_yaxes(range=[0,105],ticksuffix='%');chart(f)
    a,b=st.columns(2)
    with a:
        heading('Reported award exposure')
        chart(bar(g.dropna(subset=['Reported_value']).nlargest(12,'Reported_value'),'Reported_value','Competitor',TEAL,'$%{x:,.0f}'))
    with b:
        if len(companies)==2:
            heading('Competitor overlap')
            x,y,z=overlap(d);chart(px.pie(names=['YAM only','Common','AMAFHH only'],values=[x,y,z],hole=.65,color_discrete_sequence=[BLUE,ORANGE,TEAL]))
            st.caption(f'{y} shared normalized names in selected scope.')
        else:
            heading('Repeat vs single-loss competitors')
            chart(px.pie(names=['One recorded loss','Multiple recorded losses'],values=[int(g.Losses.eq(1).sum()),int(g.Losses.gt(1).sum())],hole=.65,color_discrete_sequence=[BLUE,TEAL]))
    heading('Competitor ranking');st.dataframe(g.drop(columns='Key'),hide_index=True,width="stretch");export(g.drop(columns='Key'),'competitor_ranking.csv')
elif page=='Competitor 360°':
    chosen=st.selectbox('Select competitor',g.Key.tolist(),format_func=lambda k:g.loc[g.Key.eq(k),'Competitor'].iloc[0]);p=d[d.Key.eq(chosen)];r=g[g.Key.eq(chosen)].iloc[0]
    kpis([('Recorded losses',int(r.Losses)),('Reported award sum',money(r.Reported_value)),('Companies affected',int(r.Companies)),('Share of selected losses',f'{r.Losses/total:.1%}')])
    a,b=st.columns(2)
    with a: heading('Losses by company');chart(px.bar(p,x='Company',y='Beat_us',color='Company',color_discrete_map=COLORS,text='Beat_us',labels={'Beat_us':'Competitor Wins Against Us'}))
    with b: heading('Reported price gaps by company');chart(px.bar(p.dropna(subset=['Median_gap']),x='Company',y='Median_gap',color='Company',color_discrete_map=COLORS,text_auto='.1f',labels={'Median_gap':'Median Price Gap (%)'}))
    st.caption('Positive gap = our price above award; negative = below. Reported medians are not scope-validated. Shared totals may still affect legacy summary medians; individual bid comparisons omit shared amounts.')
    heading('Source profile');st.dataframe(p[ ['Company','winner','Beat_us','Award_total','Median_gap','Agencies','Top_agency','Top_NAICS','Agents','Gap status']],hide_index=True,width="stretch");export(p.drop(columns='Key'),'competitor_profile.csv')
    st.divider()
    heading('Individual lost bids — '+str(r.Competitor))
    st.caption('All selected competitor losses, not limited to the top 15. Company and sidebar filters select competitor summary rows; details show the full associated local bid history for those rows.')
    if not local:
        st.info('Refresh Competitor Data to load individual bids and synchronize the profile KPIs with the current local classifications.')
    else:
        expected=d[d.Key.eq(chosen)].groupby('Company').Beat_us.sum()
        for company in p.Company.unique():
            heading(company)
            saved=st.session_state.get('cmi_detail_'+company) if local else None
            if saved is None:
                st.info('Use Refresh Competitor Data in the sidebar.');continue
            q=saved[saved.Key.eq(chosen)].copy()
            exp=int(expected.get(company,0))
            kpis([('Selected summary losses',exp),('Local bid records',len(q)),('Price pairs available',int(q['Gap %'].notna().sum())),('Shared award amounts',int(q['Shared award amount'].sum()))])
            if len(q)!=exp: st.warning('Counts differ: local classifications may have changed or the export used different filters. Refresh the local data if needed.')
            if q.empty: continue
            q['Label']=q.bid_id.astype(str)+' | '+q.sol_no.fillna('').astype(str)
            paired=q[q['Gap %'].notna()]
            if not paired.empty:
                long=paired.melt(id_vars=['Label'],value_vars=['Our quote','Winner value'],var_name='Price',value_name='USD')
                chart(px.bar(long,x='USD',y='Label',color='Price',orientation='h',barmode='group',color_discrete_map={'Our quote':BLUE,'Winner value':TEAL}))
            st.caption('Winner value is the recorded award amount, not the competitor’s private quotation. Shared award totals are shown separately; missing prices stay blank. Comparability is not yet verified.')
            cols=['bid_id','sol_no','item','agent','bid_date','agency','Our quote','Winner value','Reported award','Gap %','Shared award amount','award_piid','award_date','award_source','award_link']
            show=q[cols].rename(columns={'bid_id':'Bid ID','sol_no':'Solicitation','item':'Product','agent':'Agent','bid_date':'Bid date','agency':'Agency','award_piid':'Award PIID','award_date':'Award date','award_source':'Match evidence','award_link':'Award link'})
            st.dataframe(show,hide_index=True,width="stretch",column_config={'Award link':st.column_config.LinkColumn('Award link'),'Gap %':st.column_config.NumberColumn('Gap %',format='%.2f%%')})
            st.download_button('Download '+company+' bid details',show.to_csv(index=False).encode('utf-8-sig'),company.replace(' ','_')+'_'+chosen+'_bid_details.csv',mime='text/csv',key='detail_export_'+company)
elif page=='Pricing intelligence':
    valid=d[d['Gap status'].eq('Within review band')].copy(); missing=d.Median_gap.isna().sum();ext=d.Median_gap.abs().gt(100).sum()
    kpis([('Price medians present',f'{d.Median_gap.notna().sum():,}'),('Missing gaps',f'{missing:,}'),('Excluded: extreme gaps',f'{ext:,}'),('In review band',f'{len(valid):,}')])
    st.caption('Each dot is a company-competitor summary row, not a bid. ±100% is a review threshold, not proof of invalidity or comparability. Legacy summary gaps may include shared award totals; financial-quality corrections are deferred.')
    from pricing_charts import histogram, scatter
    heading('Median price gap distributions')
    columns=st.columns(len(companies))
    for col,company in zip(columns,companies):
        with col:
            q=valid[valid.Company.eq(company)]
            st.markdown('**'+company+'**')
            chart(histogram(q,COLORS[company]))
            allrows=d[d.Company.eq(company)]
            st.caption(f'{len(q)} displayed | {allrows.Median_gap.isna().sum()} missing | {allrows.Median_gap.abs().gt(100).sum()} outside review band')
    heading('Competitor frequency and pricing position')
    chart(scatter(valid,g.head(15).Key,COLORS))
    st.caption('Repeat means two or more recorded losses. Positive gap means our price was higher. Outlined diamonds identify the top 15 in the filtered ranking, if their gaps are in the review band. Price differences do not establish why a bid was lost.')
    valid['Price position']='Within ±5%';valid.loc[valid.Median_gap>5,'Price position']='Our median >5% higher';valid.loc[valid.Median_gap< -5,'Price position']='Our median >5% lower'
    heading('Competitor rows by reported price position');q=valid.groupby(['Company','Price position']).size().reset_index(name='Rows');chart(px.bar(q,x='Price position',y='Rows',color='Company',color_discrete_map=COLORS,barmode='group',text='Rows'))
    st.dataframe(valid.sort_values('Median_gap',ascending=False)[['Company','winner','Beat_us','Median_gap','Price position','Award_total']],hide_index=True,width="stretch",column_config={'Median_gap':st.column_config.NumberColumn('Median Price Gap (%)',format='%.2f%%'),'Beat_us':'Competitor Wins Against Us','winner':'Competitor','Award_total':st.column_config.NumberColumn('Reported award sum',format='$%.2f')});export(valid.drop(columns='Key'),'pricing_review.csv')
elif page=='Market exposure':
    kpis([('Top agency labels',d.Top_agency.nunique()),('Top NAICS labels',d.Top_NAICS.nunique()),('Multi-agency rows',int(d.Agencies.gt(1).sum())),('Agent names listed',len(set(a.strip() for s in d.Agents for a in s.split(',') if a.strip())))])
    st.caption('Top agency/NAICS fields describe each competitor’s leading category only. Charts count export rows, not awards by agency or product.')
    a,b=st.columns(2)
    with a:
        heading('Leading agency labels');q=d.Top_agency.value_counts().head(12).rename_axis('Agency').reset_index(name='Rows');chart(bar(q,'Rows','Agency'))
    with b:
        heading('Leading NAICS labels');q=d.Top_NAICS.value_counts().head(15).rename_axis('NAICS').reset_index(name='Rows');chart(bar(q,'Rows','NAICS',TEAL))
    heading('Agent exposure — distinct competitor names listed');a=agent_exposure(d);chart(px.bar(a.head(25),x='Competitors',y='Agent',color='Company',color_discrete_map=COLORS,orientation='h',barmode='group'));st.caption('Association only: these exports do not identify how many bids each agent lost.')
    st.dataframe(a,hide_index=True,width="stretch");export(a,'agent_exposure.csv')
else:
    kpis([('Missing gaps',int(d.Median_gap.isna().sum())),('Extreme gaps',int(d.Median_gap.abs().gt(100).sum())),('Zero/missing award sums',int((d.Award_total.isna()|d.Award_total.eq(0)).sum())),('Name variant groups',int(g.Name_variants.gt(1).sum()))])
    a,b=st.columns(2)
    with a:
        heading('Price evidence coverage');q=d.groupby(['Company','Gap status']).size().reset_index(name='Rows');chart(px.bar(q,x='Company',y='Rows',color='Gap status',barmode='stack',color_discrete_map={'Within review band':TEAL,'Extreme: review':ORANGE,'Missing':'#9aa9b8'},text='Rows'))
    with b:
        heading('Largest absolute price gaps');q=d.assign(Absolute=d.Median_gap.abs()).dropna(subset=['Absolute']).nlargest(10,'Absolute');chart(bar(q,'Absolute','winner',ORANGE,'%{x:,.0f}%'))
    heading('Review queue');q=d[(d['Gap status']!='Within review band')|d.Award_total.isna()|d.Award_total.eq(0)].copy();st.dataframe(q.drop(columns='Key'),hide_index=True,width="stretch");export(q.drop(columns='Key'),'data_quality_review.csv')
    with st.expander('Methodology and limitations'):
        st.write('Source: local classified bid snapshot after refresh, otherwise saved aggregated competitor CSV snapshots. No bid IDs, award PIIDs, dates, quantity, UEI or transaction-level details. Losses follow upstream matching policy, including accepted inferred matches. Name normalization may merge distinct legal entities; award totals can include duplicate or incomparable amounts. No market share, competitor win probability, growth or validated price advantage is inferred.')
