"""
kpi.py - the ONE place every number is calculated. Charts, cards, Excel, PDF and PowerPoint all call these.

Definitions (spec section 6):
  Decided bids   = Won + Lost              (pending, cancelled and no-award are excluded)
  Win rate       = Won / Decided x 100      Loss rate = Lost / Decided x 100
  Price diff     = Our price - Winning price  (comparable lost bids only)
  Price gap %    = (Our - Winning) / Winning x 100   (+ = we were higher)
  Near miss      = lost, comparable, 0% <= gap < 5%  (exact-price losses are a subgroup; negative gaps excluded)
  Bids per win   = Decided / Won
  Gross margin % = (Price - Cost) / Price x 100  (estimated from the bid sheet unless "actual" is entered)
  Competition    = Low 1-3 offers, Medium 4-6, High 7+, Unknown when offers are missing
  Cancelled/No-award rate = those bids / all submitted bids x 100
Each KPI comes with n (eligible records) and excluded (records left out and why).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

MIN_DECIDED = 20


def safe_div(a, b, scale: float = 1.0):
    try:
        if b is None or pd.isna(b) or b == 0 or a is None or pd.isna(a):
            return np.nan
    except TypeError:
        return np.nan
    return a / b * scale


def rate(won, decided):
    return safe_div(won, decided, 100.0)


def nsum(s: pd.Series):
    """Sum that returns NaN (unknown) when every value is missing, never 0."""
    return s.sum(min_count=1)


@dataclass
class K:
    value: float
    n: int            # eligible records
    excluded: int = 0
    note: str = ""


def kpis(m: pd.DataFrame) -> dict:
    """All company-level numbers. m must already be filtered and de-duplicated (use base())."""
    d = m
    won, lost = int(d["won"].sum()), int(d["lost"].sum())
    dec = won + lost
    L = d[d["lost"]]
    comp = L[L["price_comparable"]]
    nm = d[d["near_miss"]]
    gaps = comp["price_gap_pct"]
    pos_gaps = gaps[gaps.ge(0)]
    single = d[d["single_offer"] & d["decided"]]
    out = {
        "bids": len(d), "decided": dec, "won": won, "lost": lost,
        "pending": int(d["pending"].sum()), "cancelled": int(d["cancelled"].sum()), "no_award": int(d["no_award"].sum()),
        "win_rate": rate(won, dec), "loss_rate": rate(lost, dec),
        "cancel_rate": safe_div(int(d["cancelled"].sum()), len(d), 100),
        "no_award_rate": safe_div(int(d["no_award"].sum()), len(d), 100),
        "pending_rate": safe_div(int(d["pending"].sum()), len(d), 100),
        "bid_value": nsum(d["our_price"]), "bid_value_n": int(d["our_price"].notna().sum()),
        "won_submitted_value": nsum(d["won_submitted_value"]),
        "awarded_value": nsum(d["awarded_value"]), "awarded_value_n": int(d["awarded_value"].notna().sum()),
        "lost_submitted_value": nsum(d["lost_submitted_value"]),
        "lost_winning_value": nsum(d["lost_winning_value"]),
        "near_misses": len(nm), "near_miss_value": nsum(nm["our_price"]),
        "near_miss_share": safe_div(len(nm), len(L), 100), "exact_price_losses": int(d["exact_price_loss"].sum()),
        "comparable_losses": len(comp),
        "avg_win_value": d.loc[d["won"], "awarded_value"].mean(),
        "avg_gap": pos_gaps.mean(), "median_gap": pos_gaps.median(), "gap_n": len(pos_gaps),
        "avg_gap_all": gaps.mean(), "median_gap_all": gaps.median(),
        "bids_per_win": safe_div(dec, won),
        "avg_quotes": d["vendor_quotes"].mean(), "quotes_n": int(d["vendor_quotes"].notna().sum()),
        "avg_lead": d["days_before_deadline"].mean(), "lead_n": int(d["days_before_deadline"].notna().sum()),
        "avg_offers": d.loc[d["decided"], "offers_received"].mean(),
        "offers_n": int(d.loc[d["decided"], "offers_received"].notna().sum()),
        "lower_priced_losses": int(d["lower_priced_loss"].sum()),
        "higher_priced_losses": int(L["price_position"].eq("HIGHER").sum()),
        "unknown_price_losses": int(L["price_position"].eq("UNKNOWN").sum()),
        "single_offer_bids": len(single), "single_offer_won": int(single["won"].sum()),
        "single_offer_win_rate": rate(int(single["won"].sum()), len(single)),
        "est_gross_profit": nsum(d.loc[d["won"], "est_gross_profit"]),
        "actual_gross_profit": nsum(d.loc[d["won"], "actual_gross_profit"]),
        "avg_margin": d["margin_pct"].mean(), "margin_n": int(d["margin_pct"].notna().sum()),
        "avg_margin_won": d.loc[d["won"], "margin_pct"].mean(),
        "confirmed_losses": int(L["loss_confidence"].eq("Confirmed").sum()),
        "inferred_losses": 0,
        "likely_losses": int(L["evidence_strength"].eq("Strong").sum()),
        "possible_losses": int(L["evidence_strength"].eq("Moderate").sum()),
        "unknown_losses": int(L["loss_code"].eq("").sum()),
    }
    return out


def base(m: pd.DataFrame) -> pd.DataFrame:
    """Rows that count in KPIs: duplicates removed (they are listed in Data Quality)."""
    return m[~m["duplicate"]]


def group(m: pd.DataFrame, by: str, min_decided: int = 0, drop_unknown: bool = False) -> pd.DataFrame:
    """Standard performance table per value of <by>."""
    d = m.copy()
    d[by] = d[by].astype(object).where(d[by].notna() & d[by].astype(str).ne(""), "Unknown").astype(str)
    if drop_unknown:
        d = d[~d[by].isin(["Unknown", "Not Available"])]
    if not len(d):
        return pd.DataFrame(columns=[by, "Bids", "Decided", "Won", "Lost", "Win rate", "Loss rate"])
    g = d.groupby(by, observed=True)
    t = pd.DataFrame({
        "Bids": g.size(), "Won": g["won"].sum(), "Lost": g["lost"].sum(),
        "Bid value": g["our_price"].sum(min_count=1),
        "Awarded value": g["awarded_value"].sum(min_count=1),
        "Lost submitted value": g["lost_submitted_value"].sum(min_count=1),
        "Near misses": g["near_miss"].sum(),
        "Lower-priced losses": g["lower_priced_loss"].sum(),
        "Avg gap %": g.apply(lambda x: x.loc[x["price_comparable"] & x["price_gap_pct"].ge(0), "price_gap_pct"].mean()),
        "Median gap %": g.apply(lambda x: x.loc[x["price_comparable"] & x["price_gap_pct"].ge(0), "price_gap_pct"].median()),
        "Avg offers": g.apply(lambda x: x.loc[x["decided"], "offers_received"].mean()),
        "Avg margin %": g["margin_pct"].mean(),
        "Avg quotes": g["vendor_quotes"].mean(),
    })
    t["Decided"] = t["Won"] + t["Lost"]
    t["Win rate"] = (t["Won"] / t["Decided"].replace(0, np.nan) * 100)
    t["Loss rate"] = (t["Lost"] / t["Decided"].replace(0, np.nan) * 100)
    main = d[d["lost"]].groupby(by)["loss_code"].agg(lambda x: x.value_counts().index[0] if len(x) else "")
    t["Main loss reason"] = main.reindex(t.index).fillna("—")
    top = d[d["lost"] & d["competitor_key"].ne("")].groupby(by)["winning_company"].agg(
        lambda x: x.value_counts().index[0] if len(x) else "")
    t["Top winning competitor"] = top.reindex(t.index).fillna("—")
    t = t[t["Decided"] >= min_decided].reset_index()
    cols = [by, "Bids", "Decided", "Won", "Lost", "Win rate", "Loss rate", "Bid value", "Awarded value",
            "Lost submitted value", "Near misses", "Lower-priced losses", "Avg gap %", "Median gap %", "Avg offers",
            "Avg margin %", "Main loss reason", "Top winning competitor"]
    return t[cols]


def ordered(t: pd.DataFrame, by: str, order: list[str]) -> pd.DataFrame:
    """Keeps a band table in its natural order (value bands, timing ...) and adds empty bands as 0 rows."""
    t = t.set_index(by)
    idx = [o for o in order if o in t.index] + [x for x in t.index if x not in order]
    return t.reindex(idx).reset_index()


def loss_table(m: pd.DataFrame, by: str) -> pd.DataFrame:
    """Loss breakdown per category with the spec's columns."""
    L = m[m["lost"]].copy()
    total = len(L)
    if not total:
        return pd.DataFrame()
    L[by] = L[by].astype(object).where(L[by].notna() & L[by].astype(str).ne(""), "Unknown").astype(str)
    rows = []
    for k, g in L.groupby(by):
        comp = g[g["price_comparable"]]
        pos = comp.loc[comp["price_gap_pct"].ge(0), "price_gap_pct"]
        rows.append({by: k, "Losses": len(g), "% of losses": len(g) / total * 100,
                     "Submitted value": nsum(g["our_price"]), "Winning award value": nsum(comp["award_total"]),
                     "Avg gap %": pos.mean(), "Median gap %": pos.median(), "Near misses": int(g["near_miss"].sum()),
                     "Confirmed": int(g["loss_confidence"].eq("Confirmed").sum()),
                     "Strong evidence": int(g["evidence_strength"].eq("Strong").sum()),
                     "Moderate evidence": int(g["evidence_strength"].eq("Moderate").sum()),
                     "Top reason": g["loss_reason"].str.split(":").str[0].value_counts().index[0] if len(g) else ""})
    return pd.DataFrame(rows).sort_values("Losses", ascending=False).reset_index(drop=True)


def gap_bands(m: pd.DataFrame) -> pd.DataFrame:
    from award_intel.master import GAP_BANDS
    H = m[m["lost"] & m["price_position"].isin(["HIGHER", "EQUAL"])]
    rows = []
    for band in GAP_BANDS:
        g = H[H["gap_band"].eq(band)]
        top_c = g["winning_company"].value_counts().head(3)
        rows.append({"Gap band": band, "Lost bids": len(g), "Submitted value": nsum(g["our_price"]),
                     "Winning value": nsum(g["award_total"]), "Avg gap %": g["price_gap_pct"].mean(),
                     "Top competitors": ", ".join(top_c.index) if len(top_c) else "—",
                     "Top NAICS": ", ".join(g["naics"].value_counts().head(3).index) or "—",
                     "Top bidders": ", ".join(g.loc[g["bidder"].ne(""), "bidder"].value_counts().head(3).index) or "—",
                     "Avg vendor quotes": g["vendor_quotes"].mean(), "Avg est. margin %": g["margin_pct"].mean()})
    return pd.DataFrame(rows)


def price_reduction(m: pd.DataFrame) -> pd.DataFrame:
    """For higher-priced comparable losses: could a markup cut alone have matched the winner?"""
    H = m[m["lost"] & m["price_position"].eq("HIGHER")].copy()
    if not len(H):
        return H
    H["required_reduction"] = H["our_price"] - H["award_total"]
    H["margin_at_winning"] = ((H["award_total"] - H["procurement_cost"]) / H["award_total"] * 100).where(
        H["procurement_cost"].notna())
    H["cost_cut_needed"] = (H["procurement_cost"] - H["award_total"]).clip(lower=0).where(H["procurement_cost"].notna())
    H["profit_at_winning"] = (H["award_total"] - H["procurement_cost"]).where(H["procurement_cost"].notna())
    H["fix"] = np.select([H["procurement_cost"].isna(), H["procurement_cost"].lt(H["award_total"])],
                         ["Cost unknown", "Markup cut alone could match"], default="Supplier cost cut required")
    return H


def scenario(m: pd.DataFrame, cuts=(1, 2, 3, 5, 7, 10)) -> pd.DataFrame:
    """Hypothetical: how many historical comparable higher-priced losses a price cut of x% would have closed."""
    H = m[m["lost"] & m["price_position"].isin(["HIGHER", "EQUAL"])]
    rows = []
    for c in cuts:
        new = H["our_price"] * (1 - c / 100)
        closed = new.le(H["award_total"])
        cl = H[closed]
        cost = cl["procurement_cost"]
        new_cl = new[closed]
        margin = ((new_cl - cost) / new_cl * 100).where(cost.notna())
        rows.append({"Price cut": f"{c}%", "Gaps closed": int(closed.sum()),
                     "% of comparable higher-priced losses": safe_div(int(closed.sum()), len(H), 100),
                     "Opportunity value (winning price)": nsum(cl["award_total"]),
                     "Avg est. margin after cut %": margin.mean(),
                     "Still profitable (cost known)": int((margin > 0).sum()),
                     "Cost unknown": int(cost.isna().sum())})
    return pd.DataFrame(rows)


def competitors(m: pd.DataFrame, top: int = 10) -> pd.DataFrame:
    L = m[m["lost"] & m["competitor_key"].ne("")]
    if not len(L):
        return pd.DataFrame()
    rows = []
    for k, g in L.groupby("competitor_key"):
        comp = g[g["price_comparable"]]
        rows.append({"Competitor": g["winning_company"].value_counts().index[0], "key": k,
                     "Wins against us": len(g), "Award value": nsum(g["award_total"]),
                     "Avg winning price": comp["award_total"].mean(),
                     "Avg gap % (our price vs theirs)": comp["price_gap_pct"].mean(),
                     "Comparable": len(comp),
                     "Near misses": int(g["near_miss"].sum()), "Lower-priced losses": int(g["lower_priced_loss"].sum()),
                     "Top NAICS": ", ".join(g["naics"].value_counts().head(3).index),
                     "Top agencies": ", ".join(g["agency"].value_counts().head(2).index),
                     "Top products": ", ".join(g["product_category"].value_counts().head(2).index),
                     "Top set-asides": ", ".join(g["set_aside"].value_counts().head(2).index),
                     "Competition": ", ".join(g["competition_level"].value_counts().head(2).index),
                     "UEI": next((u for u in g["winner_uei"] if u not in ("", "Not Available")), "Not Available"),
                     "First seen": g["award_date"].min(), "Last seen": g["award_date"].max()})
    t = pd.DataFrame(rows).sort_values(["Wins against us", "Award value"], ascending=False)
    return t.head(top).reset_index(drop=True) if top else t.reset_index(drop=True)


def bidders(m: pd.DataFrame) -> pd.DataFrame:
    """Every bidder with KPIs; 'Eligible' = at least MIN_DECIDED decided bids."""
    d = m[m["bidder"].ne("")]
    rows = []
    for name, g in d.groupby("bidder"):
        k = kpis(g)
        L = g[g["lost"]]
        rows.append({"Bidder": name, "Bids": k["bids"], "Decided": k["decided"], "Won": k["won"], "Lost": k["lost"],
                     "Pending": k["pending"], "Win rate": k["win_rate"], "Loss rate": k["loss_rate"],
                     "Bid value": k["bid_value"], "Awarded value": k["awarded_value"],
                     "Won submitted value": k["won_submitted_value"], "Lost value": k["lost_submitted_value"],
                     "Near misses": k["near_misses"], "Near-miss value": k["near_miss_value"],
                     "Avg gap %": k["avg_gap"], "Median gap %": k["median_gap"],
                     "Lower-priced losses": k["lower_priced_losses"],
                     "PRICE losses": int(L["loss_code"].eq("PRICE").sum()),
                     "COMPLIANCE losses": int(L["loss_code"].eq("COMPLIANCE").sum()),
                     "VENDOR losses": int(L["loss_code"].eq("VENDOR").sum()),
                     "OUTSIDE JURISDICTION losses": int(L["loss_code"].eq("OUTSIDE JURISDICTION").sum()),
                     "INCUMBENT losses": int(L["loss_code"].eq("INCUMBENT").sum()),
                     "Moderate-evidence losses": int(L["evidence_strength"].eq("Moderate").sum()),
                     "Compliance loss rate": safe_div(int(L["loss_code"].eq("COMPLIANCE").sum()), k["lost"], 100),
                     "Avg quotes": k["avg_quotes"], "Avg lead days": k["avg_lead"],
                     "High-competition %": safe_div(int((g["competition_level"].eq("High (7+)") & g["decided"]).sum()),
                                                    int((g["decided"] & g["competition_level"].ne("Unknown")).sum()), 100),
                     "Low-competition win rate": rate(int((g["won"] & g["competition_level"].eq("Low (1–3)")).sum()),
                                                      int((g["decided"] & g["competition_level"].eq("Low (1–3)")).sum())),
                     "Avg margin %": k["avg_margin"], "Bids per win": k["bids_per_win"],
                     "Eligible": k["decided"] >= MIN_DECIDED, "Over 20 submitted": k["bids"] > 20})
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values(["Eligible", "Decided"], ascending=False).reset_index(drop=True)


def team_benchmark(bt: pd.DataFrame) -> dict:
    """Unweighted average of ELIGIBLE bidders' rates (shown next to the weighted company rate)."""
    e = bt[bt["Eligible"]] if len(bt) else bt
    if not len(e):
        return {}
    cols = ["Win rate", "Avg gap %", "Avg quotes", "Avg lead days", "High-competition %", "Avg margin %", "Bids per win",
            "Near misses", "Compliance loss rate"]
    return {c: e[c].mean() for c in cols}


def monthly(m: pd.DataFrame) -> pd.DataFrame:
    d = m[m["month"].notna()]
    if not len(d):
        return pd.DataFrame(columns=["month", "Won", "Lost", "Decided", "Win rate", "Awarded value", "Bid value"])
    g = d.groupby("month")
    t = pd.DataFrame({"Won": g["won"].sum(), "Lost": g["lost"].sum(), "Bids": g.size(),
                      "Awarded value": g["awarded_value"].sum(min_count=1), "Bid value": g["our_price"].sum(min_count=1)})
    t["Decided"] = t["Won"] + t["Lost"]
    t["Win rate"] = t["Won"] / t["Decided"].replace(0, np.nan) * 100
    return t.reset_index()


def correlation_findings(m: pd.DataFrame, min_n: int = 10) -> list[dict]:
    """Win-rate differences by factor, computed from the records (observed associations, not causes)."""
    from award_intel import master as M
    dec = m[m["decided"]]
    overall = rate(int(dec["won"].sum()), len(dec))
    out = []
    factors = [("competition_level", "competition level", M.COMP_LEVELS[:3]), ("window_band", "response window", M.WINDOW_BANDS),
               ("value_band", "contract value", M.VALUE_BANDS), ("set_aside", "set-aside", None),
               ("naics", "NAICS", None), ("agency", "agency", None), ("product_category", "product category", None),
               ("brand", "brand", None)]
    for col, label, order in factors:
        g = group(dec, col, min_decided=min_n, drop_unknown=True)
        if order:
            g = g[g[col].isin(order)]
        if len(g) < 2 or pd.isna(overall):
            continue
        best = g.sort_values(["Win rate", "Decided"], ascending=False).iloc[0]
        diff = best["Win rate"] - overall
        if diff >= 5:
            out.append({"factor": label, "segment": best[col], "win_rate": best["Win rate"], "n": int(best["Decided"]),
                        "won": int(best["Won"]), "overall": overall, "diff_pp": diff,
                        "text": f"{label[0].upper() + label[1:]} '{best[col]}': {int(best['Won'])} wins from {int(best['Decided'])} "
                                f"decided bids ({best['Win rate']:.0f}% win rate), {diff:.0f} percentage points above "
                                f"the company average of {overall:.0f}%."})
    return sorted(out, key=lambda x: (x["diff_pp"] * np.sqrt(x["n"])), reverse=True)


def theme_table(m: pd.DataFrame, col: str, flag: str) -> pd.DataFrame:
    """Counts of a reason/theme column for won (flag='won') or lost (flag='lost') bids."""
    d = m[m[flag] & m[col].astype(str).ne("")]
    if not len(d):
        return pd.DataFrame(columns=[col, "Bids", "% of bids", "Value"])
    val = "awarded_value" if flag == "won" else "our_price"
    g = d.groupby(col).agg(Bids=("bid_id", "size"), Value=(val, "sum")).reset_index()
    g["% of bids"] = g["Bids"] / len(d) * 100
    return g.sort_values("Bids", ascending=False)[[col, "Bids", "% of bids", "Value"]].reset_index(drop=True)


LOSS_ONLY_FACTORS = {"Our price was lower than the winner", "Our price was higher than the winner", "Near miss (<5%)",
                     "Winner is this office's regular supplier"}


def factor_group(tag: str) -> str:
    """Collapses per-bid detail (brand names, percentages) so the same factor is counted together."""
    t = str(tag).strip()
    if t.startswith("Brand: "):
        return "A named brand was required/offered"
    if t.startswith("Agency often buys by brand name"):
        return "Agency often buys by brand name (30%+ of its buys)"
    if t.startswith("Agency's most-requested brand"):
        return "Agency's most-requested brand"
    if t.startswith("Crowded field"):
        return "Crowded field (7+ offers)"
    return t


def factor_table(m: pd.DataFrame, min_bids: int = 1) -> pd.DataFrame:
    """For each bid factor tag: how often it shows up on wins vs losses and the win rate when present."""
    d = m[m["decided"]][["bid_factors", "won"]].copy()
    d["Factor"] = d["bid_factors"].astype(str).str.split("; ")
    d = d.explode("Factor")
    d = d[d["Factor"].fillna("").str.strip().ne("")]
    d["Factor"] = d["Factor"].map(factor_group)
    d = d[~d["Factor"].isin(LOSS_ONLY_FACTORS)]   # these only exist on losses, so their win rate is 0% by definition
    if not len(d):
        return pd.DataFrame(columns=["Factor", "Decided", "Won", "Lost", "Win rate", "vs company"])
    g = d.groupby("Factor")["won"].agg(Decided="size", Won="sum").reset_index()
    g["Won"] = g["Won"].astype(int)
    g["Lost"] = g["Decided"] - g["Won"]
    g["Win rate"] = g["Won"] / g["Decided"] * 100
    base = float(m.loc[m["decided"], "won"].mean() * 100) if m["decided"].any() else 0.0
    g["vs company"] = g["Win rate"] - base
    g = g[g["Decided"] >= min_bids]
    return g.sort_values("Decided", ascending=False).reset_index(drop=True)


def other_reason_table(m: pd.DataFrame, mask=None) -> pd.DataFrame:
    """How often each non-price reason appears on lost bids (optionally a subset, e.g. higher-priced or near misses)."""
    L = m[m["lost"]] if mask is None else m[m["lost"] & mask]
    s = L["other_loss_reasons"].astype(str).str.split("; ").explode()
    s = s[s.fillna("").str.strip().ne("")].str.split(":").str[0]
    if not len(s):
        return pd.DataFrame(columns=["Reason", "Lost bids", "% of these losses"])
    g = s.value_counts().rename_axis("Reason").reset_index(name="Lost bids")
    g["% of these losses"] = g["Lost bids"] / len(L) * 100
    return g


PRICE_CATS = ["Our price was higher", "Prices were equal", "Our price was lower", "Our price missing",
              "Winning price missing", "Both prices missing", "Split / multi-line award", "Different scope (flagged)"]


def price_position_table(m: pd.DataFrame) -> pd.DataFrame:
    """Lost bids by price comparison, with the not-comparable group split by which price is missing."""
    L = m[m["lost"]]
    pos = L["price_position"].map({"HIGHER": PRICE_CATS[0], "EQUAL": PRICE_CATS[1], "LOWER": PRICE_CATS[2]})
    cat = pos.where(pos.notna(), L["price_availability"])
    g = L.assign(Category=cat).groupby("Category").agg(**{"Lost bids": ("bid_id", "size"),
                                                         "Submitted value": ("our_price", lambda x: x.sum(min_count=1)),
                                                         "Winning value": ("award_total", lambda x: x.sum(min_count=1))})
    g = g.reindex(PRICE_CATS).fillna({"Lost bids": 0}).reset_index()
    g["Lost bids"] = g["Lost bids"].astype(int)
    g["% of losses"] = g["Lost bids"] / max(len(L), 1) * 100
    return g[g["Lost bids"].gt(0) | g["Category"].isin(PRICE_CATS[:3])]
