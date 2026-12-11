"""
FPDS lookup for YAM TECH "Unknown" bids.

What it does
  For every bid in your Unknown list it asks the public FPDS award feed
  (the same contract data USAspending shows; no key, no login) for any award
  whose record mentions the solicitation number. It then classifies the bid:

    Won              an award to YAM TECH (UEI KJ96ZKBWX4G5 or name contains YAM TECH)
    Lost             an award to another company that still stands
    Cancelled        the only award(s) found were fully de-obligated / terminated
    Not Awarded Yet  DoD bid with no public award yet (DoD posts ~90 days after signing)
    Unknown          nothing public found

  Bids with no hit get a second, looser search (item words + buying office +
  signed date after the deadline). Those hits are marked "Possible" and need
  a human to open the link and confirm.

How to run (Windows, from the folder holding this file)
  py -m pip install pandas openpyxl requests
  py fpds_unknown_lookup.py "C:\\path\\to\\unknown_bids.csv"   (csv, tsv or xlsx)

Output: unknown_bids_RESOLVED.xlsx and .csv next to the input file.
Takes about 10-20 minutes for 400 bids (it pauses between calls to be polite).
"""
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

OUR_UEI = "KJ96ZKBWX4G5"
OUR_NAME = "YAM TECH"
FEED = "https://www.fpds.gov/ezsearch/FEEDS/ATOM"
TODAY = date.today()
DOD_LAG_DAYS = 90
PAUSE = 0.6
STOP = set("""A AN AND OR THE OF FOR TO IN ON WITH BY KIT KITS EA EACH SET SETS
SYSTEM SYSTEMS EQUIPMENT ITEMS ITEM SUPPLIES SUPPLY PURCHASE BRAND NAME OR EQUAL
COMBINED SYNOPSIS SOLICITATION RFQ NEW 26 2026 FY26""".split())

session = requests.Session()
session.headers["User-Agent"] = "bid-status-lookup/1.0"


def norm_sol(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(s or "")).upper()


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def find_text(node, *path):
    """Namespace-agnostic: find first descendant chain by local names."""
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


def fetch(q: str, max_pages: int = 3) -> list[dict]:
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
            link = next((l.attrib.get("href", "") for l in e if local(l.tag) == "link"), "")
            rows.append({
                "piid": find_text(e, "awardContractID", "PIID") or find_text(e, "PIID"),
                "idv_piid": find_text(e, "referencedIDVID", "PIID"),
                "mod": find_text(e, "awardContractID", "modNumber") or find_text(e, "modNumber"),
                "vendor": find_text(e, "vendorHeader", "vendorName") or find_text(e, "vendorName"),
                "uei": find_text(e, "vendorUEIInformation", "UEI") or find_text(e, "UEI"),
                "obligated": float(find_text(e, "obligatedAmount") or 0),
                "total": float(find_text(e, "baseAndAllOptionsValue") or 0),
                "signed": find_text(e, "signedDate")[:10],
                "desc": find_text(e, "descriptionOfContractRequirement"),
                "sol": find_text(e, "solicitationID"),
                "offers": find_text(e, "numberOfOffersReceived"),
                "agency": find_text(e, "contractingOfficeAgencyID"),
                "office": find_text(e, "contractingOfficeID"),
                "reason": find_text(e, "reasonForModification"),
                "link": link,
            })
        if len(entries) < 10:
            break
    return rows


def is_ours(vendor: str, uei: str) -> bool:
    return uei.upper() == OUR_UEI or OUR_NAME in vendor.upper()


def summarize(hits: list[dict]) -> list[dict]:
    """Group transactions by PIID and keep those whose net obligation/value stands."""
    by = {}
    for h in hits:
        if not h["piid"]:
            continue
        a = by.setdefault(h["piid"], {**h, "net": 0.0, "net_total": 0.0, "first": h["signed"], "cancel": False})
        a["net"] += h["obligated"]
        a["net_total"] += h["total"]
        if h["mod"] in ("0", "") and h["signed"]:
            a.update({k: h[k] for k in ("vendor", "uei", "signed", "desc", "offers", "link")})
            a["first"] = h["signed"]
        if re.search(r"TERMINAT|CLOSE ?OUT", h["reason"].upper()):
            a["cancel"] = True
    out = list(by.values())
    for a in out:
        a["standing"] = not (a["cancel"] or (a["net"] <= 0.01 and a["net_total"] <= 0.01))
    return sorted(out, key=lambda a: a["first"])


def parse_date(s):
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y"):
        try:
            return datetime.strptime(str(s).strip()[:10], fmt).date()
        except ValueError:
            pass
    return None


def is_dod(sol: str) -> bool:
    return bool(re.match(r"^(W|N|FA|F[0-9A-Z]{2}|SP|HQ|H9|HU|HD|M[0-9]|DJ|HT|HS)", sol))


def keywords(item: str) -> list[str]:
    words = [w for w in re.findall(r"[A-Za-z]{4,}", str(item).upper()) if w not in STOP]
    return words[:3]


def classify(bid: dict) -> dict:
    sol = norm_sol(bid["sol_no"])
    deadline = parse_date(bid.get("deadline"))
    res = {"Updated Status": "Unknown", "Awardee Name": "", "Awardee UEI": "", "Award Amount": "",
           "Award Date": "", "Award / PIID Number": "", "Offers Received": "", "Source URL": "",
           "Confidence Level": "", "Root Cause": "", "Investigation Remarks": ""}
    if len(sol) < 8:
        res["Root Cause"] = "Not a federal (SAM.gov) solicitation number"
        res["Investigation Remarks"] = "Ask the buyer or check the state/local portal."
        return res

    awards = summarize(fetch(sol))
    exact = [a for a in awards if sol in norm_sol(a["sol"]) or sol in norm_sol(a["desc"])]
    awards = exact or awards
    if awards:
        stand = [a for a in awards if a["standing"]]
        pick = (stand or awards)[-1]
        ours = any(is_ours(a["vendor"], a["uei"]) for a in stand)
        if ours:
            pick = next(a for a in stand if is_ours(a["vendor"], a["uei"]))
            status = "Won"
        elif stand:
            status = "Lost"
        else:
            status = "Cancelled"
        res.update({"Updated Status": status, "Awardee Name": pick["vendor"], "Awardee UEI": pick["uei"],
                    "Award Amount": round(max(pick["net_total"], pick["net"], pick["total"]), 2),
                    "Award Date": pick["first"], "Award / PIID Number": pick["piid"],
                    "Offers Received": pick["offers"], "Source URL": pick["link"],
                    "Confidence Level": "High" if exact else "Medium",
                    "Root Cause": "Award was public in FPDS; earlier matcher missed it (DoD 90-day delay "
                                  "had passed, or solicitation # only in award description)"})
        notes = []
        if len(awards) > 1:
            notes.append("Earlier award(s) cancelled: " + "; ".join(
                f"{a['piid']} {a['vendor']} {a['first']}" for a in awards if not a["standing"]))
        if status == "Cancelled":
            notes.append("Award was made then fully cancelled; watch for a re-award.")
        res["Investigation Remarks"] = " ".join(notes)
        return res

    # Looser search: item words + buying office + signed after the deadline
    office = sol[:6]
    kw = keywords(bid.get("item", ""))
    if kw and deadline:
        q = " ".join(kw[:2]) + f" CONTRACTING_OFFICE_ID:{office} SIGNED_DATE:[{deadline:%Y/%m/%d},{TODAY:%Y/%m/%d}]"
        try:
            loose = [a for a in summarize(fetch(q, 1)) if a["standing"]]
        except RuntimeError:
            loose = []
        if len(loose) == 1:
            a = loose[0]
            res.update({"Updated Status": "Won" if is_ours(a["vendor"], a["uei"]) else "Lost",
                        "Awardee Name": a["vendor"], "Awardee UEI": a["uei"],
                        "Award Amount": round(max(a["net_total"], a["total"]), 2), "Award Date": a["first"],
                        "Award / PIID Number": a["piid"], "Offers Received": a["offers"],
                        "Source URL": a["link"], "Confidence Level": "Low",
                        "Root Cause": "Award record has no solicitation #; found by item words + office + date",
                        "Investigation Remarks": f"POSSIBLE match, open the link and confirm. FPDS text: {a['desc'][:120]}"})
            return res

    lag_until = (deadline or TODAY) + timedelta(days=DOD_LAG_DAYS + 30)
    if is_dod(sol) and TODAY <= lag_until:
        res.update({"Updated Status": "Not Awarded Yet", "Confidence Level": "Medium",
                    "Root Cause": "DoD awards are published about 90 days after signing",
                    "Investigation Remarks": f"No public award yet. Check again after {lag_until:%b %d, %Y}."})
    else:
        res.update({"Root Cause": "No public award record found by solicitation # or item search",
                    "Investigation Remarks": "May be cancelled, under the micro-purchase threshold, or bought on "
                                             "a card. Email the contracting officer for status."})
    return res


def main(path: str):
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(p, dtype=str)
    else:
        df = pd.read_csv(p, sep=None, engine="python", dtype=str)
    df = df[df["bid_id"].fillna("").str.match(r"^[A-Z]{2,}\d")].copy()
    out = []
    for i, bid in enumerate(df.to_dict("records"), 1):
        try:
            r = classify(bid)
        except Exception as e:  # keep going on any single failure
            r = {"Updated Status": "Unknown", "Investigation Remarks": f"Lookup error: {e}"}
        print(f"{i}/{len(df)} {bid['bid_id']} {bid['sol_no']} -> {r['Updated Status']} {r.get('Awardee Name','')}")
        out.append({"Previous Status": "Unknown", **r})
    res = pd.concat([df.reset_index(drop=True), pd.DataFrame(out)], axis=1)
    stem = p.with_name(p.stem + "_RESOLVED")
    res.to_csv(stem.with_suffix(".csv"), index=False)
    with pd.ExcelWriter(stem.with_suffix(".xlsx")) as xw:
        res.to_excel(xw, sheet_name="Bids", index=False)
        res["Updated Status"].value_counts().rename_axis("Status").reset_index(name="Bids").to_excel(xw, sheet_name="Summary", index=False)
    print("\n", res["Updated Status"].value_counts().to_string())
    print("Saved", stem.with_suffix(".xlsx"))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1])
