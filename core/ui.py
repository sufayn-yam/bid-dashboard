"""
ui.py - look and feel, sidebar filters and shared chart helpers.
"""
from __future__ import annotations

import html

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from core.data import STATUS_COLORS, STATUS_ORDER

INK = "#0b2540"
MUTED = "#5b6b7c"
ACCENT = "#1463ff"

CSS = """
<style>
html, body, [class*="css"], .stMarkdown { font-family: 'Segoe UI', 'Inter', system-ui, sans-serif; }
.block-container { padding-top: 1.4rem; max-width: 1360px; }
.hero { padding: 20px 26px; border-radius: 18px; color:#fff; margin-bottom: 16px;
        background: linear-gradient(120deg, #0b2540 0%, #12365e 55%, #1463ff 140%); }
.hero h1 { color:#fff; margin:0; font-size: 1.9rem; line-height:1.15; }
.hero p { margin:6px 0 0; color:#c9d8ea; font-size: 0.96rem; }
.kpi { background: var(--secondary-background-color); border-radius: 14px; padding: 14px 16px 12px;
       border: 1px solid rgba(128,128,128,.18); height: 100%; }
.kpi .label { font-size: 0.8rem; color: #5b6b7c; font-weight: 600; }
.kpi .value { font-size: clamp(1.35rem, 2.2vw, 1.9rem); font-weight: 700; line-height: 1.15; margin-top: 4px;
              white-space: nowrap; }
.kpi .sub { font-size: 0.78rem; color: #5b6b7c; margin-top: 4px; }
.kpi.good .value { color:#0f9d74; } .kpi.warn .value { color:#d98b12; } .kpi.bad .value { color:#e4572e; }
.section { font-size:1.12rem; font-weight:700; margin: 18px 0 2px; color:#0b2540; }
.note { color:#5b6b7c; font-size:0.86rem; margin-bottom: 6px; }
.rec { background:#fff; border-left: 5px solid #1463ff; border-radius: 10px; padding: 12px 16px; margin: 8px 0;
       border-top:1px solid rgba(128,128,128,.15); border-right:1px solid rgba(128,128,128,.15);
       border-bottom:1px solid rgba(128,128,128,.15); }
.rec.good { border-left-color:#0f9d74; } .rec.bad { border-left-color:#e4572e; } .rec.warn { border-left-color:#f2a541; }
.rec b { color:#0b2540; } .rec .why { color:#5b6b7c; font-size:0.86rem; margin-top:4px; }
</style>
"""


def setup(title: str) -> None:
    st.set_page_config(page_title=title, page_icon=":material/insights:", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)


def money(x, short: bool = True) -> str:
    if x is None or pd.isna(x):
        return "-"
    if short and abs(x) >= 1_000_000:
        return f"${x / 1_000_000:,.2f}M"
    if short and abs(x) >= 10_000:
        return f"${x / 1_000:,.1f}K"
    return f"${x:,.0f}"


def pct(x, digits: int = 0) -> str:
    return "-" if x is None or pd.isna(x) else f"{x:.{digits}f}%"


def hero(title: str, subtitle: str) -> None:
    st.markdown(f'<div class="hero"><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div>',
                unsafe_allow_html=True)


def kpi(col, label: str, value: str, sub: str = "", tone: str = "") -> None:
    col.markdown(
        f'<div class="kpi {tone}"><div class="label">{html.escape(label)}</div>'
        f'<div class="value">{html.escape(value)}</div><div class="sub">{html.escape(sub)}</div></div>',
        unsafe_allow_html=True)


def section(title: str, note: str = "") -> None:
    st.markdown(f'<div class="section">{html.escape(title)}</div>', unsafe_allow_html=True)
    if note:
        st.markdown(f'<div class="note">{html.escape(note)}</div>', unsafe_allow_html=True)


def rec(title: str, why: str = "", tone: str = "") -> None:
    st.markdown(f'<div class="rec {tone}"><b>{html.escape(title)}</b>'
                f'{"<div class=why>" + html.escape(why) + "</div>" if why else ""}</div>',
                unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Sidebar filters (shared by every page; choices are kept when you switch pages)
# ---------------------------------------------------------------------------
def _opts(s: pd.Series) -> list[str]:
    return sorted(x for x in s.dropna().astype(str).unique() if x)


def filters(b: pd.DataFrame) -> pd.DataFrame:
    sb = st.sidebar
    sb.markdown("### Filters")
    dates = b["bid_date"].dropna()
    if len(dates):
        lo, hi = dates.min().date(), dates.max().date()
        if "f_dates" not in st.session_state:
            st.session_state["f_dates"] = (lo, hi)
        rng = sb.date_input("Bid date", min_value=lo, max_value=hi, key="f_dates")
    else:
        rng = None
    q = sb.text_input("Search", key="f_q", placeholder="Bid ID, solicitation #, item, winner ...")
    agents = sb.multiselect("Agent", _opts(b["agent"]), key="f_agent")
    agencies = sb.multiselect("Agency", _opts(b["agency"]), key="f_agency")
    naics = sb.multiselect("NAICS", _opts(b["naics"]), key="f_naics")
    setas = sb.multiselect("Set-aside", _opts(b["set_aside"]), key="f_setaside")
    flagged = sb.checkbox("Only rows with data problems", key="f_flag")
    if sb.button("Clear filters", icon=":material/filter_alt_off:", width="stretch"):
        for k in ("f_dates", "f_q", "f_agent", "f_agency", "f_naics", "f_setaside", "f_flag", "status_pick"):
            st.session_state.pop(k, None)
        st.rerun()

    f = b
    if rng and isinstance(rng, (tuple, list)) and len(rng) == 2:
        keep_nodate = rng == (lo, hi)
        m = f["bid_date"].between(pd.Timestamp(rng[0]), pd.Timestamp(rng[1]))
        f = f[m | (keep_nodate & f["bid_date"].isna())]
    if q:
        hay = (f["bid_id"].fillna("") + " " + f["sol_no"].fillna("") + " " + f["item"].fillna("") + " "
               + f["winners"].fillna("") + " " + f["title"].fillna("")).str.upper()
        f = f[hay.str.contains(q.strip().upper(), regex=False)]
    for col, sel in (("agent", agents), ("agency", agencies), ("naics", naics), ("set_aside", setas)):
        if sel:
            f = f[f[col].astype(str).isin(sel)]
    if flagged:
        f = f[f["data_flag"].ne("")]
    sb.caption(f"{len(f):,} of {len(b):,} SAM.gov bids shown")
    return f


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def style(fig: go.Figure, height: int = 330) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=10, b=8),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=INK, size=12), legend_title_text="",
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,.15)")
    return fig


def status_bar(df: pd.DataFrame, by: str, top: int = 15, height: int = 380) -> go.Figure:
    """Horizontal stacked bar: number of bids per <by>, split by status."""
    top_vals = df[by].value_counts().head(top).index
    d = (df[df[by].isin(top_vals)].groupby([by, "status"], observed=True).size()
         .reset_index(name="Bids"))
    d["status"] = d["status"].astype(str)
    fig = px.bar(d, y=by, x="Bids", color="status", orientation="h",
                 color_discrete_map=STATUS_COLORS,
                 category_orders={"status": STATUS_ORDER, by: list(top_vals)[::-1]})
    fig.update_yaxes(title="")
    return style(fig, height)


def table_config() -> dict:
    return {
        "bid_date": st.column_config.DateColumn("Bid date", format="MMM D, YYYY"),
        "deadline": st.column_config.DateColumn("Deadline", format="MMM D, YYYY"),
        "award_date": st.column_config.DateColumn("Award date", format="MMM D, YYYY"),
        "gross_sales": st.column_config.NumberColumn("Our price", format="$%,.0f"),
        "cost": st.column_config.NumberColumn("Cost", format="$%,.0f"),
        "gross_profit": st.column_config.NumberColumn("Gross profit", format="$%,.0f"),
        "margin_pct": st.column_config.NumberColumn("Margin", format="%.1f%%"),
        "award_total": st.column_config.NumberColumn("Winning award", format="$%,.0f"),
        "price_gap": st.column_config.NumberColumn("Gap $", format="$%,.0f"),
        "price_gap_pct": st.column_config.NumberColumn("Gap %", format="%+.1f%%",
                                                       help="How much higher (+) or lower (-) our price was than the award"),

        "link": st.column_config.LinkColumn("SAM link", display_text="Open"),
        "award_link": st.column_config.LinkColumn("Award notice", display_text="Open"),
        "bid_id": "Bid ID", "sol_no": "Solicitation #", "item": "Item", "agent": "Agent",
        "status": "Status", "agency": "Agency", "naics": "NAICS", "set_aside": "Set-aside",
        "winners": "Winner", "loss_reason": "Reason we lost", "price_position": "Price position", "loss_main": "Main reason", "note": "Notes", "win_reason": "Why we won",
        "offers_band": "Offers", "pending_reason": "Award status reason", "unknown_category": "Unknown category", "match_method": "Match method",
        "offers_received": st.column_config.NumberColumn("Offers received", help="From USAspending.gov"),
        "competition": "How it was competed", "award_piid": "Award #",
        "winner_office_awards": st.column_config.NumberColumn("Winner's awards at this office",
                                                              help="Award notices on SAM.gov at the same office"), "data_flag": "Data problem",
        "days_since_deadline": st.column_config.NumberColumn("Days since deadline"),
        "title": "SAM title", "award_source": "Result source", "match_confidence": "Evidence strength", "psc": "PSC", "office": "Office", "include_reason": "Why included",
    }


def download(df: pd.DataFrame, name: str, label: str = "Download CSV") -> None:
    st.download_button(label, df.to_csv(index=False).encode("utf-8"), file_name=name, mime="text/csv",
                       icon=":material/download:")
