"""Read-only source Excel/CSV audit. Record numbers count the header as row 1."""
import csv
import re
from pathlib import Path
from decimal import Decimal, InvalidOperation
import pandas as pd

FIELDS = ['Internal Status','Bid ID','Solicitation Number','PORTAL','Item Description','Cost','Gross Sales','Gross Profit','DATE','Agent','Approved by']
MONEY = ['Cost','Gross Sales','Gross Profit']
MISSING = {'','N/A','NA','NULL','NONE','NAN','-','--','—','TBD','UNKNOWN'}
def key(v): return re.sub(r'[^A-Z0-9]', '', str(v).upper())
def missing(v):
    t=str(v).strip().upper()
    return t in MISSING or re.sub(r'[$\s,]', '', t) in {'','-','--','—'}
def display_names(values, column):
    """Display-only grouping; original field values are never overwritten."""
    if column not in ('Agent', 'Approved by'): raise ValueError('Invalid name field')
    fallback = 'Missing agent' if column == 'Agent' else 'Missing team lead'
    return values.map(lambda v: fallback if pd.isna(v) or missing(v) else ' '.join(str(v).split()).title())

def amount(v):
    if missing(v): return None
    t=re.sub(r'[$,\s]', '', str(v))
    if t.startswith('(') and t.endswith(')'): t='-'+t[1:-1]
    try:
        n=Decimal(t)
        return n if n.is_finite() else None
    except InvalidOperation: return None

def source_path(path):
    """Prefer the workbook when the caller supplies the old CSV path."""
    path = Path(path)
    if path.suffix.lower() == '.csv':
        workbook = path.with_suffix('.xlsx')
        if workbook.is_file():
            return workbook
    return path

def _header(value):
    return ' '.join(str(value or '').replace('\\ufeff', '').split())

def _validate_header(header):
    named = [h for h in header if h]
    if len(set(named)) != len(named) or not set(FIELDS).issubset(named):
        raise ValueError('Unexpected or duplicate submitted source headers. Required: '
                         + ', '.join(FIELDS) + '. Found: ' + repr(header))
    if {'Source row', 'CSV line'}.intersection(named):
        raise ValueError('Source contains reserved audit column names.')

def _read_excel(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        matches = []
        for ws in wb.worksheets:
            header = [_header(v) for v in next(ws.values, ())]
            if set(FIELDS).issubset(header):
                matches.append((ws, header))
        if len(matches) != 1:
            raise ValueError(f'Expected exactly one worksheet with required headers; found {len(matches)}.')
        ws, header = matches[0]
        _validate_header(header)
        rows = []
        for i, values in enumerate(ws.values, 1):
            if i == 1:
                continue
            if not any(v is not None and str(v).strip() for v in values):
                continue
            row = {h: '' if v is None else str(v) for h, v in zip(header, values) if h}
            row.update({'Source row': i, 'CSV line': i})
            rows.append(row)
        return pd.DataFrame(rows, columns=[h for h in header if h]+['Source row','CSV line'])
    finally:
        wb.close()

def read_source(path):
    path = source_path(path)
    if path.suffix.lower() == '.xlsx':
        return _read_excel(path)
    return _read_csv(path)

def _read_csv(path):
    for enc in ('utf-8-sig','cp1252'):
        try:
            with open(path,encoding=enc,newline='') as f:
                reader=csv.reader(f); header=[_header(x) for x in next(reader)]
                if len(set(header))!=len(header) or not set(FIELDS).issubset(header):
                    raise ValueError('Unexpected or duplicate submitted CSV headers. Required: '+', '.join(FIELDS))
                rows=[]; prev=reader.line_num
                for i,values in enumerate(reader,2):
                    start=prev+1; prev=reader.line_num
                    if not values or not any(str(v).strip() for v in values): continue
                    if len(values)!=len(header): raise ValueError(f'CSV record {i} has {len(values)} fields; expected {len(header)}. Repair CSV structure first.')
                    rows.append(dict(zip(header,values), **{'Source row':i,'CSV line':start}))
                return pd.DataFrame(rows,columns=header+['Source row','CSV line'])
        except UnicodeDecodeError:
            if enc=='cp1252': raise
    raise ValueError('Unable to decode CSV')

def sam_keys(path):
    if not Path(path).exists(): return set()
    d=pd.read_csv(path,dtype=str,keep_default_na=False,encoding_errors='replace',usecols=['sol_key'])
    return {key(v) for v in d.sol_key if len(key(v))>=8}

def audit(raw, official_keys):
    d=raw.copy()
    d['_id']=d['Bid ID'].map(lambda v:'' if missing(v) else str(v).strip().upper())
    d['_sol']=d['Solicitation Number'].map(lambda v:'' if missing(v) else key(v))
    explicit=d.PORTAL.map(lambda v:bool(re.search(r'SAMGOV|^SAM$',re.sub(r'[\s.]','',v.upper()))))
    scope=explicit | d._sol.isin(official_keys)
    d['Scope']= ['SAM.gov portal' if e else 'SAM.gov notice match' if s else 'Other portal' for e,s in zip(explicit,scope)]
    ids={k:g for k,g in d[d._id.ne('')].groupby('_id')}; sols={k:g for k,g in d[d._sol.ne('')].groupby('_sol')}
    exact=d.groupby(FIELDS,dropna=False,sort=False).indices
    exact_map={int(d.iloc[i]['Source row']):[int(d.iloc[j]['Source row']) for j in ix if j!=i] for ix in exact.values() if len(ix)>1 for i in ix}
    flags=[]
    def add(r,field,kind,detail,related='',suggestion='',priority='Action'):
        flags.append({'Source row':r['Source row'],'CSV line':r['CSV line'],'Agent':r['Agent'],'Approved by':r['Approved by'],'Bid ID':r['Bid ID'],'Solicitation Number':r['Solicitation Number'],'Item Description':r['Item Description'],'DATE':r['DATE'],'PORTAL':r['PORTAL'],'Field':field,'Current value':r.get(field,''),'Flag':kind,'Details':detail,'Related rows':related,'Suggested value (verify)':suggestion,'Priority':priority,'Agent correction':'','Agent comments':''})
    for _,r in d[scope].iterrows():
        vals={f:amount(r[f]) for f in MONEY}
        for f in FIELDS:
            if missing(r[f]):
                sug=''
                if f in MONEY and sum(v is not None for v in vals.values())==2:
                    c,s,p=[vals[x] for x in MONEY]; n={'Cost':lambda:s-p,'Gross Sales':lambda:c+p,'Gross Profit':lambda:s-c}[f](); sug=str(n) if f=='Gross Profit' or n>=0 else ''
                add(r,f,'Missing value','Blank or placeholder in original submitted source.',suggestion=sug,priority='Action')
            elif f in MONEY and vals[f] is None: add(r,f,'Invalid amount','Not a readable monetary amount.')
        if not explicit.loc[r.name]: add(r,'PORTAL','Portal mismatch','Solicitation exists in local SAM.gov notices; verify portal.',suggestion='SAM.GOV')
        if not missing(r.DATE) and pd.isna(pd.to_datetime(r.DATE,errors='coerce')): add(r,'DATE','Invalid date','Date cannot be parsed.')
        if vals['Gross Sales'] is not None and vals['Gross Sales']<=0: add(r,'Gross Sales','Nonpositive sales','Verify original quote amount.')
        if vals['Cost'] is not None and vals['Cost']<0: add(r,'Cost','Negative cost','Verify original cost.')
        if all(v is not None for v in vals.values()) and abs(vals['Gross Sales']-vals['Cost']-vals['Gross Profit'])>Decimal('1.00'): add(r,'Gross Profit','Financial inconsistency','Gross Sales minus Cost differs from Gross Profit by more than $1 (rounding tolerance).',suggestion=str(vals['Gross Sales']-vals['Cost']))
        if vals['Cost'] is not None and vals['Gross Sales'] is not None and vals['Cost']>vals['Gross Sales']: add(r,'Gross Sales','Below cost','Quoted sales below cost; may be intentional.',priority='Review')
        if vals['Gross Sales'] is None and vals['Cost'] is None and vals['Gross Profit'] is not None: add(r,'Gross Profit','Possible wrong column','Only profit entered; verify whether this is actually the quote total.',priority='Review')
        for field,group,k,kind in [('Bid ID',ids,r._id,'Duplicate Bid ID'),('Solicitation Number',sols,r._sol,'Repeated solicitation')]:
            if k in group:
                others=group[k][group[k]['Source row'].ne(r['Source row'])]
                if len(others): add(r,field,kind,'Also appears in source row(s) shown; may be a legitimate revision.',', '.join(map(str,others['Source row'])),priority='Review')
        if r['Source row'] in exact_map: add(r,'','Exact duplicate','All original fields identical.',', '.join(map(str,exact_map[r['Source row']])),priority='Review')
    columns=['Source row','CSV line','Agent','Approved by','Bid ID','Solicitation Number','Item Description','DATE','PORTAL','Field','Current value','Flag','Details','Related rows','Suggested value (verify)','Priority','Agent correction','Agent comments']
    return d[scope].drop(columns=['_id','_sol']),pd.DataFrame(flags,columns=columns)

def export_csv(df):
    # Guard spreadsheet formula injection; leave numeric negative values readable.
    def safe(v):
        if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')):
            if amount(v) is None: return "'"+v
        return v
    return df.apply(lambda c:c.map(safe)).to_csv(index=False).encode('utf-8-sig')


def grouped_report(flags):
    """One record per original source row, retaining all selected issue details."""
    identity = ['Source row','CSV line','Agent','Approved by','Bid ID','Solicitation Number','Item Description','DATE','PORTAL']
    columns = identity + ['Missing fields','Missing count','Flag count','Affected fields','Flags','Current values','Details','Related rows','Suggested values (verify)','Agent correction','Agent comments']
    def unique_join(values):
        return ', '.join(dict.fromkeys(str(v) for v in values if str(v).strip()))
    out = []
    for _, g in flags.groupby('Source row', sort=False):
        r = g.iloc[0]
        missing_fields = list(dict.fromkeys(g.loc[g.Flag.eq('Missing value'),'Field']))
        out.append({**{k:r[k] for k in identity},
            'Missing fields': ', '.join(missing_fields), 'Missing count':len(missing_fields), 'Flag count':len(g),
            'Affected fields':unique_join(g.Field), 'Flags':unique_join(g.Flag), 
            'Current values':'; '.join(dict.fromkeys(f'{x.Field or "Record"}: {x["Current value"] or "(blank)"}' for _,x in g.iterrows())),
            'Details':'; '.join(dict.fromkeys(f'{x.Field or "Record"} [{x.Flag}]: {x.Details}' for _,x in g.iterrows())),
            'Related rows':'; '.join(dict.fromkeys(f'{x.Flag}: {x["Related rows"]}' for _,x in g.iterrows() if x['Related rows'])),
            'Suggested values (verify)':'; '.join(dict.fromkeys(f'{x.Field}: {x["Suggested value (verify)"]}' for _,x in g.iterrows() if x['Suggested value (verify)'])),
            'Agent correction':'', 'Agent comments':''})
    return pd.DataFrame(out,columns=columns)


def agent_zip(flags, group_by="Agent"):
    if group_by not in ("Agent", "Approved by"): raise ValueError("Invalid report grouping")
    from io import BytesIO
    from zipfile import ZipFile, ZIP_DEFLATED
    result = BytesIO()
    used = set()
    with ZipFile(result,'w',ZIP_DEFLATED) as z:
        for agent,g in flags.groupby(display_names(flags[group_by], group_by),sort=True):
            slug = re.sub(r'[^A-Za-z0-9_-]','_',str(agent)).strip('_') or 'Unassigned'
            label = 'Team_Lead' if group_by == 'Approved by' else 'Agent'
            base = f'YAM_{label}_{slug}_Correction_Report'
            name = base+'.csv'; i=2
            while name.casefold() in used:
                name=f'{base}_{i}.csv'; i+=1
            used.add(name.casefold())
            z.writestr(name,export_csv(grouped_report(g)))
    return result.getvalue()


