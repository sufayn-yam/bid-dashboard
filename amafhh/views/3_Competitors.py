"""Competitors - the companies that won the solicitations we bid on."""
import plotly.express as px
import streamlit as st

from core import ui

b = st.session_state["bids"]
ui.hero("Competitors", "Who won the SAM.gov solicitations we bid on and lost")
lost = b[b.status == "Lost"].copy()
if lost.empty:
    st.info("No lost bids match the filters.")
    st.stop()

w = lost.assign(winner=lost.winners.str.split("; ")).explode("winner")
w = w[w.winner.fillna("").ne("")]
from core import data
from core.award_quality import load_awards, competitor_amounts
w = competitor_amounts(w.reset_index(drop=True), load_awards(data.DATA))
# Financial aggregation is separate from bid frequency and price comparison.
w["award_total"] = w["winner_value"]
w.loc[w["winner_value"].isna(), "price_gap_pct"] = float("nan")
g = w.groupby("winner").agg(Beat_us=("bid_id", "count"), Award_total=("counted_award_value", lambda x: x.sum(min_count=1)),
                            Median_gap=("price_gap_pct", lambda x: x.dropna().median() if x.notna().any() else float("nan")), Agencies=("agency", "nunique"),
                            Top_agency=("agency", lambda s: s.mode().iat[0] if len(s.mode()) else ""),
                            Top_NAICS=("naics", lambda s: s.mode().iat[0] if len(s.mode()) else ""),
                            Agents=("agent", lambda s: ", ".join(sorted(set(s))))).reset_index()
g = g.sort_values(["Beat_us", "Award_total"], ascending=False)

c = st.columns(4)
ui.kpi(c[0], "Companies that beat us", f"{len(g):,}")
ui.kpi(c[1], "Repeat competitors", f"{(g.Beat_us >= 2).sum()}", "Beat us 2+ times", "warn")
ui.kpi(c[2], "Top competitor wins", f"{g.Beat_us.iat[0]}", g.winner.iat[0][:40])
ui.kpi(c[3], "Attributed award value", ui.money(g.Award_total.sum()))

l, r = st.columns([3, 2])
with l:
    ui.section("Top competitors", "Number of our bids each company won")
    top = g.head(15)
    fig = px.bar(top, x="Beat_us", y="winner", orientation="h", color="Median_gap",
                 color_continuous_scale=["#0f9d74", "#f2a541", "#e4572e"],
                 labels={"Beat_us": "Bids they won over us", "winner": "", "Median_gap": "Our gap %"})
    fig.update_yaxes(autorange="reversed")
    st.plotly_chart(ui.style(fig, 460), width="stretch")
with r:
    ui.section("Where they beat us", "Lost bids by agency")
    a = lost.agency.value_counts().head(10).reset_index(); a.columns = ["Agency", "Lost"]
    fig = px.bar(a, x="Lost", y="Agency", orientation="h", color_discrete_sequence=["#e4572e"])
    fig.update_yaxes(title="", autorange="reversed")
    st.plotly_chart(ui.style(fig, 460), width="stretch")

st.caption("Financial totals count an identified contract once within the selected company. Unattributed or conflicting amounts are excluded; bid counts are retained.")
ui.section("Competitor table", "Our gap % = how much higher our price was than theirs (median)")
st.dataframe(g, hide_index=True, width="stretch", column_config={
    "winner": "Company", "Beat_us": "Bids won over us",
    "Award_total": st.column_config.NumberColumn("Attributed award $", format="$%,.0f"),
    "Median_gap": st.column_config.NumberColumn("Our gap %", format="%+.1f%%"),
    "Top_agency": "Main agency", "Top_NAICS": "Main NAICS", "Agents": "Our agents who lost to them"})
ui.download(g, "competitors.csv")

ui.section("Look at one competitor")
pick = st.selectbox("Company", g.winner.tolist())
d = w[w.winner == pick]
st.dataframe(d[["bid_id", "sol_no", "item", "agent", "bid_date", "agency", "naics", "gross_sales", "award_total",
                "price_gap_pct", "price_position", "loss_reason", "award_link"]],
             hide_index=True, width="stretch", column_config=ui.table_config())
