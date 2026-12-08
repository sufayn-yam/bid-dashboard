"""
insights.py - groups our bids (by NAICS, agency ...) and puts each group in a bucket:

  Go for       we won here, or we lose only by a small price gap either way (we are competitive)
  Stay away    we keep losing here by a wide price gap and never win
  High margin  our average margin here is in the top quarter of our bids
  Low margin   our average margin here is in the bottom quarter of our bids

A group can be in one of Go for / Stay away AND in one of High / Low margin.
Thresholds can be changed on the page.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.data import PENDING


def group_stats(b: pd.DataFrame, by: str) -> pd.DataFrame:
    b = b.assign(rival=b["winners"].where(b["status"] == "Lost"))
    g = b.groupby(by, observed=True).agg(
        Bids=("bid_id", "count"),
        Won=("status", lambda s: (s == "Won").sum()),
        Lost=("status", lambda s: (s == "Lost").sum()),
        Pending=("status", lambda s: s.isin(PENDING).sum()),
        Bid_value=("gross_sales", "sum"),
        Avg_margin=("margin_pct", "mean"),
        Median_gap=("price_gap_pct", "median"),
        Top_winner=("rival", lambda s: s.dropna().mode().iat[0] if len(s.dropna().mode()) else ""),
        Example=("item", lambda s: s.dropna().iat[0][:60] if len(s.dropna()) else ""),
    ).reset_index()
    g["Win_rate"] = g.Won / (g.Won + g.Lost).replace(0, np.nan) * 100
    return g


def buckets(g: pd.DataFrame, min_bids: int, close_gap: float, far_gap: float,
            hi_margin: float, lo_margin: float) -> pd.DataFrame:
    g = g.copy()
    ok = g.Bids >= min_bids
    go = ok & ((g.Won >= 1) | ((g.Lost >= 1) & (g.Median_gap.abs() <= close_gap)))
    stay = ok & ~go & (g.Lost >= 2) & (g.Won == 0) & (g.Median_gap >= far_gap)
    g["Bucket"] = np.select([go, stay], ["Go for", "Stay away"], default="Watch")
    g["Margin_bucket"] = np.select([ok & (g.Avg_margin >= hi_margin), ok & (g.Avg_margin <= lo_margin)],
                                   ["High margin", "Low margin"], default="")

    def why(r):
        parts = []
        if r.Won:
            parts.append(f"won {r.Won} of {r.Won + r.Lost} decided")
        elif r.Lost:
            parts.append(f"lost {r.Lost}, none won")
        if pd.notna(r.Median_gap):
            parts.append(f"our price {r.Median_gap:+.0f}% vs winners")
        if pd.notna(r.Avg_margin):
            parts.append(f"avg margin {r.Avg_margin:.1f}%")
        if r.Pending:
            parts.append(f"{r.Pending} still pending")
        return ", ".join(parts)

    g["Why"] = g.apply(why, axis=1)
    return g
