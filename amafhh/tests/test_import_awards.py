import sys,tempfile,json,unittest
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import import_awards as a
import company_config as cfg
class Test(unittest.TestCase):
 def test_import_reconcile(self):
  with tempfile.TemporaryDirectory() as tmp:
   a.DATA=Path(tmp); cfg.CONFIG=a.DATA/'company.json'; cfg.CONFIG.write_text(json.dumps({'legal_name':'AMAFHH, INC','uei':'ABCDEFGHIJKL'})); cfg.identity.cache_clear()
   a.folder().mkdir(parents=True)
   rows=[dict(contract_award_unique_key=f'K{i}',award_id_piid=f'P{i}',recipient_name='AMAFHH, INC',recipient_uei='ABCDEFGHIJKL',solicitation_identifier=f'Q{i}',action_date='2025-03-01' if i<4 else '2026-06-01',modification_number='0',current_total_value_of_award='100',total_dollars_obligated='50') for i in range(16)]
   rows.append(dict(rows[4],modification_number='P00001',action_date='2026-07-01',current_total_value_of_award='120'))
   rows.append(dict(rows[4],contract_award_unique_key='OTHER',recipient_uei='ZZZZZZZZZZZZ'))
   pd.DataFrame(rows).to_csv(a.folder()/'download.csv',index=False)
   b=pd.DataFrame([dict(bid_id=f'B{i}',agent='Agent',sol_key=f'Q{i}',bid_date='2026-05-01',status='Award Status Unknown',award_piid='',award_total=float('nan'),amount_source='',award_source='',award_date=pd.NaT) for i in range(4,16)])
   n=pd.DataFrame(columns=['is_award','award_number','sol_key','title']); n['is_award']=n['is_award'].astype(bool)
   o=a.overlay(b,n,{})
   self.assertEqual(len(a.read()[0]),16);self.assertEqual(o.status.eq('Won').sum(),12);self.assertEqual(o.iloc[0].award_total,120)
   reg=a.register(o,n);self.assertEqual(len(reg),16);self.assertEqual(reg.Reconciliation.str.contains('outside').sum(),4);self.assertEqual(reg.Agents.eq('Agent').sum(),12)
   cfg.identity.cache_clear()
if __name__=='__main__': unittest.main()
