import unittest
from bid_search.decision import assess
class DecisionTests(unittest.TestCase):
    def test_rules(self):
        checks={'Eligibility':'Passes','Delivery':'Passes'}
        r=assess(3200,100,8,3650,checks)
        self.assertEqual(r['status'],'GO'); self.assertAlmostEqual(r['selling'],3586.95652,places=4); self.assertAlmostEqual(r['max_supplier'],3258)
        self.assertEqual(assess(3200,100,8,0,checks)['status'],'HOLD')
        self.assertEqual(assess(4000,100,8,3650,checks)['status'],'HOLD')
        self.assertEqual(assess(3200,100,8,3650,{'Eligibility':'Fails'})['status'],'NO-GO')
        self.assertEqual(assess(3200,100,8,3650,{'Eligibility':'Unknown'})['status'],'HOLD')
