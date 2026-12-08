import unittest
from bid_search.research import sam_rows
class SamExtraction(unittest.TestCase):
 def test_documented_fields(self):
  r=sam_rows({'awardSummary':[{'contractId':{'piid':'TEST','modificationNumber':'0'},'coreData':{'solicitationId':'Q1'},'awardDetails':{'dates':{'dateSigned':'2026-01-01'},'dollars':{'actionObligation':'100','baseAndExercisedOptionsValue':'200'},'totalContractDollars':{'totalActionObligation':'300','totalBaseAndExercisedOptionsValue':'400'},'competitionInformation':{'numberOfOffersReceived':'10'},'awardeeData':{'awardeeHeader':{'awardeeName':'Example'}}}}]})[0]
  self.assertEqual((r['Date signed'],r['Offers received'],r['Exercised award value'],r['Action obligation'],r['Total obligated']),('2026-01-01',10,400,100,300))
 def test_action_only(self):
  r=sam_rows({'awardSummary':[{'contractId':{'piid':'X'},'awardDetails':{'dollars':{'baseAndExercisedOptionsValue':'0'},'competitionInformation':{'numberOfOffersReceived':'0'}}}]})[0]
  self.assertIsNone(r['Exercised award value']);self.assertEqual(r['Action exercised value'],0);self.assertEqual(r['Offers received'],0)
 def test_missing(self):
  r=sam_rows({'awardSummary':[{'contractId':{'piid':'X'}}]})[0];self.assertIsNone(r['Offers received']);self.assertIsNone(r['Date signed'])
  self.assertEqual(sam_rows({'awardSummary':[]}),[])
