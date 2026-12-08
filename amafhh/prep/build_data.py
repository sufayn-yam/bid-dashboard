"""
build_data.py - makes the two small data files the dashboard reads.

  data/sam_bids.csv     Our submitted bids that are SAM.gov (federal) bids only.
  data/sam_records.csv  Only the SAM.gov notices that belong to OUR bids
                        (presolicitation, solicitation, amendments, award notice...).
                        Everything else in the big SAM files is dropped.

Run it again whenever you have a newer bids sheet or newer SAM.gov CSV downloads:

    python prep\\build_data.py
    python prep\\build_data.py --bids "D:\\Downloads\\Submitted_Bids.xlsx" --sam "D:\\sam\\FY2026.csv" "D:\\sam\\current.csv"

Defaults: bids from  data\\amafhh\\input\\Submitted_Bids.xlsx  (or .csv)
          SAM files: every .csv inside  data\\input\\sam\\
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from company_config import DATA, SAM_SOURCE, USA_SOURCE, identity, own_recipient
from core.names import clean_awardee  # noqa: E402

SAM_COLS = ["NoticeId", "Title", "Sol#", "Department/Ind.Agency", "Sub-Tier", "Office", "AAC Code",
            "PostedDate", "Type", "SetASide", "ResponseDeadLine", "NaicsCode",
            "ClassificationCode", "PopCity", "PopState", "AwardNumber", "AwardDate",
            "Award$", "Awardee", "Link", "Description"]


def sol_key(s) -> str:
    """Solicitation number with spaces, dashes and case removed, so W912CH-27-R-A030 == w912ch27ra030."""
    return re.sub(r"[^A-Z0-9]", "", str(s).upper()) if pd.notna(s) else ""


def to_num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(r"[$,\s]", "", regex=True), errors="coerce")


def read_bids(path: Path) -> pd.DataFrame:
    if path.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        try:
            df = pd.read_excel(path, dtype=str)
        except ImportError:
            sys.exit("Reading .xlsx needs the 'openpyxl' package, which is not installed.\n"
                     "Either open the file in Excel and 'Save As' CSV, then run with --bids <file>.csv,\n"
                     "or run:  pip install openpyxl")
    else:
        df = pd.read_csv(path, dtype=str, encoding_errors="replace")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def load_audit_flags() -> dict[str, str]:
    """Problems found in the earlier sheet audit, keyed by Bid ID (optional file)."""
    for p in (DATA / "input" / "rows_to_fix_in_sheet.csv", DATA / "rows_to_fix_in_sheet.csv"):
        if p.exists():
            a = pd.read_csv(p, dtype=str, encoding="utf-8-sig")
            a["Bid ID as read"] = a["Bid ID as read"].fillna("").str.strip().str.upper()
            return a.groupby("Bid ID as read")["Problem"].apply(lambda x: "; ".join(sorted(set(x)))).to_dict()
    return {}


def read_sam(paths: list[Path]) -> pd.DataFrame:
    parts = []
    for p in paths:
        n = 0
        print(f"  reading {p.name} ...", flush=True)
        for chunk in pd.read_csv(p, usecols=lambda c: c in SAM_COLS, dtype=str, chunksize=100_000,
                                 encoding_errors="replace", low_memory=False):
            chunk["source_file"] = p.name
            parts.append(chunk)
            n += len(chunk)
        print(f"    {n:,} rows", flush=True)
    sam = pd.concat(parts, ignore_index=True)
    sam["sol_key"] = sam["Sol#"].map(sol_key)
    return sam


def assign_bid_keys(b: pd.DataFrame) -> pd.DataFrame:
    """Keep unique source IDs; use distinct technical keys for missing/duplicate IDs."""
    b = b.copy()
    source = b["bid_id"].fillna("").astype(str).str.strip().str.upper()
    duplicate = source.ne("") & source.duplicated(keep=False)
    used = set(source) - {""}
    keys, notes = [], []
    for idx, r in b.iterrows():
        original = source.loc[idx]
        if original and not duplicate.loc[idx]:
            keys.append(original)
            notes.append("")
            continue
        fields = [original] + [str(r.get(c, "")).strip().upper() if pd.notna(r.get(c)) else ""
                               for c in ("sol_key", "portal", "item", "bid_date", "agent")]
        digest = hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode("utf-8")).hexdigest()[:20].upper()
        base = "AUTO-" + digest
        candidate, seq = base, 1
        while candidate in used:
            seq += 1
            candidate = f"{base}-{seq}"
        used.add(candidate)
        keys.append(candidate)
        notes.append(f"Duplicate source Bid ID: {original}; technical ID assigned" if original else
                     "Missing source Bid ID; technical ID assigned")
    b["source_bid_id"] = source
    b["bid_id"] = keys
    b["id_flag"] = notes
    print(f"  {source.eq('').sum():,} missing and {duplicate.sum():,} duplicate Bid IDs in SAM.gov scope; retained with technical IDs")
    return b


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bids", type=Path, help="Submitted bids file (.xlsx or .csv)")
    ap.add_argument("--sam", type=Path, nargs="+", help="SAM.gov contract-opportunity CSV file(s)")
    args = ap.parse_args()

    bids_path = args.bids
    if bids_path is None:
        for cand in ("Submitted_Bids.xlsx", "Submitted_Bids.csv"):
            if (DATA / "input" / cand).exists():
                bids_path = DATA / "input" / cand
                break
    if bids_path is None or not bids_path.exists():
        sys.exit("Bids file not found. Put it in data\\amafhh\\input\\Submitted_Bids.xlsx or use --bids <path>.")
    identity()
    sam_paths = args.sam or list(SAM_SOURCE.glob("*.csv"))
    # newest file first, so when the same notice is in two files the newest copy is kept
    sam_paths = sorted(sam_paths, key=lambda p: p.stat().st_mtime, reverse=True)
    if not sam_paths:
        sys.exit("No SAM.gov CSV found. Put FY2026.csv / current.csv in data\\input\\sam\\ or use --sam <paths>.")

    print(f"Bids: {bids_path}")
    raw = read_bids(bids_path)
    required = ["Solicitation Number", "PORTAL", "Item Description", "Cost", "Gross Sales", "Gross Profit", "DATE", "Agent", "Approved by"]
    missing = [col for col in required if col not in raw.columns]
    if missing:
        sys.exit("Missing Excel headers: " + ", ".join(missing))
    raw = raw.replace(r"^\s*$", pd.NA, regex=True).dropna(how="all").copy()
    if "Bid ID" not in raw.columns:
        raw["Bid ID"] = ""
    if raw.empty:
        sys.exit("AMAFHH input is blank. Enter your submitted bids first.")
    print(f"  {len(raw):,} bids in the sheet (all portals)")
    print("SAM.gov files:")
    sam = read_sam(sam_paths)
    sam_keys = set(sam["sol_key"]) - {""}

    # ---- 1. SAM.gov bids only ------------------------------------------------
    b = raw.rename(columns={"Bid ID": "bid_id", "Solicitation Number": "sol_no", "PORTAL": "portal",
                            "Item Description": "item", "Cost": "cost", "Gross Sales": "gross_sales",
                            "Gross Profit": "gross_profit", "DATE": "bid_date", "Agent": "agent",
                            "Approved by": "approved_by", "Internal Status": "internal_status"})
    b["sol_no"] = b["sol_no"].fillna("").str.strip()
    b["sol_key"] = b["sol_no"].map(sol_key)
    portal = b["portal"].fillna("").str.strip().str.upper()
    is_sam = portal.str.replace(r"[\s.]", "", regex=True).str.contains("SAMGOV|^SAM$", regex=True)
    # rows labelled with another portal (or blank) whose solicitation # IS on SAM.gov
    mislabel = ~is_sam & b["sol_key"].isin(sam_keys) & (b["sol_key"].str.len() >= 8)
    b = b[is_sam | mislabel].copy()
    if b.empty:
        sys.exit("No SAM.gov bids found. Check PORTAL and solicitation numbers.")
    b["include_reason"] = "PORTAL = SAM.GOV"
    b.loc[mislabel[mislabel].index.intersection(b.index), "include_reason"] = \
        "Portal says '" + b["portal"].fillna("blank") + "' but solicitation # is on SAM.gov"

    for c in ("cost", "gross_sales", "gross_profit"):
        b[c] = to_num(b[c])
    b["bid_date"] = pd.to_datetime(b["bid_date"], errors="coerce").dt.date
    b["agent"] = b["agent"].fillna("Unknown").str.strip().str.title()
    b = assign_bid_keys(b)
    b["item"] = b["item"].fillna("").str.strip()

    flags = load_audit_flags()
    notes = []
    for _, r in b.iterrows():
        n = [r["id_flag"]] if r["id_flag"] else []
        if r["source_bid_id"] and r["source_bid_id"] in flags:
            n.append(flags[r["source_bid_id"]])
        if pd.isna(r["gross_sales"]) and pd.notna(r["gross_profit"]):
            n.append("Only Gross Profit filled (bid total may be in the wrong column)")
        if pd.notna(r["gross_sales"]) and pd.notna(r["cost"]) and r["gross_sales"] < r["cost"]:
            n.append("Gross Sales lower than Cost")
        if pd.isna(r["bid_date"]):
            n.append("Missing or unreadable date")
        if not r["sol_key"]:
            n.append("Missing solicitation #")
        notes.append("; ".join(dict.fromkeys(n)))
    b["data_flag"] = notes
    dup = b["sol_key"].ne("") & b.duplicated("sol_key", keep=False)
    b.loc[dup, "data_flag"] = (b.loc[dup, "data_flag"] + "; Same solicitation bid more than once").str.lstrip("; ")

    keep = ["bid_id", "source_bid_id", "sol_no", "sol_key", "portal", "include_reason", "item", "cost", "gross_sales",
            "gross_profit", "bid_date", "agent", "approved_by", "data_flag"]
    b = b[keep]

    # ---- 2. SAM.gov notices for our bids only ----------------------------------
    rel = sam[sam["sol_key"].isin(set(b["sol_key"]) - {""})].copy()
    rel = rel.drop_duplicates("NoticeId", keep="first")
    rel["Description"] = rel["Description"].fillna("").str.slice(0, 600)   # same notice in several files: keep newest
    rel = rel.rename(columns={"Department/Ind.Agency": "agency", "Sub-Tier": "sub_tier", "Office": "office",
                              "AAC Code": "office_code",
                              "Sol#": "sol_no", "NoticeId": "notice_id", "Title": "title",
                              "PostedDate": "posted_date", "Type": "notice_type", "SetASide": "set_aside",
                              "ResponseDeadLine": "response_deadline", "NaicsCode": "naics",
                              "ClassificationCode": "psc", "PopCity": "pop_city", "PopState": "pop_state",
                              "AwardNumber": "award_number", "AwardDate": "award_date", "Description": "description",
                              "Award$": "award_amount", "Awardee": "awardee", "Link": "link"})

    # ---- 3. how often each company that beat us wins at the same office / agency --------------
    aw = sam[sam["Type"].eq("Award Notice")].drop_duplicates("NoticeId").copy()
    aw["winner"] = aw["Awardee"].map(clean_awardee)
    aw = aw[aw["winner"].ne("")].drop_duplicates(["winner", "sol_key", "Award$"])
    our_winners = set(aw.loc[aw["sol_key"].isin(set(b["sol_key"]) - {""}), "winner"])
    aw = aw[aw["winner"].isin(our_winners)]
    aw = aw.rename(columns={"Office": "office", "Department/Ind.Agency": "agency"})
    office = aw.groupby(["winner", "office", "agency"]).size().rename("office_awards").reset_index()
    agency = aw.groupby(["winner", "agency"]).size().rename("agency_awards").reset_index()
    total = aw.groupby("winner").size().rename("total_awards").reset_index()
    stats = office.merge(agency, on=["winner", "agency"]).merge(total, on="winner")
    stats = stats[["winner", "office", "agency", "office_awards", "agency_awards", "total_awards"]]

    DATA.mkdir(parents=True, exist_ok=True)
    stats.to_csv(DATA / "winner_stats.csv", index=False)
    b.to_csv(DATA / "sam_bids.csv", index=False)
    rel.to_csv(DATA / "sam_records.csv", index=False)

    print("\nDone.")
    print(f"  data\\sam_bids.csv     {len(b):,} SAM.gov bids "
          f"({(b.include_reason != 'PORTAL = SAM.GOV').sum()} added from other portal labels)")
    print(f"  data\\sam_records.csv  {len(rel):,} SAM.gov notices kept (of {len(sam):,}) "
          f"for {rel.sol_key.nunique():,} of our solicitations")


if __name__ == "__main__":
    main()
