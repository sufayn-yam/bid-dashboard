import unittest,tempfile,sqlite3
from pathlib import Path
from bid_search import research,usaspending_api as usa,sam_api
from datetime import date
class TestResearch(unittest.TestCase):
 def test_pages(self):
  a={'generated_internal_id':'a','Award Amount':100}; b={'generated_internal_id':'b','Award Amount':200}
  self.assertEqual(research.unique_remote([[a,b],[a]]),[a,b]);self.assertEqual(research.stats([100,200,None,-4])['average'],150)
 def test_offers_detail_cache(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'state'; calls=[]
   def fake(uid):calls.append(uid);return {'latest_transaction_contract_data':{'number_of_offers_received':'7'}}
   with self.assertRaises(ValueError):usa.award_offers('CONT_AWD_A',path=p,transport=fake)
   self.assertEqual(usa.award_offers('CONT_AWD_A',True,p,fake),(7,False));self.assertEqual(usa.award_offers('CONT_AWD_A',True,p,fake),(7,True));self.assertEqual(len(calls),1)
 def test_exact_local(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'local'; c=sqlite3.connect(p);c.execute('create table records(kind,uid,offers)');c.execute("insert into records values('Award','CONT_AWD_A',8)");c.commit();c.close()
   self.assertEqual(research.enriched([{'generated_internal_id':'CONT_AWD_A'}],db=p)[0]['Offers received'],8)
   self.assertIsNone(research.enriched([{'generated_internal_id':'B'}],db=p)[0]['Offers received'])
 def test_sam(self):
  r=research.sam_rows({'awardSummary':[{'contractId':{'piid':'A'},'awardDetails':{'competitionInformation':{'numberOfOffersReceived':'12'},'totalContractDollars':{'totalActionObligation':'99'}}}]})
  self.assertEqual(r[0]['Offers received'],12);self.assertEqual(r[0]['Total obligated'],99.0)
  self.assertNotIn('format',sam_api.make_params('Contract awards','X','Solicitation / PIID',date.today(),date.today()))
 def test_competition(self):
  s=research.competition([{'Offers received':None},{'Offers received':0},{'Offers received':6}]);self.assertEqual((s['known'],s['total'],s['median']),(2,3,3))
