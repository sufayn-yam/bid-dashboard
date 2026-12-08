"""Offline company-wide archive scan. Never writes shared sources or calls APIs."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from company_config import DATA, USA_SOURCE, SAM_SOURCE, identity, normalized
from core.names import clean_awardee

def scan():
    legal,names,uei=identity(); found=[]; errors=[]; files=0
    cols={'contract_award_unique_key','award_id_piid','recipient_name','recipient_name_raw','recipient_uei','awarding_agency_name','awarding_sub_agency_name','solicitation_identifier','action_date','modification_number','current_total_value_of_award','base_and_exercised_options_value','total_dollars_obligated','potential_total_value_of_award','number_of_offers_received','prime_award_base_transaction_description','transaction_description','usaspending_permalink','initial_date_signed','period_of_performance_start_date'}
    for p in sorted(USA_SOURCE.rglob('*.csv')):
        try:
            for d in pd.read_csv(p,usecols=lambda c:c.strip().lower() in cols,dtype=str,keep_default_na=False,chunksize=100000,encoding_errors='replace'):
                d.columns=d.columns.str.strip().str.lower()
                if 'award_id_piid' not in d: continue
                n=d.get('recipient_name',d.get('recipient_name_raw',pd.Series('',index=d.index))).map(normalized)
                u=d.get('recipient_uei',pd.Series('',index=d.index)).str.strip().str.upper()
                mask=n.isin(names)
                if uei: mask=mask.where(~u.str.fullmatch('[A-Z0-9]{12}'),u.eq(uei))
                hit=d[mask & d.award_id_piid.ne('')].copy()
                if not hit.empty:
                    hit['evidence_source']='Local USAspending archive: '+str(p.relative_to(USA_SOURCE)); found.append(hit)
            files+=1; print('Scanned',p.name,flush=True)
        except Exception as e: errors.append(f'{p}: {e}')
    # SAM award notices: exact awardee name only; never infer from description.
    mapping={'AwardNumber':'award_id_piid','Awardee':'recipient_name','Sol#':'solicitation_identifier','AwardDate':'award_date','Award$':'notice_award_amount','Title':'award_description','Department/Ind.Agency':'awarding_agency_name','Sub-Tier':'awarding_sub_agency_name','Link':'usaspending_permalink'}
    for p in sorted(SAM_SOURCE.rglob('*.csv')):
        try:
            for d in pd.read_csv(p,usecols=lambda c:c in set(mapping)|{'Type'},dtype=str,keep_default_na=False,chunksize=100000,encoding_errors='replace'):
                if not {'AwardNumber','Awardee','Type'}.issubset(d.columns): continue
                mask=d.Awardee.map(lambda x: normalized(clean_awardee(x))).isin(names)&d.Type.str.contains('award',case=False)&~d.Type.str.contains('cancel',case=False)&d.AwardNumber.ne('')
                hit=d[mask].rename(columns=mapping).copy()
                if not hit.empty:
                    hit['recipient_name']=hit['recipient_name'].map(clean_awardee)
                    hit['evidence_source']='Local SAM.gov award notice: '+str(p.relative_to(SAM_SOURCE)); found.append(hit)
            files+=1; print('Scanned',p.name,flush=True)
        except Exception as e: errors.append(f'{p}: {e}')
    out=DATA/'research'/'local_company_awards.csv'; out.parent.mkdir(parents=True,exist_ok=True)
    if errors:
        print('\n'.join(errors)); raise SystemExit('Scan incomplete; previous scan preserved.')
    d=pd.concat(found,ignore_index=True) if found else pd.DataFrame(columns=['award_id_piid','recipient_name'])
    tmp=out.with_suffix('.tmp'); d.to_csv(tmp,index=False); tmp.replace(out)
    print(f'Scanned {files} files; saved {len(d)} evidence rows (not unique contracts). Zero API calls.')
if __name__=='__main__': scan()
