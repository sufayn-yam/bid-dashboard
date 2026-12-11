"""
import_lookup_results.py - adds the results of the FPDS lookup scripts (the *_RESOLVED.csv files) to the
dashboard, so bids that were found leave "Award Status Unknown".

Works for both dashboards (YAM and AMAFHH): run it from the dashboard's own folder.
    python prep\\import_lookup_results.py                       uses data\\unknowns_review_RESOLVED.csv
    python prep\\import_lookup_results.py "C:\\path\\file.csv"    any RESOLVED .csv or .xlsx

How results are used
  Won / Lost / Cancelled with confidence Exact or High      -> counted automatically (proof: award #, winner,
                                                               amount, date, FPDS link)
  Won / Lost with confidence Strong or Medium               -> counted automatically, marked "Inferred"
                                                               (you can Reject it on the Our bids page)
  Possible / Possible Lost / confidence Low                 -> "Possible awards to confirm" on the Our bids page
  Not Awarded Yet / Unknown / Likely Cancelled              -> no award: the lookup's note is shown as the reason
Running it again with a newer file replaces the earlier lookup rows. Your Confirm / Reject choices are kept.
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from resolve_unknowns import (DATA, EVIDENCE_COLS, counts, evidence, key, load_board, num,  # noqa: E402
                              txt, write_review)

SOURCE = "FPDS API (lookup script)"
# both lookup scripts' column names -> one set of names
ALIASES = {
    "bid_id": ["bid_id", "Bid ID"], "sol_no": ["sol_no", "Solicitation Number"],
    "status": ["new_status", "Updated Status"], "winner": ["winner", "Awardee Name"],
    "uei": ["winner_uei", "Awardee UEI"], "amount": ["award_amount", "Award Amount"],
    "date": ["award_date", "Award Date"], "piid": ["piid", "Award / PIID Number"],
    "offers": ["offers", "Offers Received"], "link": ["proof_link", "Source URL"],
    "confidence": ["confidence", "Confidence Level"],
    "note": ["note", "Investigation Remarks"], "cause": ["Root Cause"],
}
AUTO = {"EXACT": "Exact", "HIGH": "Exact", "STRONG": "Strong", "MEDIUM": "Strong"}


def read(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, dtype=str) if path.suffix.lower() in (".xlsx", ".xls") \
        else pd.read_csv(path, dtype=str, sep=None, engine="python")
    df.columns = [str(c).strip() for c in df.columns]
    out = pd.DataFrame(index=df.index)
    for want, names in ALIASES.items():
        col = next((n for n in names if n in df.columns), None)
        out[want] = df[col].fillna("").astype(str).str.strip() if col else ""
    if not out["bid_id"].str.strip().ne("").any() or not out["status"].str.strip().ne("").any():
        sys.exit(f"{path.name} does not look like a lookup result (needs bid_id and new_status / Updated Status).")
    return out[out["bid_id"].ne("")]


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA / "unknowns_review_RESOLVED.csv"
    if not path.exists():
        sys.exit(f"Not found: {path}\nRun the lookup script first, or give the file path.")
    res = read(path)
    print(f"Read {len(res)} bids from {path.name}")

    b = load_board()
    before = counts(b)
    known = set(b["bid_id"].astype(str).str.upper())
    rows, checks, skipped = [], [], 0
    today = date.today().isoformat()
    for _, r in res.iterrows():
        bid = {"bid_id": r["bid_id"].upper(), "sol_no": r["sol_no"]}
        if bid["bid_id"] not in known:
            skipped += 1
            continue
        status, conf = r["status"].upper(), r["confidence"].upper()
        note = r["note"] or r["cause"]
        possible = "POSSIBLE" in status or conf in ("POSSIBLE", "LOW")
        if status in ("WON", "LOST", "CANCELLED", "POSSIBLE LOST") and (r["piid"] or status == "CANCELLED"):
            outcome = "Ours" if status == "WON" else "Cancelled" if status == "CANCELLED" else "Other company"
            level = "Candidate" if possible else AUTO.get(conf, "Candidate")
            rows.append(evidence(bid, level=level, outcome=outcome, source=SOURCE,
                                 match_on="Solicitation #" if level == "Exact" else f"FPDS lookup ({r['confidence'] or 'unrated'})",
                                 award_piid=r["piid"], winner=r["winner"], winner_uei=r["uei"], amount=num(r["amount"]),
                                 amount_basis="FPDS base and all options / obligated", award_date=r["date"][:10],
                                 offers=r["offers"], link=r["link"], note=note[:300]))
        checks.append({"bid_id": bid["bid_id"], "searched": f"FPDS API lookup ({today}): {note[:160]}".strip(),
                       "last_run": today, "dod": ""})

    ev_path, ck_path = DATA / "award_evidence.csv", DATA / "award_checks.csv"
    old = pd.read_csv(ev_path, dtype=str) if ev_path.exists() else pd.DataFrame(columns=EVIDENCE_COLS)
    old = old[old["source"].fillna("") != SOURCE]               # replace earlier lookup imports
    pd.concat([old, pd.DataFrame(rows, columns=EVIDENCE_COLS).astype(str).replace("None", "")],
              ignore_index=True).to_csv(ev_path, index=False)
    if checks:
        ck = pd.read_csv(ck_path, dtype=str) if ck_path.exists() else pd.DataFrame(columns=["bid_id", "searched", "last_run", "dod"])
        new = pd.DataFrame(checks)
        prev = ck.set_index(ck["bid_id"].str.upper())["searched"].fillna("").to_dict() if len(ck) else {}
        strip = lambda t: re.sub(r";?\s*FPDS API lookup \(.*$", "", t).strip()  # noqa: E731 (drop older lookup note)
        new["searched"] = ["; ".join(x for x in (strip(prev.get(i, "")), s) if x)
                           for i, s in zip(new["bid_id"], new["searched"])]
        ck = pd.concat([ck[~ck["bid_id"].str.upper().isin(new["bid_id"])], new], ignore_index=True)
        ck.to_csv(ck_path, index=False)

    b2 = load_board()
    after = counts(b2)
    write_review(b2, pd.read_csv(ev_path, dtype=str).fillna(""))
    by_agent = pd.crosstab(b2["agent"].fillna("Unknown"), b2["status"]).reindex(columns=after.index, fill_value=0)
    by_agent["Total"] = by_agent.sum(axis=1)
    by_agent.sort_values("Total", ascending=False).to_csv(DATA / "status_by_agent.csv")

    lv = pd.Series([x["level"] for x in rows]).value_counts()
    print(f"Imported {len(rows)} awards ({', '.join(f'{k} {v}' for k, v in lv.items()) or 'none'}); "
          f"{skipped} bid IDs not in this dashboard were skipped")
    print("\nStatus          before  after")
    for s in after.index:
        print(f"  {s:<22}{before[s]:>6}{after[s]:>7}")
    print("\nOpen the dashboard (or press R in it). Possible matches are under Our bids > Possible awards to confirm.")


if __name__ == "__main__":
    main()
