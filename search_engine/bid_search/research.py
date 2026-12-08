"""Read-only evidence integration. Never equates obligations with exercised award value."""
import statistics, math, re
from contextlib import closing
from . import index, explore
from .history import positive

def offers(v):
    try:
        n=float(v)
        return int(n) if math.isfinite(n) and n>=0 and n.is_integer() else None
    except (ValueError,TypeError): return None

def unique_remote(pages):
    result={}
    for rows in pages:
        for r in rows:
            uid=r.get('generated_internal_id')
            if uid: result[str(uid)]=dict(r)
    return list(result.values())

def local_offer(row, db=None):
    # Exact USAspending unique award key only; never transfer counts on PIID alone.
    uid=row.get('generated_internal_id')
    if not uid:return None
    with closing(index.connect(db or index.DB)) as c:
        r=c.execute("SELECT offers FROM records WHERE kind='Award' AND uid=?",(uid,)).fetchone()
        return offers(r[0]) if r else None

def enriched(rows, details=None, db=None):
    details=details or {}; out=[]
    ids=list({r.get('generated_internal_id') for r in rows if r.get('generated_internal_id')}); counts={}
    if ids and (db or index.DB).exists():
        with closing(index.connect(db or index.DB)) as c:
            for i in range(0,len(ids),500):
                chunk=ids[i:i+500]; counts.update(c.execute("SELECT uid,offers FROM records WHERE kind='Award' AND uid IN ("+','.join('?' for _ in chunk)+")",chunk).fetchall())
    for row in rows:
        r=dict(row); uid=r.get('generated_internal_id'); v=offers(details.get(uid)); source='USAspending award detail'
        if v is None: v=offers(counts.get(uid)); source='Local exact award key'
        if v is None: v=offers(r.get('Offers received')); source=r.get('Offer count source') or 'Reported source'
        r['Offers received']=v; r['Offer count source']=source if v is not None else 'Not reported / not retrieved';out.append(r)
    return out

def stats(values):
    v=[x for y in values if (x:=positive(y)) is not None]
    return dict(count=len(v),average=statistics.mean(v) if v else None,median=statistics.median(v) if v else None,minimum=min(v,default=None),maximum=max(v,default=None))

def sam_rows(payload):
    """Documented SAM sections; action amounts never substituted for cumulative totals."""
    def obj(v): return v if isinstance(v,dict) else {}
    def money(v):
        try:
            n=float(str(v).replace(',','').replace('$',''))
            return n if math.isfinite(n) else None
        except (ValueError,TypeError): return None
    out=[]
    for x in obj(payload).get('awardSummary') or []:
        if not isinstance(x,dict): continue
        ci=obj(x.get('contractId')); d=obj(x.get('awardDetails')); core=obj(x.get('coreData'))
        a=obj(x.get('awardeeData') or d.get('awardeeData')); header=obj(a.get('awardeeHeader'))
        comp=obj(d.get('competitionInformation')); totals=obj(d.get('totalContractDollars')); action=obj(d.get('dollars')); dates=obj(d.get('dates'))
        product=obj(d.get('productOrServiceInformation')); cp=obj(core.get('productOrServiceInformation')); classification=obj(cp.get('productOrService')); org=obj(obj(core.get('federalOrganization')).get('contractingInformation'))
        out.append({'PIID':ci.get('piid'),'Recipient':header.get('awardeeName') or header.get('awardeeNameFromContract'),'Date signed':dates.get('dateSigned'),'Offers received':offers(comp.get('numberOfOffersReceived')),'Exercised award value':money(totals.get('totalBaseAndExercisedOptionsValue')),'Total obligated':money(totals.get('totalActionObligation')),'Action exercised value':money(action.get('baseAndExercisedOptionsValue')),'Action obligation':money(action.get('actionObligation')),'Potential total value':money(totals.get('totalBaseAndAllOptionsValue')),'Solicitation':core.get('solicitationId'),'Description':product.get('descriptionOfContractRequirement') or core.get('title'),'Agency':obj(org.get('contractingDepartment')).get('name') or obj(ci.get('subtier')).get('name'),'Modification':ci.get('modificationNumber'),'Transaction':ci.get('transactionNumber'),'PSC':classification.get('code'),'PSC description':classification.get('name'),'Product/service':classification.get('type'),'Award type':core.get('awardOrIDV'),'Subtier code':obj(ci.get('subtier')).get('code'),'Referenced IDV':ci.get('referencedIDVPiid'),'Set aside':obj(obj(core.get('competitionInformation')).get('typeOfSetAside')).get('name')})
    return out

def local_evidence(args,db=None):
    base,p,_=explore.scope(*args,'Award')
    with closing(index.connect(db or index.DB)) as c:
        return [dict(r) for r in c.execute('SELECT r.uid,r.amount,r.offers,r.recipient,r.event_date'+base,p)]

def competition(rows):
    v=[n for r in rows if (n:=offers(r.get('Offers received'))) is not None]
    return dict(known=len(v),total=len(rows),mean=statistics.mean(v) if v else None,median=statistics.median(v) if v else None)


def sam_verified(rows,term,mode):
    """Only identifiable original awards, with explicit query evidence; deduplicate identities."""
    seen=set(); result=[]
    tokens=re.findall(r'[a-z0-9]+',term.casefold())
    for r in rows:
        if str(r.get('Modification'))!='0' or str(r.get('Award type','')).upper()!='AWARD': continue
        if mode=='Award PIID': match=str(r.get('PIID') or '').casefold()==term.strip().casefold()
        elif mode=='Solicitation / PIID': match=str(r.get('Solicitation') or '').casefold()==term.strip().casefold()
        else:
            words=set(re.findall(r'[a-z0-9]+',str(r.get('Description') or '').casefold()))
            match=bool(tokens) and all(t in words for t in tokens)
            if str(r.get('Product/service') or '').upper()=='SERVICE': match=False
        identity=(r.get('Subtier code'),r.get('PIID'),r.get('Referenced IDV'))
        if not match or not identity[0] or not identity[1] or identity in seen: continue
        seen.add(identity); result.append(r)
    return result
