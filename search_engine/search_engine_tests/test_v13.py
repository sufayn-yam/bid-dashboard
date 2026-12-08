import unittest,tempfile,sqlite3
from pathlib import Path
from datetime import date
from bid_search import company,research,sam_api,usaspending_api as usa,batch
from search_engine_tests.test_search import write
class ApiFirst(unittest.TestCase):
 def test_no_index(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); p=root/'missing.sqlite3'
   self.assertIsNone(research.enriched([{'generated_internal_id':'CONT_X'}],db=p)[0]['Offers received']);self.assertFalse(p.exists())
   write(root/'data/sam_bids.csv',['bid_id','sol_no','item','bid_date','gross_sales','cost','agent'],[['B1','Q1','Hydraulic Pump','2026-01-01','900','800','A']]);write(root/'data/bid_results.csv',['bid_id','result'],[['B1','Won']])
   rows=company.matching('hydraulic pump','Keyword','2025-01-01','2026-12-03',root);self.assertEqual(len(rows),1);self.assertEqual(rows[0]['status'],'Won')
 def test_no_daily_cap(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'api.db'; end=date.today();start=usa.five_year_start(end)
   for n in range(31):usa.lookup('pump '+str(n),usa.MODES[0],start,end,confirmed=True,path=p,transport=lambda b:{'results':[],'page_metadata':{'hasNext':False}})
   with sqlite3.connect(p) as c:self.assertEqual(c.execute('select count(*) from usage').fetchone()[0],31)
 def test_sam_modes(self):
  for mode,field in [('Keyword','q'),('Award PIID','piid'),('Solicitation / PIID','solicitationID'),('NSN / Part number','q')]:
   p=sam_api.make_params('Contract awards','X',mode,date.today(),date.today());self.assertEqual(p[field],'X');self.assertNotIn('includeSections',p)
 def test_batch_beyond_ten(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'db';sig=('pump',usa.MODES[0],date(2025,1,1),date(2025,12,1))
   def fake(*a,**kw):
    if kw.get('count_only'):return {'results':{'contracts':1101}},False
    page=kw['page'];return {'results':[{'generated_internal_id':str(i)} for i in range((page-1)*100,min(page*100,1101))],'page_metadata':{'hasNext':page<12}},False
   batch.count(sig,p,fake);self.assertEqual(batch.retrieve(sig,p,fake,delay=0)['retrieved'],1101)
