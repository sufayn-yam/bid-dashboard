import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import unittest
import pandas as pd
from core.presentation_master import build,summary,grouped,eligible
class TestPresentation(unittest.TestCase):
 def test_metrics(self):
  b=pd.DataFrame({'bid_id':[str(i) for i in range(25)],'agent':['A']*25,'status':['Won']*5+['Lost']*16+['Cancelled','Open','Award Status Unknown','Not Awarded Yet'],'gross_sales':[104]*25,'award_total':[100]*25,'price_gap_pct':[4]*25,'gross_profit':[10]*25,'offers_received':[7]*25,'award_piid':[str(i) for i in range(25)],'bid_date':['2026-01-01']*25,'deadline':['2026-01-05']*25})
  b.loc[5,'price_gap_pct']=5;b.loc[6,'price_gap_pct']=-1;b.loc[7,'price_review']='scope';b.loc[8,'award_quality']='conflict';b.loc[9,'price_gap_pct']=0
  b.loc[1,'award_piid']='0'
  s=pd.DataFrame({'bid_id':['5','6'],'loss_code':['PRICE','COMPLIANCE'],'loss_evidence':['debrief','']})
  f=build(b,s);r=summary(f)
  self.assertEqual((r['bids'],r['wins'],r['losses'],r['decided'],r['near_misses']),(25,5,16,21,12))
  self.assertAlmostEqual(r['win_rate'],500/21);self.assertEqual(r['known_award_value'],300)
  self.assertEqual(f.loc[5,'loss_code'],'PRICE');self.assertEqual(f.loc[6,'loss_code'],'UNKNOWN');self.assertEqual(f.loc[0,'days_early'],4);self.assertEqual(len(eligible(f)),1);self.assertEqual(grouped(f,'agent').decided.sum(),21)
  self.assertEqual(f.loc[0,'competition_band'],'High (7+)')
 def test_duplicate(self):
  with self.assertRaises(ValueError):build(pd.DataFrame({'bid_id':['x','x']}))
 def test_no_decisions(self):
  f=build(pd.DataFrame({'bid_id':['x'],'status':['Open']}));self.assertTrue(pd.isna(summary(f)['win_rate']));self.assertEqual(len(eligible(f)),0)
if __name__=='__main__':unittest.main()
