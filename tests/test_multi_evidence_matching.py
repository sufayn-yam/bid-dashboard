import sys
from pathlib import Path
import pandas as pd
root=Path(sys.argv[1]);sys.path.insert(0,str(root))
from prep import build_usaspending as m
from core.award_quality import blocking_conflict
base=dict(bid_id='B1',sol_key='SPRRA126Q0033',sol_no='SPRRA126Q0033',office_code='SPRRA1',item_text='GUIDE BLADE NSN 5120-01-234-5678',psc='5120',naics='333611',bid_date=pd.Timestamp('2026-07-01'),first_posted=pd.Timestamp('2026-06-20'),gross_sales=14606)
def award(k,**kw):
 return dict(dict(award_key=k,piid='SPRRA126F0033',sol_key='',office_code='SPRRA1',desc_full='CONTROL UNIT APU NSN 2995-01-496-3686',psc='2995',naics='333611',award_date=pd.Timestamp('2026-03-16'),award_amount=9034737),**kw)
def match(bs,aa):return m.match(pd.DataFrame(bs),pd.DataFrame(aa))
wrong=award('wrong'); correct=award('correct',piid='SPRRA126P0099',sol_key='SPRRA126Q0034',desc_full=base['item_text'],psc='5120',award_date=pd.Timestamp('2026-06-25'),award_amount=13000)
assert match([base],[wrong]).empty
r=match([base],[wrong,correct]);assert r.award_key.tolist()==['correct'] and 'typo' in r.match_method.iloc[0]
exact=award('exact',sol_key=base['sol_key']); assert match([base],[wrong,correct,exact]).award_key.tolist()==['exact']
assert match([base],[correct,{**correct,'award_key':'another'}]).empty
assert match([base,{**base,'bid_id':'B2','sol_key':correct['sol_key']}],[correct]).bid_id.tolist()==['B2']
assert not blocking_conflict('Award predates first solicitation posting')
assert blocking_conflict('Award predates first solicitation posting; PSC mismatch')
assert m.near_id('SPRRA126Q0033','SPRRA126Q0303')
assert m.near_id('SPRRA126Q0033','SPRRA126Q033')
print('PASS: wrong award, typo recovery, internal date error, exact priority, ambiguity, known owner, isolated discrepancy, identifier edit variants')
