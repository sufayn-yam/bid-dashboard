"""
advice.py - turns the lost-bid analysis into plain recommendations, one set per price position.
Used on the "Lost bids vs winner" page and the "Buckets & advice" page.
Each recommendation is (title, why, tone) where tone is good / bad / warn / "".
"""
from __future__ import annotations

import pandas as pd

from core.ui import money


def _reasons(df: pd.DataFrame) -> pd.Series:
    return df["loss_reason"].str.split("; ").explode().value_counts()


def _ids(df: pd.DataFrame, n: int = 6) -> str:
    ids = df["bid_id"].astype(str).tolist()
    return ", ".join(ids[:n]) + (f" and {len(ids) - n} more" if len(ids) > n else "")


def loss_recommendations(lost: pd.DataFrame) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    if lost.empty:
        return out
    n = len(lost)

    # ---- Higher price -------------------------------------------------------------------------
    hi = lost[lost.price_position == "Higher price"]
    if len(hi):
        r = _reasons(hi)
        sup = hi[hi.loss_reason.str.contains("Supplier cost above", regex=False)]
        mar = hi[hi.loss_reason.str.contains("Margin too high", regex=False)]
        out.append((f"Higher price: {len(hi)} of {n} losses. Median gap {hi.price_gap_pct.median():+.0f}%.",
                    "Price is our biggest problem. Fix sourcing before bidding more.", "bad"))
        if len(sup):
            over = ((sup.cost / sup.award_total - 1) * 100).median()
            out.append((f"Find cheaper suppliers: in {len(sup)} bids our COST alone was above the winning price "
                        f"(median {over:.0f}% above).",
                        "No markup cut could have won these. Get quotes from distributors / the manufacturer, "
                        "or skip these items. Bids: " + _ids(sup), "bad"))
        if len(mar):
            out.append((f"Lower the markup: in {len(mar)} higher-price bids our cost was below the winning price.",
                        "A smaller margin would have won. Bids: " + _ids(mar), "warn"))
        spec = hi[hi.loss_reason.str.contains("Quantity or spec changed|Different scope", regex=True)]
        if len(spec):
            out.append((f"Re-check amendments: {len(spec)} higher-price losses had a changed title/quantity or a "
                        "different scope.", "Read the last amendment before pricing. Bids: " + _ids(spec), "warn"))
        if r.get("Brand-name requirement", 0) or r.get("Brand or manufacturer direct", 0):
            k = int(r.get("Brand-name requirement", 0) + r.get("Brand or manufacturer direct", 0))
            out.append((f"Brand-name buys: {k} higher-price losses were brand-name or won by the maker.",
                        "Bid these only with an authorized-dealer price from the manufacturer.", "warn"))

    # ---- Close on price -----------------------------------------------------------------------
    cl = lost[lost.price_position == "Close on price"]
    if len(cl):
        mar = cl[cl.loss_reason.str.contains("Margin too high", regex=False)]
        lost_val = (cl.gross_sales - cl.award_total).clip(lower=0).sum()
        out.append((f"Close on price: {len(cl)} near misses within 5% of the winner.",
                    f"Together we were only {money(lost_val)} above the winners. These are the easiest wins to "
                    "convert.", "warn"))
        if len(mar):
            out.append((f"Trim 3-5% margin on similar bids: {len(mar)} near misses had cost below the winning price.",
                        "A small discount would have won them. Bids: " + _ids(mar), "good"))
        out.append(("Win the tie-break: state delivery days, stock, warranty and past performance in every quote.",
                    "When prices are close the contracting officer chooses on these. Ask for a debrief on: "
                    + _ids(cl), ""))

    # ---- Lower price --------------------------------------------------------------------------
    lo = lost[lost.price_position == "Lower price"]
    if len(lo):
        r = _reasons(lo)
        deb = lo[lo.loss_reason.str.contains("ask for debrief", regex=False)]
        out.append((f"Lower price but still lost: {len(lo)} bids (median {lo.price_gap_pct.median():+.0f}%).",
                    "Price was not the problem here: something in the offer was.", "bad"))
        miss = lo[lo.loss_reason.str.contains("missing items|Different scope|Quantity or spec", regex=True)]
        if len(miss):
            out.append((f"Check what we priced: {len(miss)} cheaper losses look like missing lines, a changed "
                        "quantity/spec, or a different scope.",
                        "Use a line-by-line checklist against the final amendment (qty, accessories, shipping, "
                        "install). Bids: " + _ids(miss), "warn"))
        if r.get("Brand-name requirement", 0):
            out.append((f"{int(r['Brand-name requirement'])} cheaper losses were brand-name buys.",
                        "An 'or equal' or grey-market offer is often rejected. Quote the exact brand and part number "
                        "and include proof we are an authorized reseller.", "warn"))
        if r.get("Regular supplier to that office", 0) or r.get("Experienced federal seller", 0):
            out.append(("Some cheaper losses went to the office's regular supplier.",
                        "Build past performance with that office: start with small buys and add references to quotes.",
                        ""))
        if len(deb):
            out.append((f"Ask for a debrief on {len(deb)} cheaper losses the data cannot explain.",
                        "Email the contracting officer: 'Please advise why our quote was not selected.' Save the "
                        "answer in the Notes column. Bids: " + _ids(deb), "bad"))

    # ---- No price / data quality ---------------------------------------------------------------
    nop = lost[lost.price_position == "No price"]
    bad = lost[lost.loss_reason.str.contains("unreliable", regex=False)]
    if len(nop) or len(bad):
        out.append((f"Fix the sheet: {len(nop)} lost bids have no price to compare and {len(bad)} have a sheet "
                    "problem.", "Fill Cost and Gross Sales so these can be analysed.", "warn"))

    late = lost[lost.loss_reason.str.contains("Late bid", regex=False)]
    if len(late):
        out.append((f"{len(late)} lost bids are dated after the deadline in our sheet.",
                    "Check the submission time. If they were late, set an internal cut-off 1 day before the deadline. "
                    "Bids: " + _ids(late), "warn"))
    return out


def win_recommendations(won: pd.DataFrame, lost: pd.DataFrame) -> list[tuple[str, str, str]]:
    """What our wins say about where and how to bid."""
    out: list[tuple[str, str, str]] = []
    if won.empty:
        return out
    r = won["win_reason"].str.split("; ").explode().value_counts()
    wo, lo = won["offers_received"].dropna(), lost["offers_received"].dropna()
    if len(wo) and len(lo):
        out.append((f"We win when competition is thin: {wo.mean():.1f} offers on average on our wins vs "
                    f"{lo.mean():.1f} on our losses.",
                    "Favour solicitations with few expected bidders: remote delivery sites, niche items, short "
                    "response times, small business set-asides.", "good"))
    elif len(wo):
        out.append((f"Our wins had {wo.mean():.1f} offers on average.",
                    "Run update_data.bat with the USAspending files to compare with our losses.", ""))
    if r.get("Only offer received", 0):
        out.append((f"{int(r['Only offer received'])} wins had no other bidder.",
                    "Keep bidding these offices and items: the field is empty and a fair margin is safe.", "good"))
    rep = won[won["win_reason"].str.contains("Repeat customer office|Agency we win often", regex=True)]
    if len(rep):
        offices = rep["office"].dropna().value_counts().head(3)
        out.append(("Go back to offices that already buy from us: " + ", ".join(offices.index.astype(str)),
                    "Past performance with the same office is our strongest advantage.", "good"))
    hm = won[won["win_reason"].str.contains("good margin", regex=False)]
    if len(hm):
        out.append((f"{len(hm)} wins came with a top-quarter margin.",
                    "These item types can carry more markup: " + ", ".join(hm["item"].astype(str).str[:30].head(4)),
                    "good"))
    chk = won[won["win_reason"].str.contains("check qty", regex=False)]
    if len(chk):
        out.append((f"Check {len(chk)} wins where the award amount differs from our quote by 5%+.",
                    "The quantity or options may have changed. Bids: " + _ids(chk), "warn"))
    return out
