import sys,tempfile,json,unittest
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import import_awards as a
import company_config as cfg
class Test(unittest.TestCase):
 def test_missing_sol(self):
  with tempfile.TemporaryDirectory() as tmp:
   a.DATA=Path(tmp); cfg.CONFIG=a.DATA/'company.json'; cfg.CONFIG.write_text(json.dumps({'legal_name':'AMAFHH, INC','uei':'ABCDEFGHIJKL'})); cfg.identity.cache_clear(); a.folder().mkdir(parents=True)
   pd.DataFrame([{'Award ID':f'P{i}','Recipient Name':'AMAFHH, INC','Awarding Agency':'Army','Start Date':'2025-03-01' if i<4 else '2026-06-01','Award Amount':100,'Solicitation Number':f'Q{i}' if 4<=i<9 else ''} for i in range(16)]).to_csv(a.folder()/'export.csv',index=False)
   cache=a.DATA/'research';cache.mkdir();pd.DataFrame([{'contract_award_unique_key':'K9','award_id_piid':'P9','recipient_name':'AMAFHH, INC','awarding_agency_name':'Army','solicitation_identifier':'Q9','action_date':'2026-06-01','modification_number':'0','current_total_value_of_award':120,'evidence_source':'Local USAspending archive: test.csv'}]).to_csv(cache/'local_company_awards.csv',index=False)
   b=pd.DataFrame([dict(bid_id=f'B{i}',agent='Agent',sol_key=f'Q{i}',bid_date='2026-05-01',status='Award Status Unknown',award_piid='',award_total=float('nan'),amount_source='',award_source='',award_date=pd.NaT) for i in range(4,16)])
   o=a.overlay(b,None,{});reg=a.register(o)
   self.assertEqual(len(reg),16); self.assertEqual(o.status.eq('Won').sum(),6);self.assertEqual(reg.Reconciliation.str.contains('outside').sum(),4); self.assertEqual(reg.loc[reg.PIID.eq('P9'),'Exercised value'].iloc[0],120);self.assertEqual(reg.Agents.eq('Not verified').sum(),10)
   cfg.identity.cache_clear()
if __name__=='__main__': unittest.main()
