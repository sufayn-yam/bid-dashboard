import unittest,tempfile
from pathlib import Path
from datetime import date
from bid_search import batch,usaspending_api as usa
class BatchTests(unittest.TestCase):
 def test_resume_and_count(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'saved';sig=('steel',usa.MODES[0],date(2025,1,1),date(2025,12,1));calls=[]
   def fake(*args,**kw):
    if kw.get('count_only'):return {'results':{'contracts':150}},False
    page=kw['page'];calls.append(page)
    if page==2 and calls.count(2)==1:raise ValueError('Interrupted')
    return {'results':[{'generated_internal_id':str(i)} for i in range((page-1)*100,min(page*100,150))],'page_metadata':{'hasNext':page==1}},False
   self.assertEqual(batch.count(sig,p,fake),150)
   with self.assertRaises(ValueError):batch.retrieve(sig,p,fake,delay=0)
   self.assertEqual(batch.state(sig,p)['retrieved'],100)
   self.assertEqual(batch.retrieve(sig,p,fake,delay=0)['retrieved'],150)
   self.assertEqual(len(batch.rows(sig,p)),150);self.assertEqual(calls,[1,2,2])
 def test_early_end(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'saved';sig=('steel',usa.MODES[0],date(2025,1,1),date(2025,12,1))
   def fake(*a,**kw):return ({'results':{'contracts':2}} if kw.get('count_only') else {'results':[{'generated_internal_id':'1'}],'page_metadata':{'hasNext':False}}),False
   batch.count(sig,p,fake);s=batch.retrieve(sig,p,fake,delay=0);self.assertEqual(s['retrieved'],1);self.assertTrue(s['stopped'])
 def test_count_transport(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'state';args=('steel',usa.MODES[0],date(2025,1,1),date(2025,12,1))
   def fake(body):self.assertNotIn('page',body);return {'results':{'contracts':9}}
   self.assertEqual(usa.lookup(*args,confirmed=True,path=p,transport=fake,count_only=True)[0]['results']['contracts'],9)
