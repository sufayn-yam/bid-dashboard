import unittest,tempfile
from pathlib import Path
from bid_search import offer_kpis as k
class OfferTests(unittest.TestCase):
 def test_batch(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'db'; calls=[]
   def lookup(uid,confirmed):
    self.assertTrue(confirmed);calls.append(uid);return (None if uid.endswith('B') else 7),False
   ids=['CONT_A','CONT_B','CONT_A','CONT_C']
   self.assertEqual(k.enrich_batch(ids,lookup,p,limit=2,delay=0),2)
   self.assertEqual(k.enrich_batch(ids,lookup,p,delay=0),1)
   self.assertEqual(k.saved(p),{'CONT_A':7,'CONT_B':None,'CONT_C':7});self.assertEqual(len(calls),3)
 def test_partial_failure(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'db'
   def lookup(uid,confirmed):
    if uid.endswith('B'):raise ValueError('429')
    return 4,False
   with self.assertRaises(ValueError):k.enrich_batch(['CONT_A','CONT_B'],lookup,p,delay=0)
   self.assertEqual(k.saved(p),{'CONT_A':4})
 def test_metrics(self):
  m=k.metrics([{'Offers received':n} for n in [None,0,1,5,21]])
  self.assertEqual((m['known'],m['missing'],m['median'],m['single'],m['coverage']),(4,1,3,1,80));self.assertEqual(sum(x['Records'] for x in m['distribution']),4)
