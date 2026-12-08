"""
deck.py - slide-ready charts for the award presentation.

Every chart:
  * has a title that states the finding ("We lost 7 bids by under 5%"), not a topic ("Price gap")
  * sorts bars largest to smallest (bands like value or month keep their natural order)
  * prints how many bids it is based on and the data source at the bottom (also in the PNG download)
  * downloads as a 16:9 PNG for slides from the camera icon on the chart
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from core import master as M

INK = "#0b2540"
MUTED = "#5b6b7c"
BLUE = "#257de0"
WON = "#0f9d74"
LOST = "#e4572e"
GREY = "#a0a8b5"
FONT = "Segoe UI, Inter, Arial, sans-serif"


@dataclass
class Slide:
    key: str                        # short id, used for the PNG file name
    title: str                      # the finding
    fig: go.Figure | None = None
    bullets: list[str] = field(default_factory=list)
    table: pd.DataFrame | None = None
    note: str = ""


# ---------------------------------------------------------------------------
# formatting
# ---------------------------------------------------------------------------
def money(x) -> str:
    if x is None or pd.isna(x):
        return "-"
    if abs(x) >= 1_000_000:
        return f"${x / 1_000_000:,.1f}M"
    if abs(x) >= 1_000:
        return f"${x / 1_000:,.0f}K"
    return f"${x:,.0f}"


def pct(x, d: int = 0) -> str:
    return "-" if x is None or pd.isna(x) else f"{x:.{d}f}%"


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else ('es' if word.endswith('s') else 's')}"


def finish(fig: go.Figure, title: str, n: int, what: str = "decided bids", height: int = 440,
           source: str = M.SOURCE) -> go.Figure:
    """Slide look: white background, finding as title, 'based on n' + source in the footer."""
    fig.update_layout(
        title=dict(text=f"<b>{html.escape(title)}</b>", x=0.01, xanchor="left", y=0.97, font=dict(size=20, color=INK)),
        height=height, margin=dict(l=12, r=24, t=70, b=92), paper_bgcolor="white", plot_bgcolor="white",
        font=dict(family=FONT, color=INK, size=14), legend_title_text="",
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0.01, font=dict(size=13)), bargap=0.28)
    fig.update_xaxes(showgrid=False, zeroline=False, title_font=dict(size=13, color=MUTED))
    fig.update_yaxes(gridcolor="rgba(128,128,128,.15)", zeroline=False, title_font=dict(size=13, color=MUTED))
    fig.add_annotation(text=f"Based on {n:,} {what}  ·  {source}", xref="paper", yref="paper", x=0, y=-0.02,
                       yanchor="top", xanchor="left", yshift=-62, showarrow=False, font=dict(size=11, color=MUTED))
    return fig


def hbar(d: pd.DataFrame, x: str, y: str, title: str, n: int, what: str = "decided bids", text: str | None = None,
         color: str | dict = BLUE, color_by: str | None = None, sort: bool = True, height: int | None = None,
         xtitle: str = "", xsuffix: str = "", xmax: float | None = None) -> go.Figure:
    """Horizontal bars, largest at the top (unless sort=False: then the rows keep their order, top to bottom)."""
    d = d.copy()
    if sort:
        d = d.sort_values(x, ascending=False)
    order = list(d[y].astype(str))
    d[y] = d[y].astype(str)
    if color_by:
        fig = px.bar(d, x=x, y=y, orientation="h", color=color_by, color_discrete_map=color, text=text,
                     category_orders={y: order})
    else:
        fig = px.bar(d, x=x, y=y, orientation="h", text=text, category_orders={y: order})
        fig.update_traces(marker_color=color)
    fig.update_traces(textposition="outside", cliponaxis=False, marker_line_width=0,
                      textfont=dict(size=13, color=INK))
    top = xmax if xmax is not None else (d[x].max() if len(d) else 1)
    fig.update_xaxes(title=xtitle, range=[0, (top or 1) * (1.32 if xmax is not None else 1.5)], ticksuffix=xsuffix)
    fig.update_yaxes(title="", automargin=True, type="category")
    if xmax == 100 and xsuffix == "%":
        fig.update_xaxes(tickvals=[0, 25, 50, 75, 100])
    if color_by:
        fig.update_layout(showlegend=False)
    h = height or max(300, 90 + 38 * len(d))
    return finish(fig, title, n, what, h)


def vbar(d: pd.DataFrame, x: str, y: str, title: str, n: int, what: str = "decided bids", text: str | None = None,
         color=BLUE, sort: bool = False, ysuffix: str = "", height: int = 440, highlight: str | None = None) -> go.Figure:
    """Vertical bars; used for ordered bands (value band, month ...) which keep their natural order."""
    d = d.copy()
    if sort:
        d = d.sort_values(y, ascending=False)
    d[x] = d[x].astype(str)
    colors = [LOST if highlight and v == highlight else color for v in d[x]]
    fig = go.Figure(go.Bar(x=d[x], y=d[y], text=d[text] if text else None, marker_color=colors,
                           textposition="outside", cliponaxis=False, textfont=dict(size=13, color=INK)))
    fig.update_yaxes(title="", ticksuffix=ysuffix, range=[0, (d[y].max() if len(d) and d[y].max() else 1) * 1.25])
    fig.update_xaxes(title="", type="category")
    return finish(fig, title, n, what, height)


def show(fig: go.Figure | None, key: str) -> None:
    """Draw a chart in the page; the camera icon saves a 1280x720 PNG for slides."""
    if fig is None:
        return
    st.plotly_chart(fig, width="stretch", key=f"fig_{key}", config={
        "displaylogo": False,
        "toImageButtonOptions": {"format": "png", "filename": key, "width": 1280, "height": 720, "scale": 2}})


def all_charts_html(slides: list[Slide], heading: str) -> bytes:
    """All charts on one HTML page (opens in any browser; good for a quick copy into slides)."""
    parts = [f"<html><head><meta charset='utf-8'><title>{html.escape(heading)}</title>"
             "<style>body{font-family:Segoe UI,Arial;margin:24px;color:#0b2540} .s{page-break-after:always;"
             "margin-bottom:40px} li{margin:4px 0}</style></head><body>", f"<h1>{html.escape(heading)}</h1>"]
    first = True
    for i, s in enumerate(slides, 1):
        parts.append(f"<div class='s'><h2>{i}. {html.escape(s.title)}</h2>")
        if s.bullets:
            parts.append("<ul>" + "".join(f"<li>{html.escape(b)}</li>" for b in s.bullets) + "</ul>")
        if s.fig is not None:
            parts.append(s.fig.to_html(full_html=False, include_plotlyjs="cdn" if first else False,
                                       config={"displaylogo": False}))
            first = False
        if s.note:
            parts.append(f"<p style='color:#5b6b7c'>{html.escape(s.note)}</p>")
        parts.append("</div>")
    parts.append("</body></html>")
    return "\n".join(parts).encode("utf-8")


def _rate_label(r) -> str:
    return f"{pct(r['Win rate'])}  ({int(r['Won'])} of {int(r['Decided'])})"


# ---------------------------------------------------------------------------
# The deck (Step 2)
# ---------------------------------------------------------------------------
def deck(m: pd.DataFrame) -> list[Slide]:
    s = M.summary(m)
    d = m[m["decided"]]
    lost = m[m["lost"]]
    out: list[Slide] = []
    nd = s["decided"]

    # 1. Company summary ------------------------------------------------------
    t = pd.DataFrame({"What": ["Bids submitted", "Decided (won + lost)", "Lost", "Won", "Near misses (lost by <5%)"],
                      "Bids": [s["bids"], nd, s["lost"], s["won"], s["near_misses"]]})
    t["label"] = t["Bids"].map(lambda v: f"{v:,}")
    fig = hbar(t, "Bids", "What", f"We won {s['won']:,} of {nd:,} decided bids: a {pct(s['win_rate'])} win rate",
               s["bids"], "bids", text="label", sort=False, height=380)
    out.append(Slide("01_company_summary", fig.layout.title.text.replace("<b>", "").replace("</b>", ""), fig, [
        f"{s['bids']:,} bids submitted worth {money(s['bid_value'])}; {nd:,} have a result (won or lost).",
        f"Won {s['won']:,}, lost {s['lost']:,}. Win rate = wins / (wins + losses) = {pct(s['win_rate'], 1)}.",
        f"$ bid on decided bids {money(s['decided_value'])} vs $ won {money(s['won_value'])}.",
        f"{s['near_misses']:,} near misses (lost by 0-5%) worth {money(s['near_miss_value'])}.",
        f"{s['pending']:,} bids still have no result yet and {s['cancelled']:,} were cancelled: they are not in the win rate."]))
    v = pd.DataFrame({"What": ["$ bid (decided bids)", "$ won"], "Value": [s["decided_value"], s["won_value"]]})
    v["label"] = v["Value"].map(money)
    share = s["won_value"] / s["decided_value"] * 100 if s["decided_value"] else np.nan
    fig = hbar(v, "Value", "What", f"We won {money(s['won_value'])} of the {money(s['decided_value'])} we bid ({pct(share)})",
               nd, text="label", height=300)
    fig.update_traces(marker_color=[BLUE, WON])
    out.append(Slide("01b_dollars_bid_vs_won", fig.layout.title.text.replace("<b>", "").replace("</b>", ""), fig))

    # 2. Why we lost ------------------------------------------------------------
    if len(lost):
        c = lost["loss_code"].value_counts().rename_axis("Code").reset_index(name="Lost")
        c["Share"] = c["Lost"] / c["Lost"].sum() * 100
        c["label"] = c.apply(lambda r: f"{r.Lost:,}  ({r.Share:.0f}%)", axis=1)
        top = c.iloc[0]
        auto = (lost["loss_code_source"] != "Bidder").mean() * 100
        title = f"{top.Code} caused {top.Share:.0f}% of our losses ({top.Lost} of {len(lost)})"
        fig = hbar(c, "Lost", "Code", title, len(lost), "lost bids", text="label", color=M.LOSS_COLORS,
                   color_by="Code")
        out.append(Slide("02_why_we_lost", title, fig, [f"{r.Code}: {M.LOSS_CODE_HELP[r.Code]}" for r in c.itertuples()],
                         note=(f"{auto:.0f}% of loss codes are automatic guesses; bidders should confirm them."
                               if auto else "")))

    # 3. Near misses ------------------------------------------------------------
    g = lost[lost["price_gap_pct"].notna()].copy()
    if len(g):
        bands = ["We were lower", "0-5% higher", "5-10% higher", "10-25% higher", "25-50% higher", "50%+ higher"]
        g["Gap"] = pd.cut(g["price_gap_pct"], [-np.inf, -1e-9, 5, 10, 25, 50, np.inf], labels=bands)
        h = g.groupby("Gap", observed=False).agg(Bids=("bid_id", "count"), Value=("gross_sales", "sum")).reset_index()
        h["label"] = h.apply(lambda r: f"{r.Bids}  ({money(r.Value)})" if r.Bids else "0", axis=1)
        title = f"We lost {s['near_misses']:,} bids by under 5%, worth {money(s['near_miss_value'])}"
        fig = vbar(h, "Gap", "Bids", title, len(g), "lost bids with a winning price", text="label",
                   highlight="0-5% higher")
        fig.update_xaxes(title="How much higher our price was than the winner")
        out.append(Slide("03_near_misses", title, fig, [
            f"Near miss = lost and our price was 0-5% above the winning price.",
            f"{s['near_misses']:,} near misses out of {len(g):,} losses where we know the winning price."]))

    # 4. What our wins have in common ------------------------------------------
    w = m[m["won"]]
    if len(w):
        r = (w["win_reason"].fillna("").str.split("; ").explode().loc[lambda x: x.ne("") & x.ne("No detail yet")]
             .value_counts().rename_axis("Pattern").reset_index(name="Wins"))
        if len(r):
            r = r.head(6)
            r["label"] = r["Wins"].map(lambda v: f"{v} of {len(w)}")
            title = f"{r.Pattern.iat[0]}: true for {r.Wins.iat[0]} of our {len(w)} wins"
            fig = hbar(r, "Wins", "Pattern", title, len(w), "won bids", text="label", color=WON)
            out.append(Slide("04_win_patterns", title, fig, win_patterns(m)))

    # 5. NAICS where we win / lose ---------------------------------------------
    n = M.group_rates(m, "naics", 1)
    if len(n):
        main = lost.groupby("naics")["loss_code"].agg(lambda x: x.value_counts().index[0])
        win_n = n[n["Won"] > 0].sort_values(["Won", "Win rate"], ascending=False).head(8).copy()
        if len(win_n):
            win_n["label"] = win_n.apply(_rate_label, axis=1)
            title = f"NAICS {win_n.naics.iat[0]} gives us the most wins ({int(win_n.Won.iat[0])})"
            fig = hbar(win_n, "Won", "naics", title, int(win_n["Decided"].sum()), text="label", color=WON,
                       xtitle="Wins")
            out.append(Slide("05a_naics_we_win", title, fig))
        lose_n = n.sort_values(["Lost", "Win rate"], ascending=[False, True]).head(8).copy()
        lose_n["Main reason"] = lose_n["naics"].map(main).fillna("")
        lose_n["label"] = lose_n.apply(lambda r: f"{int(r.Lost)} lost · win rate {pct(r['Win rate'])} · mostly {r['Main reason']}",
                                       axis=1)
        title = f"NAICS {lose_n.naics.iat[0]} is where we lose most ({int(lose_n.Lost.iat[0])} losses, mostly {lose_n['Main reason'].iat[0]})"
        fig = hbar(lose_n, "Lost", "naics", title, int(lose_n["Decided"].sum()), text="label", color=LOST,
                   xtitle="Losses")
        out.append(Slide("05b_naics_we_lose", title, fig))

    # 6. Most competitive bids ---------------------------------------------------
    o = d[d["offers_received"].notna()]
    if len(o):
        top = o.sort_values("offers_received", ascending=False).head(10).copy()
        top["Bid"] = top["bid_id"] + " · " + top["item"].fillna("").str.slice(0, 32)
        top["label"] = top.apply(lambda r: f"{int(r.offers_received)} offers · {r.status} · {r.agency[:28]}", axis=1)
        title = f"Our most crowded bid had {int(top.offers_received.iat[0])} offers"
        fig = hbar(top, "offers_received", "Bid", title, len(o), "decided bids with offers data", text="label",
                   color=BLUE, xtitle="Offers received")
        out.append(Slide("06a_most_competitive", title, fig, compare_competition(m)))
        fig2 = competition_profile(m)
        if fig2 is not None:
            out.append(Slide("06b_what_makes_it_crowded", fig2.layout.title.text.replace("<b>", "").replace("</b>", ""), fig2))

        # 7. Least competitive -----------------------------------------------------
        cb = M.group_rates(o, "competition_band", 1)
        cb = pd.concat([cb, pd.DataFrame([{"competition_band": "All decided bids", "Won": s["won"], "Lost": s["lost"],
                                           "Decided": nd, "Win rate": s["win_rate"], "Bids": nd}])])
        cb["label"] = cb.apply(_rate_label, axis=1)
        low = cb[cb.competition_band.eq(M.COMP_BANDS[0])]
        title = (f"With 1-3 offers we win {pct(low['Win rate'].iat[0])} vs {pct(s['win_rate'])} overall"
                 if len(low) else "Competition level vs win rate")
        fig = vbar(cb, "competition_band", "Win rate", title, len(o), "decided bids with offers data", text="label",
                   ysuffix="%")
        out.append(Slide("07_least_competitive", title, fig, [
            "Low = 1-3 offers, Medium = 4-6, High = 7+ (offers received, from USAspending.gov)."]))
    else:
        out.append(Slide("06_competition", "Competition: no offers data yet", note=(
            "Offers received comes from USAspending.gov. Run the USAspending update (prep/build_usaspending.py) "
            "so slides 6-7 can be drawn.")))

    # 8. Who beats us -------------------------------------------------------------
    c = lost[lost["first_winner"].ne("")].groupby("first_winner").agg(
        Beat=("bid_id", "count"), Value=("winning_price", lambda x: np.nansum(x))).reset_index()
    if len(c):
        c = c.sort_values(["Beat", "Value"], ascending=False).head(10)
        c["label"] = c.apply(lambda r: f"{r.Beat} · {money(r.Value)}", axis=1)
        c["first_winner"] = c["first_winner"].str.slice(0, 40)
        title = f"{c.first_winner.iat[0]} beat us most often ({c.Beat.iat[0]} times)"
        fig = hbar(c, "Beat", "first_winner", title, len(lost), "lost bids", text="label", color=LOST,
                   xtitle="Bids they won over us")
        out.append(Slide("08_who_beats_us", title, fig))

    # 9. Win rate by agency and set-aside -------------------------------------------
    a = M.group_rates(m, "agency", 3).sort_values("Win rate", ascending=False).head(12)
    if len(a):
        a["label"] = a.apply(_rate_label, axis=1)
        a["agency"] = a["agency"].str.slice(0, 45)
        title = f"{a.agency.iat[0]} is our best agency: {pct(a['Win rate'].iat[0])} win rate"
        fig = hbar(a, "Win rate", "agency", title, int(a["Decided"].sum()), text="label", xsuffix="%", xmax=100)
        out.append(Slide("09a_winrate_agency", title, fig, note="Agencies with at least 3 decided bids."))
    sa = M.group_rates(m, "set_aside", 1).sort_values("Win rate", ascending=False)
    if len(sa):
        sa["label"] = sa.apply(_rate_label, axis=1)
        sa["set_aside"] = sa["set_aside"].str.slice(0, 45)
        title = f"We win most on '{sa.set_aside.iat[0]}' bids: {pct(sa['Win rate'].iat[0])}"
        fig = hbar(sa, "Win rate", "set_aside", title, int(sa["Decided"].sum()), text="label", xsuffix="%", xmax=100)
        out.append(Slide("09b_winrate_setaside", title, fig))

    # 10. Bidder leaderboard --------------------------------------------------------
    lb = M.leaderboard(m)
    comp = lb[lb["Compared"]].copy()
    if len(comp):
        comp["label"] = comp.apply(lambda r: f"{pct(r['Win rate'])} · {int(r.Won)}/{int(r.Decided)} won · "
                                             f"{money(r.Won_value)} · {int(r.Near_misses)} near misses", axis=1)
        title = f"{comp.bidder.iat[0]} leads with a {pct(comp['Win rate'].iat[0])} win rate"
        fig = hbar(comp, "Win rate", "bidder", title, int(comp["Decided"].sum()), text="label", xsuffix="%", xmax=100)
        out.append(Slide("10_leaderboard", title, fig, note=(
            f"Only bidders with at least {M.MIN_DECIDED} decided bids are compared "
            f"({len(comp)} of {len(lb)} bidders).")))
    else:
        out.append(Slide("10_leaderboard", f"No bidder has {M.MIN_DECIDED}+ decided bids yet", note=(
            "The rules say to compare only bidders with at least 20 decided bids.")))
    lb_table = lb.rename(columns={"bidder": "Bidder", "Won_value": "$ won", "Near_misses": "Near misses",
                                  "Bid_value": "$ bid"})
    out[-1].table = lb_table

    # 11. Most losses by bidder, by loss reason ----------------------------------------
    lb_lost = lost[lost["bidder"].ne("")]
    if len(lb_lost):
        x = lb_lost.groupby(["bidder", "loss_code"]).size().reset_index(name="Lost")
        order = x.groupby("bidder")["Lost"].sum().sort_values(ascending=False)
        x = x[x["bidder"].isin(order.index[:12])]
        fig = px.bar(x, x="Lost", y="bidder", color="loss_code", orientation="h", color_discrete_map=M.LOSS_COLORS,
                     category_orders={"bidder": list(order.index[:12]), "loss_code": M.LOSS_CODES})
        fig.update_traces(marker_line_color="white", marker_line_width=2)
        fig.add_trace(go.Scatter(x=order.iloc[:12].values, y=order.index[:12], mode="text",
                                 text=[f"  {v}" for v in order.iloc[:12].values], textposition="middle right",
                                 showlegend=False, textfont=dict(size=13, color=INK)))
        fig.update_xaxes(range=[0, order.max() * 1.15], title="Lost bids")
        fig.update_yaxes(title="", type="category")
        title = f"{order.index[0]} has the most losses ({order.iat[0]}), mostly {lb_lost[lb_lost.bidder.eq(order.index[0])].loss_code.mode().iat[0]}"
        out.append(Slide("11_losses_by_bidder", title, finish(fig, title, len(lb_lost), "lost bids",
                                                              max(320, 100 + 38 * min(len(order), 12)))))

    # 12. Closest to winning ---------------------------------------------------------
    cl = lost[lost["price_gap_pct"].ge(0)].sort_values("price_gap_pct").head(10).copy()
    if len(cl):
        cl["Bid"] = cl["bid_id"] + " · " + cl["bidder"]
        cl["label"] = cl.apply(lambda r: f"+{r.price_gap_pct:.1f}%  ·  ours {money(r.gross_sales)} vs "
                                         f"{money(r.winning_price)}  ·  {r.first_winner[:18]}", axis=1)
        title = f"Our 10 closest losses were {cl.price_gap_pct.iat[0]:.1f}% to {cl.price_gap_pct.iat[-1]:.1f}% above the winner"
        fig = hbar(cl.iloc[::-1], "price_gap_pct", "Bid", title, int(lost["price_gap_pct"].notna().sum()),
                   "lost bids with a winning price", text="label", sort=False, color=LOST, xsuffix="%",
                   xtitle="Our price above the winning price")
        fig.update_yaxes(autorange="reversed")
        fig.update_xaxes(range=[0, cl["price_gap_pct"].max() * 1.9])
        tbl = cl[["bid_id", "bidder", "item", "gross_sales", "winning_price", "price_gap_pct", "first_winner", "agency"]]
        tbl.columns = ["Bid ID", "Bidder", "Item", "Our price", "Winning price", "Gap %", "Winner", "Agency"]
        out.append(Slide("12_closest_to_winning", title, fig, table=tbl.reset_index(drop=True)))

    # 13. Team-wide mistakes -----------------------------------------------------------
    mk = M.mistakes(m)
    if len(mk):
        top3 = mk.head(3).copy()
        top3["label"] = top3["Bids"].map(lambda v: f"{v:,} bids")
        title = f"Our most common mistake: {top3.Mistake.iat[0].lower()} ({top3.Bids.iat[0]:,} bids)"
        fig = hbar(top3, "Bids", "Mistake", title, s["bids"], "bids", text="label", color=LOST, height=320)
        out.append(Slide("13_team_mistakes", title, fig, [f"{r.Mistake}: {r.Bids:,} bids ({r._3})" for r in top3.itertuples()]))

    # 14. Recommendations ----------------------------------------------------------------
    out.append(Slide("14_recommendations", "5 changes for next season", bullets=recommendations(m),
                     note="Draft wording, generated from the numbers above. Edit before using."))
    # 15. Next steps -----------------------------------------------------------------------
    out.append(Slide("15_next_steps", "Next steps", bullets=[
        "Bid / no-bid scorecard before every bid: competition expected, set-aside fit, value band, our win rate in that NAICS.",
        "Log the data at submission: vendor quotes, brand, product type, submitted date and team lead on every bid.",
        "Loss reason code entered by the bidder within a week of the award notice.",
        "Monthly win/loss review: this dashboard page, 30 minutes, same charts every month."]))
    return out


def win_patterns(m: pd.DataFrame) -> list[str]:
    """3-5 plain sentences: where our win rate is clearly above average (segments with at least 5 decided bids)."""
    s = M.summary(m)
    base = s["win_rate"]
    out = []
    for col, name in [("competition_band", "competition"), ("set_aside", "set-aside"), ("value_band", "value band"),
                      ("window_band", "response window"), ("agency", "agency"), ("quote_band", "vendor quotes"),
                      ("product_type", "product type")]:
        g = M.group_rates(m, col, 5)
        if not len(g):
            continue
        best = g.sort_values(["Win rate", "Decided"], ascending=False).iloc[0]
        if pd.notna(best["Win rate"]) and best["Win rate"] > base:
            out.append((best["Win rate"] - base,
                        f"{name.capitalize()} '{best[col]}': {pct(best['Win rate'])} win rate "
                        f"({int(best.Won)} of {int(best.Decided)}) vs {pct(base)} overall."))
    w = m[m["won"]]
    if len(w) and w["margin_pct"].notna().any() and m.loc[m["lost"], "margin_pct"].notna().any():
        out.append((0, f"Median margin on wins {pct(w['margin_pct'].median(), 1)} vs "
                       f"{pct(m.loc[m['lost'], 'margin_pct'].median(), 1)} on losses."))
    out.sort(key=lambda x: -x[0])
    return [t for _, t in out[:5]] or ["Not enough decided bids yet to find patterns (needs 5+ per group)."]


def compare_competition(m: pd.DataFrame) -> list[str]:
    """Why the most competitive bids are crowded: compare High (7+) vs Low (1-3) bids."""
    o = m[m["decided"] & m["competition_band"].notna()]
    hi, lo = o[o["competition_band"].eq(M.COMP_BANDS[2])], o[o["competition_band"].eq(M.COMP_BANDS[0])]
    if not len(hi) or not len(lo):
        return ["Not enough bids in both High (7+) and Low (1-3) competition to compare."]

    def top(x, c):
        v = x[c].dropna().astype(str)
        v = v[v.ne("") & v.ne("Unknown")]
        return f"{v.mode().iat[0]} ({(v == v.mode().iat[0]).mean() * 100:.0f}%)" if len(v) else "-"
    return [
        f"High competition: {len(hi)} bids; Low competition: {len(lo)} bids.",
        f"Set-aside: high = {top(hi, 'set_aside')}; low = {top(lo, 'set_aside')}.",
        f"Median value: high = {money(hi.gross_sales.median())}; low = {money(lo.gross_sales.median())}.",
        f"Brand-name buys: high = {pct(hi.brand_name_buy.mean() * 100)}; low = {pct(lo.brand_name_buy.mean() * 100)}.",
        f"Median response window: high = {hi.response_window_days.median():.0f} days; "
        f"low = {lo.response_window_days.median():.0f} days.",
        f"Top agency: high = {top(hi, 'agency')}; low = {top(lo, 'agency')}.",
    ]


def competition_profile(m: pd.DataFrame) -> go.Figure | None:
    """Small multiples: what Low / Medium / High competition bids look like (one axis per panel)."""
    from plotly.subplots import make_subplots
    o = m[m["decided"] & m["competition_band"].notna()].copy()
    if len(o) < 5:
        return None
    o["sb"] = o["set_aside"].astype(str).str.contains("SMALL BUSINESS", case=False)
    g = o.groupby("competition_band", observed=True).agg(
        value=("gross_sales", "median"), window=("response_window_days", "median"),
        brand=("brand_name_buy", "mean"), sb=("sb", "mean"), n=("bid_id", "count")).reindex(M.COMP_BANDS).dropna(how="all")
    panels = [("value", "Median bid value ($)", money), ("window", "Median response window (days)", lambda v: f"{v:.0f}"),
              ("brand", "Brand-name buys (%)", lambda v: pct(v * 100)), ("sb", "Small-business set-aside (%)", lambda v: pct(v * 100))]
    fig = make_subplots(rows=1, cols=4, subplot_titles=[p[1] for p in panels], horizontal_spacing=0.07)
    for i, (c, _, f) in enumerate(panels, 1):
        y = g[c] * (100 if c in ("brand", "sb") else 1)
        fig.add_trace(go.Bar(x=list(g.index.astype(str)), y=y, marker_color=[GREY, BLUE, LOST][:len(g)],
                             text=[f(v) if pd.notna(v) else "-" for v in g[c]], textposition="outside",
                             cliponaxis=False, showlegend=False), 1, i)
        fig.update_yaxes(showticklabels=False, range=[0, (y.max() or 1) * 1.3], row=1, col=i)
    fig.update_annotations(font_size=13)
    hi = g.index.astype(str).tolist()
    title = "Crowded bids (7+ offers) look different from quiet ones" if M.COMP_BANDS[2] in hi else \
        "What each competition level looks like"
    return finish(fig, title, int(g["n"].sum()), "decided bids with offers data", 420)


def recommendations(m: pd.DataFrame) -> list[str]:
    """5 draft recommendations, each with the number behind it."""
    s = M.summary(m)
    lost = m[m["lost"]]
    out = []
    if s["near_misses"]:
        out.append(f"Sharpen price on close bids: {s['near_misses']} bids ({money(s['near_miss_value'])}) were lost by "
                   f"under 5%. Before submitting, check the last award price for the same item and trim margin when we are within 5%.")
    if len(lost):
        c = lost["loss_code"].value_counts()
        top = c.index[0]
        fix = {"PRICE": "review margin targets by NAICS and price against past awards",
               "VENDOR": "get at least 3 vendor quotes and look for distributor or direct-from-maker pricing",
               "COMPLIANCE": "use a submission checklist (deadline, all lines, brand/spec, forms) signed off by the team lead",
               "ELIGIBILITY": "skip set-asides we do not qualify for at the bid/no-bid step",
               "INCUMBENT": "bid incumbent-held work only when we can beat the last price clearly",
               "UNKNOWN": "ask the contracting officer for a debrief on every loss"}[top]
        out.append(f"Fix the top loss reason: {top} caused {c.iat[0]} of {len(lost)} losses "
                   f"({c.iat[0] / len(lost) * 100:.0f}%). Action: {fix}.")
    cb = M.group_rates(m, "competition_band", 1).set_index("competition_band")
    if M.COMP_BANDS[2] in cb.index:
        hi = cb.loc[M.COMP_BANDS[2]]
        lo_rate = cb["Win rate"].get(M.COMP_BANDS[0], np.nan)
        out.append(f"Pick our lanes: win rate is {pct(hi['Win rate'])} on crowded bids (7+ offers) vs "
                   f"{pct(lo_rate)} with 1-3 offers. Spend bidder time on less crowded buys.")
    n = M.group_rates(m, "naics", 5)
    bad = n[n["Won"].eq(0)].sort_values("Lost", ascending=False)
    if len(bad):
        r = bad.iloc[0]
        out.append(f"Stop or rethink NAICS {r.naics}: 0 wins in {int(r.Decided)} decided bids.")
    mk = M.mistakes(m)
    late = mk[mk["Mistake"].isin(["Submitted on the last day", "Submitted late"])]["Bids"].sum()
    if late:
        out.append(f"Submit earlier: {late:,} bids went in on the deadline day or later. Target 2+ days before the deadline.")
    if m["vendor_quotes"].notna().any():
        q = M.group_rates(m, "quote_band", 1).set_index("quote_band")["Win rate"]
        out.append(f"Get more vendor quotes: win rate {pct(q.get('3+ quotes'))} with 3+ quotes vs "
                   f"{pct(q.get('0-1 quotes'))} with 0-1.")
    miss = (m["team_lead"].eq("")).mean() * 100
    if miss > 10:
        out.append(f"Log data at submission: team lead is missing on {miss:.0f}% of bids and vendor quotes on "
                   f"{m['vendor_quotes'].isna().mean() * 100:.0f}%. We cannot coach what we do not record.")
    return out[:5]


# ---------------------------------------------------------------------------
# Appendix (Step 4)
# ---------------------------------------------------------------------------
def appendix(m: pd.DataFrame) -> list[Slide]:
    s = M.summary(m)
    out: list[Slide] = []
    bpw = s["decided"] / s["won"] if s["won"] else np.nan
    closed = s["decided"] + s["cancelled"]
    cancel = s["cancelled"] / closed * 100 if closed else np.nan
    out.append(Slide("A1_bids_per_win", f"It takes {bpw:.1f} decided bids to get one win" if s["won"] else "No wins yet",
                     bullets=[f"Bids per win: {s['decided']:,} decided / {s['won']:,} won = {bpw:.1f}"
                              + (f" (or {s['bids'] / s['won']:.1f} counting every bid submitted)." if s["won"] else ""),
                              f"Cancelled / no-award rate: {s['cancelled']:,} of {closed:,} closed bids = {pct(cancel, 1)}."]))

    for col, name, key in [("value_band", "value band", "A2_value_band"), ("window_band", "response window", "A3_window"),
                           ("quote_band", "number of vendor quotes", "A4_quotes")]:
        g = M.group_rates(m, col, 1)
        if not len(g):
            out.append(Slide(key, f"Win rate by {name}: no data yet",
                             note="Needs vendor quotes in master_additions.csv." if col == "quote_band" else ""))
            continue
        order = {"value_band": M.VALUE_BANDS, "window_band": M.WINDOW_BANDS, "quote_band": M.QUOTE_BANDS}[col]
        g[col] = pd.Categorical(g[col].astype(str), order, ordered=True)
        g = g.sort_values(col)
        g["label"] = g.apply(_rate_label, axis=1)
        best = g.sort_values("Win rate", ascending=False).iloc[0]
        title = f"Our best {name}: {best[col]} at {pct(best['Win rate'])} win rate"
        out.append(Slide(key, title, vbar(g, col, "Win rate", title, int(g["Decided"].sum()), text="label", ysuffix="%")))

    inc = m[m["incumbent_held"]]
    if len(m[m["lost"]]):
        lost = m["lost"].sum()
        title = f"{len(inc)} of our {lost} losses went to the incumbent supplier"
        out.append(Slide("A5_incumbent", title, bullets=[
            f"Incumbent-held = loss code INCUMBENT, or the winner has 5+ awards at that contracting office.",
            f"{len(inc)} incumbent-held losses = {len(inc) / lost * 100:.0f}% of losses."]))

    dta = m["days_to_award"].dropna()
    if len(dta):
        bands = ["0-30 days", "31-60 days", "61-90 days", "91-180 days", "180+ days"]
        h = pd.cut(dta, [-1, 30, 60, 90, 180, 10_000], labels=bands).value_counts().reindex(bands).reset_index()
        h.columns = ["Wait", "Bids"]
        h["label"] = h["Bids"].astype(str)
        title = f"Awards came a median {dta.median():.0f} days after we submitted"
        out.append(Slide("A6_days_to_award", title, vbar(h, "Wait", "Bids", title, len(dta),
                                                          "decided bids with an award date", text="label")))

    mg = m[m["margin_pct"].between(-100, 100)].groupby("naics").agg(Margin=("margin_pct", "median"), Bids=("bid_id", "count"))
    mg = mg[mg["Bids"] >= 5].reset_index()
    if len(mg):
        mg = mg.sort_values("Margin", ascending=False).head(15)
        mg["label"] = mg.apply(lambda r: f"{r.Margin:.1f}%  ({r.Bids} bids)", axis=1)
        title = f"NAICS {mg.naics.iat[0]} carries our highest margin ({mg.Margin.iat[0]:.1f}% median)"
        out.append(Slide("A7_margin_naics", title, hbar(mg, "Margin", "naics", title, int(mg["Bids"].sum()), "bids",
                                                         text="label", xsuffix="%"), note="NAICS with 5+ bids."))

    rb = m[m["buyer"].ne("")].groupby("buyer").agg(Bids=("bid_id", "count"), Won=("won", "sum"), Lost=("lost", "sum"))
    rb = rb[rb["Bids"] >= 3].reset_index()
    if len(rb):
        rb["Decided"] = rb["Won"] + rb["Lost"]
        rb["Win rate"] = rb["Won"] / rb["Decided"].replace(0, np.nan) * 100
        rb = rb.sort_values("Bids", ascending=False).head(12)
        rb["label"] = rb.apply(lambda r: f"{r.Bids} bids · {int(r.Won)} won", axis=1)
        rb["buyer"] = rb["buyer"].str.slice(0, 45)
        title = f"{len(rb)} buying offices sent us 3+ solicitations; {rb.buyer.iat[0]} sent {rb.Bids.iat[0]}"
        out.append(Slide("A8_repeat_buyers", title, hbar(rb, "Bids", "buyer", title, int(rb["Bids"].sum()), "bids",
                                                          text="label")))

    mo = M.group_rates(m, "month", 1)
    if len(mo):
        mo = mo.sort_values("month")
        mo["Month"] = pd.to_datetime(mo["month"]).dt.strftime("%b %Y")
        mo["label"] = mo.apply(_rate_label, axis=1)
        best = mo.sort_values("Win rate", ascending=False).iloc[0]
        title = f"{best.Month} was our best month: {pct(best['Win rate'])} win rate"
        out.append(Slide("A9_by_month", title, vbar(mo, "Month", "Win rate", title, int(mo["Decided"].sum()),
                                                      text="label", ysuffix="%")))
    return out


# ---------------------------------------------------------------------------
# Checks before the mock (totals must match)
# ---------------------------------------------------------------------------
def checks(m: pd.DataFrame) -> pd.DataFrame:
    s = M.summary(m)
    lost = m[m["lost"]]
    lb = M.leaderboard(m)
    rows = [
        ("Won + Lost = decided bids", s["won"] + s["lost"], s["decided"]),
        ("Loss codes add up to lost bids", int(lost["loss_code"].ne("").sum()), s["lost"]),
        ("Leaderboard wins add up to company wins", int(lb["Won"].sum()), int(m.loc[m["bidder"].ne(""), "won"].sum())),
        ("Leaderboard losses add up to company losses", int(lb["Lost"].sum()), int(m.loc[m["bidder"].ne(""), "lost"].sum())),
        ("Leaderboard near misses = company near misses", int(lb["Near_misses"].sum()),
         int(m.loc[m["bidder"].ne(""), "near_miss"].sum())),
        ("Every status is counted once", int(m["status"].value_counts().sum()), s["bids"]),
        ("Bids without a bidder name", int(m["bidder"].eq("").sum()), 0),
    ]
    t = pd.DataFrame(rows, columns=["Check", "Got", "Expected"])
    t["OK"] = np.where(t["Got"] == t["Expected"], "✅", "❌")
    return t
