import csv, tempfile, unittest, sqlite3, urllib.error
from pathlib import Path
from datetime import date
from bid_search import index,sam_api

def write(p,fields,rows):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f); w.writerow(fields); w.writerows(rows)
class SearchTests(unittest.TestCase):
    def test_index(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); db=root/'data'/'bid_search'/'search.sqlite3'; sam=root/'data/input/sam/a.csv'; award=root/'data/input/usaspending/FY2026/a.csv'; bid=root/'data/sam_bids.csv'
            write(sam,['NoticeId','Sol#','Title','Description','PostedDate'],[['N1','W-123','Air compressor','Part VF-0223, NSN 2640-01-563-1421','2026-01-01'],['N1','W-123','Air compressor revised','Part VF-0223, NSN 2640-01-563-1421','2026-02-01']])
            write(award,['contract_award_unique_key','award_id_piid','solicitation_identifier','prime_award_base_transaction_description','action_date','recipient_name','current_total_value_of_award','number_of_offers_received'],[['A1','P123','W123','Air compressor VF-0223','2026-03-01','Vendor A','1000',''],['A1','P123','W123','Air compressor VF-0223','2026-04-01','Vendor A','1200','3'],['A2','P123','W123','Air compressor','2026-03-01','Vendor B','2000','']])
            write(bid,['bid_id','sol_no','item','bid_date','gross_sales','cost','agent'],[['B1','W123','Air compressor','2026-02-01','900','800','Agent']]); write(root/'data/bid_results.csv',['bid_id','result'],[['B1','Lost']])
            index.build(root,db); result=index.search('air compressor',db=db); self.assertEqual([x['count'] for x in result.values()],[1,2,1]); self.assertEqual(result['Our bid']['rows'][0]['status'],'Lost')
            self.assertEqual(index.search('W-123','Solicitation / PIID',db=db)['Award']['count'],2); self.assertEqual(index.search('VF0223','NSN / Part number',db=db)['SAM']['count'],1); self.assertEqual(index.search('2640015631421','NSN / Part number',db=db)['SAM']['count'],1)
            self.assertEqual(index.search('air compressor',start='2025-01-01',end='2025-12-31',db=db)['SAM']['count'],0)
            self.assertEqual(index.search('air OR "compressor"',db=db)['SAM']['count'],0)
            self.assertEqual(index.coverage(db)[1],index.fingerprint(root)); self.assertEqual(next(x['amount'] for x in index.search('air compressor',db=db)['Award']['rows'] if x['uid']=='A1'),1200)
            write(sam,['bad'],[['x']]); old=db.read_bytes(); self.assertRaises(ValueError,index.build,root,db); self.assertEqual(old,db.read_bytes())
    def test_api(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'state.sqlite3'; cfg=(True,'secret-key',1); params=sam_api.make_params('Opportunities','pump','Keyword',date(2026,1,1),date(2026,12,1)); calls=[]
            def fake(e,x): calls.append(x); return {'api_key':'secret-key','url':'x?api_key=secret-key','ok':True}
            self.assertRaises(ValueError,sam_api.lookup,'Opportunities',params,False,p,fake,cfg); self.assertEqual(len(calls),0)
            a,cached=sam_api.lookup('Opportunities',params,True,p,fake,cfg); self.assertFalse(cached); self.assertNotIn('secret-key',str(a)); self.assertEqual(sam_api.usage(p),1)
            a,cached=sam_api.lookup('Opportunities',params,True,p,fake,cfg); self.assertTrue(cached); self.assertEqual(len(calls),1)
            self.assertRaises(ValueError,sam_api.lookup,'Opportunities',dict(params,title='other'),True,p,fake,cfg)
            self.assertRaises(ValueError,sam_api.make_params,'Opportunities','pump','Keyword',date(2020,1,1),date(2026,1,1))
            p2=Path(t)/'other.sqlite3'
            def limited(*a): raise urllib.error.HTTPError('https://example.invalid',429,'limited',{},None)
            self.assertRaises(ValueError,sam_api.lookup,'Opportunities',params,True,p2,limited,(True,'secret-key',5)); self.assertRaises(ValueError,sam_api.lookup,'Opportunities',params,True,p2,fake,(True,'secret-key',5))
if __name__=='__main__':unittest.main()
