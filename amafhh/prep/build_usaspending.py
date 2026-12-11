"""
build_usaspending.py - finds the award for each of our SAM.gov bids in the USAspending.gov
award archive files and decides Won / Lost / Cancelled.

Reads (all .csv files, any sub-folder):
    data\\input\\usaspending\\FY2026\\*.csv
    data\\input\\usaspending\\FY2027\\*.csv
These are the "Award Data Archive" contract files (one row per contract transaction). They are
big, so they are read in chunks and only rows that can belong to our bids are kept.

Needs data\\sam_bids.csv and data\\sam_records.csv (made by build_data.py) first.

Writes:
    data\\usa_awards.csv   one row per award that is tied to one of our bids
                          (bid_id, match method, winner, amount, offers received, competition, set-aside ...)
    data\\usa_coverage.csv   which award dates your USAspending files cover
    data\\usa_winner_stats.csv  how many awards each winner of our bids has at each office
    data\\bid_results.csv  one row per bid: result (Won / Lost / Cancelled / Award Status Unknown),
                          match method, winner, winning price, our price and the difference

How a bid is matched to an award (strongest first, no time limit):
    1. Solicitation #            the award's solicitation_identifier equals our solicitation #
    2. Award # from solicitation # the award # (PIID) is our solicitation # with only the 9th character
                                 changed, e.g. 70Z08526Q30025B00 -> 70Z08526P30025B00
    3. Office + NSN / part # / item words (please check)
                                 same awarding office, award on or after our bid date, and the award
                                 description shares an NSN, a part # or strong item words with our item
    4. Office + NAICS/PSC + item word (please check)
                                 same office, on or after our bid date, same NAICS or PSC, at least one
                                 shared item word, amount between 1/3 and 3x our price

Run:  python prep\\build_usaspending.py        (update_data.bat runs it for you after build_data.py)
"""
from __future__ import annotations

import hashlib
import re
import sys
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from company_config import DATA, SAM_SOURCE, USA_SOURCE, identity, own_recipient
SRC = USA_SOURCE


# No time cap: any award on or after our bid date (minus 1 day) can match.
CHUNK = 200_000

# column we need -> possible names in the archive files (first one found is used)
COLS = {
    "award_key": ["contract_award_unique_key"],
    "transaction_key": ["contract_transaction_unique_key"],
    "piid": ["award_id_piid"],
    "mod": ["modification_number"],
    "sol_id": ["solicitation_identifier"],
    "action_date": ["action_date"],
    "obligation": ["federal_action_obligation"],
    "total_obligated": ["total_dollars_obligated"],
    "current_value": ["current_total_value_of_award", "base_and_exercised_options_value"],
    "agency": ["awarding_agency_name"],
    "office_code": ["awarding_office_code"],
    "office_name": ["awarding_office_name"],
    "recipient": ["recipient_name", "recipient_name_raw"],
    "uei": ["recipient_uei"],
    "naics": ["naics_code"],
    "psc": ["product_or_service_code"],
    "offers": ["number_of_offers_received"],
    "extent_competed": ["extent_competed"],
    "procedures": ["solicitation_procedures"],
    "set_aside": ["type_of_set_aside"],
    "action_type": ["action_type"],
    "description": ["transaction_description"],
    "base_description": ["prime_award_base_transaction_description"],
    "award_type": ["award_type"],
    "link": ["usaspending_permalink"],
}


def key(s) -> str:
    s = "" if s is None or (isinstance(s, float) and np.isnan(s)) else str(s)
    return "" if s.strip().upper() in ("", "NA", "NAN", "NONE") else re.sub(r"[^A-Z0-9]", "", s.upper())


def resolve_columns(path: Path) -> dict[str, str]:
    header = pd.read_csv(path, nrows=0, encoding_errors="replace").columns
    lower = {c.lower().strip(): c for c in header}
    found = {}
    for want, names in COLS.items():
        for n in names:
            if n in lower:
                found[want] = lower[n]
                break
    return found


def load_bids() -> pd.DataFrame:
    for f in ("sam_bids.csv", "sam_records.csv"):
        if not (DATA / f).exists():
            sys.exit(f"data\\{f} not found. Run prep\\build_data.py first.")
    b = pd.read_csv(DATA / "sam_bids.csv", dtype=str)
    rec = pd.read_csv(DATA / "sam_records.csv", dtype=str)
    b["sol_key"] = b["sol_key"].fillna("")
    b["bid_date"] = pd.to_datetime(b["bid_date"], errors="coerce")
    for c in ("cost", "gross_sales"):
        b[c] = pd.to_numeric(b[c], errors="coerce")
    # office code: SAM 'AAC Code' when we have it, else the first 6 characters of the solicitation #
    rec["office_code"] = rec.get("office_code", pd.Series("", index=rec.index)).fillna("").str.upper().str.strip()
    rec["naics"] = rec["naics"].fillna("").str.replace(r"\.0$", "", regex=True)
    pre = rec[rec["notice_type"].ne("Award Notice")]
    first = lambda s: next((x for x in s if isinstance(x, str) and x.strip()), "")  # noqa: E731
    info = pd.concat([pre, rec]).groupby("sol_key").agg(office_code=("office_code", first),
                                                         naics=("naics", first), psc=("psc", first))
    posted = pd.to_datetime(pre["posted_date"], errors="coerce").groupby(pre["sol_key"]).min()
    b["first_posted"] = b["sol_key"].map(posted)
    b = b.merge(info, left_on="sol_key", right_index=True, how="left")
    rec["t"] = rec["title"].fillna("") + " " + rec.get("description", pd.Series("", index=rec.index)).fillna("")
    sam_text = rec.groupby("sol_key")["t"].apply(" ".join)
    b["item_text"] = b["item"].fillna("") + " " + b["sol_key"].map(sam_text).fillna("")
    for c in ("office_code", "naics", "psc"):
        b[c] = b[c].fillna("")
    b["office_code"] = np.where(b["office_code"].ne(""), b["office_code"], b["sol_key"].str[:6])
    return b


def _pattern_text(k: str) -> str:
    """piid_pattern() as one comparable text ('' when there is none)."""
    p = piid_pattern(k)
    return "" if p is None else f"{p[0]}|{p[1]}|{p[2]}"


def _scan_keys(ch: pd.DataFrame) -> pd.DataFrame:
    """Per-row keys scan() filters on. Saved in the USAspending cache so they are computed once per file."""
    x = pd.DataFrame(index=ch.index)
    x["sk"] = ch["sol_id"].map(key) if "sol_id" in ch else ""
    if "office_code" in ch:
        x["office"] = ch["office_code"].fillna("").str.upper()
    if "action_date" in ch:
        x["adate"] = pd.to_datetime(ch["action_date"], errors="coerce")
    x["pk"] = ch["piid"].map(key)
    x["pat"] = x["pk"].map(_pattern_text)
    return x


def _keys_tag() -> str:
    """Changes whenever the code behind the cached keys changes, so old cached keys are never reused."""
    import inspect
    return "".join(inspect.getsource(f) for f in (key, piid_pattern, _pattern_text, _scan_keys)) + pd.__version__


def scan(bids: pd.DataFrame) -> pd.DataFrame:
    files = sorted(SRC.rglob("*.csv"))
    if not files:
        sys.exit(f"No USAspending CSV files in {SRC}. Put the extracted archive CSVs in "
                 "data\\input\\usaspending\\FY2026 and FY2027.")
    sol_keys = set(bids["sol_key"]) - {""}
    offices = set(bids["office_code"]) - {""}
    piids = set()
    if (DATA / "our_awards.csv").exists():
        piids = {key(x) for x in pd.read_csv(DATA / "our_awards.csv", dtype=str)["award_id"]} - {""}
    start = bids["bid_date"].min() - pd.Timedelta(days=7) if bids["bid_date"].notna().any() else None
    pats = {_pattern_text(k) for k in sol_keys} - {""}

    try:
        import usa_cache
        use_cache = usa_cache.AVAILABLE
        if not use_cache:
            print("  (pyarrow not installed: reading the CSVs directly, no cache)")
    except ImportError:
        use_cache = False
    if use_cache:
        usa_cache.prune(SRC, files)
        tag = _keys_tag()

    keep, cov = [], []
    for f in files:
        cols = resolve_columns(f)
        if "piid" not in cols or "recipient" not in cols:
            print(f"  skipped {f.name}: not a contract award file (no award_id_piid / recipient_name column)")
            continue
        t0, rows, kept, dmin, dmax = time.time(), 0, 0, pd.NaT, pd.NaT
        inv = {v: k for k, v in cols.items()}
        cache = None
        if use_cache:
            try:
                cache = usa_cache.CachedCsv(f, list(cols.values()), CHUNK, SRC,
                                            derive=lambda raw: _scan_keys(raw.rename(columns=inv)), tag=tag)
                print(f"  reading {f.parent.name}\\{f.name} ...", flush=True)
                cache.open()
                if cache.built:
                    print(f"    saved a fast copy for next time ({time.time() - t0:.0f}s)", flush=True)
            except Exception as exc:
                print(f"    (fast copy not used: {exc}) reading the CSV directly ...", flush=True)
                cache = None
        else:
            print(f"  reading {f.parent.name}\\{f.name} ...", flush=True)
        if cache is not None:
            groups = ((cache.extra(i), i) for i in range(cache.n_groups))
        else:
            groups = ((None, ch.rename(columns=inv)) for ch in pd.read_csv(
                f, usecols=list(cols.values()), dtype=str, chunksize=CHUNK, encoding_errors="replace",
                low_memory=False))
        for x, ch in groups:
            if x is None:
                x = _scan_keys(ch)
            rows += len(x)
            if "adate" in x:
                dts = x["adate"]
                dmin = min(v for v in (dmin, dts.min()) if pd.notna(v)) if dts.notna().any() else dmin
                dmax = max(v for v in (dmax, dts.max()) if pd.notna(v)) if dts.notna().any() else dmax
            sk = x["sk"]
            m = sk.isin(sol_keys)
            if "office" in x:
                m |= x["office"].isin(offices) & (x["adate"] >= start if start is not None else True)
            m |= x["pk"].isin(piids)
            m |= x["pat"].isin(pats)
            if m.any():
                if cache is not None:
                    ch = cache.data(ch).rename(columns=inv)
                part = ch[m].copy()
                part["sol_key"] = sk[m]
                part["source_file"] = f"{f.parent.name}/{f.name}"
                keep.append(part)
                kept += int(m.sum())
        print(f"    {rows:,} rows, kept {kept:,}, award dates {dmin:%Y-%m-%d} to {dmax:%Y-%m-%d} "
              f"({time.time() - t0:.0f}s)" if pd.notna(dmax) else f"    {rows:,} rows, kept {kept:,}", flush=True)
        cov.append({"file": f"{f.parent.name}/{f.name}", "rows": rows, "min_action_date": dmin,
                    "max_action_date": dmax})
    pd.DataFrame(cov).to_csv(DATA / "usa_coverage.csv", index=False)
    if not keep:
        return pd.DataFrame(columns=list(COLS) + ["sol_key", "source_file"])
    t = pd.concat(keep, ignore_index=True)
    for c in COLS:
        if c not in t:
            t[c] = ""
    return t


def to_awards(t: pd.DataFrame) -> pd.DataFrame:
    """Transactions -> one row per award. Amount = the original award (base transaction, mod 0)."""
    if t.empty:
        return pd.DataFrame(columns=["award_key", "piid", "sol_id", "recipient", "is_us", "award_amount", "award_date", "offers_received", "extent_competed", "solicitation_procedures", "set_aside", "terminated", "agency", "office_code", "office_name", "naics", "psc", "award_type", "obligated_total", "current_value", "transactions", "description", "link", "source_file"])
    t = t.copy()
    t["action_date"] = pd.to_datetime(t["action_date"], errors="coerce")
    t["obligation"] = pd.to_numeric(t["obligation"], errors="coerce")
    t["current_value"] = pd.to_numeric(t["current_value"], errors="coerce")
    t["missing_award_key"] = t["award_key"].fillna("").eq("")
    t["award_key"] = np.where(t["award_key"].fillna("").ne(""), t["award_key"],
                              t["piid"].fillna("") + "|" + t["office_code"].fillna(""))
    sys.path.insert(0, str(ROOT))
    from core.award_quality import dedup_transactions
    t = dedup_transactions(t)
    t["is_base"] = t["mod"].eq("0")
    t["terminated"] = t["action_type"].fillna("").str.upper().str.contains("TERMINAT|CANCEL")
    t = t.sort_values(["award_key", "action_date"])
    t["description"] = t["description"].fillna("").astype(str).str.strip()
    t["description"] = t["description"].where(t["description"].ne(""), t["base_description"].fillna(""))
    txt = ["piid", "sol_id", "sol_key", "recipient", "uei", "agency", "office_code", "office_name", "naics", "psc",
           "offers", "extent_competed", "procedures", "set_aside", "award_type", "description", "link", "source_file"]
    for c in txt:
        t[c] = t[c].astype("string").str.strip().replace("", pd.NA)
    g = t.groupby("award_key", sort=False)
    a = g[txt].first()                                    # first non-empty value per award
    base_piid = t[t["is_base"]].groupby("award_key")["piid"].first()
    a["piid"] = base_piid.reindex(a.index).fillna(a["piid"])
    a["award_date"] = g["action_date"].min()
    a["obligated_total"] = g["obligation"].sum(min_count=1)
    a["current_value"] = g["current_value"].last()
    a["terminated"] = g["terminated"].any()
    a["transactions"] = g.size()
    base_amt = t[t["is_base"]].groupby("award_key")["obligation"].sum(min_count=1).reindex(a.index)
    # Original obligation is not the same as the current exercised value.
    base_count = t[t["is_base"]].groupby("award_key").size().reindex(a.index, fill_value=0)
    a["award_amount"] = base_amt.where((base_amt > 0) & base_count.eq(1))
    a.loc[g["financial_conflict"].any(), ["award_amount", "obligated_total"]] = np.nan
    a["award_amount_basis"] = np.where(a["award_amount"].notna(), "Deduplicated original action obligation", "Unavailable or conflicting transaction evidence")
    a = a.rename(columns={"offers": "offers_received", "procedures": "solicitation_procedures"}).reset_index()
    a = a.fillna({c: "" for c in ["piid", "sol_id", "sol_key", "recipient", "uei", "agency", "office_code",
                                  "office_name", "naics", "psc", "offers_received", "extent_competed",
                                  "solicitation_procedures", "set_aside", "award_type", "description", "link",
                                  "source_file"]})
    a["recipient"] = a["recipient"].str.upper()
    a["office_code"] = a["office_code"].str.upper()
    a["desc_full"] = a["description"]
    a["description"] = a["description"].str.slice(0, 300)
    a["is_us"] = pd.Series([own_recipient(name, uei) for name, uei in zip(a["recipient"], a["uei"])], index=a.index, dtype=bool)
    a["sol_key"] = np.where(a["sol_key"].ne(""), a["sol_key"], a["sol_id"].map(key))
    return a


_STOP = {"WITH", "THAT", "THIS", "FROM", "WILL", "SHALL", "ITEM", "ITEMS", "EACH", "QUANTITY", "DESCRIPTION",
         "PURCHASE", "ORDER", "CONTRACT", "AWARD", "NOTICE", "SOLICITATION", "REQUEST", "QUOTE", "QUOTATION",
         "BRAND", "NAME", "EQUAL", "PART", "NUMBER", "MANUFACTURER", "SUPPLY", "SUPPLIES", "DELIVERY", "SERVICE",
         "SERVICES", "PROVIDE", "REQUIRED", "REQUIREMENT", "PROCUREMENT", "ACTION", "FUNDING", "FIRM", "FIXED",
         "PRICE", "NONE", "ATTACHED", "ATTACHMENT", "SEE", "PLEASE", "COMBINED", "SYNOPSIS", "AMENDMENT", "MODIFICATION",
         "UNITED", "STATES", "DEPARTMENT", "OFFICE", "BASE", "CENTER", "NEED", "NEEDED", "UNIT", "UNITS"}
_NSN = re.compile(r"\b(\d{4})-?(\d{2})-?(\d{3})-?(\d{4})\b")
_PART = re.compile(r"\b(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[0-9]{3})[A-Z0-9][A-Z0-9-]{5,}\b")


def fingerprint(text: str) -> tuple[set, set, set]:
    """(NSNs, part numbers, strong words) found in a piece of text."""
    t = str(text or "").upper()
    nsns = {"".join(m) for m in _NSN.findall(t)}
    t_no_nsn = _NSN.sub(" ", t)
    parts = {p.replace("-", "") for p in _PART.findall(t_no_nsn)}
    parts = {p for p in parts if not re.fullmatch(r"(19|20)\d{2}|\d{1,5}", p) and len(p) >= 6}
    words = {w for w in re.findall(r"[A-Z]{4,}", t) if w not in _STOP}
    return nsns, parts, words


def _as_set(x) -> set:
    """Always a plain set, whatever pandas turned the value into (set, list, array, NaN, None)."""
    if isinstance(x, set):
        return x
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return set()
    try:
        return set(x)
    except TypeError:
        return set()


def item_match(fa, fb) -> tuple[int, str]:
    """Strength 3 = same NSN, 2 = same part #, 1 = strong word match, 0 = no match."""
    fa = tuple(_as_set(x) for x in fa)
    fb = tuple(_as_set(x) for x in fb)
    if fa[0] & fb[0]:
        return 3, "NSN " + sorted(fa[0] & fb[0])[0]
    if fa[1] & fb[1]:
        return 2, "part # " + sorted(fa[1] & fb[1])[0]
    common = fa[2] & fb[2]
    if len(common) >= 3 or (len(common) >= 2 and len(common) >= 0.5 * max(1, min(len(fa[2]), len(fb[2])))):
        return 1, "item words " + ", ".join(sorted(common)[:4])
    return 0, ""


def piid_pattern(k: str) -> tuple[str, str, int] | None:
    """Solicitation 70Z08526Q30025B00 and award 70Z08526P30025B00 share everything except the 9th character
    (instrument letter Q/R/B -> P/F/C...). Returns (first 8 chars, rest after the 9th, length)."""
    if len(k) >= 12 and k[8].isalpha():
        return k[:8], k[9:], len(k)
    return None


def near_id(a, b):
    # One substitution, insertion/deletion, or adjacent transposition. Same office prefix required.
    if min(len(a),len(b)) < 12 or a[:6]!=b[:6] or a==b: return False
    if len(a)==len(b):
        d=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y]
        return len(d)==1 or (len(d)==2 and d[1]==d[0]+1 and a[d[0]]==b[d[1]] and a[d[1]]==b[d[0]])
    if abs(len(a)-len(b))!=1: return False
    if len(a)>len(b): a,b=b,a
    return any(b[:i]+b[i+1:]==a for i in range(len(b)))


@lru_cache(maxsize=200_000)
def _cached_fp(text):
    return fingerprint(text)


@lru_cache(maxsize=8192)
def _cached_key(value):
    return key(value)


def _bid_proposals(r, pool, patterns):
    """Every candidate award for one bid, scored by the matching rules. Returns
    (rank, bid_id, sol_key, award_key, method, award_sol_key). The 'already linked to another bid' and
    'award belongs to another known solicitation' checks are applied afterwards by match(), so this result
    depends only on this bid and the awards in its pool, and can be saved and reused."""
    out = []
    day = pd.Timedelta(days=1)
    sk=r.sol_key; fp=fingerprint(r.item_text); office=r.office_code
    pat=piid_pattern(sk)
    rp=_cached_key(r.psc); rn=_cached_key(r.naics)
    posted=pd.to_datetime(getattr(r,'first_posted',None),errors='coerce')
    bd=pd.to_datetime(r.bid_date,errors='coerce')
    posted_min=posted-day; bid_min=bd-day
    for k,q in pool.items():
        pattern=pat is not None and pat==patterns[k]
        same_office=bool(office and office==q.office_code)
        typo=bool(q.sol_key and near_id(sk,q.sol_key))
        # Explicit solicitation IDs can only pass the original typo branch.
        if q.sol_key and not (typo and same_office): continue
        if not q.sol_key and not (same_office or pattern): continue
        ad=q.award_date
        early=pd.notna(posted) and pd.notna(ad) and ad < posted_min
        timely=pd.notna(bd) and pd.notna(ad) and ad >= bid_min
        if q.sol_key and early: continue
        if not q.sol_key and not pattern and early and not timely: continue
        other=_cached_fp(q.desc_full if pd.notna(q.desc_full) else '')
        strength,why=item_match(fp,other)
        nsn_conflict=bool(fp[0] and other[0] and not fp[0]&other[0])
        qp=_cached_key(q.psc); qn=_cached_key(q.naics)
        psc_match=bool(rp and rp==qp); psc_conflict=bool(rp and qp and not psc_match)
        naics_match=bool(rn and rn==qn)
        # Strong identifier/product corroboration can survive a bad internal date or code.
        if nsn_conflict or (early and psc_conflict and strength<2): continue
        if typo and same_office and strength>=2 and not early:
            rank=90+strength; method='Corroborated solicitation typo + '+why
        elif q.sol_key: continue
        elif same_office and strength>=2 and not early:
            rank=70+strength+int(pattern)*5+int(psc_match); method='Corroborated office + '+why
        elif pattern:
            rank=50+strength*3+int(psc_match)+int(timely); method='Award # from solicitation #'
        elif same_office and timely and strength>=1:
            rank=30+int(psc_match)+int(naics_match); method='Office + '+why+' (please check)'
        elif same_office and timely and (psc_match or naics_match) and fp[2]&other[2] and pd.notna(r.gross_sales) and r.gross_sales>0 and pd.notna(q.award_amount) and r.gross_sales/3<=q.award_amount<=r.gross_sales*3:
            rank=20; method='Office + NAICS/PSC + item word (please check)'
        else: continue
        out.append((rank,r.bid_id,sk,k,method,q.sol_key))
    return out


MATCH_CACHE = DATA / "match_cache.pkl"
_BID_FIELDS = ("bid_id", "sol_key", "item_text", "office_code", "psc", "naics", "first_posted", "bid_date", "gross_sales")
_AWARD_FIELDS = ("award_key", "sol_key", "piid_key", "office_code", "award_date", "desc_full", "psc", "naics",
                 "award_amount")


def _digest(*parts) -> str:
    return hashlib.blake2b(repr(parts).encode("utf-8", "surrogatepass"), digest_size=16).hexdigest()


def _match_code_tag() -> str:
    """Changes whenever any rule used for alternative matching changes, so saved results are never stale."""
    import inspect
    src = "".join(inspect.getsource(f) for f in (_bid_proposals, fingerprint, item_match, near_id, piid_pattern,
                                                  key, _as_set))
    return _digest(src, sorted(_STOP), _NSN.pattern, _PART.pattern, pd.__version__, np.__version__)


def _load_match_cache(tag):
    try:
        import pickle
        with open(MATCH_CACHE, "rb") as fh:
            saved = pickle.load(fh)
        if saved.get("tag") == tag:
            return saved["bids"]
    except Exception:
        pass
    return {}


def _save_match_cache(tag, entries) -> None:
    import os
    import pickle
    tmp = MATCH_CACHE.with_name(MATCH_CACHE.name + f".{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as fh:
            pickle.dump({"tag": tag, "bids": entries}, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, MATCH_CACHE)
    except Exception as exc:
        print(f"  (could not save matching results for next time: {exc})")
        tmp.unlink(missing_ok=True)


def match(bids: pd.DataFrame, a: pd.DataFrame) -> pd.DataFrame:
    """Exact identifiers first; corroborated alternatives before weak PIID guesses.
    A lone date or price discrepancy is not grounds to discard a match.
    Never assign an award explicitly belonging to another known solicitation.
    A bid whose details and candidate awards are unchanged since the last run reuses its saved scores
    (match_cache.pkl in the data folder); the final decisions are always made fresh over all bids.
    """
    cols=['bid_id','award_key','match_method']
    if a.empty: return pd.DataFrame(columns=cols)
    a=a.copy(); a['sol_key']=a.sol_key.fillna(''); a['piid_key']=a.piid.map(key)
    # Build lightweight indexes once; only fingerprint awards actually considered.
    from collections import defaultdict
    records = list(a.itertuples(index=False))
    by_sol = defaultdict(list)
    by_office = defaultdict(list)
    by_pat = defaultdict(list)
    wanted_patterns = {piid_pattern(k) for k in bids.sol_key if k} - {None}
    patterns = {}
    for q in records:
        if q.sol_key:
            by_sol[q.sol_key].append(q)
        by_office[q.office_code].append(q)
        pat = piid_pattern(q.piid_key)
        patterns[q.award_key] = pat
        if pat in wanted_patterns:
            by_pat[pat].append(q)
    known=set(bids.sol_key)-{''}; used=set(); out=[]; remaining=[]
    for r in bids.itertuples(index=False):
        sk=r.sol_key
        if not sk: continue
        if sk in by_sol:
            for q in by_sol[sk]:
                out.append((r.bid_id,q.award_key,'Solicitation #')); used.add(q.award_key)
        else: remaining.append(r)
    print(f"  Matching: {len(out):,} exact links; {len(remaining):,} bids need alternatives", flush=True)
    tag = _match_code_tag()
    saved = _load_match_cache(tag)
    award_sig = {}
    group_sig = {}

    def sig_of(group_key, group):
        if group_key not in group_sig:
            parts = []
            for q in group:
                s = award_sig.get(q.award_key)
                if s is None or s[0] is not q:
                    s = (q, _digest(*(getattr(q, f) for f in _AWARD_FIELDS)))
                    award_sig[q.award_key] = s
                parts.append(s[1])
            group_sig[group_key] = _digest(parts)
        return group_sig[group_key]

    # Keep the original candidate order and all original scoring rules.
    proposals=[]; fresh={}; reused=0
    for i,r in enumerate(remaining,1):
        sk=r.sol_key; pat=piid_pattern(sk); office=r.office_code
        pat_group=by_pat.get(pat,()); office_group=by_office.get(office,())
        ck = _digest(tuple(getattr(r, f, None) for f in _BID_FIELDS),
                     sig_of(("pat", pat), pat_group), sig_of(("office", office), office_group))
        props = saved.get(ck)
        if props is None:
            pool={q.award_key:q for q in pat_group}
            pool.update((q.award_key,q) for q in office_group)
            props = _bid_proposals(r, pool, patterns)
        else:
            reused += 1
        fresh[ck] = props
        for rank,bid_id,psk,k,method,qsk in props:
            if k in used or (qsk and qsk in known and qsk!=sk): continue
            proposals.append((rank,bid_id,psk,k,method))
        if i % 25 == 0 or i == len(remaining):
            print(f"    alternative matching {i:,}/{len(remaining):,}; {len(proposals):,} proposals"
                  f" ({reused:,} bids unchanged, reused)", flush=True)
    _save_match_cache(tag, fresh)
    # A unique best candidate per solicitation, and no equal-score competing solicitation for an award.
    by_bid={}; by_award={}
    for x in proposals:
        by_bid.setdefault(x[1],[]).append(x); by_award.setdefault(x[3],[]).append(x)
    for bid,rows in sorted(by_bid.items(),key=lambda kv:-max(x[0] for x in kv[1])):
        best=max(x[0] for x in rows); top=[x for x in rows if x[0]==best]
        if len(top)!=1: continue
        rank,_,sk,k,method=top[0]
        if k in used: continue
        rivals=by_award[k]
        if any(x[2]!=sk and x[0]>=rank for x in rivals): continue
        out.append((bid,k,method)); used.add(k)
    return pd.DataFrame(out,columns=cols)


def results(bids: pd.DataFrame, a: pd.DataFrame, links: pd.DataFrame) -> pd.DataFrame:
    m = links.merge(a, on="award_key", how="left")
    rows = []
    for _, r in bids.iterrows():
        g = m[m["bid_id"].eq(r["bid_id"])]
        price = r["gross_sales"]
        if g.empty:
            rows.append({"bid_id": r["bid_id"], "sol_no": r["sol_no"], "result": "Award Status Unknown",
                         "match_method": "", "our_price": price})
            continue
        ours, others = g[g["is_us"]], g[~g["is_us"]]
        if len(ours):
            res = "Award Status Unknown" if ours["terminated"].all() else "Won"
            w = ours
        else:
            # the award to another company was terminated / cancelled -> the buy was cancelled
            res, w = ("Award Status Unknown" if others["terminated"].all() or others["recipient"].fillna("").eq("").all() else "Lost"), others
        win_price = w["award_amount"].sum(min_count=len(w))
        rows.append({
            "bid_id": r["bid_id"], "sol_no": r["sol_no"], "result": res,
            "match_method": g["match_method"].iloc[0],
            "winner": "; ".join(dict.fromkeys(w["recipient"])), "winner_count": w["recipient"].nunique(),
            "winning_price": win_price, "our_price": price,
            "price_diff": price - win_price if pd.notna(price) else np.nan,
            "price_diff_pct": (price - win_price) / win_price * 100 if pd.notna(price) and win_price > 0 else np.nan,
            "award_piid": "; ".join(dict.fromkeys(w["piid"].astype(str))),
            "award_date": w["award_date"].min(), "offers_received": w["offers_received"].iloc[0],
            "extent_competed": w["extent_competed"].iloc[0],
            "solicitation_procedures": w["solicitation_procedures"].iloc[0],
            "set_aside": w["set_aside"].iloc[0], "terminated": bool(w["terminated"].any()),
            "link": w["link"].iloc[0],
        })
    return pd.DataFrame(rows)


def main() -> None:
    identity()
    t0 = time.time()
    bids = load_bids()
    print(f"USAspending: matching {len(bids):,} SAM.gov bids")
    tx = scan(bids)
    print(f"  Aggregating {len(tx):,} retained transactions ...", flush=True)
    awards = to_awards(tx)
    print(f"  Aggregated {len(awards):,} unique awards ({time.time() - t0:.0f}s so far). Starting matching ...",
          flush=True)
    del tx
    links = match(bids, awards)
    print(f"  Matching finished ({time.time() - t0:.0f}s so far). Writing results ...", flush=True)
    res = results(bids, awards, links)
    res = res.reindex(columns=["bid_id", "sol_no", "result", "match_method", "winner", "winner_count", "winning_price", "our_price", "price_diff", "price_diff_pct", "award_piid", "award_date", "offers_received", "extent_competed", "solicitation_procedures", "set_aside", "terminated", "link"])
    tied = links.merge(awards, on="award_key", how="left")
    cols = ["bid_id", "match_method", "piid", "sol_id", "recipient", "is_us", "award_amount", "award_date",
            "offers_received", "extent_competed", "solicitation_procedures", "set_aside", "terminated",
            "agency", "office_code", "office_name", "naics", "psc", "award_type", "obligated_total",
            "current_value", "transactions", "description", "link", "source_file", "award_key", "award_amount_basis"]
    tied = tied.reindex(columns=cols)
    tied.to_csv(DATA / "usa_awards.csv", index=False)
    # how often each company wins at each office (used for "Regular supplier to that office")
    if len(awards):
        ws = (awards[awards["recipient"].ne("")].groupby(["recipient", "office_code"]).size()
              .rename("office_awards").reset_index())
        ws = ws[ws["recipient"].isin(set(tied["recipient"].dropna()))]
        ws.to_csv(DATA / "usa_winner_stats.csv", index=False)
    else:
        pd.DataFrame(columns=["recipient", "office_code", "office_awards"]).to_csv(DATA / "usa_winner_stats.csv", index=False)
    res.to_csv(DATA / "bid_results.csv", index=False)
    vc = res["result"].value_counts()
    print("\nDone. Inferred results retain evidence labels; financial quality is evaluated separately.")
    print(f"  data\\usa_awards.csv   {len(tied):,} awards tied to our bids")
    print(f"  data\\bid_results.csv  {len(res):,} bids: " + ", ".join(f"{k} {v}" for k, v in vc.items()))
    def level(m: str) -> str:
        if m.startswith("Office + NAICS"):
            return "Office + NAICS/PSC + item word (please check)"
        if m.startswith("Office + "):
            return "Office + NSN / part # / item words (please check)"
        return m
    lvl = res.loc[res["match_method"].fillna("").ne(""), "match_method"].map(level)
    for k, v in lvl.value_counts().items():
        print(f"    matched by {k}: {v}")
    lost = res[res["result"].eq("Lost")]
    if len(lost):
        print(f"  Lost: {len(lost)} bids. Our price {lost['our_price'].sum():,.0f} vs winners "
              f"{lost['winning_price'].sum():,.0f} (we were {lost['price_diff'].sum():+,.0f} in total; "
              f"{(lost['price_diff_pct'] < -5).sum()} lower, {(lost['price_diff_pct'].abs() <= 5).sum()} close, "
              f"{(lost['price_diff_pct'] > 5).sum()} higher)")
    won = res[res["result"].eq("Won")]
    if len(won):
        print(f"  Won: {len(won)} bids worth {won['winning_price'].sum():,.0f}")
    print(f"  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
