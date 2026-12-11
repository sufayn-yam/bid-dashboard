"""
award_full_details.py - full details for every award tied to our bids (won AND lost), one row per award number.

find_awards.bat runs this as the last step (prep\\run_award_update.py). Works for YAM and AMAFHH.

Order (cheapest first). Each award is looked up only until it is complete:
  1. Local files (no internet)
       data\\usa_awards.csv              awards matched from your downloaded USAspending files
       local search database             every transaction of the award (all modifications)
       data\\input\\awards (AMAFHH)       your own award export
  2. USAspending.gov API (free, no key) the award's own page: total obligated (all modifications),
                                        winner + UEI, signed date, end date, offers, contract type,
                                        department / agency / office, description, solicitation #
  3. SAM.gov Contract Awards API        ONLY if you type y when asked. At most 5 calls per run
                                        (each call covers up to 10 awards / solicitations).
                                        Key: sam_search.local in the dashboard folder (never printed).

Writes data\\award_full_details.csv. The award presentation reads it.
Awards already complete are not looked up again, so the next run only searches new or missing ones.

Run on its own:
    python prep\\award_full_details.py                 normal run (asks before SAM.gov)
    python prep\\award_full_details.py --no-sam        never use SAM.gov
    python prep\\award_full_details.py --no-internet   local files only
    python prep\\award_full_details.py --refresh       look every award up again
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

PREP = Path(__file__).resolve().parent
ROOT = PREP.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PREP))

AMAFHH = (ROOT / "company_config.py").exists()
if AMAFHH:
    from company_config import DATA, own_recipient  # noqa: E402
    COMPANY = "AMAFHH"

    def is_ours(name, uei="") -> bool:
        try:
            return bool(own_recipient(name, uei))
        except Exception:  # noqa: BLE001
            return False
else:
    DATA = ROOT / "data"
    COMPANY = "YAM TECH"

    def is_ours(name, uei="") -> bool:
        return bool(re.search(r"\bYAM\s*TECH", str(name or ""), re.I))

OUT = DATA / "award_full_details.csv"
USA = "https://api.usaspending.gov/api/v2"
SAM_AWARDS = "https://api.sam.gov/contract-awards/v1/search"
SAM_MAX_CALLS = 5
SAM_BATCH = 10          # award #s per SAM.gov call
SAM_BATCH_SOL = 25      # solicitation #s per SAM.gov call (bids with no award # yet: these come first)
SAM_RECHECK_DAYS = 7
DB_PATHS = [ROOT / "data" / "bid_search" / "search.sqlite3", ROOT.parent / "data" / "bid_search" / "search.sqlite3"]
KEY_FILES = [ROOT / "sam_search.local", ROOT.parent / "sam_search.local", DATA / "sam_search.local"]

FIELDS = ["piid", "bid_ids", "sol_no", "outcome", "winner", "winner_uei", "amount_total", "amount_basis",
          "base_and_all_options", "award_date", "completion_date", "offers", "contract_type", "department", "agency",
          "office", "description", "naics", "psc", "set_aside", "extent_competed", "link", "source", "complete",
          "missing", "usa_checked_at", "sam_checked_at", "updated_at"]
REQUIRED = {"winner": "winner", "amount_total": "amount", "award_date": "award date", "winner_uei": "UEI",
            "contract_type": "contract type", "completion_date": "completion date", "agency": "agency"}


# ------------------------------------------------------------------------------------------------ helpers
def key(s) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def txt(v) -> str:
    s = "" if v is None else str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat", "<na>") else s


def num(v):
    t = txt(v).replace("$", "").replace(",", "")
    if t in ("", "--", "-"):
        return None
    if t.startswith("(") and t.endswith(")"):
        t = "-" + t[1:-1]
    try:
        return float(t)
    except ValueError:
        return None


def day(v) -> str:
    d = pd.to_datetime(txt(v), errors="coerce")
    return "" if pd.isna(d) else d.strftime("%Y-%m-%d")


def dig(obj, *names):
    """First non-empty value under any of the names, anywhere in a nested JSON object."""
    stack = [obj]
    while stack:
        o = stack.pop(0)
        if isinstance(o, dict):
            for n in names:
                if n in o and o[n] not in (None, "", [], {}):
                    v = o[n]
                    return v.get("name") or v.get("description") or v.get("code") if isinstance(v, dict) else v
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)
    return None


def say(msg: str = "") -> None:
    print(msg, flush=True)


def http(url: str, body: dict | None = None, pause: float = 0.4) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "Accept": "application/json",
                                                         "User-Agent": "bid-dashboard/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                time.sleep(pause)
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except urllib.error.URLError:
            if attempt < 2:
                time.sleep(5)
                continue
            raise
    return {}


def finish(r: dict) -> dict:
    miss = [lab for f, lab in REQUIRED.items() if r.get(f) in (None, "")]
    r["missing"] = ", ".join(miss)
    if r.get("winner"):
        r["outcome"] = "Won" if is_ours(r.get("winner"), r.get("winner_uei")) else "Lost"
    r["complete"] = (not miss) or bool(r.get("usa_checked_at") and "USAspending API" in r.get("source", "")) \
        or bool(r.get("sam_checked_at") and "SAM.gov" in r.get("source", ""))
    r["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return r


def merge(r: dict, new: dict, source: str, authoritative: bool = False) -> None:
    """Fill fields from a source. An authoritative source (the award's own record) replaces local values."""
    used = False
    for f, v in new.items():
        if v in (None, ""):
            continue
        if authoritative or r.get(f) in (None, ""):
            if r.get(f) != v:
                used = True
            r[f] = v
    if used and source not in r.get("source", ""):
        r["source"] = "; ".join(x for x in (r.get("source", ""), source) if x)


# ------------------------------------------------------------------------------------------------ targets
def targets(board: pd.DataFrame | None) -> tuple[dict, list]:
    """{piid_key: {piid, bid_ids, sol_no}} for every won / lost bid with an award #, plus the solicitations of
    won / lost bids that have no award # yet (SAM.gov can find those by solicitation #)."""
    out, sols = {}, []
    if board is not None and len(board):
        b = board.copy()
        st = b["status"].astype(str)
        dec = b[st.isin(["Won", "Lost", "Award Status Unknown", "Not Awarded Yet"])]
        for _, r in dec.iterrows():
            piids = [p.strip() for p in txt(r.get("award_piid")).split(";") if p.strip()]
            for p in piids:
                t = out.setdefault(key(p), {"piid": p, "bid_ids": [], "sol_no": txt(r.get("sol_no"))})
                t["bid_ids"].append(txt(r.get("bid_id")))
            if not piids and txt(r.get("sol_key") or r.get("sol_no")) and str(r.get("status")) != "Not Awarded Yet":
                sols.append({"bid_id": txt(r.get("bid_id")), "sol_no": txt(r.get("sol_no")), "status": str(r.get("status")),
                             "sol_key": key(r.get("sol_key") or r.get("sol_no"))})
    for p, sol in own_award_file_piids():
        out.setdefault(key(p), {"piid": p, "bid_ids": [], "sol_no": sol})
    return out, sols


def own_award_file_piids() -> list[tuple[str, str]]:
    folder = DATA / "input" / "awards"
    rows = []
    for f in sorted(folder.rglob("*")) if folder.exists() else []:
        if f.suffix.lower() not in (".csv", ".xlsx"):
            continue
        try:
            d = pd.read_excel(f, dtype=str) if f.suffix.lower() == ".xlsx" else pd.read_csv(f, dtype=str, encoding="utf-8-sig")
        except Exception:  # noqa: BLE001
            continue
        cols = {re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_"): c for c in d.columns}
        pc = next((cols[c] for c in ("award_id_piid", "award_id", "piid") if c in cols), None)
        sc = next((cols[c] for c in ("solicitation_identifier", "solicitation_id", "solicitation_number") if c in cols), None)
        if pc:
            rows += [(txt(p), txt(s) if sc else "") for p, s in zip(d[pc], d[sc] if sc else [""] * len(d)) if txt(p)]
    return rows


# ------------------------------------------------------------------------------------------------ 1. local
def local_usa_awards() -> dict:
    """data\\usa_awards.csv (made from your downloaded USAspending files) -> {piid_key: fields}."""
    f = DATA / "usa_awards.csv"
    if not f.exists():
        return {}
    a = pd.read_csv(f, dtype=str).fillna("")
    out = {}
    for _, r in a.iterrows():
        k = key(r.get("piid"))
        if not k:
            continue
        tot = num(r.get("obligated_total"))
        amt = tot if tot and tot > 0 else num(r.get("award_amount"))
        out.setdefault(k, {
            "winner": txt(r.get("recipient")), "amount_total": amt,
            "amount_basis": "total obligated, all modifications" if tot and tot > 0 else txt(r.get("award_amount_basis")),
            "base_and_all_options": num(r.get("current_value")), "award_date": day(r.get("award_date")),
            "offers": txt(r.get("offers_received")), "agency": txt(r.get("agency")), "office": txt(r.get("office_name")),
            "description": txt(r.get("description"))[:300], "naics": txt(r.get("naics")), "psc": txt(r.get("psc")),
            "set_aside": txt(r.get("set_aside")), "extent_competed": txt(r.get("extent_competed")),
            "sol_no": txt(r.get("sol_id")), "link": txt(r.get("link")), "contract_type": "",
        })
    return out


def local_db_award(con, pk: str) -> dict:
    """Every transaction of the award in the local search database: base + all modifications."""
    try:
        rows = con.execute("SELECT recipient, event_date, amount, offers, link, agency, title, sol_key FROM records "
                           "WHERE piid_key=? AND kind='Award'", (pk,)).fetchall()
    except sqlite3.Error:
        return {}
    if not rows:
        return {}
    rows = sorted(rows, key=lambda x: txt(x[1]))
    amts = [num(r[2]) for r in rows if num(r[2]) is not None]
    first = lambda i: next((txt(r[i]) for r in rows if txt(r[i])), "")  # noqa: E731
    return {"winner": first(0), "award_date": day(rows[0][1]), "amount_total": sum(amts) if amts else None,
            "amount_basis": f"sum of {len(amts)} transaction(s) in local database" if amts else "",
            "offers": first(3), "link": first(4), "agency": first(5), "description": first(6)[:300]}


def stage_local(rows: dict, todo: list) -> None:
    say(f"\n[1/3] LOCAL FILES: {len(todo)} award(s) to complete")
    ua = local_usa_awards()
    say(f"      usa_awards.csv: {len(ua):,} awards from your downloaded USAspending files")
    db = next((p for p in DB_PATHS if p.exists()), None)
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True) if db else None
    say(f"      local search database: {'found' if con else 'not found, skipped'}")
    got = 0
    for i, pk in enumerate(todo, 1):
        r = rows[pk]
        before = r.get("source", "")
        if pk in ua:
            merge(r, ua[pk], "Local: usa_awards.csv")
        if con is not None:
            merge(r, local_db_award(con, pk), "Local: search database")
        finish(r)
        got += r.get("source", "") != before
        if i % 50 == 0 or i == len(todo):
            say(f"      {i}/{len(todo)} checked, {got} filled from local files")
    done = sum(rows[pk]["complete"] for pk in todo)
    say(f"      Local result: {got} award(s) got details, {done} fully complete")


# ------------------------------------------------------------------------------------------------ 2. USAspending
def usa_find(piid: str, hint_winner: str = "") -> str:
    body = {"filters": {"award_type_codes": ["A", "B", "C", "D"], "award_ids": [piid],
                        "time_period": [{"start_date": "2007-10-01", "end_date": date.today().isoformat()}]},
            "fields": ["Award ID", "Recipient Name", "Award Amount", "generated_internal_id"], "limit": 10}
    res = http(f"{USA}/search/spending_by_award/", body).get("results", [])
    res = [x for x in res if key(x.get("Award ID")) == key(piid)]
    if not res:
        return ""
    if hint_winner and len(res) > 1:
        res.sort(key=lambda x: key(x.get("Recipient Name")) != key(hint_winner))
    return txt(res[0].get("generated_internal_id"))


def usa_details(gid: str) -> dict:
    d = http(f"{USA}/awards/{urllib.parse.quote(gid)}/")
    c = d.get("latest_transaction_contract_data") or {}
    rec = d.get("recipient") or {}
    ag = d.get("awarding_agency") or {}
    pop = d.get("period_of_performance") or {}
    tot = num(d.get("total_obligation"))
    return {
        "winner": txt(rec.get("recipient_name")), "winner_uei": txt(rec.get("recipient_uei")),
        "amount_total": tot, "amount_basis": "total obligated, all modifications (USAspending)" if tot is not None else "",
        "base_and_all_options": num(d.get("base_and_all_options_value")),
        "award_date": day(d.get("date_signed")),
        "completion_date": day(pop.get("end_date") or pop.get("potential_end_date")),
        "offers": txt(c.get("number_of_offers_received")),
        "contract_type": txt(c.get("type_of_contract_pricing_description")),
        "department": txt((ag.get("toptier_agency") or {}).get("name")),
        "agency": txt((ag.get("subtier_agency") or {}).get("name")),
        "office": txt(ag.get("office_agency_name")),
        "description": txt(d.get("description"))[:300],
        "naics": txt(c.get("naics")), "psc": txt(c.get("product_or_service_code")),
        "set_aside": txt(c.get("type_set_aside_description")),
        "extent_competed": txt(c.get("extent_competed_description")),
        "sol_no": txt(c.get("solicitation_identifier")),
        "link": f"https://www.usaspending.gov/award/{gid}",
    }


def stage_usaspending(rows: dict, todo: list) -> None:
    say(f"\n[2/3] USASPENDING.GOV API (free, no key): {len(todo)} award(s) still missing details")
    found = 0
    for i, pk in enumerate(todo, 1):
        r = rows[pk]
        try:
            gid = usa_find(r["piid"], r.get("winner", ""))
            if gid:
                merge(r, usa_details(gid), "USAspending API", authoritative=True)
                found += 1
                msg = f"found: {r.get('winner', '')[:30]}, ${r.get('amount_total') or 0:,.2f}, signed {r.get('award_date')}"
            else:
                msg = "not on USAspending yet (DoD awards appear about 90 days after signing)"
            r["usa_checked_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        except Exception as e:  # noqa: BLE001 - one award must not stop the run
            msg = f"error ({str(e)[:80]}); will retry next run"
        finish(r)
        say(f"      {i}/{len(todo)} {r['piid']}: {msg}")
    say(f"      USAspending result: {found} of {len(todo)} found")


# ------------------------------------------------------------------------------------------------ 2b. office search
OFFICE_RX = re.compile(r"^([A-Z0-9]{6}\d{2})[A-Z]")        # office code (6) + fiscal year (2), e.g. FA4418 26
SOLCACHE = DATA / "cache" / "usa_award_solicitations.csv"
OFFICE_STATE = DATA / "cache" / "usa_office_search.json"
OFFICE_RECHECK_DAYS = 7


def office_awards(prefix: str, start: str, how: str) -> list:
    """Awards whose award # starts with prefix, signed since start. how = 'award_ids' (award # filter) or
    'keywords' (text search, used when the award # filter returns nothing)."""
    res, page = [], 1
    while page <= 5:
        body = {"filters": {"award_type_codes": ["A", "B", "C", "D"], how: [prefix],
                            "time_period": [{"start_date": max(start, "2007-10-01"), "end_date": date.today().isoformat()}]},
                "fields": ["Award ID", "Recipient Name", "Award Amount", "Start Date", "generated_internal_id"],
                "limit": 100, "page": page}
        r = http(f"{USA}/search/spending_by_award/", body)
        res += [x for x in r.get("results", []) if key(x.get("Award ID")).startswith(prefix)]
        if not (r.get("page_metadata") or {}).get("hasNext"):
            break
        page += 1
    return res


def stage_office_search(board, rows: dict) -> int:
    """Open bids (Unknown / Not Awarded Yet): ask USAspending for every award whose award # starts with the same
    office code + year as our solicitation (FA441826Q0068 -> awards FA441826...), signed after our bid, then read
    each award's own solicitation # and keep only exact matches. This finds awards whose number has nothing to do
    with the solicitation number (FA441826P0058 for FA441826Q0068), which no other step can find."""
    if board is None or not len(board):
        return 0
    st = board["status"].astype(str)
    open_b = board[st.isin(["Award Status Unknown", "Not Awarded Yet"])].copy()
    open_b["sk"] = open_b["sol_key"].fillna(open_b.get("sol_no", "")).map(key)
    open_b["prefix"] = open_b["sk"].str.extract(OFFICE_RX)[0]
    open_b = open_b[open_b["prefix"].notna()]
    memo = json.loads(OFFICE_STATE.read_text(encoding="utf-8")) if OFFICE_STATE.exists() else {}
    today = date.today()
    due = lambda b: not memo.get(b) or (today - date.fromisoformat(memo[b])).days >= OFFICE_RECHECK_DAYS  # noqa: E731
    todo = open_b[open_b["bid_id"].map(due)]
    say(f"\n[2b/3] USASPENDING OFFICE SEARCH (free): {len(open_b)} open bid(s) with an office-style solicitation #, "
        f"{len(open_b) - len(todo)} skipped (searched in the last {OFFICE_RECHECK_DAYS} days), "
        f"{todo['prefix'].nunique() if len(todo) else 0} office/year group(s) to search")
    if todo.empty:
        return 0
    cache = pd.read_csv(SOLCACHE, dtype=str).fillna("") if SOLCACHE.exists() else pd.DataFrame(
        columns=["gid", "piid", "sol", "recipient", "uei", "amount", "date"])
    known = {r["gid"]: r for _, r in cache.iterrows()}
    new_cache, found = [], 0
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    for gi, (prefix, g) in enumerate(todo.groupby("prefix"), 1):
        start = pd.to_datetime(g.get("bid_date"), errors="coerce").min()
        start = (start - timedelta(days=2)).date().isoformat() if pd.notna(start) else "2019-10-01"
        want = {sk: b for sk, b in zip(g["sk"], g.to_dict("records"))}
        try:
            res = office_awards(prefix, start, "award_ids") or office_awards(prefix, start, "keywords")
        except Exception as e:  # noqa: BLE001
            say(f"      {gi}. {prefix}: error ({str(e)[:80]}); will retry next run")
            continue
        hits = 0
        for x in res:
            gid = txt(x.get("generated_internal_id"))
            if not gid:
                continue
            c = known.get(gid)
            if c is None:
                try:
                    d = usa_details(gid)
                except Exception:  # noqa: BLE001
                    continue
                c = {"gid": gid, "piid": txt(x.get("Award ID")), "sol": key(d.get("sol_no")), "recipient": d.get("winner", ""),
                     "uei": d.get("winner_uei", ""), "amount": d.get("amount_total"), "date": d.get("award_date", ""),
                     "_d": d}
                known[gid] = c
                new_cache.append({k: v for k, v in c.items() if k != "_d"})
            b = want.get(key(c["sol"]))
            if not b:
                continue
            d = c.get("_d") or usa_details(gid)
            pk = key(c["piid"])
            r = rows.setdefault(pk, {"piid": c["piid"], "bid_ids": "", "sol_no": b.get("sol_no", "")})
            r["bid_ids"] = "; ".join(x for x in dict.fromkeys(txt(r.get("bid_ids")).split("; ") + [b["bid_id"]]) if x)
            merge(r, d, "USAspending API (office search)", authoritative=True)
            r["usa_checked_at"] = stamp
            finish(r)
            EVIDENCE.append({"bid_id": b["bid_id"], "sol_no": b.get("sol_no", ""), "level": "Exact",
                             "outcome": "Ours" if is_ours(d.get("winner"), d.get("winner_uei")) else "Other company",
                             "source": "USAspending API (office search)", "match_on": "Solicitation # on the award",
                             "award_piid": c["piid"], "winner": d.get("winner", ""), "winner_uei": d.get("winner_uei", ""),
                             "amount": d.get("amount_total"), "amount_basis": d.get("amount_basis", ""),
                             "award_date": d.get("award_date", ""), "offers": d.get("offers", ""),
                             "link": d.get("link", ""), "note": "award_full_details.py", "found_at": stamp})
            hits += 1
        found += hits
        for bid in g["bid_id"]:
            memo[bid] = today.isoformat()
        say(f"      {gi}. {prefix}: {len(g)} open bid(s), {len(res)} award(s) from this office since our bid, "
            f"{hits} matched by solicitation #")
    if new_cache:
        SOLCACHE.parent.mkdir(parents=True, exist_ok=True)
        pd.concat([cache, pd.DataFrame(new_cache)], ignore_index=True).drop_duplicates("gid").to_csv(SOLCACHE, index=False)
    OFFICE_STATE.parent.mkdir(parents=True, exist_ok=True)
    OFFICE_STATE.write_text(json.dumps(memo), encoding="utf-8")
    say(f"      Office search result: {found} open bid(s) matched to an award")
    return found


# ------------------------------------------------------------------------------------------------ 3. SAM.gov
def sam_key() -> str:
    """Reads the key from sam_search.local. Never printed."""
    try:
        from resolve_unknowns import local_config
    except Exception:  # noqa: BLE001
        local_config = None
    for f in KEY_FILES:
        if f.exists():
            if local_config:
                k = local_config(str(f)).get("key", "")
            else:
                m = re.search(r"(?im)^\s*[\w.-]*key[\w.-]*\s*[=:]\s*['\"]?([^'\"\s]+)", f.read_text(encoding="utf-8-sig"))
                k = m.group(1) if m else ""
            if k:
                return k
    return ""


def sam_items(param: str, values: list, api_key: str) -> list:
    q = urllib.parse.urlencode({"api_key": api_key, param: "~".join(values), "limit": 100}, safe="~")
    res = http(f"{SAM_AWARDS}?{q}", pause=1.0)
    return res.get("awardSummary") or res.get("data") or []


def sam_parse(items: list) -> dict:
    """SAM.gov rows (base award + modifications) -> {piid_key: fields}."""
    groups: dict[str, list] = {}
    for it in items:
        p = txt(dig(it, "piid"))
        if p:
            groups.setdefault(key(p), []).append(it)
    out = {}
    for pk, g in groups.items():
        g.sort(key=lambda it: (txt(dig(it, "modificationNumber")) not in ("0", "00", "000", ""), txt(dig(it, "dateSigned"))))
        base = g[0]
        obl = [num(dig(it, "actionObligation", "dollarsObligated")) for it in g]
        obl = [x for x in obl if x is not None]
        tot = num(dig(base, "totalDollarsObligated", "totalActionObligation"))
        amt = tot if tot is not None else (sum(obl) if obl else None)
        out[pk] = {
            "piid": txt(dig(base, "piid")), "winner": txt(dig(base, "awardeeName", "awardeeLegalBusinessName", "legalBusinessName")),
            "winner_uei": txt(dig(base, "awardeeUniqueEntityId", "uniqueEntityId")),
            "amount_total": amt, "amount_basis": "total obligated, all modifications (SAM.gov)" if amt is not None else "",
            "base_and_all_options": num(dig(base, "baseAndAllOptionsValue")),
            "award_date": day(dig(base, "dateSigned")),
            "completion_date": day(dig(g[-1], "ultimateCompletionDate", "currentCompletionDate", "estimatedUltimateCompletionDate")),
            "offers": txt(dig(base, "numberOfOffersReceived")),
            "contract_type": txt(dig(base, "typeOfContractPricing", "typeOfContractPricingName")),
            "department": txt(dig(base, "contractingDepartmentName", "departmentName")),
            "agency": txt(dig(base, "contractingSubtierName", "subtierName", "contractingAgencyName")),
            "office": txt(dig(base, "contractingOfficeName", "officeName")),
            "description": txt(dig(base, "descriptionOfContractRequirement", "description"))[:300],
            "naics": txt(dig(base, "naicsCode")), "psc": txt(dig(base, "productOrServiceCode", "pscCode")),
            "set_aside": txt(dig(base, "typeOfSetAside", "typeOfSetAsideName")),
            "sol_no": txt(dig(base, "solicitationId", "solicitationID")),
            "link": "https://sam.gov/search/?index=cont&q=" + urllib.parse.quote(txt(dig(base, "piid"))),
        }
    return out


EVIDENCE: list[dict] = []


def save_evidence() -> int:
    """Awards found by solicitation # go into award_evidence.csv, so the dashboard's Unknown count drops."""
    if not EVIDENCE:
        return 0
    f = DATA / "award_evidence.csv"
    old = pd.read_csv(f, dtype=str) if f.exists() else pd.DataFrame()
    new = pd.DataFrame(EVIDENCE).astype(str)
    out = pd.concat([old, new], ignore_index=True)
    out = out.drop_duplicates([c for c in ("bid_id", "level", "source", "award_piid", "outcome") if c in out])
    out.to_csv(f, index=False)
    return len(new)


def ask(question: str) -> bool:
    if not sys.stdin or not sys.stdin.isatty():
        say("      (no keyboard in this window, so SAM.gov is skipped)")
        return False
    try:
        return input(question).strip().lower() in ("y", "yes")
    except EOFError:
        return False


def stage_sam(rows: dict, todo: list, sols: list, allowed: bool) -> None:
    now = datetime.now()
    fresh = lambda r: txt(r.get("sam_checked_at")) and (  # noqa: E731
        now - pd.to_datetime(r["sam_checked_at"]) < timedelta(days=SAM_RECHECK_DAYS))
    todo = [pk for pk in todo if not fresh(rows[pk])]
    sols = [s for s in sols if s["sol_key"]]
    say(f"\n[3/3] SAM.GOV CONTRACT AWARDS API: {len(todo)} award(s) still incomplete, "
        f"{len(sols)} bid(s) with no award # yet (won/lost or status unknown)")
    if not todo and not sols:
        say("      Nothing left for SAM.gov.")
        return
    if not allowed:
        say("      SAM.gov skipped (--no-sam / --no-internet).")
        return
    k = sam_key()
    if not k:
        say("      SAM.gov skipped: no key found in sam_search.local.")
        return
    # bids with no award # first (they lower the Unknown count), then details for incomplete awards
    sols = sorted(sols, key=lambda x: x.get("status") != "Award Status Unknown")
    calls_sols = min(SAM_MAX_CALLS, -(-len(sols) // SAM_BATCH_SOL))
    calls_awards = min(SAM_MAX_CALLS - calls_sols, -(-len(todo) // SAM_BATCH))
    covered = min(len(todo), calls_awards * SAM_BATCH) + min(len(sols), calls_sols * SAM_BATCH_SOL)
    say(f"      Plan: {calls_awards + calls_sols} call(s) (limit {SAM_MAX_CALLS}), covering {covered} item(s), "
        f"{SAM_BATCH_SOL} solicitations or {SAM_BATCH} award #s per call; bids with no award # first.")
    if not ask(f"      Use SAM.gov now? This uses {calls_awards + calls_sols} of your daily SAM.gov calls. (y/n): "):
        say("      SAM.gov skipped (you answered no).")
        return
    stamp = now.strftime("%Y-%m-%d %H:%M")
    n = 0
    for i in range(calls_sols):
        chunk = sols[i * SAM_BATCH_SOL:(i + 1) * SAM_BATCH_SOL]
        n += 1
        try:
            got = sam_parse(sam_items("solicitationID", [s["sol_key"] for s in chunk], k))
        except Exception as e:  # noqa: BLE001
            say(f"      call {n}/{calls_awards + calls_sols}: SAM.gov error ({str(e)[:80]}); stopping SAM.gov for this run")
            return
        bysol = {s["sol_key"]: s for s in chunk}
        added = 0
        for pk, f in got.items():
            s = bysol.get(key(f.get("sol_no")))
            if not s:
                continue
            r = rows.setdefault(pk, {"piid": f["piid"], "bid_ids": "", "sol_no": s["sol_no"]})
            r["bid_ids"] = "; ".join(x for x in dict.fromkeys(txt(r.get("bid_ids")).split("; ") + [s["bid_id"]]) if x)
            merge(r, f, "SAM.gov Contract Awards API", authoritative=True)
            r["sam_checked_at"] = stamp
            finish(r)
            added += 1
            EVIDENCE.append({"bid_id": s["bid_id"], "sol_no": s["sol_no"], "level": "Exact",
                             "outcome": "Ours" if is_ours(f.get("winner"), f.get("winner_uei")) else "Other company",
                             "source": "SAM.gov Contract Awards API", "match_on": "Solicitation #",
                             "award_piid": f.get("piid", ""), "winner": f.get("winner", ""),
                             "winner_uei": f.get("winner_uei", ""), "amount": f.get("amount_total"),
                             "amount_basis": f.get("amount_basis", ""), "award_date": f.get("award_date", ""),
                             "offers": f.get("offers", ""), "link": f.get("link", ""), "note": "award_full_details.py",
                             "found_at": stamp})
        say(f"      call {n}/{calls_awards + calls_sols}: {len(chunk)} solicitation(s) asked, {added} award(s) found")
    for i in range(calls_awards):
        chunk = todo[i * SAM_BATCH:(i + 1) * SAM_BATCH]
        n += 1
        try:
            got = sam_parse(sam_items("piid", [rows[pk]["piid"] for pk in chunk], k))
        except Exception as e:  # noqa: BLE001
            say(f"      call {n}/{calls_awards + calls_sols}: SAM.gov error ({str(e)[:80]}); stopping SAM.gov for this run")
            return
        for pk in chunk:
            if pk in got:
                merge(rows[pk], got[pk], "SAM.gov Contract Awards API", authoritative=True)
            rows[pk]["sam_checked_at"] = stamp
            finish(rows[pk])
        say(f"      call {n}/{calls_awards + calls_sols}: {len(chunk)} award #(s) asked, {sum(pk in got for pk in chunk)} found")


# ------------------------------------------------------------------------------------------------ NAICS names
def naics_titles(board, no_internet: bool) -> None:
    """Official NAICS titles for every code in our bids -> data\\naics_titles.csv (the presentation shows
    '334111 (Electronic computer manufacturing)'). Codes already saved are not asked again."""
    if board is None or "naics" not in board:
        return
    f = DATA / "naics_titles.csv"
    old = pd.read_csv(f, dtype=str).fillna("") if f.exists() else pd.DataFrame(columns=["naics", "title"])
    have = set(old["naics"])
    codes = sorted({c for c in board["naics"].astype(str).str.extract(r"(\d{6})")[0].dropna()} - have)
    say(f"\nNAICS names: {len(have)} saved, {len(codes)} new code(s) to look up")
    if not codes or no_internet:
        return
    rows = []
    for c in codes:
        try:
            r = (http(f"{USA}/references/naics/{c}/").get("results") or [{}])[0]
            t = txt(r.get("naics_description"))
            if t:
                rows.append({"naics": c, "title": t.capitalize()})
        except Exception as e:  # noqa: BLE001
            say(f"      {c}: error ({str(e)[:60]})")
    if rows:
        pd.concat([old, pd.DataFrame(rows)], ignore_index=True).to_csv(f, index=False)
    say(f"      saved {len(rows)} new NAICS name(s) to {f.name}")


# ------------------------------------------------------------------------------------------------ main
def load_board():
    try:
        from resolve_unknowns import load_board as lb
        return lb()
    except Exception as e:  # noqa: BLE001
        say(f"      Could not load the dashboard's bids ({str(e)[:120]}); using award numbers from files only.")
        return None


def run(board, no_internet=False, no_sam=False, refresh=False) -> pd.DataFrame:
    t0 = time.time()
    say(f"{COMPANY}: full award details (award #, winner, UEI, amount with all modifications, dates, offers, "
        f"contract type, agency, office)")
    say(f"Data folder: {DATA}")
    tg, sols = targets(board)
    old = pd.read_csv(OUT, dtype=str).fillna("") if OUT.exists() else pd.DataFrame(columns=FIELDS)
    rows = {key(r["piid"]): {k: txt(v) for k, v in r.items()} for _, r in old.iterrows() if key(r.get("piid"))}
    for r in rows.values():
        for f in ("amount_total", "base_and_all_options"):
            r[f] = num(r.get(f))
        r["complete"] = str(r.get("complete")).lower() == "true"
    for pk, t in tg.items():
        r = rows.setdefault(pk, {"piid": t["piid"]})
        ids = txt(r.get("bid_ids")).split("; ") + t["bid_ids"]
        r["bid_ids"] = "; ".join(x for x in dict.fromkeys(ids) if x)
        r["sol_no"] = r.get("sol_no") or t["sol_no"]
        if refresh:
            r["complete"] = False
            r["usa_checked_at"] = r["sam_checked_at"] = ""
    known_sols = {key(r.get("sol_no")) for r in rows.values()}
    sols = [s for s in sols if s["sol_key"] not in known_sols]
    todo = [pk for pk in tg if not rows[pk].get("complete")]
    say(f"{len(tg)} award number(s) on won/lost bids: {len(tg) - len(todo)} already complete (kept), "
        f"{len(todo)} to look up.")
    if todo:
        stage_local(rows, todo)
    todo = [pk for pk in todo if not rows[pk].get("complete")]
    if no_internet:
        say("\n[2/3] USAspending skipped (--no-internet)")
    elif todo:
        stage_usaspending(rows, todo)
    else:
        say("\n[2/3] USAspending: nothing left to look up")
    todo = [pk for pk in todo if not rows[pk].get("complete")]
    if not no_internet:
        matched = stage_office_search(board, rows)
        if matched:
            done_bids = {e["bid_id"] for e in EVIDENCE}
            sols = [x for x in sols if x["bid_id"] not in done_bids]
    stage_sam(rows, todo, sols, allowed=not (no_internet or no_sam))
    n_ev = save_evidence()
    if n_ev:
        say(f"\nAdded {n_ev} award(s) found by solicitation # to award_evidence.csv: their bids are no longer Unknown "
            f"after the dashboard refreshes.")
    out = pd.DataFrame([finish(r) for r in rows.values()]).reindex(columns=FIELDS)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT, index=False)
    comp = out["complete"].astype(str).eq("True")
    say(f"\nSaved {OUT}")
    say(f"  {len(out)} award(s): {int(comp.sum())} done (found at USAspending / SAM.gov, or all fields filled), "
        f"{int((~comp).sum())} still to find ({time.time() - t0:.0f}s)")
    left = out[~comp]
    for _, r in left.head(15).iterrows():
        say(f"    {r['piid']}: missing {r['missing'] or 'details'}")
    if len(left) > 15:
        say(f"    ... and {len(left) - 15} more (see the 'missing' column in the file)")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-internet", action="store_true", help="local files only")
    ap.add_argument("--no-sam", action="store_true", help="never use SAM.gov")
    ap.add_argument("--refresh", action="store_true", help="look every award up again")
    a = ap.parse_args()
    say("Loading the dashboard's bids ...")
    board = load_board()
    run(board, a.no_internet, a.no_sam, a.refresh)
    naics_titles(board, a.no_internet)


if __name__ == "__main__":
    main()
