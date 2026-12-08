import unittest,tempfile,urllib.error
from pathlib import Path
from datetime import date
from unittest.mock import patch
from bid_search import index,usaspending_api as usa
from search_engine_tests.test_search import write
class UpgradeTests(unittest.TestCase):
    def test_incremental(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);db=root/'data/bid_search/search.sqlite3'; folder=root/'data/input/sam'; a=folder/'a.csv'; b=folder/'b.csv'; fields=['NoticeId','Sol#','Title','Description','PostedDate']
            write(a,fields,[['N1','Q1','old pump','','2026-01-01']]);index._full_build(root,db)
            with patch.object(index,'read_rows',side_effect=AssertionError('unchanged should not read')):index.build(root,db)
            write(b,fields,[['N1','Q1','new compressor','','2026-02-01'],['N2','Q2','valve','','2026-01-01']]);orig=index.read_rows;seen=[]
            def track(p):seen.append(p);return orig(p)
            with patch.object(index,'read_rows',side_effect=track):index.build(root,db)
            self.assertEqual(seen,[b]);self.assertEqual(index.search('old pump',db=db)['SAM']['count'],0);self.assertEqual(index.search('new compressor',db=db)['SAM']['count'],1);self.assertEqual(index.search('valve',db=db)['SAM']['count'],1)
            bad=folder/'bad.csv';write(bad,['bad'],[['x']]);old=index.coverage(db);self.assertRaises(ValueError,index.build,root,db);self.assertEqual(index.coverage(db),old);bad.unlink()
            b.unlink();index.build(root,db);self.assertEqual(index.search('old pump',db=db)['SAM']['count'],1);self.assertEqual(index.search('valve',db=db)['SAM']['count'],0)
    def test_usa(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'usa.sqlite3';start=date(2021,12,3);end=date(2026,12,3);calls=[]
            def fake(body):calls.append(body);return {'results':[{'Award ID':'P1','generated_internal_id':'CONT_AWD_P1','Award Amount':100}], 'page_metadata':{'hasNext':True}}
            args=('pump',usa.MODES[0],start,end)
            self.assertRaises(ValueError,usa.lookup,*args,path=p,transport=fake);self.assertFalse(calls)
            payload,cached=usa.lookup(*args,confirmed=True,path=p,transport=fake);self.assertFalse(cached);self.assertEqual(calls[0]['filters']['keywords'],['pump']);self.assertEqual(calls[0]['filters']['award_type_codes'],list('ABCD'));self.assertIsNone(usa.display_rows(payload)[0]['Offers received'])
            self.assertTrue(usa.lookup(*args,confirmed=True,path=p,transport=fake)[1]);self.assertEqual(len(calls),1)
            usa.lookup(*args,page=2,confirmed=True,path=p,transport=fake);self.assertEqual(calls[-1]['page'],2)
            self.assertEqual(usa.make_body('P1',usa.MODES[1],start,end)['filters']['award_ids'],['"P1"'])
            def limited(body):raise urllib.error.HTTPError(usa.URL,429,'limited',{},None)
            self.assertRaises(ValueError,usa.lookup,'valve',usa.MODES[0],start,end,confirmed=True,path=p,transport=limited)
            self.assertRaises(ValueError,usa.lookup,'other',usa.MODES[0],start,end,confirmed=True,path=p,transport=fake)
