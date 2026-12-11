"""
charts.py - Plotly chart builders with one consistent look. Every chart carries:
a finding-driven title, sample size, units, data source, reporting period, and a PNG download (camera icon).
Semantic colors (never used for anything else): green = wins, red = losses, amber = near misses,
blue = bid metrics, purple = competitors, gray = unknown. Meaning is also carried by labels, never color alone.
"""
from __future__ import annotations

import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go

INK, MUTED = "#191919", "#666666"
WON, LOST, NEAR, BLUE, PURPLE, GRAY = "#2e6b4f", "#a94442", "#b88a2e", "#1f3a5f", "#4a5d73", "#a6adb4"
NAVY = "#1f3a5f"
LOSS_COLORS = {"PRICE": "#1f3a5f", "COMPLIANCE": "#a94442", "OUTSIDE JURISDICTION": "#7a8694", "INCUMBENT": "#b88a2e",
               "VENDOR": "#6c8ead", "UNKNOWN": GRAY}
CLASS_COLORS = {"PRIORITIZE": WON, "GROW": BLUE, "IMPROVE": NEAR, "SELECTIVE BIDDING": LOST, "INSUFFICIENT DATA": GRAY}
FONT = "Segoe UI, Inter, Arial, sans-serif"

CONFIG = {"displaylogo": False, "toImageButtonOptions": {"format": "png", "scale": 2, "height": 600, "width": 1100},
          "modeBarButtonsToRemove": ["lasso2d", "select2d"]}


class Ctx:
    """Footer context shared by all charts on a page."""
    period = ""
    source = ""
    source_short = ""


def finish(fig: go.Figure, title: str, n: int | str, what: str = "decided bids", height: int = 420,
           units: str = "", benchmark: str = "") -> go.Figure:
    foot = f"n = {n:,} {what}" if isinstance(n, (int, np.integer)) else f"n = {n} {what}"
    if units:
        foot += f"  ·  Units: {units}"
    if benchmark:
        foot += f"  ·  Benchmark: {benchmark}"
    foot += f"  ·  {Ctx.period}<br>{Ctx.source_short or Ctx.source}"
    fig.update_layout(
        title=dict(text=f"<b>{html.escape(title)}</b>", x=0.01, xanchor="left", font=dict(size=16, color=NAVY)),
        height=height, margin=dict(l=10, r=20, t=60, b=95), paper_bgcolor="white", plot_bgcolor="white",
        font=dict(family=FONT, color=INK, size=12), legend=dict(orientation="h", y=1.02, x=0.01, yanchor="bottom"),
        bargap=0.3, hoverlabel=dict(font_size=12))
    fig.update_xaxes(showgrid=False, zeroline=False, title_font=dict(color=MUTED, size=12))
    fig.update_yaxes(gridcolor="rgba(0,0,0,.08)", zeroline=False, title_font=dict(color=MUTED, size=12))
    fig.add_annotation(text=foot, xref="paper", yref="paper", x=0, y=0, yshift=-80, xanchor="left", yanchor="bottom",
                       showarrow=False, align="left", font=dict(size=10, color=MUTED))
    return fig


def empty(title: str, msg: str = "Not enough data for this chart with the current filters.") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=msg, x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font=dict(color=MUTED, size=14))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return finish(fig, title, 0, height=260)


def hbar(d: pd.DataFrame, x: str, y: str, title: str, n, what="decided bids", color=BLUE, text_fmt="{:,.0f}",
         sort=True, units="", benchmark: float | None = None, bench_label="", max_rows=15, colors=None) -> go.Figure:
    if d is None or not len(d) or d[x].dropna().empty:
        return empty(title)
    d = d.dropna(subset=[x]).copy()
    if sort:
        d = d.sort_values(x, ascending=False)
    d = d.head(max_rows).iloc[::-1]
    cols = colors if colors is not None else [color] * len(d)
    if isinstance(colors, dict):
        cols = [colors.get(str(v), color) for v in d[y]]
    fig = go.Figure(go.Bar(x=d[x], y=d[y].astype(str), orientation="h", marker_color=cols,
                           text=[text_fmt.format(v) for v in d[x]], textposition="outside", cliponaxis=False,
                           hovertemplate="%{y}: %{x:,.1f}<extra></extra>"))
    if benchmark is not None and pd.notna(benchmark):
        fig.add_vline(x=benchmark, line_dash="dash", line_color=MUTED,
                      annotation_text=bench_label or f"Benchmark {benchmark:,.0f}", annotation_font_color=MUTED)
    fig.update_yaxes(type="category", automargin=True)
    lo, hi = float(min(d[x].min(), 0)), float(max(d[x].max(), 0))
    pad = (hi - lo) * 0.25 or 1
    fig.update_xaxes(range=[lo - (pad if lo < 0 else 0), hi + pad])
    return finish(fig, title, n, what, height=max(300, 110 + 30 * len(d)), units=units,
                  benchmark=bench_label if benchmark is not None else "")


def vbar(d, x, y, title, n, what="decided bids", color=BLUE, text_fmt="{:,.0f}", units="", height=380) -> go.Figure:
    if d is None or not len(d):
        return empty(title)
    fig = go.Figure(go.Bar(x=d[x].astype(str), y=d[y], marker_color=color,
                           text=[("" if pd.isna(v) else text_fmt.format(v)) for v in d[y]], textposition="outside",
                           cliponaxis=False))
    fig.update_xaxes(type="category")
    return finish(fig, title, n, what, height=height, units=units)


def winloss_bars(d: pd.DataFrame, x: str, title: str, n, horizontal=False, rate=True) -> go.Figure:
    """Stacked wins/losses per category with the win rate printed."""
    if d is None or not len(d):
        return empty(title)
    lab = d[x].astype(str)
    if rate:
        lab_txt = [f"{w:.1f}%" if pd.notna(w) else "" for w in d["Win rate"]]
    fig = go.Figure()
    if horizontal:
        d = d.iloc[::-1]
        lab = d[x].astype(str)
        fig.add_bar(y=lab, x=d["Won"], name="Won", orientation="h", marker_color=WON)
        fig.add_bar(y=lab, x=d["Lost"], name="Lost", orientation="h", marker_color=LOST,
                    text=[f"{w:.1f}% win" if pd.notna(w) else "" for w in d["Win rate"]], textposition="outside",
                    cliponaxis=False)
        fig.update_yaxes(type="category", automargin=True)
        h = max(300, 110 + 30 * len(d))
    else:
        fig.add_bar(x=lab, y=d["Won"], name="Won", marker_color=WON)
        fig.add_bar(x=lab, y=d["Lost"], name="Lost", marker_color=LOST, text=lab_txt if rate else None,
                    textposition="outside", cliponaxis=False)
        fig.update_xaxes(type="category")
        h = 400
    fig.update_layout(barmode="stack")
    return finish(fig, title, n, "decided bids", height=h, units="bids; label = win rate")


def monthly_winloss(t: pd.DataFrame, title: str, n) -> go.Figure:
    if not len(t):
        return empty(title)
    fig = go.Figure()
    fig.add_bar(x=t["month"], y=t["Won"], name="Won", marker_color=WON)
    fig.add_bar(x=t["month"], y=t["Lost"], name="Lost", marker_color=LOST)
    fig.update_layout(barmode="stack")
    fig.update_xaxes(dtick="M1", tickformat="%b %Y")
    return finish(fig, title, n, units="bids per month")


def line(t: pd.DataFrame, x: str, y: str, title: str, n, color=BLUE, units="%", benchmark=None, what="decided bids"):
    if not len(t) or t[y].dropna().empty:
        return empty(title)
    fig = go.Figure(go.Scatter(x=t[x], y=t[y], mode="lines+markers", line=dict(color=color, width=2),
                               marker=dict(size=8), hovertemplate="%{x|%b %Y}: %{y:.1f}<extra></extra>"))
    if benchmark is not None and pd.notna(benchmark):
        fig.add_hline(y=benchmark, line_dash="dash", line_color=MUTED, annotation_text=f"Period average {benchmark:.0f}{units}")
    fig.update_xaxes(dtick="M1", tickformat="%b %Y")
    return finish(fig, title, n, what, units=units)


def grouped_values(t: pd.DataFrame, x: str, series: dict, title: str, n, units="USD") -> go.Figure:
    if not len(t):
        return empty(title)
    fig = go.Figure()
    for col, color in series.items():
        fig.add_bar(x=t[x], y=t[col], name=col, marker_color=color)
    fig.update_layout(barmode="group")
    if np.issubdtype(t[x].dtype, np.datetime64):
        fig.update_xaxes(dtick="M1", tickformat="%b %Y")
    return finish(fig, title, n, "bids", units=units)


def donut(labels, values, colors, title, n, what="bids") -> go.Figure:
    fig = go.Figure(go.Pie(labels=labels, values=values, hole=0.55, marker=dict(colors=colors, line=dict(color="white", width=2)),
                           textinfo="label+value+percent", sort=False))
    fig.update_layout(showlegend=False)
    return finish(fig, title, n, what, height=380)


def funnel(stages: list[tuple[str, int]], title: str, n) -> go.Figure:
    fig = go.Figure(go.Funnel(y=[s for s, _ in stages], x=[v for _, v in stages], textinfo="value+percent initial",
                              marker=dict(color=[BLUE, BLUE, WON][:len(stages)] + [WON] * max(0, len(stages) - 3))))
    return finish(fig, title, n, "bids", height=340)


def price_scatter(m: pd.DataFrame, title: str) -> go.Figure:
    d = m[(m["won"] & m["our_price"].notna() & m["award_total"].notna()) | (m["lost"] & m["price_comparable"])]
    if not len(d):
        return empty(title)
    fig = go.Figure()
    groups = [("Won", d["won"], WON, "circle"), ("Lost – we were higher", d["price_position"].isin(["HIGHER", "EQUAL"]), LOST, "x"),
              ("Lost – we were LOWER", d["price_position"].eq("LOWER"), PURPLE, "diamond")]
    for name, mask, color, sym in groups:
        g = d[mask]
        fig.add_scatter(x=g["award_total"], y=g["our_price"], mode="markers", name=f"{name} ({len(g)})",
                        marker=dict(color=color, symbol=sym, size=9, line=dict(color="white", width=1)),
                        customdata=np.stack([g["sol_no"], g["bidder"]], axis=-1) if len(g) else None,
                        hovertemplate="%{customdata[0]} (%{customdata[1]})<br>Winning $%{x:,.0f}<br>Ours $%{y:,.0f}<extra></extra>")
    hi = float(np.nanmax([d["award_total"].max(), d["our_price"].max()]))
    lo = float(np.nanmin([d["award_total"].min(), d["our_price"].min()])) * 0.8
    fig.add_scatter(x=[lo, hi], y=[lo, hi], mode="lines", name="Equal price", line=dict(color=MUTED, dash="dash", width=1))
    fig.update_xaxes(type="log", title="Winning / award price (USD, log)")
    fig.update_yaxes(type="log", title="Our submitted price (USD, log)")
    return finish(fig, title, len(d), "bids with comparable prices", height=480, units="USD")


def bubble(cl: pd.DataFrame, title: str) -> go.Figure:
    d = cl.dropna(subset=["Win rate"])
    if not len(d):
        return empty(title)
    fig = go.Figure()
    mx = d["Decided"].max()
    for cls, color in CLASS_COLORS.items():
        g = d[d["Class"].eq(cls)]
        if not len(g):
            continue
        fig.add_scatter(x=g["Win rate"], y=g["Opportunity value"], mode="markers+text", name=cls, text=g["naics"],
                        textposition="top center", textfont=dict(size=10, color=INK),
                        marker=dict(size=10 + 40 * g["Decided"] / mx, color=color, opacity=0.75, line=dict(color="white", width=2)),
                        customdata=g[["Decided", "Won"]],
                        hovertemplate="NAICS %{text}<br>Win rate %{x:.1f}%<br>Bid value $%{y:,.0f}<br>"
                                      "%{customdata[1]} wins / %{customdata[0]} decided<extra></extra>")
    fig.update_xaxes(title="Win rate (%)", ticksuffix="%")
    fig.update_yaxes(title="Opportunity value (submitted USD)")
    return finish(fig, title, int(d["Decided"].sum()), "decided bids", height=500, units="win rate %, USD; size = decided bids")


def heatmap(m: pd.DataFrame, row: str, col: str, title: str, top_r=10, top_c=10, value="count") -> go.Figure:
    L = m[m["lost"] & m["competitor_key"].ne("")] if value == "count" else m
    if not len(L):
        return empty(title)
    rows = L[row].value_counts().head(top_r).index
    cols = L[col].value_counts().head(top_c).index
    p = pd.crosstab(L[row], L[col]).reindex(index=rows, columns=cols).fillna(0)
    fig = go.Figure(go.Heatmap(z=p.values, x=[str(c) for c in p.columns], y=[str(r) for r in p.index],
                               colorscale=[[0, "#eef1f5"], [1, PURPLE]], text=p.values.astype(int),
                               texttemplate="%{text}", hovertemplate="%{y} × %{x}: %{z} losses<extra></extra>"))
    fig.update_yaxes(autorange="reversed", type="category")
    fig.update_xaxes(type="category")
    return finish(fig, title, int(p.values.sum()), "losses", height=max(340, 120 + 32 * len(rows)), units="losses")


def histogram(values: pd.Series, title: str, color=LOST, units="%", bins=None, what="comparable losses") -> go.Figure:
    v = values.dropna()
    if not len(v):
        return empty(title)
    fig = go.Figure(go.Histogram(x=v, marker_color=color, xbins=bins, marker_line=dict(color="white", width=1)))
    fig.add_vline(x=0, line_color=MUTED, line_dash="dash", annotation_text="Equal price")
    fig.update_xaxes(title="Price gap % (+ = we were higher)", ticksuffix=units)
    fig.update_yaxes(title="Lost bids")
    return finish(fig, title, len(v), what, units="% gap; bars = lost bids")


def waterfall(steps: list[tuple[str, float]], title: str, n) -> go.Figure:
    measure = ["absolute"] + ["relative"] * (len(steps) - 2) + ["total"]
    fig = go.Figure(go.Waterfall(x=[s for s, _ in steps], y=[v for _, v in steps], measure=measure,
                                 text=[f"{abs(v):,.0f}" for _, v in steps], textposition="outside",
                                 increasing=dict(marker_color=WON), decreasing=dict(marker_color=LOST),
                                 totals=dict(marker_color=BLUE)))
    return finish(fig, title, n, "bids", units="bids")
