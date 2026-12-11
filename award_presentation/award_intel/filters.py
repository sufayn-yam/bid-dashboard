"""filters.py - reporting period + global filters. apply() is pure (unit-tested); sidebar() draws the controls."""
from __future__ import annotations

from award_intel.compat import W

from datetime import date

import numpy as np
import pandas as pd

from award_intel import master as M


def fiscal_year(d: date) -> int:
    """US federal fiscal year (Oct 1 - Sep 30)."""
    return d.year + 1 if d.month >= 10 else d.year


def fy_range(fy: int) -> tuple[date, date]:
    return date(fy - 1, 10, 1), date(fy, 9, 30)


def previous_fy(today: date | None = None) -> int:
    return fiscal_year(today or date.today()) - 1


def period_range(kind: str, year: int | None, start=None, end=None, today: date | None = None):
    if kind == "Fiscal year":
        return fy_range(year or previous_fy(today))
    if kind == "Calendar year":
        return date(year, 1, 1), date(year, 12, 31)
    if kind == "Custom range":
        return start, end
    return None, None


MULTI = [("bidder", "Bidder"), ("team_lead", "Team lead"), ("agency", "Agency"), ("department", "Department"),
         ("naics", "NAICS code"), ("product_category", "Product category"), ("brand", "Brand"),
         ("winning_company", "Competitor (winner)"), ("set_aside", "Set-aside"),
         ("status", "Award status"), ("loss_code", "Loss reason"), ("competition_level", "Competition level"),
         ("offer_band", "Offers received"), ("value_band", "Value band"), ("window_band", "Response window")]


def apply(m: pd.DataFrame, f: dict) -> pd.DataFrame:
    d = m
    s, e = f.get("start"), f.get("end")
    if s is not None:
        d = d[d["report_date"].ge(pd.Timestamp(s))]
    if e is not None:
        d = d[d["report_date"].le(pd.Timestamp(e))]
    for col, _ in MULTI:
        sel = f.get(col)
        if sel:
            vals = d[col].astype(str).replace("", "(blank)")
            d = d[vals.isin(sel)]
    if f.get("gap") and f["gap"] != f.get("gap_full"):
        lo, hi = f["gap"]
        # a price-gap filter only keeps lost bids with a comparable gap in range
        d = d[d["price_gap_pct"].between(lo, hi)]
    if f.get("margin") and f["margin"] != f.get("margin_full"):
        lo, hi = f["margin"]
        d = d[d["margin_pct"].between(lo, hi)]
    return d


def sidebar(st, m: pd.DataFrame, key: str) -> tuple[pd.DataFrame, dict, str]:
    """Draws the filter panel. Returns (filtered master, filter dict, period label)."""
    sb = st.sidebar
    if sb.button("Reset all filters", **W):
        for k in list(st.session_state):
            if str(k).startswith(f"f_{key}_"):
                del st.session_state[k]
        st.rerun()
    kinds = ["Fiscal year", "Calendar year", "Custom range", "All dates"]
    kind = sb.selectbox("Reporting period", kinds, index=kinds.index("All dates"), key=f"f_{key}_kind",
                        help="Default: all dates, same as the bid dashboard. Pick a fiscal year for the FY review.")
    dates = m["report_date"].dropna()
    years = sorted({d.year for d in dates} | {d.year + 1 for d in dates if d.month >= 10}) or [date.today().year]
    f: dict = {}
    if kind == "Fiscal year":
        default = previous_fy()
        opts = sorted(set(years) | {default})
        fy = sb.selectbox("Fiscal year", opts, index=opts.index(default), key=f"f_{key}_fy",
                          format_func=lambda y: f"FY{y} (Oct {y-1} - Sep {y})")
        f["start"], f["end"] = fy_range(fy)
    elif kind == "Calendar year":
        cy = sb.selectbox("Calendar year", sorted({d.year for d in dates}) or [date.today().year],
                          key=f"f_{key}_cy", index=None, placeholder="Pick a year")
        if cy:
            f["start"], f["end"] = date(cy, 1, 1), date(cy, 12, 31)
    elif kind == "Custom range":
        lo = dates.min().date() if len(dates) else date.today()
        hi = dates.max().date() if len(dates) else date.today()
        r = sb.date_input("Date range", (lo, hi), key=f"f_{key}_range")
        if isinstance(r, (list, tuple)) and len(r) == 2:
            f["start"], f["end"] = r
    label = (f"Reporting period: {f['start']:%b %d, %Y} – {f['end']:%b %d, %Y}" if f.get("start")
             else "Reporting period: all dates")
    with sb.expander("Filters", expanded=False):
        for col, lab in MULTI:
            vals = m[col].astype(str).replace("", "(blank)")
            opts = sorted(vals.unique())
            if 1 < len(opts) <= 400:
                f[col] = st.multiselect(lab, opts, key=f"f_{key}_{col}")
        g = m["price_gap_pct"].dropna()
        if len(g):
            lo, hi = float(np.floor(max(g.min(), -100))), float(np.ceil(min(g.max(), 200)))
            if hi > lo:
                f["gap_full"] = (lo, hi)
                f["gap"] = st.slider("Price gap % (lost bids)", lo, hi, (lo, hi), key=f"f_{key}_gap")
        mg = m["margin_pct"].dropna()
        if len(mg):
            lo, hi = float(np.floor(mg.min())), float(np.ceil(mg.max()))
            if hi > lo:
                f["margin_full"] = (lo, hi)
                f["margin"] = st.slider("Estimated margin %", lo, hi, (lo, hi), key=f"f_{key}_margin")
    return apply(m, f), f, label


def active(f: dict) -> list[str]:
    chips = []
    for col, lab in MULTI:
        if f.get(col):
            chips.append(f"{lab}: {', '.join(map(str, f[col][:3]))}{' …' if len(f[col]) > 3 else ''}")
    if f.get("gap") and f["gap"] != f.get("gap_full"):
        chips.append(f"Price gap {f['gap'][0]:.0f}% to {f['gap'][1]:.0f}%")
    if f.get("margin") and f["margin"] != f.get("margin_full"):
        chips.append(f"Margin {f['margin'][0]:.0f}% to {f['margin'][1]:.0f}%")
    return chips
