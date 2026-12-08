"""
fetch_award_details.py - asks USAspending.gov for extra details on the awards we lost
(and our own awards): how many offers were received, how it was competed, the
solicitation procedure, set-aside and evaluated preference. Saves data\\award_details.csv,
which the "Lost bids vs winner" page uses to explain a loss.

Run (needs internet, about 1-2 seconds per award):
    python prep\\fetch_award_details.py            only awards not fetched yet
    python prep\\fetch_award_details.py --all      fetch everything again

Uses only Python's built-in libraries. USAspending is free and needs no key.
Note: DoD awards show up on USAspending about 90 days after the award.
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))
from company_config import DATA, SAM_SOURCE, USA_SOURCE, identity, own_recipient
OUT = DATA / "award_details.csv"
API = "https://api.usaspending.gov/api/v2"
FIELDS = ["piid", "found", "generated_id", "recipient", "amount", "offers_received", "extent_competed",
          "solicitation_procedures", "set_aside", "evaluated_preference", "commercial_item", "fetched_at"]


def _call(url: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json",
                                                         "User-Agent": "bid-dashboard/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except urllib.error.URLError:
            if attempt < 2:
                time.sleep(5)
                continue
            raise
    return {}


def fetch(piid: str) -> dict:
    row = {"piid": piid, "found": False, "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
    body = {"filters": {"award_type_codes": ["A", "B", "C", "D"], "award_ids": [piid],
                        "time_period": [{"start_date": "2025-10-01",
                                         "end_date": datetime.now().strftime("%Y-%m-%d")}]},
            "fields": ["Award ID", "Recipient Name", "Award Amount", "generated_internal_id"], "limit": 10}
    res = _call(f"{API}/search/spending_by_award/", body).get("results", [])
    key = re.sub(r"[^A-Z0-9]", "", piid.upper())
    res = [r for r in res if re.sub(r"[^A-Z0-9]", "", str(r.get("Award ID", "")).upper()) == key] or res
    if not res:
        return row
    r = res[0]
    gid = r.get("generated_internal_id")
    row.update(found=True, generated_id=gid, recipient=r.get("Recipient Name"), amount=r.get("Award Amount"))
    if gid:
        d = _call(f"{API}/awards/{gid}/")
        c = d.get("latest_transaction_contract_data") or {}
        row.update(
            offers_received=c.get("number_of_offers_received"),
            extent_competed=c.get("extent_competed_description"),
            solicitation_procedures=c.get("solicitation_procedures_description"),
            set_aside=c.get("type_set_aside_description"),
            evaluated_preference=c.get("evaluated_preference_description"),
            commercial_item=c.get("commercial_item_acquisition_description"),
        )
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="fetch every award again")
    args = ap.parse_args()

    rec = pd.read_csv(DATA / "sam_records.csv", dtype=str)
    bids = pd.read_csv(DATA / "sam_bids.csv", dtype=str)
    rec = rec[rec["notice_type"].eq("Award Notice") & rec["sol_key"].isin(set(bids["sol_key"].dropna()))]
    piids = set(rec["award_number"].dropna().str.strip())
    if (DATA / "our_awards.csv").exists():
        piids |= set(pd.read_csv(DATA / "our_awards.csv", dtype=str)["award_id"].dropna().str.strip())
    piids = sorted(p for p in piids if p and p.upper() not in ("NA", "NAN"))

    old = pd.read_csv(OUT, dtype=str) if OUT.exists() else pd.DataFrame(columns=FIELDS)
    done = set() if args.all else set(old.loc[old["found"].astype(str).eq("True"), "piid"])
    todo = [p for p in piids if p not in done]
    print(f"{len(piids)} award numbers, {len(todo)} to fetch from USAspending.gov")

    rows = []
    for i, p in enumerate(todo, 1):
        try:
            rows.append(fetch(p))
            r = rows[-1]
            print(f"  {i}/{len(todo)} {p}: " + (f"{r.get('offers_received') or '?'} offers, {r.get('extent_competed') or ''}"
                                               if r["found"] else "not on USAspending yet"))
        except Exception as e:  # keep going; one bad award should not stop the run
            print(f"  {i}/{len(todo)} {p}: error {e}")
        time.sleep(0.5)
        if i % 20 == 0 or i == len(todo):
            new = pd.DataFrame(rows, columns=FIELDS)
            out = pd.concat([old[~old["piid"].isin(new["piid"])], new], ignore_index=True)
            out.to_csv(OUT, index=False)
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()
