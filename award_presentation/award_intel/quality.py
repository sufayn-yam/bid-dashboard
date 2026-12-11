"""quality.py - Data Quality & Validation Center: completeness, exceptions, and the manual verification sample."""
from __future__ import annotations

import json
from datetime import datetime

import numpy as np
import pandas as pd

from award_intel.companies import Company

ATTRIBUTION_ALERT = ("Management Alert: More than 10% of award records are missing bidder attribution. "
                     "Notify the owner today before using individual performance results.")


def checks(m: pd.DataFrame) -> pd.DataFrame:
    """One row per check: scope, records in scope, missing, % complete."""
    lost, dec = m["lost"], m["decided"]
    allr = pd.Series(True, index=m.index)
    rows = [
        ("Bidder name", allr, m["bidder"].eq("")),
        ("Team lead", allr, m["team_lead"].eq("")),
        ("Submitted price", allr, m["our_price"].isna()),
        ("Winning price (decided bids)", dec, m["award_total"].isna()),
        ("Comparable price (lost bids)", lost, ~m["price_comparable"]),
        ("Loss reason (every loss has one)", lost, m["loss_code"].eq("")),
        ("NAICS code", allr, m["naics"].eq("Unknown")),
        ("Offers received (decided bids)", dec, m["offers_received"].isna()),
        ("Procurement cost", allr, m["procurement_cost"].isna()),
        ("Maker named (not a generic / commodity buy)", allr, m["brand"].astype(str).str.startswith("Generic")),
        ("Product type from a code or keyword", allr, m["product_type_source"].isin(["NAICS code (no PSC/keyword match)", "Item wording"])),
    ]
    out = []
    for name, scope, miss in rows:
        n = int(scope.sum())
        k = int((scope & miss).sum())
        out.append({"Field": name, "Records in scope": n, "Missing": k,
                    "Complete %": (n - k) / n * 100 if n else np.nan})
    out.append({"Field": "Duplicate records", "Records in scope": len(m), "Missing": int(m["duplicate"].sum()),
                "Complete %": (1 - m["duplicate"].mean()) * 100 if len(m) else np.nan})
    out.append({"Field": "Invalid / flagged prices", "Records in scope": len(m), "Missing": int(m["invalid_price"].sum()),
                "Complete %": (1 - m["invalid_price"].mean()) * 100 if len(m) else np.nan})
    return pd.DataFrame(out)


def completeness(m: pd.DataFrame) -> float:
    c = checks(m)
    c = c[c["Records in scope"] > 0]
    return float(c["Complete %"].mean()) if len(c) else np.nan


def missing_bidder_share(m: pd.DataFrame) -> float:
    return float(m["bidder"].eq("").mean() * 100) if len(m) else 0.0


def exceptions(m: pd.DataFrame) -> pd.DataFrame:
    """Row-level exception report (download)."""
    probs = {
        "Missing bidder": m["bidder"].eq(""),
        "Missing team lead": m["team_lead"].eq(""),
        "Missing submitted price": m["our_price"].isna(),
        "Decided but no award price": m["decided"] & m["award_total"].isna(),
        "Lost, price not comparable": m["lost"] & ~m["price_comparable"],
        "Lower-priced loss (investigate)": m["lower_priced_loss"],
        "Single offer but we lost": m["lost"] & m["single_offer"],
        "Missing NAICS": m["naics"].eq("Unknown"),
        "Duplicate record": m["duplicate"],
        "Invalid / flagged price": m["invalid_price"],
        "Multiple awardees / partial award": m["partial_award"],
    }
    issue = pd.Series("", index=m.index)
    for k, v in probs.items():
        issue = issue.where(~v, issue + np.where(issue.eq(""), "", "; ") + k)
    t = m.loc[issue.ne(""), ["bid_id", "sol_no", "bidder", "status", "our_price", "award_total", "price_review_note",
                              "data_flag", "sol_url", "award_url"]].copy()
    t.insert(1, "Issues", issue[issue.ne("")])
    return t


# ---------------- manual verification (>= 10 bids) ----------------
def validation_path(c: Company):
    return c.out_dir / "validation.csv"


def sample(m: pd.DataFrame, n: int = 12, seed: int = 11) -> pd.DataFrame:
    """A fixed, reproducible sample of decided bids (wins and losses in proportion, at least 3 of each if possible)."""
    d = m[m["decided"] & ~m["duplicate"]]
    if not len(d):
        return d
    w, L = d[d["won"]], d[d["lost"]]
    kw = min(len(w), max(3, round(n * len(w) / len(d))))
    kl = min(len(L), n - kw)
    return pd.concat([w.sample(kw, random_state=seed), L.sample(kl, random_state=seed)])


def read_validation(c: Company) -> pd.DataFrame:
    p = validation_path(c)
    cols = ["bid_id", "result", "checked_by", "checked_at", "comment"]
    if not p.exists():
        return pd.DataFrame(columns=cols)
    v = pd.read_csv(p, dtype=str).fillna("")
    return v[[x for x in cols if x in v]]


def save_validation(c: Company, rows: pd.DataFrame, user: str) -> None:
    cur = read_validation(c)
    rows = rows.copy()
    rows["checked_by"] = user
    rows["checked_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    out = pd.concat([cur[~cur["bid_id"].isin(rows["bid_id"])], rows], ignore_index=True)
    out.to_csv(validation_path(c), index=False)


# ---------------- workflow / readiness ----------------
MILESTONES = [("2026-12-07", "Data additions completed"), ("2026-12-09", "Draft presentation sent to owner"),
              ("2026-12-10", "Mock presentation with owner"),
              ("2026-12-11", "Team presentation and individual scorecard distribution")]


def workflow_path(c: Company):
    return c.out_dir / "workflow.json"


def read_workflow(c: Company) -> dict:
    p = workflow_path(c)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"milestones": {d: "Not started" for d, _ in MILESTONES}, "approval": "Not approved",
            "draft_generated": "", "scorecards_generated": "", "approved_by": "", "approved_at": ""}


def save_workflow(c: Company, wf: dict) -> None:
    workflow_path(c).write_text(json.dumps(wf, indent=2, default=str), encoding="utf-8")


def readiness(m: pd.DataFrame, c: Company) -> dict:
    v = read_validation(c)
    ok = v[v["result"].eq("Matches source")] if len(v) else v
    bad = v[v["result"].eq("Does not match")] if len(v) else v
    wf = read_workflow(c)
    verified = len(ok)
    validated = verified >= 10 and len(bad) == 0 and wf.get("approval") == "Approved"
    return {"verified": verified, "mismatches": len(bad), "validated": validated,
            "completeness": completeness(m), "missing_bidder_pct": missing_bidder_share(m),
            "unresolved_price": int((m["lost"] & ~m["price_comparable"]).sum()),
            "missing_loss_reason": int((m["lost"] & m["loss_code"].eq("")).sum()),
            "approval": wf.get("approval", "Not approved"), "draft_generated": wf.get("draft_generated", ""),
            "scorecards_generated": wf.get("scorecards_generated", "")}
