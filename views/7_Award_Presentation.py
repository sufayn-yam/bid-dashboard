"""Award Presentation - master table (Step 1), deck charts (Step 2), appendix (Step 4) and checks before the mock.

Every chart has a camera icon (top right of the chart): click it to save a 16:9 PNG for your slides.
"""
import pandas as pd
import streamlit as st

from core import deck as D
from core import master as M
from core import ui

ui.hero("Award Presentation", "Last season's results for the bid team: master table, slide charts and checks")

bids = st.session_state["bids"]
notices = st.session_state.get("notices")
m = M.build(bids, notices)
st.session_state["master"] = m
s = M.summary(m)

c = st.columns(6)
ui.kpi(c[0], "Bids", f"{s['bids']:,}", "in the current filters")
ui.kpi(c[1], "Decided", f"{s['decided']:,}", "won + lost")
ui.kpi(c[2], "Win rate", D.pct(s["win_rate"], 1), "wins / (wins + losses)", "good")
ui.kpi(c[3], "$ won", D.money(s["won_value"]), f"of {D.money(s['decided_value'])} bid on decided bids")
ui.kpi(c[4], "Near misses", f"{s['near_misses']:,}", f"lost by 0-5% · {D.money(s['near_miss_value'])}", "warn")
ui.kpi(c[5], "No result yet", f"{s['pending']:,}", "not in the win rate")
st.caption("Use the sidebar filters (for example the Bid date range) to pick the season you present. "
           "Every chart and total on this page uses the same filtered bids, so the numbers match across slides.")

tab_master, tab_deck, tab_app, tab_check = st.tabs(
    [":material/table_view: Master table", ":material/slideshow: Deck charts",
     ":material/library_books: Appendix", ":material/fact_check: Checks before the mock"])

# ---------------------------------------------------------------------------
with tab_master:
    cov = M.coverage(m)
    name_miss = cov.loc[cov.Column.eq("Bidder name"), "Missing"].iat[0] / max(len(m), 1) * 100
    lead_miss = cov.loc[cov.Column.eq("Team lead"), "Missing"].iat[0] / max(len(m), 1) * 100
    if name_miss > 10 or lead_miss > 10:
        st.error(f"Tell the owner today: bidder name is missing on {name_miss:.1f}% of bids and team lead on "
                 f"{lead_miss:.1f}% (limit is 10%).", icon=":material/report:")
    else:
        st.success(f"Bidder name missing on {name_miss:.1f}% and team lead on {lead_miss:.1f}% of bids (under the 10% limit).")
    late_share = (m["days_before_deadline"].eq(0) & m["submitted_date_source"].eq("Sheet date")).mean() * 100
    if late_share > 50:
        st.warning(f"{late_share:.0f}% of bids have a sheet date equal to the SAM.gov deadline. The sheet date may be "
                   "the due date, not the day we submitted. Put the real submission date in the fill-in sheet "
                   "('Submitted Date') so 'days before the deadline' is right.", icon=":material/event:")

    ui.section("Step 1 columns: how complete they are",
               "Filled % per column. Anything below 90% needs data from the team (use the fill-in sheet below).")
    st.dataframe(cov, hide_index=True, width="stretch", height=38 + 35 * len(cov), column_config={
        "Filled %": st.column_config.ProgressColumn("Filled %", format="%.0f%%", min_value=0, max_value=100)})

    ui.section("Add the missing data",
               "1) Download the fill-in sheet. 2) Bidders fill Team Lead, Vendor Quotes, Brand, Product Type, "
               "Submitted Date and Loss Reason Code (the 'Suggested' columns show the dashboard's guess: copy it across if it is right). "
               "3) Upload it here. What you type wins over the guesses.")
    l, r = st.columns(2)
    with l:
        sheet = M.fill_in_sheet(m)
        try:
            import io
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as xw:
                sheet.to_excel(xw, index=False, sheet_name="Fill in")
                pd.DataFrame({"Loss Reason Code": M.LOSS_CODES,
                              "Meaning": [M.LOSS_CODE_HELP[k] for k in M.LOSS_CODES]}).to_excel(
                    xw, index=False, sheet_name="Loss codes")
            st.download_button("Download fill-in sheet (Excel)", buf.getvalue(), "master_additions_fill_in.xlsx",
                               icon=":material/download:", width="stretch")
        except ImportError:
            pass
        st.download_button("Download fill-in sheet (CSV)", sheet.to_csv(index=False).encode("utf-8"),
                           "master_additions_fill_in.csv", icon=":material/download:", width="stretch")
    with r:
        up = st.file_uploader("Upload the filled sheet (.xlsx or .csv)", type=["xlsx", "csv"], key="add_upload")
        if up is not None:
            try:
                new = M.read_additions(up)
                known = set(m["bid_id"].astype(str).str.upper())
                st.write(f"{len(new):,} rows read, {new['bid_id'].isin(known).sum():,} match a bid. "
                         f"Columns found: {', '.join(c for c in new.columns if c != 'bid_id')}.")
                if st.button("Save as data\\master_additions.csv", type="primary", icon=":material/save:"):
                    old = M.read_additions()
                    if len(old):   # keep earlier rows for bids not in this upload
                        new = pd.concat([old[~old["bid_id"].isin(new["bid_id"])], new], ignore_index=True)
                    new.to_csv(M.ADDITIONS, index=False)
                    st.success(f"Saved {len(new):,} rows. The page now uses them.")
                    st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"Could not read the file: {e}")
        if M.ADDITIONS.exists():
            st.caption(f"In use: data\\master_additions.csv ({len(M.read_additions()):,} rows).")

    ui.section("Master table", "One row per bid with every Step 1 column. Download it for Excel.")
    cols = ["bid_id", "bidder", "team_lead", "status", "sol_no", "item", "agency", "naics", "set_aside",
            "product_type", "brand", "brand_name_buy", "value_band", "gross_sales", "cost", "margin_pct",
            "vendor_quotes", "submitted_date", "deadline", "days_before_deadline", "response_window_days",
            "offers_received", "competition_band", "winning_price", "price_gap_pct", "near_miss", "first_winner",
            "loss_code", "loss_code_source", "loss_reason", "incumbent_held", "award_date", "days_to_award"]
    t = m[[c for c in cols if c in m]].copy()
    for cc in ("value_band", "competition_band"):
        t[cc] = t[cc].astype(str).replace("nan", "")
    st.dataframe(t, hide_index=True, width="stretch", height=420, column_config={
        **ui.table_config(), "bidder": "Bidder", "team_lead": "Team lead", "product_type": "Product type",
        "brand": "Brand", "brand_name_buy": st.column_config.CheckboxColumn("Brand-name buy"),
        "value_band": "Value band", "vendor_quotes": "Vendor quotes",
        "submitted_date": st.column_config.DateColumn("Submitted", format="MMM D, YYYY"),
        "days_before_deadline": "Days before deadline", "response_window_days": "Response window (days)",
        "competition_band": "Competition", "winning_price": st.column_config.NumberColumn("Winning price", format="$%,.0f"),
        "near_miss": st.column_config.CheckboxColumn("Near miss"), "first_winner": "Winner",
        "loss_code": "Loss code", "loss_code_source": "Loss code from", "incumbent_held": st.column_config.CheckboxColumn("Incumbent"),
        "days_to_award": "Days to award"})
    ui.download(t, "master_table.csv", "Download master table (CSV)")

# ---------------------------------------------------------------------------
with tab_deck:
    slides = D.deck(m)
    st.info("Each block below is one slide: the bold title is the finding (use it as the slide title). "
            "Click the camera icon on a chart to save it as a PNG for PowerPoint.", icon=":material/photo_camera:")
    st.download_button("Download all deck charts (one HTML page)", D.all_charts_html(slides, "Award review - deck"),
                       "award_deck_charts.html", mime="text/html", icon=":material/download:")
    for i, sl in enumerate(slides, 1):
        with st.container(border=True):
            st.markdown(f"**Slide {i}: {sl.title}**")
            D.show(sl.fig, sl.key)
            for b in sl.bullets:
                st.markdown(f"- {b}")
            if sl.table is not None and len(sl.table):
                with st.expander("Numbers behind this slide"):
                    st.dataframe(sl.table, hide_index=True, width="stretch", column_config={
                        "Win rate": st.column_config.NumberColumn(format="%.0f%%"),
                        "$ won": st.column_config.NumberColumn(format="$%,.0f"),
                        "$ bid": st.column_config.NumberColumn(format="$%,.0f"),
                        "Our price": st.column_config.NumberColumn(format="$%,.0f"),
                        "Winning price": st.column_config.NumberColumn(format="$%,.0f"),
                        "Gap %": st.column_config.NumberColumn(format="%+.1f%%")})
            if sl.note:
                st.caption(sl.note)

# ---------------------------------------------------------------------------
with tab_app:
    extra = D.appendix(m)
    st.download_button("Download all appendix charts (one HTML page)", D.all_charts_html(extra, "Award review - appendix"),
                       "award_appendix_charts.html", mime="text/html", icon=":material/download:")
    for sl in extra:
        with st.container(border=True):
            st.markdown(f"**{sl.title}**")
            D.show(sl.fig, sl.key)
            for b in sl.bullets:
                st.markdown(f"- {b}")
            if sl.note:
                st.caption(sl.note)

# ---------------------------------------------------------------------------
with tab_check:
    ui.section("Totals must match across slides", "Every slide is built from the same table, so these should all be ✅.")
    st.dataframe(D.checks(m), hide_index=True, width="stretch")
    ui.section("10 bids to check by hand",
               "The same 10 bids every time. Open each award link and the SAM.gov notice and tick 'Checked OK' "
               "when our price, the winning price, the winner and the status match the source record.")
    hc = M.hand_check_sample(m)
    if len(hc):
        h = hc[["bid_id", "bidder", "status", "sol_no", "item", "gross_sales", "winning_price", "first_winner",
                "price_gap_pct", "award_source", "link", "award_link"]].copy()
        h.insert(0, "Checked OK", False)
        h["Comment"] = ""
        edited = st.data_editor(h, hide_index=True, width="stretch", key="hand_check",
                                column_config={**ui.table_config(), "Checked OK": st.column_config.CheckboxColumn(),
                                               "first_winner": "Winner",
                                               "winning_price": st.column_config.NumberColumn("Winning price", format="$%,.0f")},
                                disabled=[c for c in h.columns if c not in ("Checked OK", "Comment")])
        st.caption(f"{int(edited['Checked OK'].sum())} of {len(edited)} checked.")
        ui.download(edited, "hand_check_10_bids.csv", "Download the check list (CSV)")
    else:
        st.info("No decided bids in the current filters.")
