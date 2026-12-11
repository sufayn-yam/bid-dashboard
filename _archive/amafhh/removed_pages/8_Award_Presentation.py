"""AMAFHH presentation workspace: one submission cohort, reusable charts and private scorecards."""
import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px
from company_config import DATA
from core.presentation_master import build, summary, grouped, eligible, EXTRA, CODES

st.title('Award Presentation | AMAFHH')
st.caption('Owner / analyst workspace • submission cohort • no live API calls • existing dashboard remains unchanged')
raw=st.session_state['bids_all']
path=DATA/'presentation_supplement.csv'
source='AMAFHH Submitted_Bids.xlsx + local SAM.gov / USAspending / saved award evidence + analyst supplement'
try:
    saved=pd.read_csv(path,dtype=str).fillna('') if path.exists() else pd.DataFrame(columns=EXTRA)
    b=build(raw,saved)
except Exception as e:
    st.error(str(e)); st.stop()
with st.expander('01 · Data additions and evidence collection', expanded=False):
    st.write('Download the template, complete verified fields, then upload it. UNKNOWN is not a proven loss reason. Never infer INCUMBENT, COMPLIANCE or PRICE from price alone.')
    template=b.reindex(columns=EXTRA)
    st.download_button('Download supplement CSV',template.to_csv(index=False),'AMAFHH_presentation_supplement.csv','text/csv')
    up=st.file_uploader('Upload edited supplement CSV',type='csv')
    if up is not None:
        try:
            new=pd.read_csv(up,dtype=str).fillna('')
            if not set(EXTRA).issubset(new.columns): raise ValueError('Required columns missing; use the downloaded template.')
            if not new.bid_id.isin(b.bid_id).all(): raise ValueError('Unknown bid IDs; use a fresh template.')
            build(raw,new)
            if st.button('Save supplement (replace previous supplement)'):
                if path.exists(): path.with_suffix('.csv.bak').write_bytes(path.read_bytes())
                tmp=path.with_suffix('.tmp'); new[EXTRA].to_csv(tmp,index=False); tmp.replace(path); st.rerun()
        except Exception as e: st.error(str(e))
    st.caption('Evidence fields: loss_evidence = debrief or other documented reason; review_evidence = source link/notes for manual check. incumbent_held = YES or NO only if supported.')
valid=b.bid_date.dropna()
if valid.empty: st.warning('No valid submission dates in loaded AMAFHH data.'); st.stop()
# The requested “last year” is ambiguous: use trailing 12 months through today by default, user may select calendar/FY dates.
end=pd.Timestamp.today().normalize(); start=end-pd.DateOffset(years=1)+pd.Timedelta(days=1)
period=st.date_input('Submission cohort (inclusive dates; adjust to owner-approved reporting year)',value=(start.date(),end.date()),key='presentation_dates')
if len(period)!=2: st.stop()
if period[0]>period[1]: st.error('Invalid date range'); st.stop()
f=b[b.bid_date.between(pd.Timestamp(period[0]),pd.Timestamp(period[1]))].copy()
if f.empty: st.warning('No bids in selected period. Change the dates.'); st.stop()
confidence=st.checkbox('Exclude inferred outcomes from decided metrics (sensitivity view)',value=False)
if confidence:
    mask=f.match_confidence.str.contains('infer|probable|weak|unconfirmed',case=False,regex=True)|f.award_source.str.contains('infer|item search',case=False,regex=True)
    f.loc[mask & f.decided,'status']='Award Status Unknown'
    # Rebuild with same supplement and preserved source columns.
    f=build(f,saved)
    f['known_award_value']=f.bid_id.map(b.set_index('bid_id').known_award_value).where(f.won)
s=summary(f); losses=f[f.lost]; wins=f[f.won]; dec=f[f.decided]; near=f[f.near_miss]; gap=f[f.gap_eligible]
N=len(f)
missing=f.agent.eq('Unknown')|f.approved_by.eq('Unknown')
if missing.mean()>.10: st.error(f'OWNER ALERT: {missing.sum():,}/{N:,} ({missing.mean():.1%}) bids missing bidder or lead. Notify owner today.')
st.caption(f'{period[0]} to {period[1]} • N={N:,} submissions • {s["decided"]:,} decided • {b.bid_date.isna().sum()} undated records excluded • uses its own cohort, not sidebar filters')

def money(x): return 'Unavailable' if pd.isna(x) else f'${x:,.0f}'
def pct(x): return 'N/A' if pd.isna(x) else f'{x:.1f}%'
def note(n,unit='bids'): st.caption(f'Base: {n:,} {unit} | Source: {source} | cohort {period[0]}–{period[1]}')
def chart(df,x,y,title,n,color=None,hover=None):
    if df.empty or df[y].dropna().empty: st.info(title+' — insufficient data'); note(n); return
    d=df.sort_values(y,ascending=True)
    fig=px.bar(d,x=y,y=x,orientation='h',color=color,hover_data=hover,title=title,template='plotly_white')
    fig.update_layout(height=max(320,min(850,40*len(d)+130)),margin=dict(l=15,r=20,t=65,b=20),showlegend=bool(color),yaxis_title=None)
    st.plotly_chart(fig,use_container_width=True,config={'displaylogo':False,'toImageButtonOptions':{'format':'png','scale':2}},key='chart_'+str(chart.counter)); chart.counter+=1; note(n)
chart.counter=0

def rates(col,title,frame=None,limit=20):
    g=grouped(f if frame is None else frame,col); g=g[g.decided.gt(0)]
    # prioritize largest decided samples, then chart sorted by rate
    g=g.nlargest(limit,'decided')
    chart(g,col,'win_rate',(f'{g.loc[g.win_rate.idxmax(),col]} leads displayed groups at {pct(g.win_rate.max())} | {title}' if len(g) else title),int(g.decided.sum()),hover=['bids','decided','wins','losses','main_loss'])
    return g

def counts(series,label,title,n):
    d=series.value_counts(dropna=False).rename_axis(label).reset_index(name='count');chart(d,label,'count',title,n)

def download(df,name): st.download_button('Download '+name,df.to_csv(index=False),name,'text/csv',key='dl_'+name)

tabs=st.tabs(['Executive story','Loss & pricing','Market & wins','Bidder analytics','Private scorecard','Appendix','Master & QA'])
with tabs[0]:
    st.subheader(f'{s["wins"]:,} wins from {s["decided"]:,} decided bids — {pct(s["win_rate"])} win rate')
    for cols,values in [(st.columns(5),[('Bids',N),('Wins',s['wins']),('Losses',s['losses']),('Win rate',pct(s['win_rate'])),('Near misses',len(near))]),(st.columns(4),[('Known award amount (partial)',money(s['known_award_value'])),('Total quoted value',money(s['bid_value'])),('Quoted value of wins',money(s['won_value'])),('Near-miss quoted value',money(near.gross_sales.sum(min_count=1)))])]:
        for c,(k,v) in zip(cols,values): c.metric(k,v)
    st.caption('Quoted value of wins is NOT actual awarded revenue. Actual award values are shown separately with deduplication checks in Appendix.')
    counts(f.status,'Outcome',f'{N-s["decided"]:,} bids are outside the decided denominator',N)
    g=losses.loss_code.value_counts().rename_axis('Reason').reset_index(name='count'); g['percent']=g['count']/max(len(losses),1)*100
    chart(g,'Reason','count',f'{int(losses.loss_code.eq("UNKNOWN").sum())} losses have no documented reason',len(losses),hover=['percent'])
    st.markdown('**Five evidence-led actions for the presentation**')
    st.write(f'1. Review the {len(near)} near misses ({money(near.gross_sales.sum(min_count=1))} quoted) for price and scope lessons.')
    st.write(f'2. Request debriefs for {losses.loss_code.eq("UNKNOWN").sum()} unknown loss reasons.')
    st.write(f'3. Repair {missing.sum()} incomplete bidder/lead assignments.')
    st.write(f'4. Capture vendor quote counts on {f.vendor_quotes.isna().sum()} bids with missing counts.')
    st.write(f'5. Review the {dec.competition_band.eq("High (7+)").sum()} decided high-competition bids using a bid/no-bid scorecard.')
    st.caption('Next season: log submission data at bid time, apply bid/no-bid scorecard, conduct monthly win/loss review. Recommendations are candidate actions, not causal conclusions.')
with tabs[1]:
    st.subheader(f'{len(near)} losses were within 0–<5% of the winning price')
    st.caption(f'{len(gap)} of {len(losses)} losses have screened price comparisons. Negative gaps, exactly 5%, and unreliable amounts are not near misses.')
    g=losses.loss_code.value_counts().rename_axis('Reason').reset_index(name='count'); g['percent']=100*g['count']/max(1,len(losses)); chart(g,'Reason','percent','Documented loss reasons — percentage of all losses',len(losses),hover=['count'])
    closest=gap[gap.price_gap_pct.ge(0)].nsmallest(10,'price_gap_pct').copy(); closest['label']=closest.bid_id+' · '+closest.agent
    chart(closest,'label','price_gap_pct','Closest 10 nonnegative price gaps (%)',len(closest),hover=['gross_sales','award_total','sol_no','winners'])
    download(closest,'AMAFHH_closest_losses.csv');download(near,'AMAFHH_near_misses.csv')
    if len(near): chart(near.nlargest(15,'gross_sales'),'bid_id','gross_sales','Largest near-miss opportunities by quoted value',min(15,len(near)))
    known=losses[losses.loss_code.ne('UNKNOWN')]; counts(known.loss_code,'Reason','Top documented team loss patterns (not automatically mistakes)',len(known))
    st.caption('Review debrief evidence before calling a pattern a team mistake.')
with tabs[2]:
    st.subheader('Where AMAFHH wins and where it faces competition')
    for col,title in [('agency','Win rate by agency'),('set_aside','Win rate by set-aside'),('naics','Win rate by NAICS — hover for main loss code')]: rates(col,title)
    comp=grouped(f,'competition_band');chart(comp[comp.decided.gt(0)],'competition_band','win_rate',f'Competition lanes vs {pct(s["win_rate"])} overall win rate',int(comp.decided.sum()),hover=['decided','wins','losses'])
    high=dec[dec.competition_band.eq('High (7+)')]; low=dec[dec.competition_band.eq('Low (1–3)')]
    st.metric('Low competition win rate',pct(summary(low)['win_rate']),delta=None if pd.isna(summary(low)['win_rate']) else f'{summary(low)["win_rate"]-s["win_rate"]:+.1f} pp vs overall')
    for c in ['agency','set_aside','value_band','brand','response_band']:
        counts(high[c],c,'High-competition profile · '+c,len(high))
    top=dec[dec.offers_received.gt(0)].nlargest(10,'offers_received');chart(top,'bid_id','offers_received','Most competitive submissions',len(top),hover=['agency','set_aside','brand','gross_sales','response_days'])
    competitors=losses.assign(competitor=losses.winners.str.split(';')).explode('competitor');competitors['competitor']=competitors.competitor.str.strip();competitors=competitors[competitors.competitor.ne('Unknown')&competitors.competitor.ne('')].drop_duplicates(['bid_id','competitor']);g=competitors.competitor.value_counts().head(10).rename_axis('Competitor').reset_index(name='count');chart(g,'Competitor','count','Top 10 competitors on lost bids (multi-winner overlap possible)',len(losses))
    st.markdown('**Win patterns — descriptive, not causal**')
    for c in ['agency','set_aside','competition_band','value_band','naics']:
        g=grouped(f,c);g=g[(g.decided>=5)&g[c].ne('Unknown')].sort_values('win_rate',ascending=False)
        if len(g): r=g.iloc[0];st.write(f'{c}: {r[c]} — {pct(r.win_rate)} ({r.wins}/{r.decided} decided) vs {pct(s["win_rate"])} overall.')
    note(len(dec))
with tabs[3]:
    e=eligible(f); names=e.agent.tolist(); ef=f[f.agent.isin(names)]
    st.subheader(f'{len(e)} bidders meet the 20-decided-bid comparison threshold')
    for y in ['bids','wins','win_rate','won_value','known_award_value','near_misses']:
        chart(e,'agent',y,'Eligible bidder leaderboard · '+y.replace('_',' '),len(ef),hover=['decided','losses'])
    if len(ef[ef.lost]):
        d=ef[ef.lost].groupby(['agent','loss_code']).size().reset_index(name='count'); order=d.groupby('agent')['count'].sum().sort_values(ascending=True).index.tolist(); fig=px.bar(d,x='count',y='agent',color='loss_code',orientation='h',category_orders={'agent':order},title='Loss reasons by eligible bidder');st.plotly_chart(fig,use_container_width=True);note(len(ef[ef.lost]))
    download(e,'AMAFHH_eligible_bidder_leaderboard.csv')
with tabs[4]:
    st.warning('PRIVATE 1:1 scorecards — do not display during team presentation or share this dashboard with agents.')
    names=sorted(f.agent[f.agent.ne('Unknown')].unique()); e=eligible(f)
    if names:
        name=st.selectbox('Bidder',names); p=f[f.agent.eq(name)]; t=summary(p); peers=e[e.agent.ne(name)]; comparable=name in e.agent.values and len(peers)>0
        m=pd.DataFrame({'Metric':['Bids','Wins','Losses','Win rate %','Quoted won value','Known award amount (partial)'],'Bidder':[t[k] for k in ['bids','wins','losses','win_rate','won_value','known_award_value']],'Eligible peer average':[peers[k].mean() if comparable else np.nan for k in ['bids','wins','losses','win_rate','won_value','known_award_value']]})
        st.dataframe(m,hide_index=True);note(len(p));st.caption('Unweighted average of other eligible bidders; no comparison below 20 decided bids.')
        pp=p[p.decided]; knownoffers=pp[pp.competition_band.ne('Unknown')]; pg=p[p.gap_eligible]; pl=p[p.lost]
        habits={'Near misses':int(p.near_miss.sum()),'Average screened price gap %':pg.price_gap_pct.mean(),'Compliance losses':int(pl.loss_code.eq('COMPLIANCE').sum()),'High competition % (known offers)':100*knownoffers.competition_band.eq('High (7+)').mean(),'Avg vendor quotes (known)':p.vendor_quotes.mean(),'Avg days early (known)':p.days_early.mean()}
        st.json({k:None if pd.isna(v) else round(float(v),2) for k,v in habits.items()});counts(pl.loss_code,'Reason','Private loss profile',len(pl));rates('naics','Private NAICS win rates',p)
        feedback=[f'Review {int(p.near_miss.sum())} near misses for comparable price improvements.',f'Obtain evidence for {int(pl.loss_code.eq("UNKNOWN").sum())} unknown losses.',f'Complete quote counts on {int(p.vendor_quotes.isna().sum())} bids.']
        strength=f'Recorded {t["wins"]} wins at {pct(t["win_rate"])} win rate.' if t['wins'] else f'{len(pg)} losses have screened price evidence available for review; no winning strength established.'
        for line in feedback:st.write(line)
        st.write('Strength / evidence: '+strength)
        # printable one-page HTML, with escaped values
        import html
        esc=html.escape
        report=f'<html><meta charset="utf-8"><style>@page{{size:A4;margin:15mm}}body{{font:13px Arial;color:#183047}}h1{{font-size:23px}}table{{border-collapse:collapse;width:100%}}td,th{{padding:5px;border-bottom:1px solid #ddd}}p{{margin:6px 0}}</style><h1>AMAFHH | Private bidder scorecard</h1><h2>{esc(name)}</h2><p>{period[0]} – {period[1]} | {len(p)} bids | {t["decided"]} decided</p>'+m.round(2).fillna('N/A').to_html(index=False)+ '<h3>Habits and near misses</h3>'+''.join(f'<p>{esc(k)}: {"N/A" if pd.isna(v) else round(float(v),2)}</p>' for k,v in habits.items())+'<h3>Loss profile / NAICS</h3><p>'+esc('; '.join(f'{k}: {v}' for k,v in pl.loss_code.value_counts().items()))+'</p><p>'+esc('; '.join(f'{r.naics}: {pct(r.win_rate)} (n={r.decided})' for r in grouped(p,'naics').nlargest(6,'decided').itertuples()))+'</p><h3>Coaching priorities</h3>'+''.join('<p>'+esc(x)+'</p>' for x in feedback+[strength])+f'<p>Source: {esc(source)}. Private; review before distributing.</p></html>'
        st.download_button('Download printable private scorecard',report,'AMAFHH_scorecard.html','text/html')
with tabs[5]:
    st.subheader('Appendix | additional performance indicators')
    st.metric('Bids per win (all submissions)',f'{N/s["wins"]:.2f}' if s['wins'] else 'N/A'); st.metric('Cancelled / explicit no-award rate',pct(100*f.status.str.contains('cancelled|no.award',case=False,regex=True).mean()))
    for c in ['value_band','response_band','quote_band','incumbent_held','month']: rates(c,'Win rate · '+c)
    g=f.groupby('naics').agg(margin_pct=('margin_pct','mean'),n=('margin_pct','count')).reset_index().nlargest(20,'n');chart(g,'naics','margin_pct','Mean quoted margin % by NAICS',int(g.n.sum()),hover=['n'])
    counts(wins.office,'Buyer office','Repeat buyers — winning submissions by office',len(wins))
    a=f[f.days_to_award.notna()];st.metric('Median days submission to award',f'{a.days_to_award.median():.0f}' if len(a) else 'N/A');note(len(a))
    # Conservative award-dollar view: exclude multi-award IDs, multiple winners, warnings and ambiguous repeat values.
    aw=wins[wins.known_award_value.notna()].copy()
    same=aw.groupby('award_piid').award_total.transform('nunique').eq(1);aw=aw[same].drop_duplicates('award_piid');st.metric('Known matched award amount (partial, deduped PIID)',money(aw.award_total.sum(min_count=1)));note(len(aw),'distinct award IDs');st.caption('Not a revenue total; PIID-only grouping may omit ambiguous awards or combine reused identifiers. Unlinked awards and missing amounts excluded. Award amount basis may vary; inspect amount_source.');download(aw,'AMAFHH_known_award_values.csv')
with tabs[6]:
    st.subheader('Master table and pre-mock validation')
    checks=['agent','approved_by','vendor_quotes','brand','product_type','days_early','margin_pct','offers_received','response_days']
    quality=pd.DataFrame([{'field':c,'missing':int((f[c].isna()|f[c].astype(str).isin(['Unknown',''])).sum())} for c in checks]);chart(quality,'field','missing','Missing fields requiring data additions',N)
    assert s['decided']==s['wins']+s['losses'];assert int(f.status.value_counts().sum())==N
    st.success('Arithmetic checks passed: decided = wins + losses; outcomes reconcile to cohort total.')
    sample=f.sort_values('bid_id').sample(min(10,N),random_state=2026); reviewed=sample.reviewed_by.ne('')&sample.review_evidence.ne('');st.write(f'Manual source checks documented: {reviewed.sum()}/{len(sample)}. Verify bid ID, bidder, solicitation, status and prices against source records before mock.');download(sample,'AMAFHH_manual_check_sample.csv')
    if reviewed.sum()<len(sample):st.warning('Not ready for mock QA sign-off: manual verification incomplete.')
    columns=['bid_id','source_bid_id','sol_no','agent','approved_by','status','loss_code','loss_evidence','vendor_quotes','days_early','brand','product_type','value_band','margin_pct','gross_sales','gross_profit','cost','bid_date','deadline','response_days','award_date','days_to_award','agency','office','naics','set_aside','offers_received','competition_band','incumbent_held','winners','award_total','known_award_value','price_gap_pct','gap_eligible','near_miss','award_piid','award_source','amount_source','match_confidence','award_quality','price_review','loss_reason','link','award_link','reviewed_by','review_evidence']
    master=f.reindex(columns=columns);st.dataframe(master,hide_index=True);download(master,'AMAFHH_presentation_master.csv')
    st.caption('Source IDs and award links are retained for audit. Original source files are not edited. Keep this export restricted to authorized management.')
