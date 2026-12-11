"""SYNTHETIC test data for unit tests only. Never used by the app."""
import numpy as np
import pandas as pd


def fake_bids(n=300, seed=1):
    r = np.random.default_rng(seed)
    status = r.choice(["Won", "Lost", "Lost", "Lost", "Open", "Cancelled", "Award Status Unknown"], n)
    price = r.uniform(2_000, 400_000, n).round(2)
    award = np.where(np.isin(status, ["Won", "Lost"]), price * r.uniform(0.8, 1.25, n), np.nan)
    gap = np.where(status == "Lost", (price - award) / award * 100, np.nan)
    deadline = pd.Timestamp("2025-10-01") + pd.to_timedelta(r.integers(0, 360, n), "D")
    return pd.DataFrame({
        "bid_id": [f"T{i}" for i in range(n)], "sol_no": [f"SOL{i}" for i in range(n)],
        "sol_key": [f"SOL{i}" for i in range(n)], "item": "Widget", "title": "Widget buy",
        "agency": r.choice(["DEPT OF DEFENSE", "VA", "DOI"], n), "sub_tier": "SUB", "office": r.choice(["O1", "O2"], n),
        "naics": r.choice(["332510", "334111", "423450"], n), "psc": r.choice(["5340", "7021", "J065"], n),
        "set_aside": r.choice(["Total Small Business", "None", "SDVOSB"], n),
        "first_posted": deadline - pd.to_timedelta(r.integers(2, 40, n), "D"), "deadline": deadline,
        "bid_date": deadline, "award_date": deadline + pd.to_timedelta(30, "D"),
        "agent": r.choice(["Eric", "Henry", "Lucas", "Unknown"], n), "approved_by": r.choice(["JOE", ""], n),
        "status": status, "gross_sales": price, "cost": price * 0.9, "gross_profit": price * 0.1,
        "award_total": award, "price_gap_pct": gap, "price_review": "", "award_quality": "",
        "winners": np.where(status == "Lost", r.choice(["ACME LLC", "Acme, L.L.C.", "Beta Inc", "Gamma Corp"], n),
                            np.where(status == "Won", "US", "")),
        "winner_count": np.where(np.isin(status, ["Won", "Lost"]), 1, np.nan),
        "offers_received": np.where(np.isin(status, ["Won", "Lost"]), r.integers(1, 15, n), np.nan),
        "award_piid": [f"P{i}" if s == "Won" else "" for i, s in enumerate(status)], "amount_source": "",
        "loss_reason": "", "data_flag": "", "link": "", "award_link": "", "note": "",
    })
