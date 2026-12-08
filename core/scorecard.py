"""
scorecard.py - one-page scorecard per bidder (Step 3). Shared 1:1, not in front of the team.

Each number is shown next to the team figure:
  * rates (win rate, near-miss share, crowded share ...) -> team-wide rate over all bids
  * counts ($ won, bids, wins ...)                       -> average per bidder, over bidders with 20+ decided bids
"""
from __future__ import annotations

import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from core import deck as D
from core import master as M


def stats(x: pd.DataFrame) -> dict:
    lost = x[x["lost"]]
    gaps = lost["price_gap_pct"].dropna()
    off = x[x["decided"] & x["offers_received"].notna()]
    won, nl = int(x["won"].sum()), int(x["lost"].sum())
    return {
        "bids": len(x), "won": won, "lost": nl, "decided": won + nl, "win_rate": M.rate(won, won + nl),
        "won_value": float(np.nansum(x["won_value"])), "near_misses": int(x["near_miss"].sum()),
        "avg_gap": gaps[gaps >= 0].mean() if len(gaps) else np.nan,
        "compliance": int(lost["loss_code"].eq("COMPLIANCE").sum()),
        "crowded_pct": off["crowded"].mean() * 100 if len(off) else np.nan, "offers_known": len(off),
        "quotes": x["vendor_quotes"].mean(), "quotes_known": int(x["vendor_quotes"].notna().sum()),
        "days_before": x["days_before_deadline"].median(), "late": int(x["late"].sum()),
        "last_day": int(x["last_day"].sum()),
        "margin": x["margin_pct"].median(), "dates_ok": bool(x["date_trusted"].any()) if len(x) else False,
    }


def team(m: pd.DataFrame) -> dict:
    t = stats(m)
    lb = M.leaderboard(m)
    comp = lb[lb["Compared"]]
    base = comp if len(comp) else lb[lb["Decided"] > 0]
    t["avg_bids"] = base["Bids"].mean() if len(base) else np.nan
    t["avg_won"] = base["Won"].mean() if len(base) else np.nan
    t["avg_lost"] = base["Lost"].mean() if len(base) else np.nan
    t["avg_won_value"] = base["Won_value"].mean() if len(base) else np.nan
    t["avg_near"] = base["Near_misses"].mean() if len(base) else np.nan
    t["n_bidders"] = len(base)
    t["lost_margin"] = m.loc[m["lost"], "margin_pct"].median()
    return t


def feedback(x: pd.DataFrame, me: dict, tm: dict) -> tuple[list[str], str]:
    """3 things to improve and 1 strength, each with its number."""
    imp: list[tuple[float, str]] = []
    if pd.notna(me["win_rate"]) and pd.notna(tm["win_rate"]) and me["win_rate"] < tm["win_rate"]:
        imp.append((tm["win_rate"] - me["win_rate"],
                    f"Raise your win rate: {D.pct(me['win_rate'])} vs team {D.pct(tm['win_rate'])}."))
    if me["near_misses"]:
        v = x.loc[x["near_miss"], "gross_sales"].sum()
        imp.append((me["near_misses"] * 6, f"Close the gap on price: {D.plural(me['near_misses'], 'bid')} ({D.money(v)}) lost by "
                                           f"under 5%. Check the last award price before you submit."))
    if pd.notna(me["avg_gap"]) and pd.notna(tm["avg_gap"]) and me["avg_gap"] > tm["avg_gap"]:
        imp.append((me["avg_gap"] - tm["avg_gap"], f"Your losing bids were {me['avg_gap']:.0f}% above the winner on "
                                                   f"average vs {tm['avg_gap']:.0f}% for the team."))
    if me["compliance"]:
        imp.append((me["compliance"] * 10, f"{D.plural(me['compliance'], 'compliance loss')} (late, missing items, wrong spec). "
                                           f"Use the submission checklist on every bid."))
    if me["late"]:
        imp.append((me["late"] * 8, f"{D.plural(me['late'], 'bid')} submitted after the deadline date."))
    elif me["bids"] and me["last_day"] / me["bids"] > 0.5:
        imp.append((me["last_day"] / me["bids"] * 20,
                    f"{me['last_day']} of {me['bids']} bids ({me['last_day'] / me['bids'] * 100:.0f}%) went in on the "
                    f"deadline day. Aim for 2+ days early."))
    if pd.notna(me["crowded_pct"]) and pd.notna(tm["crowded_pct"]) and me["crowded_pct"] > tm["crowded_pct"]:
        imp.append((me["crowded_pct"] - tm["crowded_pct"],
                    f"{D.pct(me['crowded_pct'])} of your bids were in crowded lanes (7+ offers) vs team "
                    f"{D.pct(tm['crowded_pct'])}. Pick less crowded buys."))
    if pd.notna(me["quotes"]) and pd.notna(tm["quotes"]) and me["quotes"] < tm["quotes"]:
        imp.append(((tm["quotes"] - me["quotes"]) * 10,
                    f"{me['quotes']:.1f} vendor quotes per bid vs team {tm['quotes']:.1f}. Get at least 3."))
    if me["quotes_known"] == 0 and me["bids"]:
        imp.append((1, f"Vendor quotes are recorded on 0 of your {me['bids']} bids. Log them at submission."))
    imp.sort(key=lambda t: -t[0])
    # always-available items (smaller weight), so every bidder gets 3
    lost = x[x["lost"]]
    if len(lost):
        c = lost["loss_code"].value_counts()
        imp.append((0.5, f"Your top loss reason is {c.index[0]}: {c.iat[0]} of {len(lost)} losses. "
                         f"Talk through 2 of them in the 1:1."))
        auto = int(lost["loss_code_source"].ne("Bidder").sum())
        if auto:
            imp.append((0.4, f"Confirm the loss reason on {D.plural(auto, 'lost bid')} (now an automatic guess)."))
    ml, tl = lost["margin_pct"].median(), tm.get("lost_margin", np.nan)
    if pd.notna(ml) and pd.notna(tl) and ml > tl:
        imp.append((0.3, f"Median margin on your losses {ml:.1f}% vs team {tl:.1f}%."))
    if me["bids"] and me["decided"] < M.MIN_DECIDED:
        imp.append((0.2, f"Only {me['decided']} of your {me['bids']} bids have a result; follow up on award notices."))
    out = list(dict.fromkeys(t for _, t in sorted(imp, key=lambda t: -t[0])))[:3]

    strengths: list[tuple[float, str]] = []
    if pd.notna(me["win_rate"]) and pd.notna(tm["win_rate"]) and me["win_rate"] >= tm["win_rate"] and me["won"]:
        strengths.append((me["win_rate"] - tm["win_rate"] + 5,
                          f"Win rate {D.pct(me['win_rate'])} vs team {D.pct(tm['win_rate'])}."))
    if pd.notna(tm.get("avg_won_value")) and me["won_value"] > tm["avg_won_value"]:
        strengths.append((10, f"{D.money(me['won_value'])} won vs {D.money(tm['avg_won_value'])} average per bidder."))
    n = M.group_rates(x, "naics", 3)
    n = n[n["Won"] > 0].sort_values("Win rate", ascending=False)
    if len(n):
        r = n.iloc[0]
        strengths.append((r["Win rate"] / 10, f"NAICS {r.naics}: {int(r.Won)} wins of {int(r.Decided)} decided "
                                              f"({D.pct(r['Win rate'])})."))
    if me["bids"] and me["late"] == 0 and pd.notna(me["days_before"]) and me["days_before"] > tm["days_before"]:
        strengths.append((3, f"Submits early: median {me['days_before']:.0f} days before the deadline vs team "
                             f"{tm['days_before']:.0f}."))
    if me["bids"] and pd.notna(tm.get("avg_bids")) and me["bids"] > tm["avg_bids"]:
        strengths.append((2, f"High output: {me['bids']} bids vs {tm['avg_bids']:.0f} average per bidder."))
    strengths.sort(key=lambda t: -t[0])
    return out, (strengths[0][1] if strengths else "Not enough decided bids yet to name a strength with a number.")


def loss_chart(x: pd.DataFrame, m: pd.DataFrame, name: str) -> go.Figure | None:
    lost = x[x["lost"]]
    if not len(lost):
        return None
    me = lost["loss_code"].value_counts()
    tm = m.loc[m["lost"], "loss_code"].value_counts(normalize=True) * 100
    codes = list(me.index)
    fig = go.Figure()
    fig.add_bar(y=codes, x=me.values, orientation="h", name=name, marker_color=[M.LOSS_COLORS[c] for c in codes],
                text=[f"{v} ({v / len(lost) * 100:.0f}%) · team {tm.get(c, 0):.0f}%" for c, v in me.items()],
                textposition="outside", cliponaxis=False, showlegend=False)
    fig.update_yaxes(autorange="reversed", title="")
    fig.update_xaxes(range=[0, me.max() * 1.6], title="Lost bids")
    top = me.index[0]
    title = f"{top.title()} explains {me.iat[0]} of your {len(lost)} losses"
    return D.finish(fig, title, len(lost), f"lost bids ({name})", max(280, 100 + 40 * len(codes)))


def naics_chart(x: pd.DataFrame, name: str) -> go.Figure | None:
    n = M.group_rates(x, "naics", 1)
    if not len(n):
        return None
    n = n.sort_values(["Decided", "Win rate"], ascending=False).head(8)
    n = n.sort_values(["Win rate", "Decided"], ascending=False)
    n["label"] = n.apply(lambda r: f"{D.pct(r['Win rate'])} ({int(r.Won)} of {int(r.Decided)})", axis=1)
    best = n.iloc[0]
    title = f"Your best NAICS is {best.naics}: {D.pct(best['Win rate'])} win rate"
    return D.hbar(n, "Win rate", "naics", title, int(n["Decided"].sum()), f"decided bids ({name})", text="label",
                  xsuffix="%", xmax=100)


def vs_chart(me: dict, tm: dict, name: str) -> go.Figure:
    """Results against the team: one small panel per measure (each with its own scale)."""
    from plotly.subplots import make_subplots
    panels = [("Win rate", me["win_rate"], tm["win_rate"], lambda v: D.pct(v)),
              ("$ won", me["won_value"], tm["avg_won_value"], D.money),
              ("Wins", me["won"], tm["avg_won"], lambda v: f"{v:.0f}"),
              ("Near misses", me["near_misses"], tm["avg_near"], lambda v: f"{v:.0f}")]
    fig = make_subplots(rows=1, cols=4, subplot_titles=[p[0] for p in panels], horizontal_spacing=0.06)
    for i, (_, a, b, f) in enumerate(panels, 1):
        vals = [0 if pd.isna(a) else a, 0 if pd.isna(b) else b]
        fig.add_trace(go.Bar(x=[name, "Team avg"], y=vals, marker_color=[D.BLUE, D.GREY],
                             text=[f(a) if pd.notna(a) else "-", f(b) if pd.notna(b) else "-"],
                             textposition="outside", cliponaxis=False, showlegend=False), 1, i)
        fig.update_yaxes(showticklabels=False, range=[0, (max(vals) or 1) * 1.3], row=1, col=i)
    fig.update_annotations(font_size=13)
    diff = (me["win_rate"] - tm["win_rate"]) if pd.notna(me["win_rate"]) and pd.notna(tm["win_rate"]) else np.nan
    title = (f"{name}: win rate {D.pct(me['win_rate'])}, "
             f"{abs(diff):.0f} point{'' if round(abs(diff)) == 1 else 's'} {'above' if diff >= 0 else 'below'} the team" if pd.notna(diff)
             else f"{name}: no decided bids yet")
    return D.finish(fig, title, me["decided"], f"decided bids ({name}); team avg = bidders with {M.MIN_DECIDED}+ decided",
                    360)


def to_html(name: str, me: dict, tm: dict, improve: list[str], strength: str, figs: list[go.Figure],
            habits: list[str], compared: bool) -> bytes:
    """Printable one-page scorecard (open in a browser, Ctrl+P to PDF)."""
    h = [f"<html><head><meta charset='utf-8'><title>Scorecard - {html.escape(name)}</title>"
         "<style>body{font-family:Segoe UI,Arial;margin:22px;color:#0b2540;max-width:1100px}"
         "h1{margin:0}.sub{color:#5b6b7c}.box{border:1px solid #dde3ea;border-radius:10px;padding:10px 14px;margin:10px 0}"
         "li{margin:3px 0}@media print{.box{break-inside:avoid}}</style></head><body>",
         f"<h1>{html.escape(name)} - bid scorecard</h1>",
         f"<div class='sub'>{me['bids']} bids · {me['decided']} decided · win rate = wins / (wins + losses). "
         f"Private: shared 1:1.</div>"]
    if not compared:
        h.append(f"<p><b>Note:</b> fewer than {M.MIN_DECIDED} decided bids, so this is not compared with other bidders.</p>")
    first = True
    for f in figs:
        if f is None:
            continue
        h.append("<div class='box'>" + f.to_html(full_html=False, include_plotlyjs="cdn" if first else False,
                                                 config={"displaylogo": False}) + "</div>")
        first = False
    h.append("<div class='box'><b>Habits</b><ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in habits) + "</ul></div>")
    h.append("<div class='box'><b>3 things to improve</b><ol>" + "".join(f"<li>{html.escape(x)}</li>" for x in improve)
             + f"</ol><b>1 strength</b><p>{html.escape(strength)}</p></div>")
    h.append(f"<p class='sub'>{html.escape(M.SOURCE)}</p></body></html>")
    return "\n".join(h).encode("utf-8")


def habits(me: dict, tm: dict) -> list[str]:
    q = (f"{me['quotes']:.1f} vendor quotes per bid vs team {tm['quotes']:.1f}" if pd.notna(me["quotes"])
         else f"Vendor quotes not recorded yet ({me['quotes_known']} of {me['bids']} bids)")
    d = ("Days before the deadline: waiting for real submission dates (the sheet date matches the deadline on most bids)"
         if not me.get("dates_ok", True) else
         f"Median {me['days_before']:.0f} days before the deadline vs team {tm['days_before']:.0f}; "
         f"{me['last_day']} on the deadline day, {me['late']} after it" if pd.notna(me["days_before"])
         else "Submission dates not available")
    c = (f"{D.pct(me['crowded_pct'])} of decided bids in crowded lanes (7+ offers) vs team {D.pct(tm['crowded_pct'])}"
         if pd.notna(me["crowded_pct"]) else "Offers received not known yet (needs USAspending data)")
    g = (f"Average price gap on losses {me['avg_gap']:.1f}% vs team {tm['avg_gap']:.1f}%"
         if pd.notna(me["avg_gap"]) and pd.notna(tm["avg_gap"]) else "Average price gap on losses: no winning prices yet")
    return [q, d, c, g]


def build(m: pd.DataFrame, name: str) -> dict:
    x = m[m["bidder"].eq(name)]
    me, tm = stats(x), team(m)
    improve, strength = feedback(x, me, tm)
    figs = [vs_chart(me, tm, name), loss_chart(x, m, name), naics_chart(x, name)]
    hb = habits(me, tm)
    compared = me["decided"] >= M.MIN_DECIDED
    return {"me": me, "team": tm, "improve": improve, "strength": strength, "figs": figs, "habits": hb,
            "compared": compared, "html": to_html(name, me, tm, improve, strength, figs, hb, compared)}
