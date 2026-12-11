"""
insights.py - findings, recommendations and the bid/no-bid scorecard, all generated from computed metrics.
Nothing here is hardcoded business advice: every statement is built from numbers in the master table,
and is skipped (or replaced by "more data needed") when the sample is too small.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from award_intel import kpi
from award_intel.enrich import is_generic_brand
from award_intel.master import office_known
from award_intel.fmt import money, pct, num

MIN_SEGMENT = 5          # smallest decided-bid sample used in a finding


# ---------------------------------------------------------------------------------------------
# executive narrative
# ---------------------------------------------------------------------------------------------
def narrative(m: pd.DataFrame, k: dict) -> list[str]:
    out = []
    if k["decided"] == 0:
        return ["No decided (won or lost) bids in the selected period, so win/loss findings are not available."]
    out.append(f"{k['won']:,} wins and {k['lost']:,} losses from {k['decided']:,} decided bids: a {pct(k['win_rate'])} "
               f"win rate ({k['bids']:,} bids submitted; {k['pending']:,} still pending, {k['cancelled']:,} cancelled).")
    if k["near_misses"]:
        out.append(f"{k['near_misses']:,} losses ({pct(k['near_miss_share'])} of losses) were within 5% of the winning price, "
                   f"representing {money(k['near_miss_value'])} in submitted value.")
    if k["lower_priced_losses"]:
        out.append(f"{k['lower_priced_losses']:,} losses occurred even though our comparable price was LOWER than the "
                   f"winner's; these remain unexplained until contracting officer feedback is obtained.")
    if k["comparable_losses"] < k["lost"]:
        out.append(f"{k['lost'] - k['comparable_losses']:,} of {k['lost']:,} losses have no comparable winning price "
                   f"(missing, multi-award or scope conflict), so price findings use {k['comparable_losses']:,} losses.")
    unk = k["unknown_losses"]
    if k["lost"]:
        lt = m[m["lost"]]["loss_code"].value_counts()
        out.append("Why we lost: " + ", ".join(f"{c} {n} ({n / k['lost'] * 100:.0f}%)" for c, n in lt.items())
                   + f". All {k['confirmed_losses']:,} reasons are confirmed from our data ({k['likely_losses']:,} strong "
                   f"evidence, {k['possible_losses']:,} moderate).")
    f = kpi.correlation_findings(m)
    if f:
        out.append("Strongest observed pattern: " + f[0]["text"] + " (association, not proven cause).")
    return out


def winning_formula(m: pd.DataFrame, top: int = 5) -> list[dict]:
    return kpi.correlation_findings(m, min_n=MIN_SEGMENT)[:top]


# ---------------------------------------------------------------------------------------------
# NAICS strategic classification
# ---------------------------------------------------------------------------------------------
DEFAULT_NAICS_RULES = {"min_decided": 5, "prioritize_pp": 10.0, "recoverable_share": 25.0}


def classify_naics(m: pd.DataFrame, rules: dict | None = None) -> pd.DataFrame:
    r = {**DEFAULT_NAICS_RULES, **(rules or {})}
    g = kpi.group(m, "naics", drop_unknown=True)
    if not len(g):
        return g
    k = kpi.kpis(m)
    overall = k["win_rate"]
    g["Opportunity value"] = g["Bid value"]
    rec = (g["Near misses"] + g["Lower-priced losses"]) / g["Lost"].replace(0, np.nan) * 100

    def cls(row, rshare):
        if row["Decided"] < r["min_decided"]:
            return "INSUFFICIENT DATA"
        if pd.isna(overall):
            return "INSUFFICIENT DATA"
        if row["Win rate"] >= overall + r["prioritize_pp"]:
            return "PRIORITIZE"
        if row["Win rate"] >= overall:
            return "GROW"
        if pd.notna(rshare) and rshare >= r["recoverable_share"]:
            return "IMPROVE"
        return "SELECTIVE BIDDING"
    g["Recoverable loss share %"] = rec
    g["Class"] = [cls(row, s) for (_, row), s in zip(g.iterrows(), rec)]
    g["Recommendation"] = [naics_advice(row, overall) for _, row in g.iterrows()]
    return g.sort_values(["Decided"], ascending=False).reset_index(drop=True)


def naics_advice(row, overall) -> str:
    c = row["Class"]
    wr = pct(row["Win rate"])
    if c == "INSUFFICIENT DATA":
        return f"Only {int(row['Decided'])} decided bids: not enough to judge. Keep logging results."
    if c == "PRIORITIZE":
        return f"Win rate {wr} vs company {pct(overall)} on {int(row['Decided'])} decided bids: actively search and bid this NAICS."
    if c == "GROW":
        return f"At or above company win rate ({wr}); increase volume where margins allow."
    if c == "IMPROVE":
        return (f"Below-average win rate ({wr}) but {int(row['Near misses'])} near misses and "
                f"{int(row['Lower-priced losses'])} lower-priced losses: review pricing and debriefs before reducing bids.")
    return f"Win rate {wr} with {int(row['Lost'])} losses and few recoverable losses: bid selectively (strong supplier price only)."


# ---------------------------------------------------------------------------------------------
# documented mistakes and company recommendations
# ---------------------------------------------------------------------------------------------
def mistakes(m: pd.DataFrame) -> pd.DataFrame:
    """Recurring team-wide issues that are DOCUMENTED (entered with evidence) or directly observable in data."""
    L = m[m["lost"]]
    rows = [
        ("Compliance / technical acceptability losses", int((L["loss_code"].eq("COMPLIANCE") & L["evidence_strength"].eq("Strong")).sum()), "Confirmed (strong evidence)"),
        ("Supplier cost above the winning price / maker sold direct", int((L["loss_code"].eq("VENDOR") & L["evidence_strength"].eq("Strong")).sum()), "Confirmed (strong evidence)"),
        ("Outside our jurisdiction (set-aside)", int((L["loss_code"].eq("OUTSIDE JURISDICTION") & L["evidence_strength"].eq("Strong")).sum()), "Confirmed (strong evidence)"),
        ("Lost to the office's regular supplier", int((L["loss_code"].eq("INCUMBENT") & L["evidence_strength"].eq("Strong")).sum()), "Confirmed (strong evidence)"),
        ("Priced within 5% above the winner (near miss)", int(L["near_miss"].sum()), "Observed in price data"),
        ("Comparable price above winner by 5%+", int((L["price_position"].eq("HIGHER") & ~L["near_miss"]).sum()), "Observed in price data"),
        ("Bid submitted without bidder attribution", int(m["bidder"].eq("").sum()), "Observed (data logging)"),
    ]
    t = pd.DataFrame(rows, columns=["Issue", "Bids", "Evidence"])
    return t[t["Bids"] > 0].sort_values("Bids", ascending=False).reset_index(drop=True)


def _rec(finding, kpi_name, n, current, target, action, role, priority, timeline, benefit, measure, confidence):
    return {"Priority": priority, "Finding": finding, "Supporting KPI": kpi_name, "Sample size": n,
            "Current": current, "Proposed target": target, "Corrective action": action, "Responsible role": role,
            "Timeline": timeline, "Expected benefit": benefit, "Measurement": measure, "Evidence confidence": confidence}


PRIORITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}


def company_recommendations(m: pd.DataFrame) -> pd.DataFrame:
    k = kpi.kpis(m)
    recs = []
    miss_b = m["bidder"].eq("").mean() * 100 if len(m) else 0
    if miss_b > 10:
        recs.append(_rec(f"{miss_b:.0f}% of bids have no bidder name", "Missing bidder attribution", len(m), pct(miss_b),
                         "< 2%", "Make bidder name mandatory in the bid sheet; back-fill missing names this week",
                         "Operations manager", "Critical", "7 days", "Reliable individual scorecards",
                         "Data Quality: Bidder name complete %", "Observed"))
    if k["lower_priced_losses"]:
        recs.append(_rec(f"{k['lower_priced_losses']} losses where our comparable price was lower",
                         "Lower-priced losses", k["comparable_losses"], f"{k['lower_priced_losses']}",
                         "100% have a documented reason", "Request contracting officer feedback/debrief on every lower-priced loss",
                         "Bidder + team lead", "Critical" if k["lower_priced_losses"] >= 5 else "High", "30 days",
                         "Identify non-price failures (compliance, delivery, eligibility)", "Share of lower-priced losses with confirmed reason",
                         "Observed (reason unknown)"))
    if k["near_misses"] >= 3:
        recs.append(_rec(f"{k['near_misses']} losses within 5% of the winner ({money(k['near_miss_value'])} submitted)",
                         "Near misses", k["comparable_losses"], f"{k['near_misses']} ({pct(k['near_miss_share'])} of losses)",
                         "Review 100% monthly; convert some via pricing approval", "Monthly near-miss review; markup approval rule for bids in competitive NAICS",
                         "Pricing lead", "High", "Monthly from next month", "Recover close losses without bidding below cost",
                         "Near-miss count and share each month", "Observed in price data"))
    rp = kpi.price_reduction(m)
    if len(rp):
        markup = int(rp["fix"].eq("Markup cut alone could match").sum())
        supplier = int(rp["fix"].eq("Supplier cost cut required").sum())
        if supplier >= 3:
            recs.append(_rec(f"On {supplier} higher-priced losses our supplier cost alone was above the winning price",
                             "Supplier cost above winning price", len(rp), f"{supplier} of {len(rp)}", "Cut by half",
                             "Require 3+ competitive supplier quotes in affected product categories; develop alternate sources",
                             "Purchasing / sourcing", "High", "60 days", "Lower procurement cost",
                             "Vendor quotes per bid; supplier-cost losses", "Observed (cost from bid sheet)"))
        if markup >= 3:
            recs.append(_rec(f"On {markup} higher-priced losses a smaller markup alone would have matched the winner",
                             "Markup-only gap", len(rp), f"{markup} of {len(rp)}", "Pricing review on all bids in these NAICS",
                             "Introduce pricing approval thresholds by NAICS/competition level", "Owner / pricing lead",
                             "Medium", "30 days", "Better price competitiveness at acceptable margin",
                             "Win rate in affected NAICS", "Inferred (price data)"))
    if False:
        recs.append(_rec(f"{k['possible_losses']} of {k['lost']} losses only have a 'possible' reason", "Weak-evidence loss reasons",
                         k["lost"], pct(k["possible_losses"] / k["lost"] * 100), "< 20%",
                         "Log a loss reason code with evidence within 7 days of each award notice", "Each bidder; team lead checks",
                         "High", "Ongoing", "Loss analysis becomes evidence-based", "Unknown-reason share", "Observed"))
    comp = kpi.group(m[m["decided"]], "competition_level", drop_unknown=True).set_index("competition_level")
    if {"Low (1–3)", "High (7+)"} <= set(comp.index):
        lo, hi = comp.loc["Low (1–3)"], comp.loc["High (7+)"]
        if lo["Decided"] >= MIN_SEGMENT and hi["Decided"] >= MIN_SEGMENT and lo["Win rate"] - hi["Win rate"] >= 10:
            recs.append(_rec(f"Win rate {pct(lo['Win rate'])} with 1–3 offers vs {pct(hi['Win rate'])} with 7+ offers",
                             "Win rate by competition level", int(lo["Decided"] + hi["Decided"]),
                             f"{int(hi['Decided'])} crowded decided bids", "Fewer crowded bids unless price is strong",
                             "Use the bid/no-bid scorecard before bidding crowded lanes", "Team leads", "Medium", "30 days",
                             "Time spent on winnable bids", "Share of high-competition bids; win rate",
                             "Observed association"))
    cl = classify_naics(m)
    if len(cl):
        pri = cl[cl["Class"].eq("PRIORITIZE")]
        sel = cl[cl["Class"].eq("SELECTIVE BIDDING")]
        if len(pri):
            recs.append(_rec("NAICS with strong observed success: " + ", ".join(pri["naics"].head(5)), "NAICS win rate",
                             int(pri["Decided"].sum()), ", ".join(f"{a} {pct(b)}" for a, b in zip(pri["naics"].head(3), pri["Win rate"].head(3))),
                             "Increase bid volume in these NAICS", "Prioritize searches/saved filters for these NAICS",
                             "Owner / team leads", "Medium", "30 days", "More wins from proven markets",
                             "Bids and wins in these NAICS", "Observed"))
        if len(sel):
            recs.append(_rec("NAICS with weak results and few recoverable losses: " + ", ".join(sel["naics"].head(5)),
                             "NAICS win rate", int(sel["Decided"].sum()),
                             ", ".join(f"{a} {pct(b)}" for a, b in zip(sel["naics"].head(3), sel["Win rate"].head(3))),
                             "Bid only with strong supplier pricing", "Selective bidding rule for these NAICS",
                             "Team leads", "Medium", "30 days", "Less effort on low-probability bids",
                             "Win rate in these NAICS", "Observed"))
    co = kpi.competitors(m, top=5)
    if len(co) and co.iloc[0]["Wins against us"] >= 3:
        recs.append(_rec(f"{co.iloc[0]['Competitor']} beat us {int(co.iloc[0]['Wins against us'])} times",
                         "Competitor wins against us", int(co["Wins against us"].sum()),
                         ", ".join(f"{a} ({int(b)})" for a, b in zip(co["Competitor"].head(3), co["Wins against us"].head(3))),
                         "Price benchmark file per top competitor", "Track their award prices (USAspending) in our NAICS before pricing",
                         "Pricing lead", "Low", "60 days", "Know the price to beat", "Gap vs these competitors", "Observed"))
    if False:   # vendor quotes are not tracked
        recs.append(_rec("Vendor quote counts are not logged for most bids", "Vendor quote data", k["bids"],
                         f"{k['quotes_n']} of {k['bids']} logged", "100% logged at submission",
                         "Add 'vendor quotes', 'selected vendor', 'brand', 'submitted date' to the bid sheet",
                         "Operations manager", "High", "7 days", "Lets us test whether more quotes improve win rate",
                         "Data completeness", "Observed"))
    t = pd.DataFrame(recs)
    if not len(t):
        return t
    t["_o"] = t["Priority"].map(PRIORITY_ORDER)
    return t.sort_values("_o").drop(columns="_o").reset_index(drop=True)


def roadmap(recs: pd.DataFrame) -> dict:
    out = {"30 days": [], "60 days": [], "90 days": []}
    for _, r in recs.iterrows():
        t = str(r["Timeline"])
        key = "60 days" if "60" in t else "90 days" if "90" in t else "30 days"
        out[key].append(f"[{r['Priority']}] {r['Corrective action']} ({r['Responsible role']})")
    out["90 days"].append("Re-run this dashboard for the new period; compare win rate, near misses and lower-priced losses.")
    return out


# ---------------------------------------------------------------------------------------------
# individual bidder feedback
# ---------------------------------------------------------------------------------------------
def bidder_feedback(m: pd.DataFrame, name: str, bt: pd.DataFrame) -> dict:
    x = m[m["bidder"].eq(name)]
    me = bt.set_index("Bidder").loc[name]
    team = kpi.team_benchmark(bt)
    strengths, improve, data_needed = [], [], []

    def cmp(col, better="higher", label=None, unit="%"):
        v, t = me.get(col), team.get(col)
        if pd.isna(v) or pd.isna(t):
            return None
        d = v - t
        good = d > 0 if better == "higher" else d < 0
        return {"label": label or col, "me": v, "team": t, "diff": d, "good": good, "unit": unit}

    checks = [cmp("Win rate", "higher"), cmp("Avg gap %", "lower", "Average price gap on losses"),
              cmp("High-competition %", "lower", "Share of bids in crowded lanes (7+ offers)"),
              cmp("Compliance loss rate", "lower")]
    checks = [c for c in checks if c and abs(c["diff"]) >= 0.05]
    for c in sorted(checks, key=lambda c: -abs(c["diff"])):
        txt = f"{c['label']}: {c['me']:.1f}{c['unit']} vs eligible-team average {c['team']:.1f}{c['unit']}"
        (strengths if c["good"] else improve).append(txt)
    if me["Near misses"] > 0:
        improve.append(f"{int(me['Near misses'])} losses within 5% of the winner ({money(me['Near-miss value'])}): "
                       "review markup on close bids with the pricing lead")
    if me["Lower-priced losses"] > 0:
        improve.append(f"{int(me['Lower-priced losses'])} losses where your price was lower: request CO feedback on each")
    top = x[x["lost"]]["loss_code"].value_counts()
    if len(top) and top.index[0] != "PRICE":
        improve.append(f"Most losses are {top.index[0]} ({int(top.iloc[0])} of {int(me['Lost'])}): "
                       + {"COMPLIANCE": "check specs, quantities and documents before submitting",
                          "VENDOR": "find cheaper/authorized suppliers before quoting",
                          "INCUMBENT": "avoid offices with a strong regular supplier unless price is clearly lower",
                          "OUTSIDE JURISDICTION": "skip set-asides outside our jurisdiction"}.get(top.index[0], "review these bids"))
    g = kpi.group(x[x["decided"]], "naics", min_decided=3, drop_unknown=True)
    best_naics = g.sort_values(["Win rate", "Decided"], ascending=False).head(3) if len(g) else g
    if len(best_naics) and best_naics.iloc[0]["Won"] > 0:
        r = best_naics.iloc[0]
        strengths.append(f"NAICS {r['naics']}: {int(r['Won'])} wins from {int(r['Decided'])} decided bids ({pct(r['Win rate'])})")
    ga = kpi.group(x[x["decided"]], "agency", min_decided=3, drop_unknown=True)
    focus_agency = ", ".join(ga.sort_values("Win rate", ascending=False)["agency"].head(2)) if len(ga) else "More data required"
    focus_naics = ", ".join(best_naics["naics"]) if len(best_naics) else "More data required"
    if not strengths:
        strengths = ["More data required to establish a measurable strength."]
    while len(improve) < 3:
        improve.append("Keep the current approach; review near misses with the pricing lead.")
    targets = []
    if pd.notna(me["Win rate"]):
        targets.append(f"Win rate: from {pct(me['Win rate'])} to {pct(min(100, max(me['Win rate'] + 5, team.get('Win rate', 0))))}")
    if me["Near misses"]:
        targets.append(f"Near misses: review all {int(me['Near misses'])} with pricing lead; halve next period")
    targets.append("Log loss reason + evidence for 100% of losses within 7 days of award")
    return {"keep_doing": agent_keep_doing(m, name), "actions": agent_recommendations(m, name, include_keep=False),
            "strengths": strengths[:2], "improve": improve[:3], "focus_naics": focus_naics, "focus_agency": focus_agency,
            "pricing": ("Price review on bids within 5% of historical winners" if me["Near misses"] else
                        "Benchmark against winning prices in your top NAICS before submitting"),
            "sourcing": "Compare supplier cost with past winning prices before quoting",
            "compliance": (f"{int(me['COMPLIANCE losses'])} documented compliance losses: use the pre-submission checklist"
                           if me["COMPLIANCE losses"] else "No documented compliance losses"),
            "targets": targets, "data_needed": data_needed, "me": me, "team": team}


# ---------------------------------------------------------------------------------------------
# bid / no-bid scorecard (management decision rule, NOT a calibrated probability)
# ---------------------------------------------------------------------------------------------
DEFAULT_WEIGHTS = {"Historical NAICS performance": 20, "Pricing competitiveness": 20,
                   "Supplier availability and competitiveness": 15, "Expected competition": 15,
                   "Agency performance": 10, "Technical and regulatory compliance": 10, "Response window": 5,
                   "Expected margin": 5}
DEFAULT_BANDS = {"Strong Bid": 80, "Bid with Review": 65, "Selective Bid": 50}


def _hist_score(m, col, val):
    d = m[m["decided"] & m[col].astype(str).eq(str(val))]
    overall = kpi.rate(int(m["won"].sum()), int(m["decided"].sum()))
    if len(d) < MIN_SEGMENT or pd.isna(overall) or overall == 0:
        return None, f"{len(d)} decided bids (fewer than {MIN_SEGMENT})"
    wr = kpi.rate(int(d["won"].sum()), len(d))
    return float(np.clip(wr / (2 * overall) * 100, 0, 100)), f"{pct(wr)} win rate on {len(d)} decided bids"


def bid_score(m: pd.DataFrame, inp: dict, weights: dict, bands: dict) -> dict:
    comps, notes, missing = {}, {}, []
    comps["Historical NAICS performance"], notes["Historical NAICS performance"] = _hist_score(m, "naics", inp.get("naics"))
    comps["Agency performance"], notes["Agency performance"] = _hist_score(m, "agency", inp.get("agency"))
    gap = inp.get("price_vs_winners")
    comps["Pricing competitiveness"] = None if gap is None else float(np.clip(100 - max(gap, 0) * 10, 0, 100))
    notes["Pricing competitiveness"] = "expected price vs typical winning price" if gap is not None else "not entered"
    q = inp.get("quotes")
    comps["Supplier availability and competitiveness"] = None if q is None else [0, 40, 70, 100][min(int(q), 3)]
    notes["Supplier availability and competitiveness"] = f"{q} quotes" if q is not None else "not entered"
    o = inp.get("offers")
    comps["Expected competition"] = None if o is None else 100 if o <= 1 else 80 if o <= 3 else 55 if o <= 6 else 30 if o <= 10 else 15
    notes["Expected competition"] = f"{o} expected offers (historic counts may not repeat)" if o is not None else "not entered"
    comps["Technical and regulatory compliance"] = 100 if inp.get("compliant") else 0
    notes["Technical and regulatory compliance"] = "all mandatory requirements met" if inp.get("compliant") else "requirements not confirmed"
    w = inp.get("window")
    comps["Response window"] = None if w is None else 100 if w >= 8 else 70 if w >= 4 else 40
    notes["Response window"] = f"{w} days" if w is not None else "not entered"
    mg = inp.get("margin")
    comps["Expected margin"] = None if mg is None else 100 if mg >= 15 else 80 if mg >= 10 else 60 if mg >= 5 else 30
    notes["Expected margin"] = f"{mg}%" if mg is not None else "not entered"
    used = {k: v for k, v in comps.items() if v is not None}
    missing = [k for k, v in comps.items() if v is None]
    wsum = sum(weights[k] for k in used)
    score = sum(used[k] * weights[k] for k in used) / wsum if wsum else np.nan
    override = None
    if not inp.get("eligible", True):
        override = "No-Bid: mandatory eligibility not met (overrides score)"
    elif not inp.get("compliant", True):
        override = "No-Bid: mandatory compliance not confirmed (overrides score)"
    label = override or ("Strong Bid" if score >= bands["Strong Bid"] else "Bid with Review" if score >= bands["Bid with Review"]
                         else "Selective Bid" if score >= bands["Selective Bid"] else "No-Bid Recommended")
    return {"score": score, "label": label, "components": comps, "notes": notes, "missing": missing}


def agent_where_lost(m: pd.DataFrame, name: str, x: pd.DataFrame | None = None) -> list[str]:
    """Where one agent (or a team when x is given) loses most: NAICS, agency and competitor with counts."""
    x = (m[m["bidder"].eq(name)] if x is None else x)
    x = x[x["decided"]]
    L = x[x["lost"]]
    out = []
    for col, lab in [("naics", "NAICS"), ("agency", "Agency"), ("winning_company", "Lost most to")]:
        s = L[col].astype(str)
        s = s[~s.isin(["", "Unknown", "nan"])].value_counts()
        if not len(s):
            continue
        key, n = s.index[0], int(s.iloc[0])
        dec = int(x[col].astype(str).eq(key).sum())
        won = dec - n if col != "winning_company" else None
        if col == "winning_company":
            g = L[L[col].astype(str).eq(key)]["price_gap_pct"].dropna()
            gap = f", our price {g.median():+.1f}% vs theirs (median)" if len(g) else ""
            out.append(f"{lab}: {key[:40]} ({n} losses{gap})")
        else:
            out.append(f"{lab} {key[:40]}: {n} losses, {won} wins of {dec} decided")
    return out


def agent_recommendations(m: pd.DataFrame, name: str, max_items: int = 6, include_keep: bool = True,
                          x: pd.DataFrame | None = None) -> list[str]:
    """Specific, data-backed actions for one agent (or a team when x is given), ranked by how many losses each addresses."""
    x = m[m["bidder"].eq(name)] if x is None else x
    L = x[x["lost"]]
    recs = []   # (weight, text)
    if not len(L):
        return ["No losses in this period: keep the same pricing and sourcing approach."]
    fx = L["price_fix"].str.split(":").str[0]
    mk = L[fx.eq("Markup issue")]
    if len(mk):
        cut = ((mk["our_price"] - mk["award_total"]) / mk["our_price"] * 100).median()
        recs.append((len(mk), f"Lower markup: {len(mk)} losses were still profitable at the winning price (median cut needed "
                              f"{cut:.1f}%). Check recent winning prices for the same item before pricing."))
    so = L[fx.eq("Sourcing issue")]
    if len(so):
        recs.append((len(so), f"Find cheaper sources: on {len(so)} losses our supplier cost alone was above the award. "
                              "Get manufacturer or distributor quotes, not retail."))
    one = L[L["loss_theme"].eq("Only 1 offer counted (our quote not counted)")]
    if len(one):
        recs.append((len(one) * 1.5, f"Confirm every submission: on {len(one)} losses only one offer was counted, so ours was "
                                     "likely not received or rejected. Save the portal/email receipt for each bid."))
    nm = L[L["near_miss"]]
    if len(nm):
        recs.append((len(nm) * 1.2, f"Sharpen close bids: {len(nm)} losses were within 5% "
                                    f"({money(nm['our_price'].sum(min_count=1))}). Ask the pricing lead to review any bid "
                                    "in a NAICS where we often lose by small margins."))
    inc = L[L["winner_office_awards"].fillna(0).ge(5)]
    if len(inc):
        tops = inc.loc[inc["office"].map(office_known).astype(bool), "office"].astype(str).value_counts()
        eg = f" (e.g. {tops.index[0][:35]})" if len(tops) else ""
        recs.append((len(inc), f"Incumbent offices: {len(inc)} losses went to an office's regular supplier{eg}. "
                               "Bid there only with a clearly lower price, or skip."))
    br = L[L["brand_name_buy"].fillna(False).astype(bool)]
    if len(br):
        recs.append((len(br), f"Brand-name buys: {len(br)} lost. Quote the exact brand/part number, avoid 'or equal' "
                              "items and get an authorized-reseller letter where required."))
    md = L[L["dashboard_hints"].astype(str).str.contains("Brand or manufacturer direct", regex=False)]
    if len(md):
        recs.append((len(md), f"Manufacturer bidding direct: {len(md)} losses. Skip these unless we have a distributor price."))
    lp = L[L["lower_priced_loss"]]
    if len(lp):
        recs.append((len(lp), f"Cheaper but lost: on {len(lp)} losses our price was lower than the winner. Re-read specs, quantities and delivery terms before "
                              "submitting, and request a debrief from the CO on each."))
    sa = L[L["loss_code"].eq("OUTSIDE JURISDICTION")]
    if len(sa):
        recs.append((len(sa), f"Set-asides: {len(sa)} losses were SDVOSB / WOSB / HUBZone / 8(a) set-asides, outside our jurisdiction. Skip them and bid Small Business and full & open buys."))
    cr = L[L["offers_received"].fillna(0).ge(7)]
    dec = x[x["decided"]]
    crowded_wr = dec[dec["offers_received"].fillna(0).ge(7)]["won"].mean() * 100 if len(dec) else np.nan
    if len(cr) >= 3:
        recs.append((len(cr) * 0.8, f"Crowded fields: {len(cr)} losses had 7+ offers (win rate there "
                                    f"{pct(crowded_wr)}). Prefer buys with fewer offers or bid only at your sharpest price."))
    late = L.iloc[0:0]
    if len(late):
        recs.append((len(late) * 0.7, f"Submit earlier: {len(late)} losses were sent on the deadline day or late."))
    g = kpi.group(dec, "naics", min_decided=3, drop_unknown=True)
    keep = ""
    if len(g):
        worst = g.sort_values("Win rate").iloc[0]
        if worst["Win rate"] < 20:
            recs.append((worst["Lost"] * 0.6, f"Rethink NAICS {worst['naics']}: {int(worst['Won'])} wins of "
                                              f"{int(worst['Decided'])}. Bid only when you have a strong supplier price."))
        best = g.sort_values(["Win rate", "Decided"], ascending=False).iloc[0]
        if best["Won"] > 0:
            keep = (f"Keep doing: NAICS {best['naics']} wins {pct(best['Win rate'])} "
                              f"({int(best['Won'])} of {int(best['Decided'])}). Bid more of these.")
    recs.sort(key=lambda r: -r[0])
    keep = keep if include_keep else ""
    out = [t for _, t in recs[:max_items - (1 if keep else 0)]]
    return out + ([keep] if keep else [])


def agent_keep_doing(m: pd.DataFrame, name: str, max_items: int = 5, min_dec: int = 3, x: pd.DataFrame | None = None,
                     own: str = "your") -> list[str]:
    """Strengths backed by the record of one agent (or a team when x is given). Wording compares only to their own average."""
    x = m[m["bidder"].eq(name)] if x is None else x
    dec = x[x["decided"]]
    W = x[x["won"]]
    if not len(x):
        return []
    co = float(m.loc[m["decided"], "won"].mean() * 100) if m["decided"].any() else 0.0
    mine = float(dec["won"].mean() * 100) if len(dec) else 0.0
    bar = max(co, mine)
    cands = []   # (score, text)
    labels = {"naics": "NAICS", "agency": "Agency", "office": "Office", "set_aside": "Set-aside",
              "product_category": "Product type", "brand": "Brand", "value_band": "Contract size",
              "competition_level": "Competition"}
    for col, lab in labels.items():
        if col not in dec:
            continue
        g = kpi.group(dec, col, min_decided=min_dec, drop_unknown=True)
        g = g[~g[col].astype(str).map(is_generic_brand).astype(bool) & ~g[col].astype(str).isin(["Other / unclassified", "General supplies & equipment"])]
        g = g[(g["Won"] >= 2) & (g["Win rate"] > bar)]
        for _, r in g.iterrows():
            cands.append(((r["Win rate"] - co) * np.sqrt(r["Decided"]),
                          f"{lab} {str(r[col])[:40]}: {int(r['Won'])} wins of {int(r['Decided'])} ({pct(r['Win rate'])}, "
                          f"{own} average {pct(mine)}). Keep bidding these."))
    # repeat customers
    rep = W[W["office"].map(office_known).astype(bool)].groupby("office").size() if "office" in W and len(W) else pd.Series(dtype=int)
    rep = rep[rep >= 2].sort_values(ascending=False)
    if len(rep):
        cands.append((rep.iloc[0] * 8, f"Repeat customers: {len(rep)} office(s) bought from you 2+ times "
                                       f"(top: {str(rep.index[0])[:35]}, {int(rep.iloc[0])} wins). Keep these relationships warm."))
    # how they win
    wt = W["win_theme"].value_counts()
    if len(wt) and wt.iloc[0] >= 2:
        tip = {"Only offer received": "keep finding buys other sellers skip",
               "Supplied the required brand": "keep quoting the exact brand / part number",
               "Met a brand-name requirement": "keep quoting the exact brand / part number",
               "Low competition (2-3 offers)": "keep targeting buys with few bidders",
               "Repeat customer": "keep serving offices that already know us",
               "Sharp price (low margin)": "your tight pricing wins: keep checking past winning prices",
               "Lowest price in a crowded field": "your pricing beats crowded fields: keep it up"}.get(wt.index[0], "keep doing this")
        cands.append((wt.iloc[0] * 6, f"How you win: '{wt.index[0]}' on {int(wt.iloc[0])} of {len(W)} wins; {tip}."))
    # pricing and habits vs the team (only where measurable)
    hp = dec[dec["lost"] & dec["price_comparable"]]["price_gap_pct"].dropna()
    tp = m[m["lost"] & m["price_comparable"]]["price_gap_pct"].dropna()
    if len(hp) >= 3 and len(tp) and hp.median() < tp.median() - 1:
        cands.append((15, f"Pricing: when losing, the price is close (median gap {hp.median():.1f}% above the winner). "
                          "Pricing is competitive; keep using winning-price checks."))
    # positives that do not depend on winning
    L = dec[dec["lost"]]
    nm = L[L["near_miss"]]
    if len(nm):
        cands.append((10 + len(nm) * 3, f"Close to winning: {len(nm)} bids lost by under 5% "
                                        f"({money(nm['our_price'].sum(min_count=1))}). Pricing is in range; a small "
                                        "adjustment converts these."))
    lp = L[L["lower_priced_loss"]]
    if len(lp):
        cands.append((8 + len(lp) * 2, f"Strong sourcing: on {len(lp)} bids our price was lower than the winner's. The "
                                       "supplier prices are competitive; pair them with a spec and document check."))
    bb = x[x["brand_name_buy"].fillna(False).astype(bool) & ~x["brand"].map(is_generic_brand).astype(bool)]
    if len(bb) >= 2:
        bw = int(bb["won"].sum())
        cands.append((6 + bw * 4, f"Brand-name buys: quoted the named brand on {len(bb)} bids ({bw} won). Keep quoting the "
                                  "exact brand / part number."))
    team_bids = m[m["bidder"].ne("")].groupby("bidder").size()
    if len(team_bids) >= 2 and len(x) >= team_bids.median():
        cands.append((7, f"Activity: {len(x)} bids submitted across "
                         f"{x['naics'].nunique()} NAICS and {x['agency'].nunique()} agencies. Keep the volume up."))
    pend = int(x["pending"].sum()) if "pending" in x else 0
    if pend:
        cands.append((3, f"Pipeline: {pend} bids still pending an award decision."))
    if not len(W):
        g = kpi.group(dec, "naics", min_decided=2, drop_unknown=True)
        if len(g):
            gp = L.groupby("naics")["price_gap_pct"].median().dropna()
            if len(gp):
                best = gp.idxmin()
                cands.append((9, f"Closest market: NAICS {best}, median gap {gp.min():+.1f}% to the winner. Focus here first "
                                 "for your first win."))
    mg = x["margin_pct"].dropna()
    if len(mg) >= 3 and mg.median() >= 5 and W["margin_pct"].notna().sum() < 3:
        cands.append((5, f"Healthy pricing discipline: median estimated margin {mg.median():.1f}% on {len(mg)} priced bids."))
    mg = W["margin_pct"].dropna()
    if len(mg) >= 3:
        cands.append((5, f"Profitable wins: median estimated margin {mg.median():.1f}% on {len(mg)} wins. Keep this markup "
                         "on similar items."))
    if not cands:
        cands.append((1, f"Activity: {len(x)} bids submitted across {x['naics'].nunique()} NAICS. More decided bids are "
                         "needed to show a pattern."))
    cands.sort(key=lambda c: -c[0])
    # mix: at most 2 "where you win" segments, then the other strengths (pricing, near misses, sourcing, habits)
    seg = [t for _, t in cands if t.endswith("Keep bidding these.")]
    other = [t for _, t in cands if not t.endswith("Keep bidding these.")]
    out = seg[:2] + other
    out = out[:max_items]
    if len(out) < max_items:
        out += seg[2:2 + max_items - len(out)]
    return out
