import sys,tempfile,time,json,unittest
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import live_awards as a
import company_config as cfg
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); a.DATA=Path(self.tmp.name); cfg.CONFIG=a.DATA/'company.json'; cfg.CONFIG.write_text(json.dumps({'legal_name':'AMAFHH, INC','uei':'ABCDEFGHIJKL'})); cfg.identity.cache_clear()
  self.path='awards/CONT_AWD_TEST/'
  self.detail={'category':'contract','piid':'TESTP','recipient':{'recipient_name':'AMAFHH INC','recipient_uei':'ABCDEFGHIJKL'},'latest_transaction_contract_data':{'solicitation_identifier':'TESTQ','number_of_offers_received':'10'},'base_exercised_options':1234.5,'total_obligation':100,'base_and_all_options':2000,'date_signed':'2026-09-01'}
 def tearDown(self): self.tmp.cleanup(); cfg.identity.cache_clear()
 def test_auth_cache(self):
  with self.assertRaises(ValueError): a.request(self.path,None,'s',transport=lambda *_:self.detail)
  self.assertEqual(a.count('s'),0)
  a.request(self.path,None,'s',True,lambda *_:self.detail)
  _,hit=a.request(self.path,None,'s',True,lambda *_:self.fail('cache should prevent request'))
  self.assertTrue(hit); self.assertEqual(a.count('s'),1); self.assertEqual(a.count('other'),0)
 def test_bad_schema(self):
  with self.assertRaises(ValueError): a.request(self.path,None,'s',True,lambda *_:{})
  self.assertEqual(a.count('s'),1);self.assertIsNone(a.cached(self.path))
 def test_overlay(self):
  a.request(self.path,None,'s',True,lambda *_:self.detail)
  b=pd.DataFrame([{'bid_id':'1','sol_key':'TESTQ','status':'Won','award_piid':'TESTP','award_source':'SAM.gov award notice','award_total':float('nan'),'winner_count':1,'winners':'AMAFHH INC','award_link':'','award_date':pd.NaT,'usa_offers':float('nan')},{'bid_id':'2','sol_key':'OTHERQ','status':'Award Status Unknown','award_piid':'','award_source':'','award_total':float('nan'),'winner_count':0,'winners':'','award_link':'','award_date':pd.NaT,'usa_offers':float('nan')}])
  n=pd.DataFrame(columns=['sol_key','is_award','title','award_number']);n['is_award']=n['is_award'].astype(bool)
  o=a.overlay(b,n,{})
  self.assertEqual(o.loc[0,'award_total'],1234.5);self.assertEqual(o.loc[0,'live_obligation'],100);self.assertEqual(o.loc[0,'usa_offers'],10);self.assertTrue(pd.isna(o.loc[1,'award_total']));self.assertIn('current exercised',o.loc[0,'amount_source'])
 def test_missing_exercised(self):
  self.detail['base_exercised_options']=None
  a.request(self.path,None,'s',True,lambda *_:self.detail)
  b=pd.DataFrame([{'bid_id':'1','sol_key':'TESTQ','status':'Award Status Unknown','award_piid':'','award_source':'','award_total':float('nan'),'winner_count':0,'winners':'','award_link':'','award_date':pd.NaT,'usa_offers':float('nan')}]);n=pd.DataFrame(columns=['sol_key','is_award','title','award_number']);n['is_award']=n['is_award'].astype(bool)
  o=a.overlay(b,n,{});self.assertEqual(o.loc[0,'status'],'Won');self.assertTrue(pd.isna(o.loc[0,'award_total']));self.assertEqual(o.loc[0,'live_obligation'],100)
 def test_batch_sixteen(self):
  from unittest.mock import patch
  rows=[{'Award ID':f'P{i}','Recipient Name':'AMAFHH INC','Recipient UEI':'ABCDEFGHIJKL','generated_internal_id':f'CONT_AWD_{i}','Award Amount':100+i} for i in range(16)]
  calls=[]; b=pd.DataFrame([{'bid_id':'B1','status':'Won','award_total':float('nan'),'award_piid':'P9','sol_key':'TESTQ'}])
  def mock(path,body):
   calls.append(path)
   if body is not None:
    self.assertEqual(body['filters']['recipient_search_text'],['ABCDEFGHIJKL']);self.assertIn('time_period',body['filters'])
    return {'results':rows,'page_metadata':{'hasNext':False}}
   return dict(self.detail,piid=path.split('_')[-1].strip('/'))
  with patch.object(a.time,'time',side_effect=iter(range(1000000,1100000,3)).__next__):
   sent,notes=a.run_batch(b,'batch',transport=mock,pause=lambda _:None)
   self.assertEqual(sent,5);self.assertEqual(len(calls),5);self.assertEqual(len(a.company_register(b,None)),16);self.assertEqual(len(a.details()),4);self.assertEqual(calls[1],'awards/CONT_AWD_9/')
   self.assertTrue(a.claim_auto_run());self.assertFalse(a.claim_auto_run())
   sent,_=a.run_batch(b,'batch',transport=mock,pause=lambda _:None);self.assertEqual(sent,5);self.assertEqual(len(a.details()),9)
 def test_503(self):
  import urllib.error
  b=pd.DataFrame(columns=['status','award_total','award_piid','sol_key'])
  def mock(path,body): raise urllib.error.HTTPError('https://api.usaspending.gov',503,'Unavailable',{},None)
  from unittest.mock import patch
  with patch.object(a.time,'time',side_effect=iter(range(1000000,1100000,3)).__next__):
   sent,notes=a.run_batch(b,'failure',transport=mock,pause=lambda _:None)
  self.assertEqual(sent,2); self.assertEqual(len(a.entries()),0)
  self.assertIn('503',' '.join(notes));self.assertEqual(len(a.candidates()),0)
if __name__=='__main__': unittest.main()
