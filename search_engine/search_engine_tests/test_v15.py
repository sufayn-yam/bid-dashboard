import unittest,tempfile
from datetime import date
from pathlib import Path
from bid_search import sam_api,research
class V15(unittest.TestCase):
 def test_request(self):
  p=sam_api.make_params('Contract awards','Centrifugal Pump','Keyword',date(2021,12,3),date(2026,12,3),'4320','333914')
  self.assertNotIn('includeSections',p);self.assertEqual(p['dateSigned'],'[12/03/2021,12/03/2026]');self.assertEqual(p['modificationNumber'],'0');self.assertEqual(p['productOrServiceType'],'PRODUCT');self.assertEqual(p['productOrServiceCode'],'4320');self.assertEqual(p['naicsCode'],'333914')
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'cache.db'; calls=[]
   def fake(e,p):calls.append(p);return {'awardSummary':[],'totalRecords':'0'}
   for _ in range(2):sam_api.lookup('Contract awards',p,True,path,fake,(True,'test-secret',5))
   self.assertEqual(len(calls),1)
 def test_relevance(self):
  r={'PIID':'A','Subtier code':'X','Award type':'AWARD','Modification':'0','Description':'CENTRIFUGAL PUMP','Product/service':'PRODUCT'}
  self.assertEqual(research.sam_verified([r,r,dict(r,Modification='P00002'),dict(r,Description='maintenance'),dict(r,**{'Product/service':'SERVICE'})],'Centrifugal Pump','Keyword'),[r])
  self.assertEqual(research.sam_verified([r],'A','Award PIID'),[r])
 def test_partial(self):
  r=research.sam_rows({'awardSummary':[{'contractId':{'piid':'X'},'awardDetails':{'awardeeData':{'awardeeHeader':{'awardeeName':'Test'}}}}]})[0]
  self.assertEqual(r['Recipient'],'Test');self.assertIsNone(r['Offers received']);self.assertIsNone(r['Exercised award value'])
