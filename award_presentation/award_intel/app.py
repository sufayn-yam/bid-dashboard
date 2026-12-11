"""
app.py - Streamlit shell shared by both companies. app_amafhh.py / app_yam.py call main("amafhh"/"yam").
Loads the dashboard's resolved bids (read-only), builds the master table, draws filters and the section menu.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

import pandas as pd
import streamlit as st

from award_intel.compat import W

from award_intel import charts, companies, filters, kpi, quality, source
from award_intel import master as M


class Ctx:
    """Everything a page needs, computed once per run."""

    def __init__(self, c, m_all, m, f, period, meta):
        self.c, self.m_all, self.f, self.period, self.meta = c, m_all, f, period, meta
        self.m_full = m                 # filtered, duplicates still present (master table + data quality)
        self.m = kpi.base(m)            # filtered, duplicates counted once (every KPI, chart and export)
        self.k = kpi.kpis(self.m)
        # win count check against the bid dashboard (which counts every 'Won' row, all dates)
        src = m_all["won"]
        nif = int(m_all["status"].isin(["Won - not in award file", "Won - same award as another bid"]).sum())
        self.win_check = {"source": int(src.sum()) + nif, "shown": int(self.m["won"].sum()),
                          "outside": int((src & ~m_all.index.isin(m.index)).sum()),
                          "dups": int((m["won"] & m["duplicate"]).sum()), "not_in_file": nif}
        self.chips = filters.active(f)


# ---------------------------------------------------------------- access control
def _settings_path(c):
    return c.out_dir / "settings.json"


def settings(c) -> dict:
    p = _settings_path(c)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_settings(c, s: dict):
    _settings_path(c).write_text(json.dumps(s, indent=2), encoding="utf-8")


def _hash(x: str) -> str:
    return hashlib.sha256(("award-intel:" + x).encode()).hexdigest()


def is_manager(c) -> bool:
    return bool(st.session_state.get(f"mgr_{c.key}"))


def access_panel(c):
    s = settings(c)
    with st.sidebar.expander("🔒 Management access", expanded=False):
        if not s.get("passcode"):
            st.warning("No management passcode set yet: individual scorecards and editing are locked until one is set.")
            new = st.text_input("Create a management passcode", type="password", key=f"newpw_{c.key}")
            if st.button("Save passcode", key=f"savepw_{c.key}") and len(new) >= 4:
                s["passcode"] = _hash(new)
                save_settings(c, s)
                st.session_state[f"mgr_{c.key}"] = True
                st.rerun()
        elif is_manager(c):
            st.success("Unlocked (management).")
            st.session_state[f"user_{c.key}"] = st.text_input("Your name (for the change log)",
                                                              st.session_state.get(f"user_{c.key}", ""), key=f"uname_{c.key}")
            if st.button("Lock", key=f"lock_{c.key}"):
                st.session_state[f"mgr_{c.key}"] = False
                st.rerun()
        else:
            pw = st.text_input("Passcode", type="password", key=f"pw_{c.key}")
            if st.button("Unlock", key=f"unlock_{c.key}"):
                if _hash(pw) == s["passcode"]:
                    st.session_state[f"mgr_{c.key}"] = True
                    st.rerun()
                st.error("Wrong passcode.")


def require_manager(c, what="this section") -> bool:
    if is_manager(c):
        return True
    st.info(f"🔒 {what} is restricted to management. Unlock it in the sidebar (Management access).")
    return False


def user(c) -> str:
    return st.session_state.get(f"user_{c.key}") or "management"


# ---------------------------------------------------------------- shared UI
CSS = """
<style>
.block-container {padding-top: 1.2rem; max-width: 1500px;}
h1, h2, h3 {color: #1f3a5f;}
div[data-testid="stMetric"] {background:#f5f7fa; border:1px solid #e3e7ee; border-radius:8px; padding:8px 12px;}
div[data-testid="stMetricLabel"] p {font-size:0.8rem; color:#5b6b7c;}
.chip {display:inline-block; background:#eef2f8; color:#1f3a5f; border-radius:12px; padding:2px 10px; margin:2px; font-size:0.8rem;}
.hdr {color:#5b6b7c; font-size:0.85rem;}
</style>
"""


def header(ctx: Ctx, title: str, intro: str = ""):
    st.markdown(f"## {title}")
    ref = ctx.meta.get("refreshed")
    st.markdown(
        f"<div class='hdr'><b>{ctx.c.name}</b> · {ctx.period} · Data refreshed "
        f"{ref:%b %d, %Y %H:%M} · {len(ctx.m):,} records analyzed ({ctx.k['decided']:,} decided; {len(ctx.m_full) - len(ctx.m):,} duplicates excluded)</div>"
        if ref else f"<div class='hdr'>{ctx.period} · {len(ctx.m):,} records</div>", unsafe_allow_html=True)
    wc = getattr(ctx, "win_check", None)
    if wc and wc["shown"] != wc["source"]:
        parts = []
        if wc["outside"]:
            parts.append(f"{wc['outside']} outside the reporting period / filters")
        if wc["dups"]:
            parts.append(f"{wc['dups']} duplicate rows counted once")
        if wc.get("not_in_file"):
            parts.append(f"{wc['not_in_file']} not in the award file (input\\awards), so not counted as wins")
        st.info(f"Wins shown: {wc['shown']} of {wc['source']} in the bid dashboard ("
                + "; ".join(parts) + "). Set Reporting period to 'All dates' to see every win.")
    if ctx.chips:
        st.markdown("".join(f"<span class='chip'>{x}</span>" for x in ctx.chips), unsafe_allow_html=True)
    if quality.missing_bidder_share(ctx.m) > 10:
        st.error("⚠️ " + quality.ATTRIBUTION_ALERT + f" ({quality.missing_bidder_share(ctx.m):.0f}% missing in this view.)")
    if intro:
        st.caption(intro)


def chart(fig, key: str):
    st.plotly_chart(fig, **W, config=charts.CONFIG, key=key)


def table(df: pd.DataFrame, key: str, fname: str, height: int | None = None, money_cols=(), pct_cols=()):
    if df is None or not len(df):
        st.info("No records for this table with the current filters.")
        return
    cfg = {}
    for c in df.columns:
        lc = str(c).lower()
        numeric = pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
        if c in pct_cols or (numeric and ("%" in lc or "rate" in lc)):
            cfg[c] = st.column_config.NumberColumn(format="%.1f%%")
        elif c in money_cols or (numeric and "loss" not in lc and "quote" not in lc and
                                 any(w in lc for w in ("value", "price", "profit", "cost", "difference $", "reduction"))):
            cfg[c] = st.column_config.NumberColumn(format="$%,.0f")
        elif "url" in lc:
            cfg[c] = st.column_config.LinkColumn(display_text="open")
    kw = {"height": height} if height else {}
    st.dataframe(df, **W, hide_index=True, column_config=cfg, **kw)
    from award_intel import reports
    st.download_button("⬇ CSV", reports.csv(df), f"{fname}.csv", "text/csv", key=f"d_{key}")


def n_note(n: int, excluded: int = 0, what="decided bids", why=""):
    st.caption(f"Based on {n:,} {what}" + (f"; {excluded:,} excluded ({why})" if excluded else ""))


# ---------------------------------------------------------------- data
@st.cache_data(show_spinner="Building the master award table ...")
def _build(key: str, stamp: str, _bids: pd.DataFrame, sup_mtime: float, _notices=None, _atext=None) -> pd.DataFrame:
    return M.build(_bids, companies.get(key), notices=_notices, award_text=_atext)


def load(c) -> tuple[pd.DataFrame, dict]:
    bids, notices, meta = source.load(c)
    sp = M.supplement_path(c)
    sm = sp.stat().st_mtime if sp.exists() else 0.0
    base = c.data_dir / "master_additions.csv"
    sm += base.stat().st_mtime if base.exists() else 0.0
    stamp = f"{meta.get('refreshed')}|{len(bids)}|{datetime.now():%Y-%m-%d}"
    m = _build(c.key, stamp, bids, sm, notices, meta.get("award_text"))
    return m, meta


# ---------------------------------------------------------------- main
def main(key: str):
    c = companies.get(key)
    st.set_page_config(page_title=f"{c.name} | Award Intelligence", page_icon="📊", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    st.sidebar.markdown(f"### {c.name}\n**Award Intelligence & Bid Performance**")
    try:
        m_all, meta = load(c)
    except source.SourceError as exc:
        st.error(str(exc))
        st.stop()
    m, f, period = filters.sidebar(st, m_all, key)
    charts.Ctx.period = period
    charts.Ctx.source = c.source
    charts.Ctx.source_short = c.source_short
    access_panel(c)
    ctx = Ctx(c, m_all, m, f, period, meta)
    st.session_state["ctx"] = ctx

    from award_intel import pages_bidders as PB
    from award_intel import pages_company as PC
    from award_intel import pages_output as PO

    def page(fn, title, icon, url, default=False):
        return st.Page(lambda: fn(st.session_state["ctx"]), title=title, icon=icon, url_path=url, default=default)

    sections = {
        "Company analysis": [
            page(PC.master_table, "1. Master award data", ":material/table_view:", "master", True),
            page(PC.data_quality, "Data quality & validation", ":material/fact_check:", "quality"),
            page(PC.executive, "2. Executive summary", ":material/dashboard:", "executive"),
            page(PC.wins, "3. Win analysis", ":material/emoji_events:", "wins"),
            page(PC.losses, "4. Loss analysis", ":material/trending_down:", "losses"),
            page(PC.price, "5. Price competitiveness", ":material/price_change:", "price"),
            page(PC.near_miss, "6. Near misses", ":material/target:", "nearmiss"),
            page(PC.competitors, "7. Competitor intelligence", ":material/groups:", "competitors"),
            page(PC.naics, "8. NAICS performance", ":material/category:", "naics"),
            page(PC.competition, "9. Competition & offers", ":material/stacked_bar_chart:", "competition"),
            page(PC.agency, "10. Agency & set-aside", ":material/account_balance:", "agency"),
            page(PC.operations, "11. Brand, product, vendor", ":material/inventory_2:", "operations"),
            page(PC.recommendations, "12. Recommendations & bid/no-bid", ":material/lightbulb:", "recommendations"),
            page(PO.downloads, "13. Company reports & downloads", ":material/download:", "downloads"),
        ],
        "Bidder analysis": [
            page(PB.leaderboard, "14. Bidder leaderboard", ":material/leaderboard:", "leaderboard"),
            page(PB.individual, "15–16. Individual bidder", ":material/badge:", "bidder"),
        ],
        "Appendix & presentation": [
            page(PO.appendix, "17. Additional analytics", ":material/analytics:", "appendix"),
            page(PO.presentation, "18. PowerPoint & readiness", ":material/slideshow:", "presentation"),
        ],
    }
    try:
        nav = st.navigation(sections, expanded=True)
    except TypeError:            # older Streamlit without the expanded option
        nav = st.navigation(sections)
    nav.run()
