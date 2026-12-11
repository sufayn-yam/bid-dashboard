"""
AMAFHH Unknown-bid lookup (FPDS, the public contract data behind USAspending; no key, no login).

For every bid in unknowns_review it searches FPDS for an award and sets new_status:
  Won              award to AMAFHH (name contains AMAFHH, or UEI = OUR_UEI below)
  Lost             award to any other company (YAM TECH counts as Lost here)
  Possible Lost    no award cites our number, but one award matches item words +
                   same buying office + signed after our deadline. Open the link and confirm.
  Cancelled        the only award(s) found were fully de-obligated / terminated
  Not Awarded Yet  DoD bid with nothing public yet (DoD posts ~90 days after signing)
  Unknown          nothing public found (note says what to do next)

It also checks the candidate_award column (if filled): the candidate is accepted
when its description shares item words, or its buying office matches our solicitation.

Run (from C:\\bid-dashboard with .venv active):
  python amafhh_unknown_lookup.py
  (or give another file:  python amafhh_unknown_lookup.py "C:\\path\\file.csv")

Output: unknowns_review_RESOLVED.csv and .xlsx next to the input file.
About 3-6 seconds per bid (it pauses between calls to be polite).
"""
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

DEFAULT_INPUT = r"C:\bid-dashboard\data\amafhh\unknowns_review.csv"
OUR_NAME = "AMAFHH"
OUR_UEI = ""          # optional: put AMAFHH's 12-character UEI here for an exact match
TODAY = date.today()
DOD_LAG_DAYS = 90
PAUSE = 0.6
FEED = "https://www.fpds.gov/ezsearch/FEEDS/ATOM"
PROOF = "https://www.fpds.gov/ezsearch/search.do?indexName=awardfull&templateName=1.5.3&s=FPDS.GOV&q={}"
STOP = set("""A AN AND OR THE OF FOR TO IN ON WITH BY KIT KITS EA EACH SET SETS
SYSTEM SYSTEMS EQUIPMENT EQUIPMENTS ITEMS ITEM SUPPLIES SUPPLY PURCHASE BRAND NAME EQUAL
COMBINED SYNOPSIS SOLICITATION RFQ NEW 2026 FY26 CONS""".split())

session = requests.Session()
session.headers["User-Agent"] = "bid-status-lookup/1.0"


def txt(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


def norm_sol(s) -> str:
    s = re.sub(r"-\d{1,2}$", "", txt(s))          # drop repost suffix like FA930226Q0049-2
    return re.sub(r"[^A-Za-z0-9]", "", s).upper()


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def find_text(node, *path):
    cur = [node]
    for name in path:
        nxt = []
        for c in cur:
            for el in c.iter():
                if el is not c and local(el.tag) == name:
                    nxt.append(el)
                    break
        if not nxt:
            return ""
        cur = nxt
    el = cur[0]
    return (el.text or "").strip() or el.attrib.get("name", "").strip()


def fetch(q: str, max_pages: int = 3) -> list:
    rows = []
    for page in range(max_pages):
        for attempt in range(4):
            try:
                r = session.get(FEED, params={"FEEDNAME": "PUBLIC", "q": q, "start": page * 10}, timeout=60)
                r.raise_for_status()
                break
            except requests.RequestException:
                time.sleep(3 * (attempt + 1))
        else:
            raise RuntimeError(f"FPDS did not answer for: {q}")
        time.sleep(PAUSE)
        root = ET.fromstring(r.content)
        entries = [e for e in root if local(e.tag) == "entry"]
        for e in entries:
            def num(*p):
                try:
                    return float(find_text(e, *p) or 0)
                except ValueError:
                    return 0.0
            rows.append({
                "piid": find_text(e, "awardContractID", "PIID") or find_text(e, "PIID"),
                "mod": find_text(e, "awardContractID", "modNumber") or find_text(e, "modNumber"),
                "vendor": find_text(e, "vendorHeader", "vendorName") or find_text(e, "vendorName"),
                "uei": find_text(e, "vendorUEIInformation", "UEI") or find_text(e, "UEI"),
                "obligated": num("obligatedAmount"),
                "total": num("baseAndAllOptionsValue"),
                "signed": find_text(e, "signedDate")[:10],
                "desc": find_text(e, "descriptionOfContractRequirement"),
                "sol": find_text(e, "solicitationID"),
                "offers": find_text(e, "numberOfOffersReceived"),
                "reason": find_text(e, "reasonForModification"),
            })
        if len(entries) < 10:
            break
    return rows


def is_ours(vendor: str, uei: str) -> bool:
    return (OUR_UEI and uei.upper() == OUR_UEI.upper()) or OUR_NAME in vendor.upper()


def summarize(hits: list) -> list:
    by = {}
    for h in hits:
        if not h["piid"]:
            continue
        a = by.setdefault(h["piid"], {**h, "net": 0.0, "net_total": 0.0, "first": h["signed"], "cancel": False})
        a["net"] += h["obligated"]
        a["net_total"] += h["total"]
        if h["mod"] in ("0", "") and h["signed"]:
            a.update({k: h[k] for k in ("vendor", "uei", "signed", "desc", "offers", "obligated", "total")})
            a["first"] = h["signed"]
        if re.search(r"TERMINAT|CLOSE ?OUT", h["reason"].upper()):
            a["cancel"] = True
    out = list(by.values())
    for a in out:
        a["standing"] = not (a["cancel"] or (a["net"] <= 0.01 and a["net_total"] <= 0.01))
    return sorted(out, key=lambda a: a["first"])


def parse_date(s):
    s = txt(s)[:10]
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def is_federal(sol: str) -> bool:
    return bool(re.match(r"^[A-Z0-9]{6}\d{2}[A-Z]", sol) or sol.startswith("80NSSC"))


def is_dod(sol: str) -> bool:
    return bool(re.match(r"^(W|N\d|FA|SP|HQ|H9|HU|HT|M\d)", sol))


def keywords(item: str) -> list:
    return [w for w in re.findall(r"[A-Za-z]{4,}", txt(item).upper()) if w not in STOP][:3]


def price_gap(our, amount):
    try:
        return round((float(our) / float(amount) - 1) * 100, 1)
    except (TypeError, ValueError, ZeroDivisionError):
        return ""


def fill(res, bid, a, status, conf, note):
    amount = round(max(a["net_total"], a["net"], a["total"], a["obligated"]), 2)
    res.update({"new_status": status, "winner": a["vendor"], "winner_uei": a["uei"],
                "award_amount": amount, "award_date": a["first"], "piid": a["piid"],
                "offers": a["offers"], "proof_link": PROOF.format(a["piid"]), "confidence": conf,
                "note": note, "our_price_vs_winner_pct": price_gap(bid.get("our_price"), amount)})
    gap = res["our_price_vs_winner_pct"]
    if status == "Lost" and gap != "" and gap < 0:
        res["note"] = res["note"].rstrip(". ") + ". Our price was LOWER than the winner: request a debrief."
    return res


def classify(bid: dict) -> dict:
    sol = norm_sol(bid.get("sol_no"))
    deadline = parse_date(bid.get("deadline"))
    res = {k: "" for k in ("new_status", "winner", "winner_uei", "award_amount", "award_date", "piid",
                           "offers", "proof_link", "confidence", "note", "our_price_vs_winner_pct")}
    res["new_status"] = "Unknown"

    # 1. Check the candidate award, if one was suggested
    cand = norm_sol(bid.get("candidate_award"))
    if cand:
        aw = [a for a in summarize(fetch(cand, 1)) if a["piid"].upper() == cand]
        if aw:
            a = aw[0]
            kw = keywords(bid.get("item"))
            same_item = sum(w in a["desc"].upper() for w in kw) >= min(2, len(kw)) if kw else False
            same_office = bool(sol) and cand[:6] == sol[:6]
            if same_item or same_office:
                st = "Won" if is_ours(a["vendor"], a["uei"]) else ("Lost" if a["standing"] else "Cancelled")
                why = ("item words" if same_item else "") + (" + " if same_item and same_office else "") + \
                      ("buying office" if same_office else "")
                return fill(res, bid, a, st, "Strong" if same_item and same_office else "Possible",
                            f"Candidate checked: matches on {why}. FPDS text: {a['desc'][:100]}")

    if not sol:
        res["note"] = "No solicitation number. Find the RFQ email or portal record, then search again."
        return res
    if not is_federal(sol):
        res["note"] = ("Not a standard SAM.gov solicitation number, so it is not in FPDS/USAspending. "
                       "Check the buyer's portal or email the buyer.")
        return res

    # 2. Exact search by solicitation number (FPDS checks solicitation ID and description)
    awards = summarize(fetch(sol))
    exact = [a for a in awards if sol in norm_sol(a["sol"]) or sol in norm_sol(a["desc"])]
    if exact:
        stand = [a for a in exact if a["standing"]]
        ours = [a for a in stand if is_ours(a["vendor"], a["uei"])]
        pick = ours[0] if ours else (stand or exact)[-1]
        status = "Won" if ours else ("Lost" if stand else "Cancelled")
        note = f"Award record cites {sol}."
        gone = [a for a in exact if not a["standing"]]
        if gone:
            note += " Cancelled earlier award(s): " + "; ".join(f"{a['piid']} {a['vendor']} {a['first']}" for a in gone)
        return fill(res, bid, pick, status, "Exact", note)

    # 3. Looser search: item words + same buying office + signed after deadline
    kw = keywords(bid.get("item"))
    if kw:
        start = deadline or (TODAY - timedelta(days=365))
        q = " ".join(kw[:2]) + f" CONTRACTING_OFFICE_ID:{sol[:6]} SIGNED_DATE:[{start:%Y/%m/%d},{TODAY:%Y/%m/%d}]"
        try:
            loose = [a for a in summarize(fetch(q, 1)) if a["standing"]]
        except RuntimeError:
            loose = []
        if len(loose) == 1:
            a = loose[0]
            if is_ours(a["vendor"], a["uei"]):
                return fill(res, bid, a, "Won", "Possible", f"POSSIBLE match, confirm. FPDS text: {a['desc'][:100]}")
            return fill(res, bid, a, "Possible Lost", "Possible",
                        f"No award cites our number; same office + item words. Open the link and confirm. "
                        f"FPDS text: {a['desc'][:100]}")

    # 4. Nothing found
    res["proof_link"] = PROOF.format(sol)
    if is_dod(sol):
        res["new_status"] = "Not Awarded Yet"
        res["note"] = "DoD bid with no award in FPDS yet (DoD publishes about 90 days after signing). Check again next month."
        if deadline and (TODAY - deadline).days > 180:
            res["note"] += " Deadline was over 6 months ago, so also email the contracting officer."
    else:
        res["note"] = ("Civilian agency (posts awards within days) but no award found by number or item. "
                       "Likely cancelled, still open, or awarded under another number: email the contracting officer.")
    return res


def main(path: str):
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(p, dtype=str)
    else:
        df = pd.read_csv(p, sep=None, engine="python", dtype=str)
    df.columns = [c.strip() for c in df.columns]
    df = df[df["bid_id"].fillna("").str.strip() != ""].reset_index(drop=True)
    out = []
    for i, bid in enumerate(df.to_dict("records"), 1):
        try:
            r = classify(bid)
        except Exception as e:  # keep going on any single failure
            r = {"new_status": "Unknown", "note": f"Lookup error, run again later: {e}"}
        print(f"{i}/{len(df)} {bid['bid_id']} {txt(bid.get('sol_no'))} -> {r['new_status']} {r.get('winner', '')}")
        out.append({"old_status": "Unknown", **r})
    res = pd.concat([df, pd.DataFrame(out)], axis=1)
    stem = p.with_name(p.stem + "_RESOLVED")
    res.to_csv(stem.with_suffix(".csv"), index=False)
    summary = res["new_status"].value_counts().rename_axis("status").reset_index(name="after")
    summary["before"] = [len(res) if s == "Unknown" else 0 for s in summary["status"]]
    with pd.ExcelWriter(stem.with_suffix(".xlsx")) as xw:
        res.to_excel(xw, sheet_name="Resolved", index=False)
        summary.to_excel(xw, sheet_name="Summary", index=False)
    print("\n" + summary.to_string(index=False))
    print("Saved", stem.with_suffix(".xlsx"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_INPUT)
