"""Overview - our SAM.gov bids at a glance. Click a status to see those bids."""
import pandas as pd
import plotly.express as px
import streamlit as st

from core import ui
from core.data import PENDING, STATUS_COLORS, STATUS_HELP, STATUS_ORDER

b = st.session_state["bids"]
ui.hero("AMAFHH | SAM.gov Bid Analysis", "Our submitted SAM.gov bids, matched to SAM.gov notices and award results")

won = (b.status == "Won").sum(); lost = (b.status == "Lost").sum()
decided = won + lost
c = st.columns(5)
ui.kpi(c[0], "SAM.gov bids", f"{len(b):,}", f"{b.sol_key.replace('', pd.NA).nunique():,} solicitations")
ui.kpi(c[1], "Total bid value", ui.money(b.gross_sales.sum()), "Sum of our Gross Sales")
ui.kpi(c[2], "Gross profit bid", ui.money(b.gross_profit.sum()), f"Avg margin {ui.pct(b.margin_pct.mean(), 1)}")
ui.kpi(c[3], "Submitted-bid win rate", ui.pct(won / decided * 100 if decided else None, 1),
       f"{won} won of {decided} with an award found", "good" if won else "warn")
ui.kpi(c[4], "Matched bid award value", ui.money(b.loc[b.status == "Won", "award_total"].sum()),
       "Known award amounts only", "good")

from core.won_portfolio import portfolio as get_portfolio
portfolio = get_portfolio(st.session_state['bids_all'], st.session_state['notices'])
ui.section("Bid status", "Won shows confirmed company contracts across all fiscal years. Other cards, win rate and bid charts use filtered submitted rows.")
counts = b["status"].value_counts().reindex(STATUS_ORDER, fill_value=0)
cols = st.columns(3) + st.columns(3)
for col, s in zip(cols, STATUS_ORDER):
    if col.button(f"{s}  \n**{(len(portfolio) if s == 'Won' else counts[s]):,}**", key=f"st_{s}", width="stretch",
                  type="secondary", help=STATUS_HELP.get(s)):
        if s == "Won":
            st.switch_page("views/5_Won_Bids.py")
        st.session_state["status_pick"] = [s]
        st.switch_page("views/1_Bid_List.py")

l, r = st.columns([3, 2])
with l:
    ui.section("Bids per month", "By the date in our sheet")
    m = b.dropna(subset=["bid_month"]).groupby(["bid_month", "status"], observed=True).size().reset_index(name="Bids")
    m["status"] = m["status"].astype(str)
    fig = px.bar(m, x="bid_month", y="Bids", color="status", color_discrete_map=STATUS_COLORS,
                 category_orders={"status": STATUS_ORDER})
    fig.update_xaxes(title="", dtick="M1", tickformat="%b %Y")
    st.plotly_chart(ui.style(fig), width="stretch")
with r:
    ui.section("Status share", "Share of our bids in each status")
    d = counts.reset_index(); d.columns = ["status", "Bids"]
    d["Share"] = d.Bids / max(d.Bids.sum(), 1) * 100
    d["label"] = d.apply(lambda r: f"{r.Bids:,}  ({r.Share:.1f}%)", axis=1)
    fig = px.bar(d, x="Bids", y="status", orientation="h", color="status", text="label",
                 color_discrete_map=STATUS_COLORS)
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_yaxes(title="", categoryorder="array", categoryarray=STATUS_ORDER[::-1])
    fig.update_layout(showlegend=False)
    fig.update_xaxes(range=[0, d.Bids.max() * 1.35])
    st.plotly_chart(ui.style(fig), width="stretch")

l, r = st.columns(2)
with l:
    ui.section("Bids by agent")
    st.plotly_chart(ui.status_bar(b, "agent", 20, 420), width="stretch")
with r:
    ui.section("Top agencies we bid to")
    st.plotly_chart(ui.status_bar(b, "agency", 12, 420), width="stretch")

ui.section("Agent summary", "Win rate counts only classified wins and losses from available award evidence.")
g = b.groupby("agent").agg(Bids=("bid_id", "count"), Won=("status", lambda s: (s == "Won").sum()),
                           Lost=("status", lambda s: (s == "Lost").sum()),
                           Pending=("status", lambda s: s.isin(PENDING).sum()),
                           Bid_value=("gross_sales", "sum"), Avg_margin=("margin_pct", "mean"),
                           Problems=("data_flag", lambda s: (s != "").sum()))
g["Win_rate"] = g.Won / (g.Won + g.Lost).replace(0, pd.NA) * 100
g = g.sort_values("Bids", ascending=False).reset_index()
st.dataframe(g, hide_index=True, width="stretch", column_config={
    "agent": "Agent", "Bid_value": st.column_config.NumberColumn("Bid value", format="$%,.0f"),
    "Avg_margin": st.column_config.NumberColumn("Avg margin", format="%.1f%%"),
    "Win_rate": st.column_config.NumberColumn("Submitted-bid win rate", format="%.0f%%"),
    "Problems": st.column_config.NumberColumn("Rows with data problems")})

links = st.session_state.get("award_links")
if links is not None and len(links):
    nl = (links.linked_bid == "").sum()
    with st.expander(f"Our awards from USAspending ({len(links)} awards, {len(links) - nl} linked to a bid"
                     f"{f', {nl} not linked' if nl else ''})", icon=":material/verified:"):
        st.caption("Edit data\\amafhh\\our_awards.csv to add awards. If an award is not linked, type its Bid ID in the "
                   "bid_id column. Use Solicitation Cancelled only for verified cancellation of the solicitation. Terminated awards require review.")
        st.dataframe(links[["award_id", "solicitation_id", "agency", "description", "status", "linked_bid", "match"]],
                     hide_index=True, width="stretch", column_config={
                         "award_id": "Award # (PIID)", "solicitation_id": "Solicitation #", "agency": "Agency",
                         "description": "Description", "status": "Status", "linked_bid": "Our bid",
                         "match": "How it was linked"})

nf = b.pending_reason.str.contains("not found on SAM|Not a SAM.gov|No solicitation", case=False, na=False).sum(); fl = (b.data_flag != "").sum()
if nf or fl:
    st.info(f"{nf} bids were not found in the SAM.gov files (mostly newer bids, or a typo in the solicitation #). "
            f"{fl} rows have a data problem in the sheet. Tick **Only rows with data problems** in the sidebar to see them.",
            icon=":material/info:")
