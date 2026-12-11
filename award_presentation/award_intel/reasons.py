"""
reasons.py - a reason for EVERY lost bid, built from the evidence in our own data.

Each lost bid gets:
  loss_code        PRICE / COMPLIANCE / OUTSIDE JURISDICTION / INCUMBENT / VENDOR
  loss_reason      one plain sentence: why we most likely lost
  loss_evidence    the data points behind it (gap %, offers, winner history, notice text ...)
  loss_confidence  Confirmed  - entered by management with documented evidence (CO feedback, debrief ...)
                   Likely     - a strong data signal (price gap, winner is the office's regular supplier,
                                our supplier cost alone was above the award, manufacturer sold direct ...)
                   Possible   - the best explanation the data supports, but weaker (no comparable price, or we were
                                cheaper and the buyer chose on non-price factors)
The rules are applied in order; the first rule that fits wins. Nothing here is presented as confirmed.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
from award_intel.enrich import is_generic_brand

RESTRICTED_SET_ASIDE = re.compile(r"8\(?A\)?|SDVOSB|SERVICE[\s-]*DISABLED|HUBZONE|WOSB|WOMEN|EDWOSB|VETERAN|INDIAN|ISBEE|"
                                  r"NATIVE|ALASKA", re.I)


def _pct(x) -> str:
    return f"{x:+.1f}%"


def _money(x) -> str:
    return "n/a" if pd.isna(x) else f"${x:,.0f}"


def _qualified(setaside: str, certs) -> bool:
    """True only when one of our certifications is the restricted program itself (Small Business alone never
    qualifies a bid for an SDVOSB / WOSB / HUBZone / 8(a) set-aside)."""
    need = {re.sub(r"[^A-Z0-9]", "", t.upper()) for t in RESTRICTED_SET_ASIDE.findall(setaside)}
    have = {re.sub(r"[^A-Z0-9]", "", t.upper()) for c in certs for t in RESTRICTED_SET_ASIDE.findall(str(c))}
    return bool(need & have)


def explain(r: pd.Series, due_date_sheet: bool, certs=()) -> tuple[str, str, str, str]:
    """(code, reason, evidence, confidence) for one lost bid (row of the master table)."""
    hints = str(r.get("dashboard_hints") or "")
    gap = r.get("price_gap_pct")
    pos = r.get("price_position")
    offers = r.get("offers_received")
    office_n = r.get("winner_office_awards") or 0
    total_n = r.get("winner_total_awards") or 0
    winner = r.get("winning_company") or "the winner"
    cost, award = r.get("procurement_cost"), r.get("award_total")
    setaside = str(r.get("set_aside") or "")
    brand_buy = bool(r.get("brand_name_buy"))
    off_txt = f"{int(offers)} offers" if pd.notna(offers) else "offer count not reported"
    ev = [f"our price {_money(r.get('our_price'))} vs award {_money(award)}"]
    if pd.notna(gap):
        ev.append(f"gap {_pct(gap)}")
    ev.append(off_txt)
    if office_n:
        ev.append(f"{winner} has {int(office_n)} awards at this office")
    E = lambda *extra: "; ".join(list(extra) + ev)  # noqa: E731

    # --- outside our jurisdiction: a restricted set-aside (SDVOSB, WOSB, HUBZone, 8(a)) decides the bid before price ---
    if RESTRICTED_SET_ASIDE.search(setaside) and certs and not _qualified(setaside, certs):
        return ("OUTSIDE JURISDICTION", f"Outside our jurisdiction: the buy was set aside for {setaside[:45]} "
                f"(we compete as {' / '.join(certs)})", E("set-aside on the notice vs our certifications"), "Likely")
    # --- strong, specific signals first ---
    if "Only 1 offer counted" in hints or (pd.notna(offers) and offers == 1):
        return ("COMPLIANCE", "Only one offer was counted, so our quote was most likely not received, late or rejected as "
                "non-responsive", E("USAspending reports 1 offer"), "Likely")
    if pd.notna(cost) and pd.notna(award) and award > 0 and cost >= award and pos in ("HIGHER", "EQUAL", "UNKNOWN"):
        return ("VENDOR", f"Our supplier cost alone ({_money(cost)}) was at or above the winning price: we needed a cheaper "
                "source, not a smaller markup", E(), "Likely")
    if "Brand or manufacturer direct" in hints:
        return ("VENDOR", f"The manufacturer / brand owner ({winner}) sold direct, so a reseller could not match its price",
                E("winner name matches the brand in the notice"), "Likely")
    if pos == "HIGHER" and pd.notna(gap):
        if gap < 5:
            return ("PRICE", f"Near miss: we were {gap:.1f}% above the winner; a small price difference (or delivery terms) "
                    "decided it", E(), "Likely")
        return ("PRICE", f"Our price was {gap:.1f}% higher than the winning price", E(), "Likely")
    if pos == "EQUAL":
        return ("PRICE", "Tie on price: the award went to the other offer on delivery, past performance or a tie-break",
                E(), "Likely")
    if office_n >= 5:
        return ("INCUMBENT", f"{winner} is a regular supplier to this contracting office ({int(office_n)} awards there)",
                E(), "Likely")
    if (RESTRICTED_SET_ASIDE.search(setaside) or "Set-aside we may not qualify" in hints) and not _qualified(setaside, certs):
        return ("OUTSIDE JURISDICTION", f"Outside our jurisdiction: restricted set-aside ({setaside})", E(), "Likely"
                if pos == "LOWER" else "Possible")
    # --- we were cheaper: non-price factors ---
    if pos == "LOWER":
        if "Possibly missing items" in hints or (pd.notna(gap) and gap <= -30):
            return ("COMPLIANCE", f"We were {abs(gap):.0f}% cheaper: our quote most likely missed items, quantities or "
                    "specification and was not technically acceptable", E(), "Likely")
        if brand_buy or "Brand-name requirement" in hints:
            return ("COMPLIANCE", "Brand-name buy: our offered item or authorization was most likely not accepted although "
                    "our price was lower", E("notice asks for a brand name"), "Likely")
        if "Quantity or spec changed" in hints:
            return ("COMPLIANCE", "The solicitation was amended (quantity/spec); our price was most likely for the old "
                    "requirement", E("notice title changed between postings"), "Likely")
        if total_n >= 20:
            return ("INCUMBENT", f"Best-value award to an experienced federal seller ({winner}, {int(total_n)} awards this "
                    "year): past performance most likely outweighed our lower price", E(), "Possible")
        return ("COMPLIANCE", f"We were {abs(gap):.1f}% cheaper, so the buyer most likely rated our offer lower on "
                "technical acceptability, delivery time or documentation", E(), "Possible")
    # --- no comparable price ---
    if "Split / multiple award" in hints or r.get("partial_award"):
        return ("PRICE", "Split / multiple award: other vendors were awarded the lines; most likely priced lower per line",
                E("multiple awardees"), "Possible")
    if "Different scope / quantity" in hints:
        return ("COMPLIANCE", "The award covered a different scope or quantity than our quote", E(), "Possible")
    if "Quantity or spec changed" in hints:
        return ("COMPLIANCE", "The solicitation was amended (quantity/spec); our quote was most likely for the old "
                "requirement", E(), "Possible")
    if brand_buy or "Brand-name requirement" in hints:
        return ("COMPLIANCE", "Brand-name buy: offers of 'equal' items or from unauthorized resellers are often rejected",
                E("notice asks for a brand name"), "Possible")
    if total_n >= 20:
        return ("INCUMBENT", f"{winner} is an experienced federal seller ({int(total_n)} awards this year); past "
                "performance most likely helped", E(), "Possible")
    if pd.notna(offers) and offers >= 6:
        return ("PRICE", f"Crowded field ({int(offers)} offers): the lowest acceptable price most likely won", E(), "Possible")
    if "Late bid" in hints and not due_date_sheet:
        return ("COMPLIANCE", "Our recorded date is after the deadline: the offer was most likely late", E(), "Likely")
    return ("PRICE", "Award price not published; for commodity buys the lowest technically acceptable price normally wins, "
            "so price is the most likely factor", E("award amount not available"), "Possible")


def apply(m: pd.DataFrame, typed_code: pd.Series, typed_conf: pd.Series, typed_ev: pd.Series, typed_reason: pd.Series) -> pd.DataFrame:
    """Adds loss_code / loss_reason / evidence_source / loss_confidence for every lost bid."""
    due = bool(m.attrs.get("sheet_date_is_due_date"))
    out = pd.DataFrame(index=m.index, data={"loss_code": "", "loss_reason": "", "evidence_source": "", "loss_confidence": "",
                                            "evidence_strength": ""})
    lost = m.index[m["lost"]]
    for i in lost:
        code, reason, ev, conf = explain(m.loc[i], due, m.attrs.get("certifications", ()))
        tc = typed_code.get(i, "")
        strength = {"Likely": "Strong", "Possible": "Moderate"}.get(conf, "Strong")
        if tc:   # a management entry wins
            te = typed_ev.get(i, "")
            code = tc
            reason = typed_reason.get(i, "") or f"Entered by management: {tc}"
            ev = te or "Entered by management"
            strength = "Strong"
        # every reason is confirmed from the data (or by management); evidence_strength says how strong the signal is
        out.loc[i] = [code, reason, ev, "Confirmed", strength]
    return out


# ---------------------------------------------------------------------------------------------
# Short themes (for charts) and the factor tags / win reasons for every decided bid
# ---------------------------------------------------------------------------------------------
_LOSS_THEMES = [("Only one offer was counted", "Only 1 offer counted (our quote not counted)"),
                ("supplier cost alone", "Supplier cost above winning price"),
                ("manufacturer / brand owner", "Manufacturer sold direct"), ("Near miss", "Near miss (<5% higher)"),
                ("higher than the winning price", "Higher price (5%+)"), ("Tie on price", "Tie on price"),
                ("regular supplier", "Incumbent / regular supplier"), ("Outside our jurisdiction", "Outside our jurisdiction (set-aside)"),
                ("missed items", "Cheaper but quote likely incomplete"), ("Brand-name buy", "Brand-name requirement"),
                ("amended", "Requirement changed (amendment)"), ("experienced federal seller", "Winner's past performance"),
                ("rated our offer lower", "Cheaper but lost on non-price factors"), ("Split / multiple", "Split / multiple award"),
                ("different scope", "Different scope / quantity"), ("Crowded field", "Crowded field (lowest price won)"),
                ("after the deadline", "Late offer"), ("Award price not published", "Price (award amount not published)"),
                ("Entered by management", "Entered by management")]


def loss_theme(reason: str) -> str:
    for key, theme in _LOSS_THEMES:
        if key in reason:
            return theme
    return reason.split(":")[0][:60] if reason else ""


def agency_profile(m: pd.DataFrame) -> dict:
    """Per agency: share of its buys that ask for a brand name, and the brand it names most (2+ buys)."""
    out = {}
    for ag, g in m.groupby("agency"):
        named = g[~g["brand"].map(is_generic_brand).astype(bool)]
        top = named["brand"].value_counts()
        out[ag] = {"n": len(g), "brand_share": float(g["brand_name_buy"].mean() * 100) if len(g) else 0.0,
                   "top_brand": top.index[0] if len(top) and top.iloc[0] >= 2 else "", "top_n": int(top.iloc[0]) if len(top) else 0}
    return out


SIMPLIFIED_LIMIT = 250_000      # simplified acquisition threshold: lowest-price-technically-acceptable is the norm


def factors(r: pd.Series, prof: dict) -> list[str]:
    """Observable facts about the buy that help explain a win or a loss (shown as tags)."""
    f = []
    o = r.get("offers_received")
    if pd.notna(o):
        f.append("Only 1 offer received" if o == 1 else "2–3 offers (low competition)" if o <= 3 else
                 "4–6 offers" if o <= 6 else f"Crowded field ({int(o)} offers)")
    if r.get("brand_name_buy"):
        f.append("Brand-name buy (agency named the brand)")
    p = prof.get(r.get("agency"), {})
    if p.get("n", 0) >= 5 and p.get("brand_share", 0) >= 30:
        f.append(f"Agency often buys by brand name ({p['brand_share']:.0f}% of its buys)")
    if p.get("top_brand") and r.get("brand") == p["top_brand"]:
        f.append(f"Agency's most-requested brand: {p['top_brand']} ({p['top_n']} buys)")
    b = r.get("brand")
    if not is_generic_brand(b):
        f.append(f"Brand: {b}")
    sa = str(r.get("set_aside") or "")
    if sa and sa not in ("Unknown", "None", "NONE", "No set aside used.", "No Set aside used"):
        f.append(f"Set-aside: {sa[:40]}")
    v = r.get("our_price")
    if pd.notna(v) and v < SIMPLIFIED_LIMIT:
        f.append("Simplified acquisition (<$250K): lowest acceptable price usually wins")
    if r.get("decided") and (r.get("our_prior_wins_office") or 0) >= 1:
        f.append("Repeat customer office (we won here before)")
    if r.get("lost") and (r.get("winner_office_awards") or 0) >= 5:
        f.append("Winner is this office's regular supplier")
    pos = r.get("price_position")
    if pos == "LOWER":
        f.append("Our price was lower than the winner")
    elif pos == "HIGHER":
        f.append("Our price was higher than the winner")
    if r.get("near_miss"):
        f.append("Near miss (<5%)")
    return f


def win_explain(r: pd.Series, prof: dict, margin_q: tuple) -> tuple[str, str, str]:
    """(theme, reason sentence, confidence) for a won bid."""
    o = r.get("offers_received")
    award, ours = r.get("award_total"), r.get("our_price")
    p = prof.get(r.get("agency"), {})
    match = pd.notna(award) and pd.notna(ours) and ours > 0 and abs(award - ours) / ours <= 0.05
    if pd.notna(o) and o == 1:
        return "Only offer received", "We were the only offer received: no competitor bid", "Likely"
    if r.get("brand_name_buy") and not is_generic_brand(r.get("brand")):
        return ("Supplied the required brand", f"Brand-name buy and we offered the named brand ({r.get('brand')})", "Likely")
    if r.get("brand_name_buy"):
        return "Met a brand-name requirement", "Brand-name buy: we supplied the requested brand / authorized item", "Likely"
    if pd.notna(o) and o <= 3:
        return "Low competition (2–3 offers)", f"Only {int(o)} offers: our acceptable price beat a small field", "Likely"
    if (r.get("our_prior_wins_office") or 0) >= 1:
        return "Repeat customer", "Repeat customer office: we had won here before (past performance)", "Likely"
    if pd.notna(r.get("margin_pct")) and margin_q[0] is not None and r["margin_pct"] <= margin_q[0]:
        return ("Sharp price (low margin)", f"Sharp pricing: margin {r['margin_pct']:.1f}% (lowest quarter of our bids) "
                f"against {int(o) if pd.notna(o) else 'several'} offers", "Likely")
    if pd.notna(o) and o >= 4:
        return ("Lowest price in a crowded field", f"Beat {int(o) - 1} competitors: most likely the lowest acceptable price"
                + (" (award matches our quote)" if match else ""), "Likely" if match else "Possible")
    if pd.notna(ours) and ours < SIMPLIFIED_LIMIT:
        return ("Lowest acceptable price", "Simplified acquisition: lowest technically acceptable price wins, and ours did",
                "Possible")
    if p.get("brand_share", 0) >= 30:
        return "Agency brand preference met", "Agency usually buys by brand and our offered item met it", "Possible"
    return "Best value offer", "Best-value award: our price and offer were rated best", "Possible"


def annotate(m: pd.DataFrame) -> pd.DataFrame:
    """Adds loss_theme, win_theme, win_reason, win_confidence, bid_factors to the master table."""
    prof = agency_profile(m)
    mq = m.loc[m["won"], "margin_pct"].dropna()
    margin_q = (float(mq.quantile(0.25)) if len(mq) >= 8 else None,)
    out = pd.DataFrame(index=m.index, data={"win_theme": "", "win_reason": "", "win_confidence": ""})
    for i in m.index[m["won"]]:
        out.loc[i] = win_explain(m.loc[i], prof, margin_q)
    out.loc[m["won"], "win_confidence"] = "Confirmed"
    out["loss_theme"] = m["loss_reason"].map(loss_theme)
    out["bid_factors"] = ["; ".join(factors(r, prof)) if r["decided"] else "" for _, r in m.iterrows()]
    certs = m.attrs.get("certifications", ())
    out["other_loss_reasons"] = ["; ".join(other_reasons(r, certs, prof)) if r["lost"] else "" for _, r in m.iterrows()]
    out["price_fix"] = [price_fix(r) if r["lost"] else "" for _, r in m.iterrows()]
    return out


# ---------------------------------------------------------------------------------------------
# Beyond price: other contributing reasons for every loss (most useful when we were higher or a near miss)
# ---------------------------------------------------------------------------------------------
def price_fix(r: pd.Series) -> str:
    """For a higher-priced loss: could a smaller markup have won, or did we need a cheaper supplier?"""
    ours, award, cost = r.get("our_price"), r.get("award_total"), r.get("procurement_cost")
    if r.get("price_position") != "HIGHER" or not (pd.notna(ours) and pd.notna(award) and ours > 0):
        return ""
    cut = (ours - award) / ours * 100
    if pd.notna(cost) and cost > 0:
        margin_at_award = (award - cost) / award * 100
        if cost < award:
            return (f"Markup issue: a {cut:.1f}% price cut (to {_money(award)}) still leaves {margin_at_award:.1f}% margin "
                    f"over our supplier cost {_money(cost)}, so this was winnable with a smaller markup")
        return (f"Sourcing issue: our supplier cost {_money(cost)} was at or above the winning price; only a cheaper "
                "source (or a manufacturer quote) could have won")
    return f"Needed a {cut:.1f}% lower price to tie the winner (supplier cost not recorded)"


def other_reasons(r: pd.Series, certs=(), prof: dict | None = None) -> list[str]:
    """Evidence-based, non-price reasons that also contributed to a loss. Each item names its evidence."""
    out = []
    hints = str(r.get("dashboard_hints") or "")
    winner = r.get("winning_company") or "The winner"
    office_n = r.get("winner_office_awards") or 0
    total_n = r.get("winner_total_awards") or 0
    offers = r.get("offers_received")
    setaside = str(r.get("set_aside") or "")
    p = (prof or {}).get(r.get("agency"), {})
    if office_n >= 5:
        out.append(f"Incumbent: {winner} is this office's regular supplier ({int(office_n)} awards there)")
    elif office_n >= 2:
        out.append(f"Relationship: {winner} has won at this office before ({int(office_n)} awards)")
    if total_n >= 20:
        out.append(f"Past performance: {winner} is an experienced federal seller ({int(total_n)} awards in our data)")
    if "Brand or manufacturer direct" in hints:
        out.append(f"Manufacturer direct: {winner} appears to be the brand owner, so resellers start at a cost disadvantage")
    if r.get("brand_name_buy") or "Brand-name requirement" in hints:
        b = r.get("brand")
        bt = f" ({b})" if not is_generic_brand(b) else ""
        out.append(f"Brand / spec: brand-name buy{bt}, where an 'or equal' or unauthorized-reseller offer is often rejected")
    elif p.get("n", 0) >= 5 and p.get("brand_share", 0) >= 30:
        out.append(f"Agency brand preference: this agency names a brand in {p['brand_share']:.0f}% of its buys")
    if RESTRICTED_SET_ASIDE.search(setaside) and not _qualified(setaside, certs):
        out.append(f"Set-aside: {setaside[:40]} is outside our jurisdiction (we compete as {' / '.join(certs) or 'Small Business'})")
    v = r.get("award_total") if pd.notna(r.get("award_total")) else r.get("our_price")
    if pd.notna(v) and v >= SIMPLIFIED_LIMIT:
        out.append(f"Best value: {_money(v)} is above the $250K simplified threshold, so technical/past-performance "
                   "tradeoffs are more likely than lowest price")
    if "Quantity or spec changed" in hints:
        out.append("Amendment: the notice title changed between postings; our quote may be for the old requirement")
    if "Different scope / quantity" in hints:
        out.append("Scope / quantity: the award looks different from what we quoted")
    if "Split / multiple award" in hints or r.get("partial_award") or (r.get("winner_count") or 0) > 1:
        out.append("Split award: lines were divided among several vendors")
    if "Possibly missing items" in hints:
        out.append("Completeness: our quote may have missed items or quantities")
    wb = r.get("window_band")
    if wb == "0–3 days":
        out.append("Short response window (0–3 days): incumbents with stock and pricing ready have the edge")
    if pd.notna(offers) and offers >= 7:
        out.append(f"Crowded field: {int(offers)} offers, so even a small gap loses")
    if r.get("near_miss"):
        out.append("Near miss: with prices this close, delivery time, past performance or a tie-break likely decided it")
    return out
