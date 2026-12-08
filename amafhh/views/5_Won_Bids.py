"""Won bids - what we won, how many offers we beat, and why we won."""
import pandas as pd
import plotly.express as px
import streamlit as st

from core import data, ui

b = st.session_state["bids"]
ui.hero('Won bids | Confirmed company contracts','All verified company contracts, including historical and unattributed awards')
from core.won_portfolio import portfolio as get_portfolio
portfolio = get_portfolio(st.session_state['bids_all'], st.session_state['notices'])
won = b[b.status == "Won"].copy()
lost = b[b.status == "Lost"]
c = st.columns(5)
ui.kpi(c[0], 'Won contracts', f'{len(portfolio):,}', 'All fiscal years', 'good')
values = portfolio.get('Award value', pd.Series(dtype=float))
offers = portfolio.get('Offers', pd.Series(dtype=float))
ui.kpi(c[1], 'Won value', ui.money(values.sum(min_count=1)), f'{values.notna().sum()} of {len(portfolio)} known', 'good')
ui.kpi(c[2], 'Avg margin on linked bids', ui.pct(won.margin_pct.mean(), 1), 'Matched filtered rows only')
ui.kpi(c[3], 'Avg offers on wins', f'{offers.mean():.1f}' if offers.notna().any() else '-', f'{offers.notna().sum()} of {len(portfolio)} known')
ui.kpi(c[4], 'Avg offers on losses', f'{lost.offers_received.mean():.1f}' if lost.offers_received.notna().any() else '-', 'Filtered submitted losses')
ui.section('Every won contract', 'One row per confirmed contract. Bid attribution is shown where verified; all fiscal years, independent of sidebar filters.')
if not portfolio.empty:
    first = ['PIID','Award value','Offers','Agents','Description','Solicitation','Award/start date','Fiscal year','Agency','Won bid IDs sharing PIID','Submitted price(s)','Submitted cost(s)','Submitted profit(s)','Submitted margin(s) %','Reconciliation','Source','Financial source','Evidence']
    columns = [x for x in first if x in portfolio] + [x for x in portfolio if x not in first]
    st.dataframe(portfolio[columns], hide_index=True, width='stretch', height=460, column_config={'Evidence':st.column_config.LinkColumn('Public evidence'), 'Award value':st.column_config.NumberColumn('Award value',format='$%.2f'), 'Exercised value':st.column_config.NumberColumn('Exercised value',format='$%.2f'), 'Obligations':st.column_config.NumberColumn('Obligations (not price)',format='$%.2f')})
    st.download_button('Download won contracts',portfolio[columns].to_csv(index=False),'AMAFHH_won_contracts.csv','text/csv')
else:
    st.info('No confirmed company contracts in the saved register.')
from core.import_awards import downloaded_transactions
tx=downloaded_transactions()
if not tx.empty:
    with st.expander(f'Downloaded transaction audit ({len(tx)} records; modifications included)'):
        st.dataframe(tx,hide_index=True)
        st.download_button('Download transaction audit',tx.to_csv(index=False),'AMAFHH_award_transactions.csv','text/csv')
if st.button('Open Award Intelligence',key='won_research'):
    st.switch_page('views/6_Award_Research.py')
ui.section('Submitted-bid analysis', f'{len(won)} matched submitted rows under current filters. These are not additional contracts.')
if won.empty:
    st.info('No matched submitted wins under current filters.')
    st.stop()

l, r = st.columns(2)
with l:
    ui.section("Why we won", "Reasons found in the data for each win. Hover a bar for its meaning.")
    w = won.win_reason.str.split("; ").explode()
    w = w[w.fillna("").ne("")].value_counts().reset_index()
    w.columns = ["Reason", "Wins"]
    w["Meaning"] = w["Reason"].map(data.WIN_REASONS).fillna("")
    fig = px.bar(w, x="Wins", y="Reason", orientation="h", text="Wins", color="Reason",
                 color_discrete_map=data.WIN_COLORS, hover_data={"Meaning": True},
                 category_orders={"Reason": w["Reason"].tolist()})
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_yaxes(title="")
    fig.update_layout(showlegend=False)
    fig.update_xaxes(range=[0, max(w.Wins.max() if len(w) else 0, 1) * 1.25])
    st.plotly_chart(ui.style(fig, max(280, 44 * len(w) + 60)), width="stretch")
with r:
    ui.section("Offers received: wins vs losses", "How many companies bid on the awards we won and lost")
    d = b[b.status.isin(["Won", "Lost"]) & b.offers_band.notna()]
    if d.empty:
        st.info("No offer data yet. Run update_data.bat with the USAspending files, or fetch_award_details.bat.")
    else:
        d = d.groupby(["offers_band", "status"], observed=True).size().reset_index(name="Bids")
        d["status"] = d["status"].astype(str)
        fig = px.bar(d, x="offers_band", y="Bids", color="status", barmode="group", text="Bids",
                     color_discrete_map=data.STATUS_COLORS,
                     category_orders={"offers_band": ["1 offer", "2-3 offers", "4-5 offers", "6-10 offers",
                                                      "11+ offers"]})
        fig.update_xaxes(title="Offers received")
        st.plotly_chart(ui.style(fig, 320), width="stretch")

ui.section("Matched submitted bid notes", "Type notes in the Notes column and click Save notes.")
cols = ["bid_id", "win_reason", "offers_received", "note", "sol_no", "item", "agent", "bid_date", "agency",
        "cost", "gross_sales", "gross_profit", "margin_pct", "award_total", "amount_source", "amount_missing_reason", "award_source", "live_obligation", "live_ceiling", "live_evidence", "award_date", "competition", "set_aside",
        "match_method", "award_piid", "award_link"]
t = won.sort_values("bid_date", ascending=False)[cols].reset_index(drop=True)
cfg = ui.table_config()
cfg["note"] = st.column_config.TextColumn("Notes (your research)", width="large")
cfg["win_reason"] = st.column_config.TextColumn("Why we won", width="large")
edited = st.data_editor(t, hide_index=True, width="stretch", height=460, column_config=cfg,
                        disabled=[x for x in cols if x != "note"], key=f"won_editor_{len(won)}")
new_n, old_n = edited["note"].fillna("").astype(str), t["note"].fillna("").astype(str)
changed = dict(zip(edited.loc[new_n != old_n, "bid_id"], new_n[new_n != old_n]))
c1, c2, _ = st.columns([1.4, 1, 3])
if c1.button(f"Save notes ({len(changed)} changed)", icon=":material/save:", type="primary",
             disabled=not changed, width="stretch", key="save_won_notes"):
    data.save_notes(changed)
    st.toast(f"Saved {len(changed)} note(s)", icon=":material/check:")
    st.rerun()
with c2:
    ui.download(edited, "won_bids.csv")
with st.expander("What each win reason means"):
    st.dataframe(pd.DataFrame({"Reason": list(data.WIN_REASONS), "Meaning": list(data.WIN_REASONS.values())}),
                 hide_index=True, width="stretch")
