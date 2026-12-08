from pathlib import Path
import tempfile, shutil, subprocess, sys, json, csv, types
import pandas as pd
src=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
 root=Path(d); app=root/'amafhh'; shutil.copytree(src,app); (app/'company.json').write_text(json.dumps({'legal_name':'AMAFHH TEST LLC','uei':'ABCDEFGHIJKL','verified_name_aliases':[]}))
 data=root/'data'; inp=data/'amafhh'/'input'; inp.mkdir(parents=True); sam=data/'input'/'sam'; sam.mkdir(parents=True); usa=data/'input'/'usaspending'; usa.mkdir(parents=True)
 sys.path.insert(0,str(app)); import company_config as cfg
 assert cfg.own_recipient('AMAFHH TEST, LLC') and not cfg.own_recipient('AMAFHH TEST LLC OTHER') and not cfg.own_recipient('AMAFHH TEST LLC','ZYXWVUTSRQPO') and cfg.own_recipient('another name','ABCDEFGHIJKL')
 from prep import build_data as bd, build_usaspending as bu
 bids=[]; notices=[]; awards=[]
 for i in range(1,5):
  sol=f'ABCDEF26Q000{i}'; name='AMAFHH TEST LLC' if i==1 else 'RIVAL LLC'; bids.append(dict(zip(['Bid ID','Solicitation Number','PORTAL','Item Description','Cost','Gross Sales','Gross Profit','DATE','Agent','Approved by','Internal Status'],[f'A{i}',sol,'SAM.GOV','TEST PUMP',80,100,20,'2026-01-01','Test','Test','Submitted'])))
  n=dict.fromkeys(bd.SAM_COLS,''); n.update({'NoticeId':f'N{i}','Title':'TEST PUMP','Sol#':sol,'Department/Ind.Agency':'TEST AGENCY','Office':'TEST','AAC Code':'ABCDEF','PostedDate':'2026-01-01','Type':'Solicitation','ResponseDeadLine':'2026-01-15','NaicsCode':'333914','ClassificationCode':'4320'}); notices.append(n)
  if i<=2:
   n=n.copy(); n.update({'NoticeId':f'W{i}','Type':'Award Notice','AwardNumber':f'ABCDEF26P000{i}','AwardDate':'2026-02-01','Award$':'95','Awardee':name});notices.append(n)
  if i<=3:
   a={v[0]:'' for v in bu.COLS.values()}; a.update({'contract_award_unique_key':f'K{i}','award_id_piid':f'ABCDEF26P000{i}','solicitation_identifier':sol if i<3 else '', 'recipient_name':name,'recipient_uei':'ABCDEFGHIJKL' if i==1 else 'ZYXWVUTSRQPO','action_date':'2026-02-01','modification_number':'0','federal_action_obligation':'95','current_total_value_of_award':'95','awarding_office_code':'ABCDEF','transaction_description':'TEST PUMP','number_of_offers_received':'4'}); awards.append(a)
 pd.DataFrame(bids).to_csv(inp/'Submitted_Bids.csv',index=False); pd.DataFrame(notices).to_csv(sam/'test.csv',index=False); pd.DataFrame(awards).to_csv(usa/'test.csv',index=False)
 # protect existing company output sentinel
 (data/'sam_bids.csv').write_text('YAM sentinel')
 for script in ['prep/build_data.py','prep/build_usaspending.py']:
  subprocess.run([sys.executable,str(app/script)],check=True,cwd=app)
 assert (data/'sam_bids.csv').read_text()=='YAM sentinel'
 r=pd.read_csv(data/'amafhh'/'bid_results.csv'); print(r[['bid_id','result','match_method']]); assert r.loc[r.bid_id=='A1','result'].iloc[0]=='Won'; assert r.loc[r.bid_id=='A2','result'].iloc[0]=='Lost'
 # mock Streamlit cache wrapper; exercise actual data loader without UI
 class Cache:
  def __call__(self, **kwargs):
   def dec(f):
    f.clear=lambda:None;return f
   return dec
 st=types.ModuleType('streamlit');st.cache_data=Cache();sys.modules['streamlit']=st
 from core import data as cd
 b,n,l=cd.get(); print(b[['bid_id','status','award_total']]); assert list(b.status.astype(str))==['Won','Lost','Lost','Award Status Unknown']
 cd.save_decisions({('A3','ABCDEF26P0003'):'Reject'}); b,_,_=cd.get(); assert b.loc[b.bid_id=='A3','status'].iloc[0]=='Award Status Unknown'
 cd.save_decisions({('A3','ABCDEF26P0003'):'Confirm'}); b,_,_=cd.get();assert b.loc[b.bid_id=='A3','status'].iloc[0]=='Lost'
 # no matching awards edge case
 empty=pd.DataFrame(columns=[v[0] for v in bu.COLS.values()]);empty.to_csv(usa/'test.csv',index=False);subprocess.run([sys.executable,str(app/'prep/build_usaspending.py')],check=True,cwd=app)
 b,_,_=cd.get(); assert b.loc[b.bid_id=='A4','status'].iloc[0]=='Award Status Unknown'
 print('PASS: isolated writes, identity, exact awards, unconfirmed/confirmed inference, empty USA archive.')
 # Missing and duplicate identifiers, non-SAM records and missing solicitation.
 extra=[]
 for original,sol,portal,item in [('', 'ABCDEF26Q0001','SAM.GOV','Missing ID'),('DUP','ABCDEF26Q0002','SAM.GOV','Duplicate 1'),('DUP','ABCDEF26Q0003','SAM.GOV','Duplicate 2'),('A1','STATE-ONLY','STATE','Excluded'),('', '', 'SAM.GOV','Missing solicitation'),('', 'ABCDEF26Q0004','OTHER','Exact SAM evidence')]:
  row=bids[0].copy();row.update({'Bid ID':original,'Solicitation Number':sol,'PORTAL':portal,'Item Description':item});extra.append(row)
 pd.DataFrame(bids+extra).to_csv(inp/'Submitted_Bids.csv',index=False)
 for script in ['prep/build_data.py','prep/build_usaspending.py']:
  subprocess.run([sys.executable,str(app/script)],check=True,cwd=app)
 q=pd.read_csv(data/'amafhh'/'sam_bids.csv',dtype=str).fillna(''); assert len(q)==9 and q.bid_id.is_unique and 'Excluded' not in set(q.item)
 assert q.loc[q.item=='TEST PUMP','bid_id'].tolist()==['A1','A2','A3','A4']
 assert q.loc[q.item.str.startswith('Duplicate'),'source_bid_id'].tolist()==['DUP','DUP']
 assert q.loc[q.item=='Missing ID','data_flag'].iloc[0].startswith('Missing source Bid ID')
 assert q.loc[q.item=='Missing solicitation','sol_key'].iloc[0]==''
 before=q.bid_id.tolist(); subprocess.run([sys.executable,str(app/'prep/build_data.py')],check=True,cwd=app); assert pd.read_csv(data/'amafhh'/'sam_bids.csv').bid_id.tolist()==before
 print('PASS: missing IDs, duplicate IDs, non-SAM exclusion, exact SAM archive override, missing solicitation, stable repeat keys.')
 # Confirmed no-award evidence and expiry; known awards never overridden.
 today=pd.Timestamp.today().normalize()
 evidence=pd.DataFrame([{'solicitation_number':'ABCDEF26Q0004','confirmed_date':today.strftime('%Y-%m-%d'),'source':'Synthetic official notice','evidence_text':'Award decision has not been made.'},{'solicitation_number':'ABCDEF26Q0001','confirmed_date':today.strftime('%Y-%m-%d'),'source':'Synthetic official notice','evidence_text':'Not awarded'}])
 ep=data/'amafhh'/'not_awarded_evidence.csv'; evidence.to_csv(ep,index=False)
 b,_,_=cd.get(); assert b.loc[b.bid_id=='A4','status'].iloc[0]=='Not Awarded Yet'; assert b.loc[b.bid_id=='A1','status'].iloc[0]=='Won'
 evidence['confirmed_date']=(today-pd.Timedelta(days=15)).strftime('%Y-%m-%d');evidence.to_csv(ep,index=False)
 b,_,_=cd.get(); assert b.loc[b.bid_id=='A4','status'].iloc[0]=='Award Status Unknown'; assert b.loc[b.bid_id=='A4','unknown_category'].iloc[0]
 assert len(cd.STATUS_ORDER)==6
 print('PASS: six statuses, confirmed evidence, expiration, award precedence.')
