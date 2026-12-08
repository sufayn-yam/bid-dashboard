"""
ui.py - look and feel, sidebar filters and shared chart helpers.
"""
from __future__ import annotations

import html

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st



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


def style(fig: go.Figure, height: int = 330) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=10, b=8),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=INK, size=12), legend_title_text="",
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,.15)")
    return fig


