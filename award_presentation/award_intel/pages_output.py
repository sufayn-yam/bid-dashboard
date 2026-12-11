"""pages_output.py - section 13 (company downloads), 17 (appendix) and 18 (PowerPoint + readiness)."""
from __future__ import annotations

import io
import zipfile
from datetime import date, datetime

import pandas as pd
import streamlit as st

from award_intel.compat import W

from award_intel import charts as CH
from award_intel import deck, insights, kpi, quality, reports
from award_intel import master as M
from award_intel.app import chart, header, is_manager, require_manager, table
from award_intel.fmt import money, num, pct


def _hdr(ctx):
    return reports.header_lines(ctx.c.name, ctx.period, ctx.k, ctx.c.source, ctx.chips)


def _draft(ctx) -> bool:
    return not quality.readiness(ctx.m, ctx.c)["validated"]


def downloads(ctx):
    header(ctx, "13. Company reports & download center",
           "Every file uses the active filters and reporting period. Individual charts download from the camera icon on each chart.")
    m = ctx.m
    if _draft(ctx):
        st.warning("Presentation data is not validated yet: PDFs carry a 'DRAFT — NOT FULLY VALIDATED' watermark.")
    if st.button("Generate all company reports", type="primary"):
        with st.spinner("Building PDF, Excel and chart files ..."):
            st.session_state["co_files"] = build_company_files(ctx)
    f = st.session_state.get("co_files")
    if not f:
        st.info("Click the button to build the files for the current filters.")
        return
    st.caption(f"Built {f['_at']} for: {f['_period']}. Rebuild after changing filters.")
    names = [("exec.pdf", "Company executive summary (PDF)"), ("full.pdf", "Complete company performance report (PDF)"),
             ("workbook.xlsx", "Company analytics workbook (Excel)"), ("kpis.csv", "Company KPIs (CSV)"),
             ("charts_png.zip", "All company charts (PNG)"), ("charts_svg.zip", "All company charts (SVG)"),
             ("competitors.pdf", "Competitor intelligence report (PDF)"), ("naics.pdf", "NAICS performance report (PDF)"),
             ("near_miss.pdf", "Near-miss opportunity report (PDF)"), ("loss.pdf", "Loss intelligence report (PDF)"),
             ("data_quality.csv", "Data quality exception report (CSV)"), ("recommendations.pdf", "Management recommendation report (PDF)"),
             ("bid_no_bid.csv", "Bid/no-bid scorecard reference (CSV)")]
    cols = st.columns(3)
    for i, (key, lab) in enumerate(names):
        cols[i % 3].download_button("⬇ " + lab, f[key], f"{ctx.c.key}_{key}", key=f"dl_{key}")
    st.download_button("⬇ Download ALL company reports (ZIP)", f["all.zip"], f"{ctx.c.key}_company_reports.zip", type="primary")


def build_company_files(ctx) -> dict:
    m, hdr, draft, c = ctx.m, _hdr(ctx), _draft(ctx), ctx.c
    t = reports.company_tables(m)
    out = {"_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "_period": ctx.period}
    out["exec.pdf"] = reports.pdf(f"{c.name} — Executive summary", hdr, reports.exec_summary_sections(m), draft=draft)
    out["full.pdf"] = reports.pdf(f"{c.name} — Company performance report", hdr, reports.company_report_sections(m, ctx.period), draft=draft)
    out["workbook.xlsx"] = reports.excel(t, hdr)
    out["kpis.csv"] = reports.csv(t["KPIs"])
    out["charts_png.zip"] = reports.charts_zip(reports.company_charts(m, ctx.period))
    out["charts_svg.zip"] = reports.charts_zip(reports.company_charts(m, ctx.period, fmt_out="svg"), "svg")
    co = t["Competitors"]
    out["competitors.pdf"] = reports.pdf(f"{c.name} — Competitor intelligence", hdr, [
        {"h": "Competitors that beat us", "table": co.drop(columns=["key"], errors="ignore") if len(co) else co, "rows": 40},
        {"h": "Notes", "p": ["Built only from bids we lost where the winner is known. Names normalized.",
                             "Competitor capabilities and strategies are not inferred."]}], draft=draft)
    out["naics.pdf"] = reports.pdf(f"{c.name} — NAICS performance", hdr, [
        {"h": "NAICS classification", "table": t["NAICS"][["naics", "Decided", "Won", "Win rate", "Bid value", "Near misses",
                                                            "Main loss reason", "Class", "Recommendation"]] if len(t["NAICS"]) else t["NAICS"], "rows": 60}], draft=draft)
    out["near_miss.pdf"] = reports.pdf(f"{c.name} — Near-miss opportunities", hdr, [
        {"h": "Near misses (0% to <5% above the winner)", "table": t["Near misses"], "rows": 60},
        {"h": "Hypothetical price-cut scenarios (not guaranteed wins)", "table": t["Price scenarios"]}], draft=draft)
    out["loss.pdf"] = reports.pdf(f"{c.name} — Loss intelligence", hdr, [
        {"h": "By loss reason", "table": t["Loss by reason"]}, {"h": "By NAICS", "table": t["Loss by NAICS"]},
        {"h": "By agency", "table": t["Loss by agency"]}, {"h": "By bidder", "table": t["Loss by bidder"]},
        {"h": "Lower-priced losses: investigation queue", "table": t["Lower-priced losses"][
            ["sol_no", "bidder", "agency", "our_price", "award_total", "price_gap_pct", "winning_company", "Follow-up"]], "rows": 50}],
        draft=draft)
    out["data_quality.csv"] = reports.csv(t["Exceptions"])
    rc = t["Recommendations"]
    rm = insights.roadmap(rc) if len(rc) else {}
    out["recommendations.pdf"] = reports.pdf(f"{c.name} — Management recommendations", hdr, [
        {"h": "Recurring issues", "table": insights.mistakes(m)},
        {"h": "Recommendations", "table": rc[["Priority", "Finding", "Supporting KPI", "Sample size", "Current", "Proposed target",
                                              "Corrective action", "Responsible role", "Timeline"]] if len(rc) else rc},
        {"h": "30/60/90-day roadmap", "p": [f"{k}: {x}" for k, v in rm.items() for x in v]}], draft=draft)
    w = pd.DataFrame({"Component": list(insights.DEFAULT_WEIGHTS), "Weight %": list(insights.DEFAULT_WEIGHTS.values())})
    w = pd.concat([w, pd.DataFrame({"Component": [f"Band: {k} from {v}" for k, v in insights.DEFAULT_BANDS.items()] +
                                    ["Below 50: No-Bid Recommended", "Eligibility/compliance failure overrides the score"],
                                    "Weight %": [None] * 5})])
    out["bid_no_bid.csv"] = reports.csv(w)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in out.items():
            if not k.startswith("_"):
                z.writestr(f"{c.key}_{k}", v)
    out["all.zip"] = b.getvalue()
    return out


def appendix(ctx):
    header(ctx, "17. Additional analytics & appendix")
    m, k = ctx.m, ctx.k
    a, b, c, d = st.columns(4)
    a.metric("Bids per win", num(k["bids_per_win"], 1))
    b.metric("Cancelled rate", pct(k["cancel_rate"], 1))
    c.metric("No-award rate", pct(k["no_award_rate"], 1))
    d.metric("Pending rate", pct(k["pending_rate"], 1))
    q = m[m["report_date"].notna()].copy()
    q["quarter"] = q["report_date"].dt.to_period("Q").astype(str)
    items = {
        "Win rate by month": kpi.monthly(m),
        "Win rate by quarter": kpi.group(q, "quarter"),
        "Win rate by value band": kpi.ordered(kpi.group(m, "value_band"), "value_band", M.VALUE_BANDS + ["Unknown"]),
        "Win rate by response window": kpi.ordered(kpi.group(m, "window_band"), "window_band", M.WINDOW_BANDS + ["Unknown"]),
        "Incumbent-held bids": kpi.group(m, "incumbent_status"),
        "Days from bid to award (by agency)": m[m["decided"]].groupby("agency")["days_to_award"].agg(["count", "mean", "median"]).reset_index(),
        "Margin by NAICS": m.groupby("naics")["margin_pct"].agg(["count", "mean", "median"]).reset_index(),
        "Margin by product category": m.groupby("product_category")["margin_pct"].agg(["count", "mean", "median"]).reset_index(),
        "Repeat buyers (offices with 2+ wins)": m[m["won"]].groupby("office").size().rename("Wins").reset_index().query("Wins >= 2"),
        "Repeat winning competitors": kpi.competitors(m, top=0).query("`Wins against us` >= 2") if m["lost"].any() else pd.DataFrame(),
        "Brand performance": kpi.group(m, "brand"),
        "High-value lost opportunities": m[m["lost"]].sort_values("our_price", ascending=False).head(25)[
            ["sol_no", "item", "agency", "bidder", "our_price", "award_total", "price_gap_pct", "winning_company", "loss_code"]],
    }
    mo = kpi.monthly(m)
    chart(CH.line(mo, "month", "Win rate", "Win rate by month", k["decided"], benchmark=k["win_rate"]), "ap_wr")
    qq = kpi.group(q, "quarter").sort_values("quarter")
    chart(CH.winloss_bars(qq, "quarter", "Wins and losses by quarter", int(qq["Decided"].sum())), "ap_q")
    miss = q.groupby("quarter")[["bidder", "procurement_cost"]].agg(
        lambda s: (s.eq("") | s.isna()).mean() * 100).reset_index()
    import plotly.graph_objects as go
    fig = go.Figure()
    for col, color in [("bidder", CH.LOST), ("procurement_cost", CH.NEAR)]:
        fig.add_scatter(x=miss["quarter"], y=miss[col], name=f"Missing {col.replace('_', ' ')}", mode="lines+markers",
                        line=dict(color=color, width=2))
    chart(CH.finish(fig, "Missing data trend by quarter", len(q), "bids", units="% of bids missing"), "ap_miss")
    for name, df in items.items():
        with st.expander(name):
            table(df, f"ap_{name}", f"{ctx.c.key}_{name.lower().replace(' ', '_')}")
    st.markdown("#### Calculation definitions")
    st.dataframe(reports.DEFINITIONS, hide_index=True, **W)


def presentation(ctx):
    header(ctx, "18. Automated PowerPoint presentation & readiness")
    m, c = ctx.m, ctx.c
    r = quality.readiness(m, c)
    wf = quality.read_workflow(c)
    st.markdown("#### Presentation readiness")
    a, b, cc, d, e = st.columns(5)
    a.metric("Data completeness", pct(r["completeness"]))
    b.metric("Verified records", f"{r['verified']} / 10", f"{r['mismatches']} mismatches" if r["mismatches"] else None,
             delta_color="inverse")
    cc.metric("Missing bidder", pct(r["missing_bidder_pct"]))
    d.metric("Unresolved price comparisons", num(r["unresolved_price"]))
    e.metric("Missing loss reasons", num(r["missing_loss_reason"]))
    status = "VALIDATED" if r["validated"] else "DRAFT — NOT FULLY VALIDATED"
    (st.success if r["validated"] else st.warning)(
        f"Presentation status: **{status}**. Validation needs 10+ verified bids with no mismatches (Data quality page), "
        f"totals reconciled, and management approval. Approval: {r['approval']}.")
    rec = reconcile(ctx)
    st.dataframe(rec, hide_index=True, **W)
    ok = bool(rec["Match"].all())
    st.caption("Totals reconciliation: " + ("all totals match." if ok else "MISMATCH — investigate before presenting."))
    st.markdown("#### Milestones")
    mcols = st.columns(len(quality.MILESTONES))
    states = ["Not started", "In progress", "Done", "Blocked"]
    for col, (dt, lab) in zip(mcols, quality.MILESTONES):
        cur = wf["milestones"].get(dt, "Not started")
        col.markdown(f"**{date.fromisoformat(dt):%a %b %d}**  \n{lab}")
        if is_manager(c):
            wf["milestones"][dt] = col.selectbox("Status", states, states.index(cur) if cur in states else 0, key=f"ms_{dt}")
        else:
            col.caption(cur)
    if is_manager(c):
        appr = st.selectbox("Management approval", ["Not approved", "Approved", "Changes requested"],
                            ["Not approved", "Approved", "Changes requested"].index(wf.get("approval", "Not approved")), key="appr")
        if appr == "Approved" and (r["verified"] < 10 or r["mismatches"] or not ok):
            st.error("Cannot approve yet: needs 10+ verified bids, no mismatches, and reconciled totals.")
            appr = wf.get("approval", "Not approved") if wf.get("approval") != "Approved" else "Not approved"
        if st.button("Save workflow status"):
            wf["approval"] = appr
            if appr == "Approved":
                wf["approved_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            quality.save_workflow(c, wf)
            st.success("Saved.")
            st.rerun()
    st.caption(f"Draft generated: {wf.get('draft_generated') or 'not yet'} · Individual scorecards: "
               f"{wf.get('scorecards_generated') or 'not yet'}")
    st.divider()
    st.markdown("### Generate the presentations (three separate PowerPoint files)")
    st.caption("1) Company deck: whole-company performance + appendix. 2) Agent deck: two slides per agent, only that "
               "agent's own numbers. 3) Team lead decks: one 7-slide deck per team lead (results, agents side by side, "
               "why and where the team lost, keep doing, the lead's actions, bids to review). All use the current filters.")
    if st.button("Generate both presentations (.PPTX)", type="primary"):
        with st.spinner("Building slides ..."):
            st.session_state["pptx"] = deck.build(m, c.name, ctx.period, c.source, draft=not r["validated"])
            st.session_state["pptx_agents"] = deck.build_agents(m, c.name, ctx.period, c.source, draft=not r["validated"])
            leads = deck.team_leads(m)
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for ld in leads:
                    z.writestr(f"{c.key}_team_{ld.replace(' ', '_')}_{date.today():%Y%m%d}.pptx",
                               deck.build_team(m, ld, c.name, ctx.period, c.source, draft=not r["validated"]))
                nolead = m[m["team_lead"].isin(["", "Unknown"])]
                if len(nolead):
                    z.writestr(f"{c.key}_team_NO_LEAD_RECORDED_{date.today():%Y%m%d}.pptx",
                               deck.build_team(nolead, None, c.name, ctx.period, c.source, draft=not r["validated"]))
            st.session_state["pptx_teams"] = b.getvalue()
            st.session_state["pptx_team_leads"] = leads
            wf["draft_generated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            quality.save_workflow(c, wf)
    mime = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    c1, c2, c3 = st.columns(3)
    if st.session_state.get("pptx"):
        c1.download_button("⬇ 1. Company performance deck", st.session_state["pptx"],
                           f"{c.key}_company_award_presentation_{date.today():%Y%m%d}.pptx", mime)
    if st.session_state.get("pptx_agents"):
        c2.download_button("⬇ 2. Agent performance deck (≤2 slides per agent)", st.session_state["pptx_agents"],
                           f"{c.key}_agent_performance_{date.today():%Y%m%d}.pptx", mime)
    if st.session_state.get("pptx_teams"):
        leads = st.session_state.get("pptx_team_leads") or []
        c3.download_button(f"⬇ 3. Team lead decks ({len(leads)} leads, ZIP)", st.session_state["pptx_teams"],
                           f"{c.key}_team_lead_decks_{date.today():%Y%m%d}.zip", "application/zip")
        nl = int(m["team_lead"].isin(["", "Unknown"]).sum())
        st.caption(f"Team = bids approved by that lead (bid sheet 'approved by' column, or the Team lead fill-in). "
                   + (f"{nl:,} bids have no team lead and are in a separate 'NO_LEAD_RECORDED' deck." if nl else ""))
    if is_manager(c):
        st.markdown("#### Individual scorecards (all eligible bidders)")
        if st.button("Generate all individual scorecards (ZIP, confidential)"):
            from award_intel.pages_bidders import scorecard_sections
            bt = kpi.bidders(m)
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for name in bt[bt["Eligible"]]["Bidder"] if len(bt) else []:
                    fb = insights.bidder_feedback(m, name, bt)
                    x = m[m["bidder"].eq(name)]
                    z.writestr(f"{name.replace(' ', '_')}_scorecard_CONFIDENTIAL.pdf",
                               reports.pdf(f"Performance scorecard — {name}", [f"{c.name} — {name}", ctx.period, "CONFIDENTIAL"],
                                           scorecard_sections(x, name, fb, ctx.k), confidential=True, draft=not r["validated"]))
            st.session_state["sc_zip"] = b.getvalue()
            wf["scorecards_generated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            quality.save_workflow(c, wf)
        if st.session_state.get("sc_zip"):
            st.download_button("⬇ Download scorecards ZIP", st.session_state["sc_zip"], f"{c.key}_individual_scorecards_CONFIDENTIAL.zip")


def reconcile(ctx) -> pd.DataFrame:
    """Recompute headline totals independently from the raw rows and compare with the KPI engine (used by the deck)."""
    m, k = ctx.m, ctx.k
    st_counts = m["status"].value_counts()
    rows = [("Bids (duplicates counted once)", int(m["bid_id"].nunique()), k["bids"]),
            ("Wins", int(st_counts.get("Won", 0)), k["won"]), ("Losses", int(st_counts.get("Lost", 0)), k["lost"]),
            ("Decided", int(st_counts.get("Won", 0) + st_counts.get("Lost", 0)), k["decided"]),
            ("Near misses", int((m["lost"] & m["price_comparable"] & m["price_gap_pct"].ge(0) & m["price_gap_pct"].lt(5)).sum()),
             k["near_misses"]),
            ("Bidder wins sum (incl. unattributed)", int(kpi.bidders(m)["Won"].sum()) + int((m["won"] & m["bidder"].eq("")).sum())
             if m["bidder"].ne("").any() else k["won"], k["won"])]
    t = pd.DataFrame(rows, columns=["Total", "Recomputed from rows", "Dashboard / deck"])
    t["Match"] = t["Recomputed from rows"].eq(t["Dashboard / deck"])
    return t
