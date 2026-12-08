import unittest
from datetime import date
from bid_search import history, usaspending_api as usa
class HistoryTests(unittest.TestCase):
    def test_remote_totals(self):
        rows=[{'generated_internal_id':'a','Award Amount':100},{'generated_internal_id':'a','Award Amount':100},{'generated_internal_id':'b','Award Amount':300},{'generated_internal_id':'c','Award Amount':-1},{'generated_internal_id':'d','Award Amount':None}]
        self.assertEqual(history.remote_stats(rows)['average'],200)
        self.assertEqual(history.remote_stats(rows)['count'],2)
        self.assertIsNone(history.remote_stats([])['average'])
    def test_format(self):
        p={'results':[{'NAICS':{'code':'332216','description':'Tools'},'PSC':{'code':'5120','description':'Hand tools'}}],'messages':['Date notice']}
        row=usa.display_rows(p)[0];self.assertEqual(row['NAICS Code'],'332216');self.assertEqual(row['PSC Description'],'Hand tools');self.assertNotIn('NAICS',row);self.assertEqual(usa.readable_messages(p),['Date notice'])
    def test_date(self):
        with self.assertRaisesRegex(ValueError,'October 1, 2007'): usa.make_body('steel',usa.MODES[0],date(2006,1,1),date(2008,1,1))
