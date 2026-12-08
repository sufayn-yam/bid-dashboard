"""Lost bids vs winner - price position (lower / close / higher), the reasons behind each loss,
and a Notes column for your own research. Recommendations are on the Buckets & advice page."""
import pandas as pd
import plotly.express as px
import streamlit as st

from core import data, ui

b = st.session_state["bids"]
ui.hero("Lost bids vs winner", "Were we cheaper, close or higher than the winner, and why did we still lose?")
lost = b[b.status == "Lost"].copy()
if lost.empty:
    st.info("No lost bids match the filters.")
    st.stop()

ORDER = data.PRICE_ORDER
lost["price_position"] = lost.price_position.where(lost.price_position.isin(ORDER), "No price")
counts = lost.price_position.value_counts().reindex(ORDER, fill_value=0)

# ---- KPIs ----
c = st.columns(5)
ui.kpi(c[0], "Lost bids", f"{len(lost):,}", f"{lost.winners.fillna('').replace('', pd.NA).nunique()} distinct winner labels", "bad")
ui.kpi(c[1], "Lower price", str(counts['Lower price']), "More than 5% below", "")
ui.kpi(c[2], "Close on price", str(counts['Close on price']), "Within 5% of award", "warn")
ui.kpi(c[3], "Higher price", str(counts['Higher price']), "More than 5% above", "bad")
ui.kpi(c[4], "No price comparison", str(counts['No price']), "Missing usable price", "")
compared = lost[lost.price_position.ne('No price')]
# Award totals may repeat across bids and may cover different quantities/scope.
st.markdown(f"**Submitted value of lost bids:** {ui.money(lost.gross_sales.sum(min_count=1))}. "
            f"Lower-priced unsuccessful bids: {ui.money(lost.loc[lost.price_position.eq('Lower price'), 'gross_sales'].sum(min_count=1))}. "
            f"Price comparison available for {len(compared):,} of {len(lost):,} bids.")
st.caption(f"Debrief recommended for {lost.loss_reason.fillna('').str.contains('debrief', case=False).sum()} bids (can overlap price groups). "
           "Price differences are indicative, not proof of comparable quantities or the reason for loss.")
with st.expander("Award evidence breakdown", expanded=False):
    methods = lost.match_method.fillna('').replace('', 'Unspecified')
    base = methods.str.replace(r' \[accepted loss policy\]$', '', regex=True)
    group = base.str.replace(r'^Local USAspending CSV: Office \+ (?:item words|part #|NSN).*',
                             'Local USAspending CSV: Office + item / part evidence', regex=True)
    summary = group.value_counts().rename_axis('Matching method').reset_index(name='Bids')
    st.dataframe(summary, hide_index=True, width="stretch")
    st.caption(f"{methods.str.contains('[accepted loss policy]', regex=False).sum()} inferred losses accepted under company policy; not independently verified. Full evidence remains in the bid table.")
    st.download_button('Download detailed matching methods', methods.value_counts().rename_axis('Matching method').reset_index(name='Bids').to_csv(index=False), 'loss_matching_evidence.csv', 'text/csv')
st.caption("Gap % = (our price - winning award) / winning award. Award amounts come from local notices, USAspending records or saved research. Aggregate winning amounts are omitted here because repeated awards and differences in scope can distort totals.")

# ---- 4 charts -------------------------------------------------------------------------------------
def reason_chart(df: pd.DataFrame, title: str, note: str, color: str) -> None:
    ui.section(title, note)
    if df.empty:
        st.info("No bids in this group.")
        return
    r = df.loss_reason.str.split("; ").explode().value_counts().reset_index()
    r.columns = ["Reason", "Bids"]
    r["Meaning"] = r["Reason"].map(data.REASONS).fillna("")
    fig = px.bar(r, x="Bids", y="Reason", orientation="h", text="Bids", hover_data={"Meaning": True},
                 color_discrete_sequence=[color])
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_yaxes(title="", autorange="reversed")
    fig.update_xaxes(title="Lost bids", range=[0, r.Bids.max() * 1.25])
    st.plotly_chart(ui.style(fig, max(260, 46 * len(r) + 60)), width="stretch")


l, r = st.columns(2)
with l:
    ui.section("1. Price position of our lost bids", "How our price compared with the winning award")
    d = counts.reset_index()
    d.columns = ["Position", "Bids"]
    d["Share"] = (d.Bids / max(d.Bids.sum(), 1) * 100).round(0)
    d["label"] = d.apply(lambda x: f"{x.Bids}  ({x.Share:.0f}%)", axis=1)
    d["Meaning"] = d["Position"].map(data.PRICE_HELP)
    fig = px.bar(d, x="Position", y="Bids", color="Position", text="label", color_discrete_map=data.PRICE_COLORS,
                 hover_data={"Meaning": True, "label": False}, category_orders={"Position": ORDER})
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_layout(showlegend=False)
    fig.update_xaxes(title="")
    fig.update_yaxes(title="Lost bids", range=[0, d.Bids.max() * 1.2])
    st.plotly_chart(ui.style(fig, 340), width="stretch")
with r:
    reason_chart(lost[lost.price_position == "Lower price"], "2. Lower price: why we still lost",
                 "We were 5%+ cheaper than the winner", data.PRICE_COLORS["Lower price"])
l, r = st.columns(2)
with l:
    reason_chart(lost[lost.price_position == "Higher price"], "3. Higher price: what else was behind it",
                 "We were 5%+ above the winner", data.PRICE_COLORS["Higher price"])
with r:
    reason_chart(lost[lost.price_position == "Close on price"], "4. Close on price: what decided it",
                 "Within 5% of the winner", data.PRICE_COLORS["Close on price"])

# ---- Table with notes -----------------------------------------------------------------------------
ui.section("Every lost bid", "Type your research or debrief answer in the Notes column, then click Save notes. "
           "Notes are kept in data\\amafhh\\our_notes.csv.")
f1, f2 = st.columns([3, 2])
pick = f1.pills("Price position", ORDER, selection_mode="multi", key="lost_pos",
                format_func=lambda p: f"{p} ({counts[p]})")
reason_opts = sorted(set(lost.loss_reason.str.split("; ").explode()) - {""}, key=list(data.REASONS).index)
rpick = f2.multiselect("Reason", reason_opts, key="lost_reason_pick", placeholder="Any reason")
t = lost
if pick:
    t = t[t.price_position.isin(pick)]
if rpick:
    t = t[t.loss_reason.str.split("; ").map(lambda xs: bool(set(xs) & set(rpick)))]

cols = ["bid_id", "price_position", "loss_reason", "note", "match_method", "sol_no", "item", "agent", "bid_date", "agency",
        "cost", "gross_sales", "award_total", "price_gap_pct", "raw_price_gap_pct", "award_quality", "price_review", "winners", "winner_office_awards", "offers_received",
        "competition", "set_aside", "deadline", "award_piid", "award_link"]
t = t.assign(price_position=pd.Categorical(t.price_position, ORDER, ordered=True))
t = t.sort_values(["price_position", "price_gap_pct"])[cols].reset_index(drop=True)
t["price_position"] = t["price_position"].astype(str)
cfg = ui.table_config()
cfg["price_position"] = st.column_config.TextColumn("Price position", help="Lower / Close / Higher than the winner")
cfg["loss_reason"] = st.column_config.TextColumn("Reason we lost", width="large",
                                                 help="Other reasons found in the data, strongest first")
cfg["note"] = st.column_config.TextColumn("Notes (your research)", width="large")
edited = st.data_editor(t, hide_index=True, width="stretch", height=520, column_config=cfg,
                        disabled=[x for x in cols if x != "note"],
                        key=f"lost_editor_{'_'.join(pick or [])}_{'_'.join(rpick)}_{len(lost)}")
new_n, old_n = edited["note"].fillna("").astype(str), t["note"].fillna("").astype(str)
changed = dict(zip(edited.loc[new_n != old_n, "bid_id"], new_n[new_n != old_n]))
c1, c2, _ = st.columns([1.4, 1, 3])
if c1.button(f"Save notes ({len(changed)} changed)", icon=":material/save:", type="primary",
             disabled=not changed, width="stretch"):
    data.save_notes(changed)
    st.toast(f"Saved {len(changed)} note(s)", icon=":material/check:")
    st.rerun()
with c2:
    ui.download(edited, "lost_bids_vs_winner.csv")

with st.expander("What each reason means"):
    st.dataframe(pd.DataFrame({"Reason": list(data.REASONS), "Meaning": list(data.REASONS.values())}),
                 hide_index=True, width="stretch")
st.caption("Offers received / competition fill in after you run fetch_award_details.bat (USAspending.gov).")
