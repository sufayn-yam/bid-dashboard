"""pages_company.py - company-level sections 1-12 (master table, data quality, executive ... recommendations)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from award_intel.compat import W

from award_intel import charts as CH
from award_intel import insights, kpi, quality, reports
from award_intel import master as M
from award_intel.app import chart, header, is_manager, n_note, require_manager, table, user
from award_intel.fmt import money, num, pct


# =====================================================================================================
# 1. Master award data table
# =====================================================================================================
def master_table(ctx):
    header(ctx, "1. Master award data table",
           "One row per bid, exactly as the bid dashboard resolved it. Missing values show as 'Not Available'; "
           "nothing is filled in by guesswork. Use the tabs to view, then fill in missing fields.")
    m = ctx.m_full
    t1, t2, t3 = st.tabs(["View & export", "Fill in / edit (management)", "Upload a filled sheet"])
    with t1:
        c1, c2, c3 = st.columns([2, 2, 1])
        groups = c1.multiselect("Column groups", list(M.DISPLAY), default=list(M.DISPLAY), key="mt_groups")
        q = c2.text_input("Search (solicitation, title, bidder, agency, winner ...)", key="mt_q")
        size = c3.selectbox("Rows per page", [50, 100, 250, 500], index=1, key="mt_size")
        d = M.display_table(m, groups or ["Internal"])
        if q:
            hay = d.astype(str).agg(" ".join, axis=1).str.lower()
            d = d[hay.str.contains(q.lower(), regex=False)]
        pages = max(1, int(np.ceil(len(d) / size)))
        pg = st.number_input(f"Page (of {pages})", 1, pages, 1, key="mt_page")
        view = d.iloc[(pg - 1) * size: pg * size]
        st.caption(f"{len(d):,} rows match · showing {len(view):,}. Click a column header to sort; "
                   "use the ⋮ menu on a column to hide it.")
        cfg = {c: st.column_config.LinkColumn(display_text="open") for c in view.columns if "URL" in c}
        st.dataframe(view, **W, hide_index=True, height=560, column_config=cfg)
        e1, e2 = st.columns(2)
        e1.download_button("⬇ Export filtered table (CSV)", reports.csv(d), f"{ctx.c.key}_master_award_table.csv", "text/csv")
        if e2.button("Prepare Excel export"):
            st.session_state["mt_xlsx"] = reports.excel({"Master table": d}, [ctx.c.name, ctx.period])
        if st.session_state.get("mt_xlsx"):
            e2.download_button("⬇ Download Excel", st.session_state["mt_xlsx"], f"{ctx.c.key}_master_award_table.xlsx")
    with t2:
        if require_manager(ctx.c, "Editing"):
            edit_supplement(ctx)
    with t3:
        if require_manager(ctx.c, "Uploading"):
            upload_supplement(ctx)


EDIT_COLS = ["bid_id", "sol_no", "bidder", "team_lead", "status", "our_price", "award_total", "price_gap_pct",
             "winning_company", "loss_reason", "loss_code", "loss_reason_text", "loss_confidence", "evidence_source", "loss_secondary", "co_feedback",
             "compliance_issue", "eligibility_issue", "vendor_issue",
             "product_category", "incumbent_status", "actual_gross_profit", "winner_uei", "winner_cage",
             "internal_notes", "corrective_action"]
READONLY = ["sol_no", "status", "our_price", "award_total", "price_gap_pct", "winning_company", "loss_reason"]


def edit_supplement(ctx):
    st.markdown("Your entries are saved to **award_presentation\\data\\%s\\award_supplement.csv** (a backup is kept on "
                "every save). The dashboard's own files are never changed." % ctx.c.key)
    m = ctx.m
    which = st.selectbox("Rows to edit", ["Lost bids with moderate evidence", "Lower-priced losses", "Near misses",
                                          "Bids missing bidder name", "All lost bids", "All bids in view"], key="ed_which")
    sel = {"Lost bids with moderate evidence": m["lost"] & m["evidence_strength"].eq("Moderate"),
           "Lower-priced losses": m["lower_priced_loss"], "Near misses": m["near_miss"],
           "Bids missing bidder name": m["bidder"].eq(""), "All lost bids": m["lost"],
           "All bids in view": pd.Series(True, index=m.index)}[which]
    d = m.loc[sel, EDIT_COLS].head(300).copy()
    st.caption(f"{int(sel.sum()):,} rows (first 300 shown). A loss reason you enter replaces the one built from data.")
    sup = M.read_supplement(ctx.c).set_index("bid_id")
    for col in ["loss_code", "loss_confidence"]:   # show what was typed, not the auto value
        typed = d["bid_id"].map(sup[col]) if col in sup else pd.Series("", index=d.index)
        d[col] = typed.fillna("").where(typed.fillna("").ne(""), d[col] if col == "loss_code" else "")
    d["evidence_source"] = d["bid_id"].map(sup["evidence_source"]).fillna("") if "evidence_source" in sup else ""
    for c in d.columns:
        if pd.api.types.is_object_dtype(d[c]) or pd.api.types.is_string_dtype(d[c]):
            d[c] = d[c].replace({"Unknown": "", "Not Available": ""})
    with st.expander("Bulk edit: apply one value to every row shown"):
        b1, b2, b3 = st.columns([2, 2, 1])
        bcol = b1.selectbox("Field", [c for c in EDIT_COLS if c not in READONLY + ["bid_id"]], key="bulk_col")
        bval = b2.text_input("Value", key="bulk_val")
        if b3.button("Apply to all shown"):
            d[bcol] = bval
            st.session_state["bulk_df"] = d
    if "bulk_df" in st.session_state and st.session_state.get("bulk_which") == which:
        d = st.session_state["bulk_df"]
    st.session_state["bulk_which"] = which
    ed = st.data_editor(
        d, **W, hide_index=True, height=520, disabled=READONLY + ["bid_id"], key="ed_grid",
        column_config={
            "loss_code": st.column_config.SelectboxColumn("Loss reason", options=[""] + M.LOSS_CODES),
            "loss_confidence": st.column_config.SelectboxColumn("Confidence", options=["", "Confirmed"]),
            "incumbent_status": st.column_config.SelectboxColumn("Incumbent", options=["", "Yes", "No"]),
            "price_gap_pct": st.column_config.NumberColumn("Gap %", format="%.1f%%"),
            "our_price": st.column_config.NumberColumn(format="$%,.0f"),
            "award_total": st.column_config.NumberColumn("Winning price", format="$%,.0f")})
    if st.button("💾 Save changes", type="primary"):
        changed = ed.copy()
        orig = d.set_index("bid_id")
        for col in ["bidder", "team_lead", "loss_code", "product_category"]:   # only store values that were actually changed or entered
            typed = changed["bid_id"].map(sup[col]).fillna("") if col in sup else pd.Series("", index=changed.index)
            same = changed[col].astype(str).eq(changed["bid_id"].map(orig[col]).astype(str))
            changed[col] = changed[col].where(~same, typed)
        keep = [c for c in M.SUPPLEMENT_COLS if c in changed.columns]
        out = changed[keep].astype(str).replace({"nan": "", "None": "", "NaT": ""})
        # bidder/team lead only saved when the user changed them (otherwise the sheet value stays the source)
        n = M.save_supplement(ctx.c, out, user(ctx.c))
        st.session_state.pop("bulk_df", None)
        st.success(f"Saved {n} rows. Reloading ...")
        st.cache_data.clear()
        st.rerun()


def upload_supplement(ctx):
    st.markdown("Download the fill-in sheet, complete it in Excel, and upload it here. Only the columns in the sheet "
                "are read; empty cells do not erase earlier entries.")
    tmpl = ctx.m[["bid_id", "sol_no", "item", "bidder", "team_lead", "status", "our_price", "award_total", "price_gap_pct",
                  "loss_code", "loss_confidence"]].copy()
    for c in M.SUPPLEMENT_COLS:
        if c not in tmpl:
            tmpl[c] = ""
    st.download_button("⬇ Fill-in sheet (CSV)", reports.csv(tmpl), f"{ctx.c.key}_fill_in_sheet.csv")
    up = st.file_uploader("Upload filled sheet (CSV or Excel)", type=["csv", "xlsx"])
    if up is not None:
        d = pd.read_excel(up, dtype=str) if up.name.lower().endswith("xlsx") else pd.read_csv(up, dtype=str)
        d.columns = [str(c).strip().lower().replace(" ", "_") for c in d.columns]
        if "bid_id" not in d:
            st.error("The file needs a bid_id column.")
            return
        d = d[[c for c in M.SUPPLEMENT_COLS if c in d.columns]].fillna("")
        st.dataframe(d.head(50), **W)
        if st.button("Import these rows"):
            cur = M.read_supplement(ctx.c).set_index("bid_id")
            d["bid_id"] = d["bid_id"].str.upper().str.strip()
            for c in d.columns:                       # empty cell = keep the earlier entry
                if c != "bid_id" and c in cur:
                    prev = d["bid_id"].map(cur[c]).fillna("")
                    d[c] = d[c].where(d[c].str.strip().ne(""), prev)
            n = M.save_supplement(ctx.c, d, user(ctx.c))
            st.success(f"Imported {n} rows.")
            st.cache_data.clear()
            st.rerun()


# =====================================================================================================
# Data quality & validation center
# =====================================================================================================
def data_quality(ctx):
    header(ctx, "Data quality & validation center",
           "Check completeness before trusting performance numbers. Every KPI on other pages states how many records it used.")
    m = ctx.m_full
    comp = quality.completeness(m)
    a, b, c, d, e = st.columns(5)
    a.metric("Total award records", num(len(m)))
    b.metric("Duplicates (counted once)", num(int(m["duplicate"].sum())))
    c.metric("Invalid / flagged prices", num(int(m["invalid_price"].sum())))
    d.metric("Missing bidder", f"{quality.missing_bidder_share(m):.0f}%")
    e.metric("Overall completeness", pct(comp))
    q = quality.checks(m)
    fig = CH.hbar(q.assign(Missing_pct=100 - q["Complete %"]), "Missing_pct", "Field",
                  f"Least complete field: {q.sort_values('Complete %').iloc[0]['Field']}", len(m), "records",
                  color=CH.GRAY, text_fmt="{:.0f}% missing", units="% of records in scope missing", max_rows=20)
    chart(fig, "dq_bar")
    table(q, "dq_tab", f"{ctx.c.key}_data_quality")
    st.markdown("#### Exception report")
    ex = quality.exceptions(m)
    st.caption(f"{len(ex):,} records with at least one issue.")
    table(ex, "dq_ex", f"{ctx.c.key}_data_quality_exceptions", height=360)

    st.markdown("#### Manual verification (at least 10 bids before the presentation is validated)")
    st.caption("A fixed sample of decided bids. Open the source links, compare status, prices and winner, and record the result.")
    s = quality.sample(m)
    v = quality.read_validation(ctx.c).set_index("bid_id") if len(quality.read_validation(ctx.c)) else pd.DataFrame()
    extra = st.multiselect("Add more bids to verify (bid IDs)", sorted(m.loc[m["decided"], "bid_id"]), key="val_extra")
    if extra:
        s = pd.concat([s, m[m["bid_id"].isin(extra)]]).drop_duplicates("bid_id")
    grid = pd.DataFrame({"bid_id": s["bid_id"], "Solicitation": s["sol_no"], "Status": s["status"],
                         "Our price": s["our_price"], "Award price": s["award_total"], "Winner": s["winning_company"],
                         "Solicitation URL": s["sol_url"], "Award URL": s["award_url"]})
    grid["result"] = grid["bid_id"].map(v["result"]) if len(v) else ""
    grid["comment"] = grid["bid_id"].map(v["comment"]) if len(v) else ""
    grid = grid.fillna({"result": "", "comment": ""})
    ed = st.data_editor(grid, hide_index=True, **W, key="val_grid",
                        disabled=[c for c in grid.columns if c not in ("result", "comment")],
                        column_config={"result": st.column_config.SelectboxColumn(
                            "Result", options=["", "Matches source", "Does not match", "Could not check"]),
                            "Our price": st.column_config.NumberColumn(format="$%,.0f"),
                            "Award price": st.column_config.NumberColumn(format="$%,.0f"),
                            "Solicitation URL": st.column_config.LinkColumn(display_text="open"),
                            "Award URL": st.column_config.LinkColumn(display_text="open")})
    r = quality.readiness(m, ctx.c)
    st.caption(f"Verified so far: {r['verified']} match · {r['mismatches']} do not match.")
    if st.button("Save verification results") and require_manager(ctx.c, "Saving verification"):
        rows = ed[ed["result"].ne("")][["bid_id", "result", "comment"]]
        quality.save_validation(ctx.c, rows, user(ctx.c))
        st.success(f"Saved {len(rows)} results.")
        st.rerun()


# =====================================================================================================
# 2. Executive summary
# =====================================================================================================
def _prior(ctx):
    """Same-length period immediately before the selected one (for YoY deltas)."""
    f = ctx.f
    if not f.get("start") or not f.get("end"):
        return None
    s, e = pd.Timestamp(f["start"]), pd.Timestamp(f["end"])
    ps, pe = s - pd.DateOffset(years=1), e - pd.DateOffset(years=1)
    from award_intel import filters
    g = dict(f)
    g["start"], g["end"] = ps.date(), pe.date()
    p = filters.apply(ctx.m_all, g)
    return kpi.kpis(kpi.base(p)) if len(p) else None


def executive(ctx):
    header(ctx, "2. Company executive performance summary")
    k, m = ctx.k, ctx.m
    p = _prior(ctx)

    def delta(key, fmt="{:+.0f}", suffix=""):
        if not p or p.get(key) is None or pd.isna(p.get(key)) or pd.isna(k.get(key)):
            return None
        return fmt.format(k[key] - p[key]) + suffix

    st.markdown("#### Executive narrative")
    for line in insights.narrative(m, k):
        st.markdown(f"- {line}")
    rows = [
        [("Bids submitted", num(k["bids"]), delta("bids")), ("Decided bids", num(k["decided"]), delta("decided")),
         ("Wins", num(k["won"]), delta("won")), ("Losses", num(k["lost"]), delta("lost")),
         ("Pending", num(k["pending"]), None), ("Cancelled", num(k["cancelled"]), None), ("No-award", num(k["no_award"]), None)],
        [("Win rate", pct(k["win_rate"], 1), delta("win_rate", "{:+.1f}", " pts")), ("Loss rate", pct(k["loss_rate"], 1), None),
         ("Total $ bid", money(k["bid_value"]), None), ("Awarded value", money(k["awarded_value"]), None),
         ("Lost bids (submitted $)", money(k["lost_submitted_value"]), None),
         ("Near misses", num(k["near_misses"]), delta("near_misses")), ("Near-miss value", money(k["near_miss_value"]), None)],
        [("Losses that are near misses", pct(k["near_miss_share"]), None), ("Avg winning contract", money(k["avg_win_value"]), None),
         ("Avg gap on losses", pct(k["avg_gap"], 1), None), ("Median gap on losses", pct(k["median_gap"], 1), None),
         ("Bids per win", num(k["bids_per_win"], 1), None), ("Lower-priced losses", num(k["lower_priced_losses"]), None),
         ("Single-offer win rate", pct(k["single_offer_win_rate"]), None)],
        [("Avg offers received", num(k["avg_offers"], 1), None), ("Single-offer bids", num(k["single_offer_bids"]), None),
         ("Est. gross profit (wins)", money(k["est_gross_profit"]), None), ("Avg est. margin", pct(k["avg_margin"], 1), None),
         ("Data completeness", pct(quality.completeness(m)), None)],
    ]
    cards = [x for r in rows for x in r]
    for i in range(0, len(cards), 6):
        cols = st.columns(6)
        for col, (lab, val, dl) in zip(cols, cards[i:i + 6]):
            col.metric(lab, "N/A" if val == "Not Available" else val, dl, help=lab)
    st.caption(f"Gap statistics use {k['gap_n']} higher/equal-priced comparable losses. Awarded value counts {k['awarded_value_n']} "
               f"wins with a unique award ID; submitted value of all wins is {money(k['won_submitted_value'])}. "
               f"Deltas compare with the same period one year earlier{' (not available)' if not p else ''}.")
    mo = kpi.monthly(m)
    c1, c2 = st.columns(2)
    with c1:
        best = mo.loc[mo["Won"].idxmax()] if len(mo) and mo["Won"].max() > 0 else None
        chart(CH.monthly_winloss(mo, f"Most wins in {best['month']:%b %Y} ({int(best['Won'])})" if best is not None
                                 else "Monthly wins vs losses", k["decided"]), "ex_mwl")
    with c2:
        chart(CH.line(mo, "month", "Win rate", f"Monthly win rate vs period average {pct(k['win_rate'])}", k["decided"],
                      benchmark=k["win_rate"]), "ex_wr")
    c3, c4 = st.columns(2)
    with c3:
        chart(CH.grouped_values(mo, "month", {"Bid value": CH.BLUE, "Awarded value": CH.WON},
                                f"{money(k['bid_value'])} bid vs {money(k['awarded_value'])} awarded", k["bids"]), "ex_val")
    with c4:
        chart(CH.funnel([("Bids submitted", k["bids"]), ("Decided", k["decided"]), ("Won", k["won"])],
                        f"{k['won']} of {k['bids']} submitted bids became wins", k["bids"]), "ex_fun")
    c5, c6 = st.columns(2)
    with c5:
        sc = m["status"].value_counts()
        cols = {"Won": CH.WON, "Lost": CH.LOST, "Cancelled": CH.GRAY, "Open": CH.BLUE, "Not Awarded Yet": "#8fa3ba",
                "Award Status Unknown": "#cfd5de", "Won - not in award file": "#e6b0b0",
                "Won - same award as another bid": "#d9c7a7"}
        chart(CH.donut(list(sc.index), list(sc.values), [cols.get(s, CH.GRAY) for s in sc.index],
                       f"{pct(sc.get('Won', 0) / max(len(m), 1) * 100)} of submitted bids were won", len(m)), "ex_donut")
    with c6:
        chart(CH.vbar(mo, "month", "Awarded value", "Awarded contract value by month", k["won"], "wins",
                      color=CH.WON, text_fmt="${:,.0f}", units="USD"), "ex_awv")
    if p:
        comp = pd.DataFrame({"Measure": ["Bids", "Decided", "Wins", "Win rate %", "Near misses", "Awarded value"],
                             "This period": [k["bids"], k["decided"], k["won"], k["win_rate"], k["near_misses"], k["awarded_value"]],
                             "Prior period": [p["bids"], p["decided"], p["won"], p["win_rate"], p["near_misses"], p["awarded_value"]]})
        st.markdown("#### Compared with the previous reporting period")
        st.dataframe(comp, hide_index=True, **W)


# =====================================================================================================
# 3. Win analysis
# =====================================================================================================
def _top_win_table(m, by, n=10, min_dec=1):
    g = kpi.group(m[m["decided"]], by, min_decided=min_dec, drop_unknown=True)
    return g[g["Won"] > 0].sort_values(["Won", "Win rate"], ascending=False).head(n)


def factor_section(ctx, key):
    """Factor table: how often each buy factor appears on wins vs losses and the win rate when it is present."""
    m, k = ctx.m, ctx.k
    ft = kpi.factor_table(m)
    st.markdown("#### What drives wins and losses (bid factors)")
    if not len(ft):
        st.info("No decided bids in the current filters.")
        return
    base = k["win_rate"]
    top = ft[ft["Decided"] >= 5].sort_values("Win rate", ascending=False)
    if len(top):
        b, w = top.iloc[0], top.iloc[-1]
        st.markdown(f"- Best factor: **{b['Factor']}** wins {pct(b['Win rate'])} (n={int(b['Decided'])}) vs company {pct(base)}.\n"
                    f"- Weakest factor: **{w['Factor']}** wins {pct(w['Win rate'])} (n={int(w['Decided'])}).")
    chart(CH.winloss_bars(ft.head(15), "Factor", "Wins and losses when each factor is present", int(k["decided"]), horizontal=True),
          f"{key}_factors")
    table(ft, f"{key}_factor_t", f"{ctx.c.key}_bid_factors")
    st.caption("A bid can carry several factors. 'vs company' = factor win rate minus the company win rate (points).")


def award_file_section(ctx):
    """Wins come from the company's award file (input\\awards): one win per contract, modifications never count."""
    af = ctx.meta.get("award_file")
    if not af:
        st.caption("No award file found in data\\<company>\\input\\awards, so wins come from the bid dashboard as they are.")
        return
    W_ = ctx.m[ctx.m["won"]]
    a, b, c, d = st.columns(4)
    a.metric("Wins in this view (award file)", num(len(W_)))
    b.metric("Award value in this view", money(W_["award_total"].sum(min_count=1)))
    c.metric("Linked to a bid / no bid row", f"{int(W_['award_link_status'].eq('Linked to bid').sum())} / "
             f"{int(W_['award_link_status'].eq('No bid row').sum())}")
    d.metric("All awards in the file (all dates)", f"{af['awards_in_file']} · {money(af['file_total'])}")
    st.caption("Each contract (PIID) in the award file is ONE win, dated by its base award (modification 0); modifications "
               "never count as wins. The amount comes from the file. 'No bid row' = a verified award with no matching row in "
               "Submitted Bids.")
    table(W_.sort_values("award_date")[["award_piid", "sol_no", "title", "agency", "bidder", "award_date", "award_total",
                                        "our_price", "award_link_status", "amount_source"]], "w_af", f"{ctx.c.key}_verified_wins")
    miss = W_[~W_["award_total"].gt(0)]
    if len(miss):
        st.warning(f"{len(miss)} win(s) have no amount: " + ", ".join(miss["award_piid"].astype(str)) + ". The check table "
                   "below shows every row read from the award file for them. Usually the export has no amount column the "
                   "app recognizes, or the amount sits only on a row for another company name.")
    pr = af.get("parsed")
    if pr is not None and len(pr):
        with st.expander(f"Award file check: {len(pr)} contracts read, amount used and where it came from", expanded=bool(len(miss))):
            st.dataframe(pr, hide_index=True, **W)
            rows = af.get("parsed_rows")
            if rows is not None and len(rows):
                st.caption("Every file row read (base award and modifications):")
                st.dataframe(rows, hide_index=True, **W)
    off = ctx.m_full[ctx.m_full["status"].isin(["Won - not in award file", "Won - same award as another bid"])]
    if len(off):
        with st.expander(f"{len(off)} bid rows the dashboard marked Won that are not counted (not in the award file, or a "
                         "second row for the same award)"):
            table(off[["bid_id", "sol_no", "title", "agency", "bidder", "our_price", "award_piid", "status",
                       "award_link_status"]], "w_nf", f"{ctx.c.key}_wins_not_counted")


def wins(ctx):
    header(ctx, "3. Company win intelligence", "Where and why we win. Patterns are observed associations, not verified causes.")
    m, k = ctx.m, ctx.k
    award_file_section(ctx)
    st.markdown("#### 🏆 Winning formula (strongest data-backed patterns)")
    wf = insights.winning_formula(m)
    if wf:
        for f in wf:
            st.markdown(f"- {f['text']}")
    else:
        st.info(f"No segment with at least {insights.MIN_SEGMENT} decided bids beats the company win rate by 5+ points yet.")
    st.caption("Correlation only: these segments won more often in our records. Debriefs are needed to establish why.")
    st.markdown("#### ✅ Why we win (reason for every won bid)")
    wt = kpi.theme_table(m, "win_theme", "won")
    if len(wt):
        chart(CH.hbar(wt, "Bids", "win_theme", f"Top win reason: {wt.iloc[0]['win_theme']} ({pct(wt.iloc[0]['% of bids'])} of wins)",
                      k["won"], "won bids", color=CH.WON, units="wins"), "w_theme")
        table(wt, "w_theme_t", f"{ctx.c.key}_why_we_win")
    else:
        st.info("No won bids in the current filters.")
    factor_section(ctx, "w")
    c1, c2 = st.columns(2)
    for col, by, lab in [(c1, "naics", "NAICS"), (c2, "agency", "agency")]:
        g = _top_win_table(m, by)
        with col:
            chart(CH.hbar(g, "Won", by, f"Top {lab}: {g.iloc[0][by]} with {int(g.iloc[0]['Won'])} wins" if len(g) else f"Wins by {lab}",
                          k["decided"], color=CH.WON, units="wins"), f"w_{by}")
    c3, c4 = st.columns(2)
    for col, by, lab in [(c3, "set_aside", "set-aside"), (c4, "product_category", "product category")]:
        g = _top_win_table(m, by)
        with col:
            chart(CH.hbar(g, "Won", by, f"Most wins by {lab}: {g.iloc[0][by]}" if len(g) else f"Wins by {lab}",
                          k["decided"], color=CH.WON, units="wins"), f"w_{by}")
    for by, lab in [("brand", "Brand")]:
        g = _top_win_table(m, by)
        if not len(g):
            st.info(f"{lab}: Not Available. No named brand with wins in this view.")
    st.markdown("#### Win rate by bid characteristic")
    dims = [("value_band", M.VALUE_BANDS, "contract value band"), ("competition_level", M.COMP_LEVELS, "competition level"),
            ("window_band", M.WINDOW_BANDS, "response window"),
            ("incumbent_status", ["Yes (we won here before)", "No (first win at this office)", "Yes (winner is regular supplier here)",
                                  "No (winner not regular here)"], "incumbent / office history")]
    cols = st.columns(2)
    for i, (by, order, lab) in enumerate(dims):
        g = kpi.ordered(kpi.group(m[m["decided"]], by), by, order + ["Unknown"])
        g = g[g["Decided"] > 0]
        known = g[g[by].ne("Unknown")]
        with cols[i % 2]:
            if not len(known):
                st.info(f"Win rate by {lab}: Not Available (field not recorded yet).")
                continue
            best = known.sort_values("Win rate", ascending=False).iloc[0]
            chart(CH.winloss_bars(g, by, f"By {lab}: best is {best[by]} ({pct(best['Win rate'])} win rate, n={int(best['Decided'])})",
                                  int(g["Decided"].sum())), f"w_dim_{by}")
    mg = m[m["decided"] & m["margin_pct"].notna()].copy()
    if len(mg):
        mg["Margin band"] = pd.cut(mg["margin_pct"], [-100, 5, 10, 15, 20, 30, 100],
                                   labels=["<5%", "5–10%", "10–15%", "15–20%", "20–30%", "30%+"]).astype(str)
        g = kpi.ordered(kpi.group(mg, "Margin band"), "Margin band", ["<5%", "5–10%", "10–15%", "15–20%", "20–30%", "30%+"])
        chart(CH.winloss_bars(g, "Margin band", "Win rate by estimated margin band", int(g["Decided"].sum())), "w_margin")
    st.markdown("#### Highest-value contracts won")
    w = m[m["won"]].sort_values("awarded_value", ascending=False).head(15)
    table(w[["sol_no", "title", "agency", "naics", "bidder", "awarded_value", "our_price", "offers_received", "set_aside",
             "brand", "win_theme", "win_reason", "award_date"]], "w_top", f"{ctx.c.key}_top_wins")
    st.markdown("#### Repeat buyers")
    rb = m[m["won"]].groupby("office").agg(Wins=("bid_id", "size"), Value=("awarded_value", "sum")).query("Wins >= 2")
    table(rb.sort_values("Wins", ascending=False).reset_index(), "w_rep", f"{ctx.c.key}_repeat_buyers")


# =====================================================================================================
# 4. Loss analysis
# =====================================================================================================
LOSS_DIMS = [("loss_code", "Primary loss reason"), ("bidder", "Bidder"), ("team_lead", "Team lead"), ("naics", "NAICS"),
             ("agency", "Agency"), ("set_aside", "Set-aside"), ("winning_company", "Competitor"), ("brand", "Brand"),
             ("product_category", "Product category"), ("value_band", "Contract value"),
             ("competition_level", "Competition level"),
             ("incumbent_status", "Incumbent status")]


def beyond_price(ctx):
    """For higher-priced losses and near misses: what else (besides price) worked against us."""
    m, k = ctx.m, ctx.k
    st.markdown("#### 🔎 Beyond price: what else cost us the award")
    st.caption("Each reason is based on a data point (winner history at the office, brand-name notice, set-aside, contract "
               "size, amendment, response window, offers). A bid can have several.")
    hi = m["price_position"].eq("HIGHER") & ~m["near_miss"]
    nm = m["near_miss"]
    c1, c2 = st.columns(2)
    for col, mask, lab, key in [(c1, hi, "we were 5%+ higher", "bp_hi"), (c2, nm, "near misses (<5% higher)", "bp_nm")]:
        t = kpi.other_reason_table(m, mask)
        n = int((m["lost"] & mask).sum())
        with col:
            if len(t):
                chart(CH.hbar(t, "Lost bids", "Reason", f"When {lab}: {t.iloc[0]['Reason']} on {int(t.iloc[0]['Lost bids'])} of {n}",
                              n, "lost bids", color=CH.NEAR if key == "bp_nm" else CH.LOST, units="lost bids"), key)
            else:
                st.info(f"No other reasons recorded for losses where {lab} ({n} bids).")
    L = m[m["lost"] & m["price_position"].eq("HIGHER")]
    if len(L):
        fx = L["price_fix"].str.split(":").str[0].value_counts()
        st.markdown(f"- Higher-priced losses winnable with a smaller markup: **{int(fx.get('Markup issue', 0))}**; "
                    f"needed a cheaper supplier: **{int(fx.get('Sourcing issue', 0))}**; supplier cost not recorded: "
                    f"**{int(sum(v for i, v in fx.items() if i.startswith('Needed')))}**.")
        table(L.sort_values("price_gap_pct")[["sol_no", "agency", "bidder", "our_price", "award_total", "price_gap_pct",
                                              "winning_company", "loss_reason", "other_loss_reasons", "price_fix"]],
              "bp_tab", f"{ctx.c.key}_higher_price_losses_beyond_price")


def losses(ctx):
    header(ctx, "4. Company loss intelligence",
           "Every lost bid has a reason built from our data (price gap, offers, winner history, set-aside, notice text, "
           "supplier cost). Every reason is confirmed from our data; 'evidence strength' says how strong the signal is "
           "(Strong = direct price/offer/winner evidence; Moderate = best fit when prices cannot be compared).")
    m, k = ctx.m, ctx.k
    L = m[m["lost"]]
    a, b, c, d, e, f = st.columns(6)
    a.metric("Losses", num(k["lost"]))
    b.metric("Submitted value lost", money(k["lost_submitted_value"]))
    c.metric("Reasons confirmed from data", num(k["confirmed_losses"]))
    d.metric("Strong evidence", num(k["likely_losses"]))
    e.metric("Moderate evidence", num(k["possible_losses"]))
    f.metric("Near misses", num(k["near_misses"]))
    st.caption("Lost submitted value is what we bid, not guaranteed lost revenue.")
    lt = kpi.loss_table(m, "loss_code")
    c1, c2 = st.columns([3, 2])
    with c1:
        chart(CH.hbar(lt, "Losses", "loss_code", f"{lt.iloc[0]['loss_code']} accounts for {pct(lt.iloc[0]['% of losses'])} of losses"
                      if len(lt) else "Loss reasons", k["lost"], "lost bids", colors=CH.LOSS_COLORS, units="lost bids"), "l_code")
    with c2:
        cf = L["evidence_strength"].value_counts()
        chart(CH.donut(list(cf.index), list(cf.values),
                       [{"Strong": CH.WON, "Moderate": CH.BLUE}.get(x, CH.GRAY) for x in cf.index],
                       f"All {len(L)} loss reasons confirmed from data; {cf.get('Strong', 0)} with strong evidence",
                       len(L), "lost bids"), "l_conf")
    st.markdown("#### ❌ Why we lose (specific reason themes)")
    lth = kpi.theme_table(m, "loss_theme", "lost")
    if len(lth):
        chart(CH.hbar(lth, "Bids", "loss_theme", f"Top loss reason: {lth.iloc[0]['loss_theme']} ({pct(lth.iloc[0]['% of bids'])} of losses)",
                      k["lost"], "lost bids", color=CH.LOST, units="lost bids"), "l_theme")
    factor_section(ctx, "l")
    beyond_price(ctx)
    with st.expander("Loss reason definitions (what each code covers)"):
        st.markdown("""
- **PRICE**: confirmed unfavorable price evaluation; comparable price above winner; insufficient supplier discounts; uncompetitive cost; excessive markup; freight/extra costs.
- **COMPLIANCE**: spec mismatch; missing documents/certifications; incomplete quote; packaging/delivery mismatch; unacceptable alternate; submission noncompliance.
- **OUTSIDE JURISDICTION**: SDVOSB / WOSB / HUBZone / 8(a) set-asides (we compete as Small Business); registration; OEM authorization; regulatory eligibility; mandatory qualification.
- **INCUMBENT**: confirmed incumbent advantage; existing relationship; past-performance advantage; infrastructure/compatibility.
- **VENDOR**: supplier late/no quote; wrong product; delivery; availability; documentation; uncompetitive supplier terms.
- **UNKNOWN**: insufficient award information; no CO feedback; no reliable evidence.

Every reason is **confirmed from our data**. **Evidence strength**: Strong = direct signal (price gap, offers, winner history, supplier cost); Moderate = best fit when prices cannot be compared.""")
    st.markdown("#### Loss breakdown")
    dim = st.selectbox("Break losses down by", [lab for _, lab in LOSS_DIMS], key="l_dim")
    by = dict((lab, col) for col, lab in LOSS_DIMS)[dim]
    t = kpi.loss_table(m, by)
    if len(t):
        chart(CH.hbar(t, "Losses", by, f"Most losses by {dim.lower()}: {t.iloc[0][by]} ({int(t.iloc[0]['Losses'])})",
                      k["lost"], "lost bids", color=CH.LOST, units="lost bids"), f"l_dim_{by}")
    table(t, f"l_tab_{by}", f"{ctx.c.key}_losses_by_{by}")
    mo = L.groupby("month").size().rename("Losses").reset_index()
    chart(CH.vbar(mo, "month", "Losses", "Losses by month", len(L), "lost bids", color=CH.LOST, units="lost bids"), "l_month")
    st.markdown("#### All lost bids")
    table(L[["bid_id", "sol_no", "bidder", "agency", "naics", "our_price", "award_total", "price_gap_pct", "price_position",
             "winning_company", "offers_received", "brand", "loss_code", "loss_theme", "loss_reason", "bid_factors", "loss_confidence", "evidence_source", "corrective_action"]],
          "l_all", f"{ctx.c.key}_lost_bids", height=400)
    st.caption("'dashboard_hints' are the bid dashboard's automatic hypotheses; they are shown as secondary factors, never as confirmed reasons.")


# =====================================================================================================
# 5. Price competitiveness
# =====================================================================================================
def price(ctx):
    header(ctx, "5. Price competitiveness & lower-priced loss analysis",
           "Only comparable prices are used: single awardee, no scope/financial conflict, both prices known.")
    m, k = ctx.m, ctx.k
    L = m[m["lost"]]
    pt = kpi.price_position_table(m)
    colors = {"Our price was higher": CH.LOST, "Our price was lower": CH.PURPLE, "Prices were equal": CH.NEAR}
    cols = st.columns(4)
    for i, r in pt.head(4).reset_index(drop=True).iterrows():
        cols[i].metric(r["Category"], f"{int(r['Lost bids']):,} ({pct(r['% of losses'])})")
    miss = pt[~pt["Category"].isin(colors)]
    chart(CH.hbar(pt, "Lost bids", "Category", (f"{int(miss['Lost bids'].sum())} losses cannot be compared: "
                  + ", ".join(f"{c.lower()} {int(n)}" for c, n in zip(miss["Category"], miss["Lost bids"])))
                  if len(miss) else "Every loss has both prices", len(L), "lost bids", color=CH.GRAY, sort=False,
                  units="lost bids"), "p_avail")
    table(pt, "p_avail_t", f"{ctx.c.key}_price_comparison")
    chart(CH.price_scatter(m, f"{k['lower_priced_losses']} lost bids sit below the equal-price line (we were cheaper)"), "p_scatter")
    st.markdown("#### Higher-priced losses by gap band")
    gb = kpi.gap_bands(m)
    chart(CH.hbar(gb, "Lost bids", "Gap band", f"{int(gb['Lost bids'].iloc[0])} higher-priced losses were within 5%",
                  int(gb["Lost bids"].sum()), "higher/equal-priced comparable losses", color=CH.LOST, sort=False, units="lost bids"),
          "p_bands")
    table(gb, "p_bands_t", f"{ctx.c.key}_price_gap_bands")
    st.markdown("#### Could a markup cut alone have matched the winner?")
    rp = kpi.price_reduction(m)
    if len(rp):
        fx = rp["fix"].value_counts()
        a, b, c = st.columns(3)
        a.metric("Markup cut alone could match", num(fx.get("Markup cut alone could match", 0)))
        b.metric("Supplier cost cut required", num(fx.get("Supplier cost cut required", 0)))
        c.metric("Cost unknown", num(fx.get("Cost unknown", 0)))
        st.caption("We never recommend bidding below cost or relaxing compliance. 'Supplier cost cut required' = our cost "
                   "alone was at or above the winning price.")
        table(rp[["sol_no", "bidder", "naics", "our_price", "award_total", "price_gap_pct", "procurement_cost",
                  "required_reduction", "margin_at_winning", "cost_cut_needed", "profit_at_winning", "fix"]].rename(columns={
            "required_reduction": "Required price reduction $", "margin_at_winning": "Margin at winning price %",
            "cost_cut_needed": "Min. cost reduction $", "profit_at_winning": "Profit at winning price $"}),
            "p_red", f"{ctx.c.key}_price_reduction_analysis", height=380)
    st.markdown("#### 🔎 Lower-priced losses (we were cheaper but did not win)")
    lp = L[L["lower_priced_loss"]]
    a, b, c, d = st.columns(4)
    a.metric("Lower-priced losses", num(len(lp)))
    b.metric("% of comparable losses", pct(len(lp) / max(k["comparable_losses"], 1) * 100))
    c.metric("Submitted value", money(lp["our_price"].sum(min_count=1)))
    d.metric("Avg price advantage", pct(-lp["price_gap_pct"].mean(), 1))
    if len(lp):
        c1, c2, c3 = st.columns(3)
        for col, by, lab in [(c1, "winning_company", "winners"), (c2, "agency", "agencies"), (c3, "naics", "NAICS")]:
            g = lp[by].value_counts().head(8).rename("n").reset_index()
            with col:
                chart(CH.hbar(g, "n", by, f"Top {lab}", len(lp), "lower-priced losses", color=CH.PURPLE), f"p_lp_{by}")
        st.markdown("**Potential explanations to check (not verified):** technical acceptability, delivery terms, product "
                    "compliance, OEM authorization, past performance, best-value tradeoff, eligibility, documentation, "
                    "incumbent status, different scope/quantity, price comparability.")
        st.markdown("**Management investigation queue**")
        table(reports.investigation_queue(m), "p_queue", f"{ctx.c.key}_lower_priced_investigation_queue", height=380)


# =====================================================================================================
# 6. Near misses
# =====================================================================================================
def near_miss(ctx):
    header(ctx, "6. Near-miss & recoverable opportunity analysis",
           "Near miss = lost, comparable price 0% to under 5% above the winner. Negative gaps are excluded (see Price page).")
    m, k = ctx.m, ctx.k
    nm = m[m["near_miss"]]
    rp = kpi.price_reduction(nm) if len(nm) else nm
    a, b, c, d, e = st.columns(5)
    a.metric("Near misses", num(k["near_misses"]))
    a.caption(f"{pct(k['near_miss_share'])} of losses")
    b.metric("Near-miss value (our price)", money(k["near_miss_value"]))
    c.metric("Avg / median gap", f"{pct(nm['price_gap_pct'].mean(), 1)} / {pct(nm['price_gap_pct'].median(), 1)}")
    d.metric("Smallest gap", pct(nm["price_gap_pct"].min(), 2))
    e.metric("Total reduction to match", money(nm["price_diff"].sum(min_count=1)))
    if len(rp):
        prof = int((rp["margin_at_winning"] > 0).sum())
        st.metric("Near misses still profitable at the winning price (cost known)", f"{prof} of {int(rp['procurement_cost'].notna().sum())}")
        st.caption(f"Average estimated margin at the winning price: {pct(rp['margin_at_winning'].mean(), 1)}")
    st.caption(f"Exact-price losses (subgroup): {k['exact_price_losses']}.")
    bands = pd.cut(nm["price_gap_pct"], [0, 1, 2, 3, 4, 5], right=False, labels=M.NEAR_BANDS).value_counts()
    bands = bands.reindex(M.NEAR_BANDS).fillna(0).rename("n").reset_index().rename(columns={"price_gap_pct": "band", "index": "band"})
    bands.columns = ["band", "n"]
    c1, c2 = st.columns(2)
    with c1:
        chart(CH.vbar(bands, "band", "n", f"{int(bands['n'].iloc[0])} losses within 1% of the winner", len(nm), "near misses",
                      color=CH.NEAR, units="lost bids"), "nm_bands")
    with c2:
        top = nm.sort_values("price_gap_pct").head(10)
        top = top.assign(label=top["sol_no"] + " · " + top["bidder"].replace("", "Unattributed"))
        chart(CH.hbar(top, "price_gap_pct", "label", "Top 10 closest lost bids", len(nm), "near misses", color=CH.NEAR,
                      text_fmt="{:.2f}%", sort=False, units="% gap").update_yaxes(autorange="reversed"), "nm_top")
    table(reports.near_miss_table(m), "nm_tab", f"{ctx.c.key}_near_misses")
    st.markdown("#### Recoverable opportunity simulation — HYPOTHETICAL")
    st.warning("Hypothetical pricing scenario: shows how many historical price gaps a cut would have closed. "
               "It does NOT mean those bids would have been won.")
    sc = kpi.scenario(m)
    chart(CH.vbar(sc, "Price cut", "Gaps closed", "Historical gaps closed by price-cut level", k["comparable_losses"],
                  "comparable losses", color=CH.NEAR, units="lost bids"), "nm_scen")
    table(sc, "nm_scen_t", f"{ctx.c.key}_price_scenarios")


# =====================================================================================================
# 7. Competitors
# =====================================================================================================
def competitors(ctx):
    header(ctx, "7. Competitor intelligence center",
           "Built only from bids we lost where the winner is known. Company names are normalized (case, punctuation, LLC/INC). "
           "We never assume a competitor bid on solicitations we won.")
    m = ctx.m
    co = kpi.competitors(m, top=0)
    if not len(co):
        st.info("No competitor wins in this view.")
        return
    top = co.head(10)
    c1, c2 = st.columns(2)
    with c1:
        chart(CH.hbar(top, "Wins against us", "Competitor", f"{top.iloc[0]['Competitor']} beat us most often",
                      int(m["lost"].sum()), "lost bids", color=CH.PURPLE, units="wins against us"), "co_n")
    with c2:
        tv = co.sort_values("Award value", ascending=False).head(10)
        chart(CH.hbar(tv, "Award value", "Competitor", f"{tv.iloc[0]['Competitor']} won the most value from us",
                      int(m["lost"].sum()), "lost bids", color=CH.PURPLE, text_fmt="${:,.0f}", units="USD"), "co_v")
    adv = top.dropna(subset=["Avg gap % (our price vs theirs)"])
    chart(CH.hbar(adv, "Avg gap % (our price vs theirs)", "Competitor", "Average price gap vs top competitors (+ = we were higher)",
                  int(adv["Comparable"].sum()), "comparable losses", color=CH.PURPLE, text_fmt="{:+.1f}%", units="% gap"), "co_gap")
    table(top.drop(columns=["key"]), "co_tab", f"{ctx.c.key}_competitors")
    c3, c4 = st.columns(2)
    with c3:
        chart(CH.heatmap(m, "winning_company", "naics", "Where top competitors beat us: NAICS"), "co_hm_n")
    with c4:
        chart(CH.heatmap(m, "winning_company", "agency", "Where top competitors beat us: agency"), "co_hm_a")
    chart(CH.heatmap(m[m["bidder"].ne("")], "winning_company", "bidder", "Which bidders lose to which competitors"), "co_hm_b")
    st.markdown("#### Competitor profile")
    pick = st.selectbox("Competitor", co["Competitor"], key="co_pick")
    r = co[co["Competitor"].eq(pick)].iloc[0]
    g = m[m["lost"] & m["competitor_key"].eq(r["key"])]
    a, b, c, d = st.columns(4)
    a.metric("Wins against us", int(r["Wins against us"]))
    b.metric("Award value", money(r["Award value"]))
    c.metric("Near misses vs them", int(r["Near misses"]))
    d.metric("Lower-priced losses vs them", int(r["Lower-priced losses"]))
    st.markdown(f"**Verified identity:** {pick} · UEI: {r['UEI']} · CAGE: Not Available · Name variants seen: "
                f"{', '.join(sorted(set(g['winning_company'])))}")
    st.markdown(f"**Strongest observed segments:** NAICS {r['Top NAICS']} · Agencies {r['Top agencies']} · "
                f"Products {r['Top products']} · Set-asides {r['Top set-asides']}")
    st.markdown(f"**Our pricing vs them:** average gap {pct(r['Avg gap % (our price vs theirs)'], 1)} on "
                f"{int(r['Comparable'])} comparable losses.")
    st.markdown("**Documented competitive advantages:** Not Available (no documented evidence entered). "
                "Capabilities, supplier relationships and certifications are not inferred.")
    gaps = g["price_gap_pct"].dropna()
    if len(gaps):
        chart(CH.histogram(gaps, f"Our price gap vs {pick}", color=CH.PURPLE), "co_hist")
    st.markdown("**Recommended response:** " + (
        "price-benchmark their awards in these NAICS before bidding" if r["Avg gap % (our price vs theirs)"] > 0 else
        "we were often cheaper: request debriefs to learn the non-price factor" if pd.notna(r["Avg gap % (our price vs theirs)"])
        else "collect comparable award prices first"))
    st.dataframe(g[["sol_no", "item", "agency", "naics", "our_price", "award_total", "price_gap_pct", "award_date", "award_url"]],
                 hide_index=True, **W,
                 column_config={"award_url": st.column_config.LinkColumn(display_text="source")})


# =====================================================================================================
# 8. NAICS
# =====================================================================================================
def naics(ctx):
    header(ctx, "8. NAICS market intelligence")
    m = ctx.m
    with st.expander("Classification thresholds (management decision rules)"):
        r1, r2, r3 = st.columns(3)
        rules = {"min_decided": r1.number_input("Min decided bids", 1, 100, 5, key="n_min"),
                 "prioritize_pp": r2.number_input("PRIORITIZE: points above company win rate", 0.0, 50.0, 10.0, key="n_pp"),
                 "recoverable_share": r3.number_input("IMPROVE: % of losses that are near/lower-priced", 0.0, 100.0, 25.0, key="n_rec")}
    cl = insights.classify_naics(m, rules)
    if not len(cl):
        st.info("No NAICS data.")
        return
    st.caption("NAICS descriptions show the 2-digit sector only (the bid dashboard data has no 6-digit titles).")
    chart(CH.bubble(cl, f"{int(cl['Class'].eq('PRIORITIZE').sum())} NAICS to prioritize; "
                        f"{int(cl['Class'].eq('SELECTIVE BIDDING').sum())} for selective bidding"), "n_bub")
    el = cl[cl["Decided"] >= rules["min_decided"]]
    views = [("Won", "Top 10 NAICS by wins", CH.WON, el), ("Win rate", "Top 10 NAICS by win rate (eligible)", CH.WON, el),
             ("Lost", "Top 10 NAICS by losses", CH.LOST, cl), ("Lost submitted value", "Top 10 NAICS by lost opportunity value", CH.LOST, cl),
             ("Avg offers", "Most competitive NAICS (avg offers)", CH.PURPLE, el), ("Avg margin %", "Highest-margin NAICS", CH.BLUE, el),
             ("Near misses", "NAICS with most near misses", CH.NEAR, cl), ("Lower-priced losses", "NAICS with most lower-priced losses", CH.PURPLE, cl)]
    cols = st.columns(2)
    for i, (col, title, color, d) in enumerate(views):
        with cols[i % 2]:
            fmt = "{:.1f}%" if "rate" in col else "${:,.0f}" if "value" in col else "{:,.1f}" if "Avg" in col else "{:,.0f}"
            chart(CH.hbar(d[d[col].notna() & (d[col] > 0)], col, "naics", title, int(d["Decided"].sum()), color=color,
                          text_fmt=fmt, max_rows=10), f"n_{i}")
    least = el.sort_values("Avg offers").head(10)
    st.markdown("**Least competitive NAICS (lowest average offers, eligible sample):** " +
                (", ".join(f"{a} ({b:.1f})" for a, b in zip(least["naics"], least["Avg offers"]) if pd.notna(b)) or "Not Available"))
    nonprice = m[m["lost"] & m["loss_code"].isin(["COMPLIANCE", "OUTSIDE JURISDICTION", "INCUMBENT", "VENDOR"])]["naics"].value_counts().head(5)
    st.markdown("**NAICS with frequent documented non-price losses:** " +
                (", ".join(f"{a} ({b})" for a, b in nonprice.items()) or "None documented yet"))
    table(cl, "n_tab", f"{ctx.c.key}_naics_performance", height=420)


# =====================================================================================================
# 9. Competition & offers
# =====================================================================================================
def competition(ctx):
    header(ctx, "9. Competition & offers received analysis",
           "Offers received come from USAspending. Historical offer counts may not repeat on future solicitations.")
    m, k = ctx.m, ctx.k
    g = kpi.ordered(kpi.group(m, "offer_band"), "offer_band", M.OFFER_BANDS + ["Unknown"])
    g = g[g["Bids"] > 0]
    chart(CH.winloss_bars(g, "offer_band", "Win rate by number of offers received", int(g["Decided"].sum())), "c_bands")
    extra = []
    for _, r in g.iterrows():
        x = m[m["offer_band"].eq(r["offer_band"])]
        extra.append({"offer_band": r["offer_band"], "Avg contract value": x["our_price"].mean(),
                      "Top agencies": ", ".join(x["agency"].value_counts().head(2).index),
                      "Top NAICS": ", ".join(x["naics"].value_counts().head(2).index)})
    table(g.merge(pd.DataFrame(extra), on="offer_band"), "c_tab", f"{ctx.c.key}_competition_bands")
    st.markdown("#### Single-offer opportunities")
    s = m[m["single_offer"]]
    sd = s[s["decided"]]
    a, b, c, d, e = st.columns(5)
    a.metric("Single-offer bids", num(len(s)))
    b.metric("Wins", num(int(sd["won"].sum())))
    c.metric("Losses", num(int(sd["lost"].sum())))
    d.metric("Single-offer win rate", pct(k["single_offer_win_rate"]),
             f"{(k['single_offer_win_rate'] - k['win_rate']):+.0f} pts vs overall" if pd.notna(k["single_offer_win_rate"]) and pd.notna(k["win_rate"]) else None)
    e.metric("Award value", money(sd["awarded_value"].sum(min_count=1)))
    if len(sd):
        cc = st.columns(3)
        for col, by in zip(cc, ["agency", "naics", "set_aside"]):
            with col:
                t = kpi.group(sd, by).sort_values("Decided", ascending=False).head(8)
                chart(CH.winloss_bars(t, by, f"Single-offer bids by {by.replace('_', '-')}", len(sd), horizontal=True), f"c_s_{by}")
    sl = s[s["lost"]]
    if len(sl):
        st.error(f"{len(sl)} bids report ONE offer received, yet we lost. Possible data inconsistency, ineligible/uncounted "
                 "submission, scope mismatch, or a different offer-count definition. Investigate; the reason is not assumed.")
        table(sl[["bid_id", "sol_no", "bidder", "agency", "our_price", "award_total", "winning_company", "award_piid",
                  "sol_url", "award_url"]], "c_sl", f"{ctx.c.key}_single_offer_losses")
    st.markdown("#### Most competitive bids")
    hi = m[m["decided"]].sort_values("offers_received", ascending=False).head(20)
    table(hi[["sol_no", "offers_received", "status", "set_aside", "value_band", "brand", "product_category", "window_band",
              "agency", "naics", "bidder", "award_total", "price_gap_pct", "loss_code"]], "c_hi", f"{ctx.c.key}_most_competitive")
    st.markdown("#### Low-competition (1–3 offers) vs company average")
    lo = m[m["competition_level"].eq("Low (1–3)")]
    kl = kpi.kpis(lo)
    comp = pd.DataFrame({"Measure": ["Win rate %", "Avg awarded value", "Avg gap % on losses", "Avg est. margin %"],
                         "Low competition": [kl["win_rate"], kl["avg_win_value"], kl["avg_gap"], kl["avg_margin"]],
                         "Company": [k["win_rate"], k["avg_win_value"], k["avg_gap"], k["avg_margin"]]})
    comp["Difference"] = comp["Low competition"] - comp["Company"]
    st.dataframe(comp, hide_index=True, **W)
    n_note(kl["decided"], what="low-competition decided bids")


# =====================================================================================================
# 10. Agency & set-aside
# =====================================================================================================
def agency(ctx):
    header(ctx, "10. Agency & set-aside performance")
    m = ctx.m
    lvl = st.radio("Level", ["agency", "department", "office", "set_aside"], horizontal=True,
                   format_func=lambda x: {"agency": "Federal agency", "department": "Department / sub-tier",
                                          "office": "Contracting office", "set_aside": "Set-aside type"}[x], key="a_lvl")
    mind = st.slider("Minimum decided bids", 1, 30, 5, key="a_min")
    g = kpi.group(m, lvl, min_decided=mind, drop_unknown=True)
    if not len(g):
        st.info("No group meets the minimum sample.")
        return
    c1, c2 = st.columns(2)
    with c1:
        best = g.sort_values("Win rate", ascending=False)
        chart(CH.hbar(best, "Win rate", lvl, f"Best: {best.iloc[0][lvl]} ({pct(best.iloc[0]['Win rate'])})", int(g["Decided"].sum()),
                      color=CH.WON, text_fmt="{:.1f}%", units="% win rate", benchmark=ctx.k["win_rate"],
                      bench_label=f"Company {pct(ctx.k['win_rate'])}"), "a_best")
    with c2:
        val = g.sort_values("Awarded value", ascending=False)
        chart(CH.hbar(val[val["Awarded value"] > 0], "Awarded value", lvl, "Most awarded value", int(g["Decided"].sum()),
                      color=CH.WON, text_fmt="${:,.0f}", units="USD"), "a_val")
    c3, c4 = st.columns(2)
    with c3:
        chart(CH.hbar(g[g["Lower-priced losses"] > 0], "Lower-priced losses", lvl, "Lower-priced losses by " + lvl.replace("_", "-"),
                      int(g["Decided"].sum()), color=CH.PURPLE), "a_lp")
    with c4:
        chart(CH.hbar(g.dropna(subset=["Avg offers"]), "Avg offers", lvl, "Average offers received (lower = less competition)",
                      int(g["Decided"].sum()), color=CH.BLUE, text_fmt="{:.1f}"), "a_off")
    table(g, "a_tab", f"{ctx.c.key}_{lvl}_performance")
    st.markdown("#### NAICS × agency win-rate heatmap")
    d = m[m["decided"]]
    top_a = d["agency"].value_counts().head(8).index
    top_n = d["naics"].value_counts().head(10).index
    p = d[d["agency"].isin(top_a) & d["naics"].isin(top_n)].pivot_table(index="naics", columns="agency", values="won",
                                                                       aggfunc="mean") * 100
    if len(p):
        import plotly.graph_objects as go
        fig = go.Figure(go.Heatmap(z=p.values, x=list(p.columns), y=list(p.index), colorscale=[[0, "#fdecec"], [1, CH.WON]],
                                   text=np.where(np.isnan(p.values), "", np.round(p.values).astype("float").astype(str)),
                                   texttemplate="%{text}", hovertemplate="NAICS %{y} · %{x}: %{z:.1f}% win rate<extra></extra>"))
        fig.update_yaxes(type="category")
        chart(CH.finish(fig, "Win rate % by NAICS and agency", len(d), units="% win rate"), "a_hm")
    st.markdown("#### Agency-specific recommendations")
    k = ctx.k
    for _, r in g.sort_values("Decided", ascending=False).head(8).iterrows():
        if r["Win rate"] >= k["win_rate"] + 10:
            txt = "prioritize: win rate well above company average"
        elif r["Lower-priced losses"] >= 2:
            txt = "request debriefs: repeated losses despite lower price"
        elif r["Near misses"] >= 2:
            txt = "tighten pricing: repeated near misses"
        elif r["Win rate"] < k["win_rate"] - 10:
            txt = "bid selectively: win rate well below company average"
        else:
            txt = "maintain: performance near company average"
        st.markdown(f"- **{r[lvl]}** ({int(r['Won'])}/{int(r['Decided'])} won, {pct(r['Win rate'])}): {txt}.")


# =====================================================================================================
# 11. Brand / product / vendor / operations
# =====================================================================================================
def operations(ctx):
    header(ctx, "11. Brand, product, vendor & operational intelligence",
           "Correlations only. Brand and product type are derived from the item, notice and award text.")
    m = ctx.m
    dims = [("window_band", M.WINDOW_BANDS, "Solicitation response window"), ("value_band", M.VALUE_BANDS, "Contract value band")]
    for by, order, lab in dims:
        g = kpi.ordered(kpi.group(m, by), by, order + ["Unknown"])
        g = g[g["Bids"] > 0]
        known = int(g.loc[g[by].ne("Unknown"), "Bids"].sum()) if len(g) else 0
        st.markdown(f"#### {lab}")
        if known == 0:
            st.info(f"{lab}: Not Available for any bid in this view.")
            continue
        chart(CH.winloss_bars(g, by, f"Win rate by {lab.lower()}", int(g["Decided"].sum())), f"o_{by}")
        st.dataframe(g[[by, "Bids", "Decided", "Won", "Lost", "Win rate", "Near misses", "Avg gap %", "Avg margin %"]],
                     hide_index=True, **W)
    st.markdown("#### Brand and product performance")
    bs = m["brand_source"].replace("", "Not found").value_counts()
    ps = m["product_type_source"].replace("", "Not found").value_counts()
    st.caption("Maker named for " + f"{int((~m['brand'].astype(str).str.startswith('Generic')).sum()):,} of {len(m):,} bids; the rest are labelled 'Generic – <product type>' (commodity buys) (" +
               ", ".join(f"{k}: {v:,}" for k, v in bs.items()) + "). Product type for " +
               f"{len(m):,} bids (" + ", ".join(f"{k}: {v:,}" for k, v in ps.items()) +
               "). A maker is shown when it is named in our item, the SAM.gov notice or the award description; "
               "otherwise the buy is labelled by what was bought. Correct any value in Master table → Fill in.")
    c1, c2 = st.columns(2)
    for col, by in [(c1, "brand"), (c2, "product_category")]:
        g = kpi.group(m, by, min_decided=3, drop_unknown=True)
        with col:
            if not len(g):
                st.info(f"{by.replace('_', ' ').title()}: Not Available (fewer than 3 decided bids per value).")
                continue
            chart(CH.winloss_bars(g.sort_values("Decided", ascending=False).head(12), by,
                                  f"Win/loss by {by.replace('_', ' ')}", int(g["Decided"].sum()), horizontal=True), f"o_{by}_wl")
            st.markdown("**Highest margins:** " + ", ".join(f"{a} ({pct(b, 1)})" for a, b in
                                                            g.sort_values("Avg margin %", ascending=False).head(3)[[by, "Avg margin %"]].values))
            st.markdown("**Most near misses:** " + (", ".join(f"{a} ({int(b)})" for a, b in g[g["Near misses"] > 0].sort_values(
                "Near misses", ascending=False).head(3)[[by, "Near misses"]].values) or "none"))
            uncompetitive = g[g["Avg gap %"] > 10].sort_values("Avg gap %", ascending=False).head(3)
            st.markdown("**Consistently higher-priced (avg gap > 10%):** " + (", ".join(uncompetitive[by]) or "none"))
    comp_issues = m[m["loss_code"].eq("COMPLIANCE")]["product_category"].value_counts().head(5)
    st.markdown("**Product categories with documented compliance losses:** " +
                (", ".join(f"{a} ({b})" for a, b in comp_issues.items()) or "none documented"))


# =====================================================================================================
# 12. Recommendations & bid/no-bid
# =====================================================================================================
def recommendations(ctx):
    header(ctx, "12. Company recommendations & management action plan",
           "Generated from the metrics on the previous pages. Each row shows its evidence and sample size.")
    m = ctx.m
    mk = insights.mistakes(m)
    st.markdown("#### Top recurring team-wide issues")
    if len(mk):
        for _, r in mk.head(3).iterrows():
            st.markdown(f"- **{r['Issue']}**: {int(r['Bids'])} bids ({r['Evidence']})")
    rc = insights.company_recommendations(m)
    st.markdown("#### Prioritized recommendations")
    if len(rc):
        for _, r in rc.iterrows():
            icon = {"Critical": "🔴", "High": "🟠", "Medium": "🟡", "Low": "⚪"}[r["Priority"]]
            with st.expander(f"{icon} {r['Priority']} — {r['Finding']}"):
                st.markdown(f"**Action:** {r['Corrective action']}  \n**Owner:** {r['Responsible role']} · **Timeline:** {r['Timeline']}  \n"
                            f"**Supporting KPI:** {r['Supporting KPI']} · **Current:** {r['Current']} · **Target:** {r['Proposed target']} · "
                            f"**Sample:** {r['Sample size']}  \n**Expected benefit:** {r['Expected benefit']} · "
                            f"**Measured by:** {r['Measurement']} · **Evidence:** {r['Evidence confidence']}")
        table(rc, "r_tab", f"{ctx.c.key}_recommendations")
    cl = insights.classify_naics(m)
    if len(cl):
        c1, c2 = st.columns(2)
        c1.markdown("**NAICS to prioritize:** " + (", ".join(cl[cl["Class"].eq("PRIORITIZE")]["naics"]) or "none yet"))
        c2.markdown("**NAICS for selective bidding:** " + (", ".join(cl[cl["Class"].eq("SELECTIVE BIDDING")]["naics"]) or "none"))
    ag = kpi.group(m, "agency", min_decided=5, drop_unknown=True)
    if len(ag):
        st.markdown("**Agencies to prioritize:** " + ", ".join(ag[ag["Win rate"] >= ctx.k["win_rate"]].sort_values(
            "Win rate", ascending=False)["agency"].head(5)))
    st.markdown("#### 30 / 60 / 90-day roadmap")
    rm = insights.roadmap(rc)
    cols = st.columns(3)
    for col, (h, items) in zip(cols, rm.items()):
        col.markdown(f"**{h}**")
        for it in items:
            col.markdown(f"- {it}")
    st.divider()
    bid_no_bid(ctx)


def bid_no_bid(ctx):
    st.markdown("### Bid / no-bid decision scorecard")
    st.caption("A management decision rule informed by our history — NOT a calibrated probability of winning. "
               "Mandatory eligibility and compliance failures override the score.")
    m = ctx.m_all[~ctx.m_all["duplicate"]]
    with st.expander("Weights and thresholds"):
        cols = st.columns(4)
        w = {k: cols[i % 4].number_input(k, 0, 100, v, key=f"bw_{i}") for i, (k, v) in enumerate(insights.DEFAULT_WEIGHTS.items())}
        if sum(w.values()) != 100:
            st.warning(f"Weights add up to {sum(w.values())}, not 100. Scores are normalized by the weights used.")
        b1, b2, b3 = st.columns(3)
        bands = {"Strong Bid": b1.number_input("Strong Bid from", 0, 100, 80), "Bid with Review": b2.number_input("Bid with Review from", 0, 100, 65),
                 "Selective Bid": b3.number_input("Selective Bid from", 0, 100, 50)}
    c1, c2, c3 = st.columns(3)
    inp = {"naics": c1.selectbox("NAICS", sorted(m["naics"].unique()), key="bn_n"),
           "agency": c2.selectbox("Agency", sorted(m["agency"].unique()), key="bn_a"),
           "offers": c3.number_input("Expected offers", 1, 50, 4, key="bn_o"),
           "price_vs_winners": c1.number_input("Our expected price vs typical winning price (%; + = higher)", -50.0, 100.0, 0.0, key="bn_p"),
           "window": c3.number_input("Response window (days)", 0, 120, 10, key="bn_w"),
           "margin": c1.number_input("Expected margin %", -20.0, 80.0, 10.0, key="bn_m"),
           "eligible": c2.checkbox("We meet all eligibility requirements (set-aside, registration, OEM)", True, key="bn_e"),
           "compliant": c3.checkbox("All mandatory technical/regulatory requirements confirmed", True, key="bn_c")}
    r = insights.bid_score(m, inp, w, bands)
    a, b = st.columns([1, 3])
    a.metric("Score", "—" if pd.isna(r["score"]) else f"{r['score']:.0f} / 100")
    color = "error" if "No-Bid" in r["label"] else "warning" if "Selective" in r["label"] or "Review" in r["label"] else "success"
    getattr(b, color)(f"**{r['label']}**")
    st.dataframe(pd.DataFrame({"Component": list(r["components"]), "Weight": [w[x] for x in r["components"]],
                               "Score (0-100)": [r["components"][x] for x in r["components"]],
                               "Basis": [r["notes"][x] for x in r["components"]]}), hide_index=True, **W)
    if r["missing"]:
        st.caption("Not scored (missing input or too little history): " + ", ".join(r["missing"]) + ". Their weight is excluded.")
