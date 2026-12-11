from pathlib import Path
from datetime import datetime
import re
import streamlit as st
from core.submitted_quality import read_source, sam_keys, audit, grouped_report, display_names
from core.submitted_quality_excel import export_excel, agent_excel_zip
ROOT=Path(__file__).resolve().parents[1]
# Support both the main dashboard and a nested AMAFHH dashboard.
company_dirs = [ROOT/'data/amafhh', ROOT.parent/'data/amafhh']
company_dir = next((d for d in company_dirs if (d/'input/Submitted_Bids.xlsx').is_file()),
                   next((d for d in company_dirs if (d/'input/Submitted_Bids.csv').is_file()),
                        next((d for d in company_dirs if d.is_dir()), company_dirs[0])))
workbook=company_dir/'input/Submitted_Bids.xlsx'
legacy_csv=company_dir/'input/Submitted_Bids.csv'
source=workbook if workbook.is_file() else legacy_csv
notices=company_dir/'sam_records.csv'
st.title('Submitted Bid Quality')
st.caption('AMAFHH audit v1.2 · Excel-first source')
st.caption('Original SAM.gov submitted records • Agent and Team Lead accountability • read-only')
if not source.exists():
    st.error(f'Original submitted bids file not found. Checked: {workbook} and {legacy_csv}'); st.stop()
st.caption(f'Audit source: {source}')
if not notices.exists(): st.warning('Local SAM notices missing: explicit SAM.gov portal labels only.')
@st.cache_data(show_spinner=False)
def load_amafhh_audit_v12(src,stamp,npath,nstamp):
    return audit(read_source(src),sam_keys(npath))
if st.button('Refresh audit'): load_amafhh_audit_v12.clear()
try:
    bids,flags=load_amafhh_audit_v12(str(source),source.stat().st_mtime_ns,str(notices),notices.stat().st_mtime_ns if notices.exists() else 0)
except Exception as e:
    st.error(f'Cannot audit source: {e}'); st.stop()
if bids.empty:
    st.info('No submitted SAM.gov records found in the source file. Check that the file contains data and the portal labels are correct.')
    st.stop()
st.caption('Source modified: '+datetime.fromtimestamp(source.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')+ (' | Source row is the actual Excel worksheet row.' if source.suffix.lower()=='.xlsx' else ' | Source row is the CSV record number, including the header.'))
# Eligibility uses the full SAM.gov scope, before either UI filter.
agent_counts=display_names(bids['Agent'], 'Agent').value_counts()
eligible=agent_counts[agent_counts.ge(20)].index.difference(['Missing agent'])
excluded=agent_counts[~agent_counts.index.isin(eligible)]
bids=bids[display_names(bids['Agent'], 'Agent').isin(eligible)].copy()
flags=flags[flags['Source row'].isin(bids['Source row'])].copy()
st.caption(f'Minimum 20 submitted SAM.gov records per named agent, before filters. {len(eligible)} eligible agents; {int(excluded.sum())} records excluded from KPIs and downloads.')
a,b=st.columns(2)
with a: agents=st.multiselect('Agent',sorted(display_names(bids['Agent'], 'Agent').unique()),key='amafhh_audit_agents_v11')
with b: leads=st.multiselect('Team Lead (Approved by)',sorted(display_names(bids['Approved by'], 'Approved by').unique()),key='amafhh_audit_leads_v11')
selected=bids.copy()
if agents: selected=selected[display_names(selected['Agent'], 'Agent').isin(agents)]
if leads: selected=selected[display_names(selected['Approved by'], 'Approved by').isin(leads)]
f=flags[flags['Source row'].isin(selected['Source row'])].sort_values(['Agent','Source row','Field'])
m=f[f.Flag.eq('Missing value')]
a,b,c,d,e=st.columns(5)
a.metric('SAM.gov records',len(selected)); b.metric('Incomplete records',m['Source row'].nunique()); c.metric('Missing cells',len(m)); d.metric('Missing team leads',len(m[m.Field.eq('Approved by')])); e.metric('Duplicate / repeat rows',f[f.Flag.isin(['Duplicate Bid ID','Repeated solicitation','Exact duplicate'])]['Source row'].nunique())
st.caption('Both filters combine. Empty selection means all. Approved by is mandatory. Missing team lead means unknown, not assigned to any named lead.')
st.subheader('Missing information by field')
if not m.empty: st.bar_chart(m.groupby('Field').size().sort_values(ascending=False),horizontal=True,x_label='Missing cells',y_label='Field')
for group,col in [('Agent','Agent'),('Team Lead','Approved by')]:
    st.subheader(group+' summary')
    summary=selected.groupby(display_names(selected[col], col)).size().rename('Submitted records').to_frame()
    summary['Incomplete records']=m.groupby(display_names(m[col], col))['Source row'].nunique()
    summary['Missing cells']=m.groupby(display_names(m[col], col)).size()
    summary['Missing team lead']=m[m.Field.eq('Approved by')].groupby(display_names(m.loc[m.Field.eq('Approved by'),col], col)).size()
    summary['Flagged records']=f.groupby(display_names(f[col], col))['Source row'].nunique()
    summary=summary.fillna(0).astype(int)
    summary['Complete records (%)']=(100*(1-summary['Incomplete records']/summary['Submitted records'])).round(1)
    st.dataframe(summary.reset_index().rename(columns={col:group}),width='stretch',hide_index=True)
st.subheader('Correction report')
report=grouped_report(f)
st.caption(f'{len(f):,} flags across {len(report):,} source records. All flag types included; one row per original record. Repeated solicitations may be legitimate revisions.')
st.dataframe(report,width='stretch',hide_index=True)
def slug(values): return '_'.join(re.sub(r'[^A-Za-z0-9_-]','_',v) for v in values)[:120] or 'All'
name=f'AMAFHH_Agent_{slug(agents)}_Lead_{slug(leads)}_Correction_Report.xlsx'
st.download_button('Download filtered correction report (Excel)',export_excel(report),name,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',disabled=f.empty)
st.subheader('Bulk correction reports')
st.caption('Agent ZIP respects selected team leads, but includes all agents. Team Lead ZIP respects selected agents, but includes all team leads, including missing team leads. Clear both filters for company-wide exports.')
by_agent=flags[display_names(flags['Approved by'], 'Approved by').isin(leads)] if leads else flags
by_lead=flags[display_names(flags['Agent'], 'Agent').isin(agents)] if agents else flags
x,y=st.columns(2)
with x: st.download_button('Download all agent reports (ZIP)',agent_excel_zip(by_agent),'AMAFHH_All_Agents_Correction_Reports.zip','application/zip',disabled=by_agent.empty)
with y: st.download_button('Download all team lead reports (ZIP)',agent_excel_zip(by_lead,'Approved by'),'AMAFHH_All_Team_Leads_Correction_Reports.zip','application/zip',disabled=by_lead.empty)
with st.expander('Original source records for selected flags'):
    st.dataframe(selected[selected['Source row'].isin(f['Source row'])],width='stretch',hide_index=True)
st.subheader('Agents excluded from the audit')
st.caption('Agents with fewer than 20 submitted SAM.gov records (or missing agent name). Counts are from the full SAM.gov scope, regardless of filters.')
if excluded.empty:
    st.info('No excluded agents.')
else:
    st.dataframe(excluded.rename('Total submitted SAM.gov records').rename_axis('Agent').reset_index(),width='stretch',hide_index=True)
st.caption('Financial suggestions are arithmetic candidates only. Missing approvals are never inferred from another bid. No original records are changed.')
