import tempfile,unittest,csv,io
from pathlib import Path
from bid_search import index,explore
from test_search import write
class ExploreTests(unittest.TestCase):
    def test_pages_and_population(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);db=root/'index.sqlite3'
            write(root/'data/input/usaspending/a.csv',['contract_award_unique_key','award_id_piid','solicitation_identifier','prime_award_base_transaction_description','action_date','recipient_name','current_total_value_of_award','number_of_offers_received','awarding_agency_name'],[[f'A{i}',f'P{i}',f'S{i//2}','Steel pipe','2026-01-01','Vendor A' if i<60 else 'Vendor B',str(i),'' if i<60 else '4','Army'] for i in range(121)])
            index.build(root,db);a=('steel','Keyword','2025-01-01','2026-12-31','Award');s=explore.summary(*a,db=db)
            self.assertEqual(s['count'],121);self.assertEqual(s['solicitations'],61);self.assertEqual(s['offers_known'],61);self.assertEqual(s['top_recipients'][0]['n'],61)
            pages=[explore.page(*a,sort='Highest value',offset=i,db=db) for i in (0,50,100)]
            self.assertEqual([len(p) for p in pages],[50,50,21]);self.assertEqual(len({r['uid'] for p in pages for r in p}),121);self.assertEqual(pages[0][0]['amount'],120)
            f={'recipient':'Vendor B','minimum':100};self.assertEqual(explore.summary(*a,f,db)['count'],21)
            self.assertEqual(len(list(csv.DictReader(io.StringIO(explore.export(*a,f,db=db).decode('utf-8-sig'))))),21)
            self.assertEqual(explore.summary('P120','Solicitation / PIID',*a[2:],db=db)['count'],1)
