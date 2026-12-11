"""pages_bidders.py - sections 14-16: bidder leaderboard, individual dashboards, recommendations and downloads."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from award_intel.compat import W

from award_intel import charts as CH
from award_intel import insights, kpi, reports
from award_intel import master as M
from award_intel.app import chart, header, require_manager, table
from award_intel.fmt import money, num, pct


def leaderboard(ctx):
    header(ctx, "14. Bidder performance leaderboard",
           f"Formal rankings include only bidders with at least {kpi.MIN_DECIDED} decided bids. Counts and rates are shown "
           "side by side so high-volume bidders are not penalized. No hidden composite score.")
    m = ctx.m
    bt = kpi.bidders(m)
    if not len(bt):
        st.info("No bidder names in this view.")
        return
    show_sub = st.checkbox("Also show bidders with more than 20 SUBMITTED bids (submission count ≠ decided-bid eligibility)",
                           key="lb_sub")
    el = bt[bt["Eligible"] | (bt["Over 20 submitted"] & show_sub)]
    team = kpi.team_benchmark(bt)
    k = ctx.k
    a, b, c = st.columns(3)
    a.metric("Eligible bidders", num(int(bt["Eligible"].sum())))
    b.metric("Weighted company win rate", pct(k["win_rate"], 1))
    c.metric("Unweighted avg of eligible bidders' win rates", pct(team.get("Win rate"), 1))
    if not len(el):
        st.warning(f"No bidder has {kpi.MIN_DECIDED}+ decided bids in this view.")
    boards = [("Awarded value", "Highest awarded value", CH.WON, "${:,.0f}"), ("Won", "Highest win count", CH.WON, "{:,.0f}"),
              ("Win rate", "Highest win rate", CH.WON, "{:.1f}%"), ("Near misses", "Most near misses", CH.NEAR, "{:,.0f}"),
              ("Avg gap %", "Most competitive pricing (lowest avg gap)", CH.BLUE, "{:.1f}%"),
              ("COMPLIANCE losses", "Compliance losses (count)", CH.LOST, "{:,.0f}"),
              ("Compliance loss rate", "Compliance loss rate", CH.LOST, "{:.0f}%"),
              ("High-competition %", "Share of crowded bids (7+ offers)", CH.PURPLE, "{:.0f}%")]
    cols = st.columns(2)
    for i, (col, title, color, fmt) in enumerate(boards):
        d = el[["Bidder", col, "Decided"]].dropna(subset=[col])
        if col == "Avg gap %":
            d = d.assign(**{col: d[col]}).sort_values(col)  # lowest first
            d = d.iloc[::-1]
        with cols[i % 2]:
            if not len(d) or (d[col] == 0).all():
                st.info(f"{title}: Not Available for eligible bidders.")
                continue
            chart(CH.hbar(d, col, "Bidder", title, int(d["Decided"].sum()), color=color, text_fmt=fmt,
                          sort=(col != "Avg gap %"), benchmark=team.get(col), bench_label="Eligible-team average"), f"lb_{i}")
    table(el, "lb_tab", f"{ctx.c.key}_bidder_leaderboard", height=380)
    st.markdown("#### Insufficient sample size (informational only, not ranked)")
    table(bt[~bt["Eligible"]][["Bidder", "Bids", "Decided", "Won", "Lost", "Pending"]], "lb_small", f"{ctx.c.key}_bidders_small_sample")
    nob = int(m["bidder"].eq("").sum())
    if nob:
        st.caption(f"{nob:,} bids in this view have no bidder name and are excluded from all bidder figures.")


def individual(ctx):
    header(ctx, "15–16. Individual bidder performance", "CONFIDENTIAL. Visible to management only.")
    if not require_manager(ctx.c, "Individual bidder feedback"):
        return
    m = ctx.m
    bt = kpi.bidders(m)
    if not len(bt):
        st.info("No bidder names in this view.")
        return
    eligible = list(bt[bt["Eligible"]]["Bidder"])
    if not eligible:
        st.warning(f"No bidder has {kpi.MIN_DECIDED}+ decided bids, so no individual scorecards are generated.")
        return
    name = st.selectbox("Bidder (eligible only)", eligible, key="ib_name")
    x = m[m["bidder"].eq(name)]
    fb = insights.bidder_feedback(m, name, bt)
    me, team, k = fb["me"], fb["team"], ctx.k
    st.markdown(f"### {name}")
    # A. personal executive summary
    rows = [("Bids", num(me["Bids"]), None), ("Decided", num(me["Decided"]), None), ("Wins", num(me["Won"]), None),
            ("Losses", num(me["Lost"]), None),
            ("Win rate", pct(me["Win rate"], 1), f"{me['Win rate'] - team.get('Win rate', float('nan')):+.1f} pts vs team"
             if pd.notna(team.get("Win rate")) else None),
            ("Awarded value", money(me["Awarded value"]), None), ("Lost value (submitted)", money(me["Lost value"]), None)]
    rows2 = [("Near misses", num(me["Near misses"]), None), ("Near-miss value", money(me["Near-miss value"]), None),
             ("Avg price gap", pct(me["Avg gap %"], 1), None), ("Avg est. margin", pct(me["Avg margin %"], 1), None),
             ("Bids per win", num(me["Bids per win"], 1), None)]
    for r in (rows, rows2):
        for col, (lab, val, dl) in zip(st.columns(len(r)), r):
            col.metric(lab, val, dl)
    bench = pd.DataFrame({"KPI": ["Win rate %", "Avg gap %", "High-competition %", "Avg margin %", "Bids per win"],
                          name: [me["Win rate"], me["Avg gap %"], me["High-competition %"], me["Avg margin %"], me["Bids per win"]],
                          "Eligible-team average (unweighted)": [team.get(c) for c in ["Win rate", "Avg gap %",
                                                                                     "High-competition %", "Avg margin %", "Bids per win"]],
                          "Company (weighted)": [k["win_rate"], k["avg_gap"], None, k["avg_margin"], k["bids_per_win"]]})
    st.dataframe(bench, hide_index=True, **W)
    tabs = st.tabs(["Wins", "Losses", "Price", "Competitors", "Bid selection", "Habits", "Near misses", "Recommendations", "Downloads"])
    with tabs[0]:
        c1, c2 = st.columns(2)
        for col, by in [(c1, "naics"), (c2, "agency")]:
            g = kpi.group(x[x["decided"]], by, drop_unknown=True).sort_values(["Won", "Win rate"], ascending=False)
            with col:
                chart(CH.winloss_bars(g.head(10), by, f"{name}: win/loss by {by}", int(g["Decided"].sum()), horizontal=True), f"ib_w_{by}")
        mo = kpi.monthly(x)
        chart(CH.monthly_winloss(mo, f"{name}: monthly wins vs losses", int(me["Decided"])), "ib_mo")
        table(x[x["won"]].sort_values("awarded_value", ascending=False).head(10)[
            ["sol_no", "title", "agency", "naics", "awarded_value", "offers_received", "set_aside"]], "ib_topw", f"{name}_top_wins")
    with tabs[1]:
        lt = kpi.loss_table(x, "loss_code")
        chart(CH.hbar(lt, "Losses", "loss_code", f"{name}: loss reasons", int(me["Lost"]), "lost bids", colors=CH.LOSS_COLORS), "ib_lc")
        st.dataframe(lt, hide_index=True, **W)
        for by in ["naics", "agency", "product_category", "competition_level", "window_band"]:
            g = kpi.group(x[x["decided"]], by, drop_unknown=True)
            if len(g):
                with st.expander(f"Loss rate by {by.replace('_', ' ')}"):
                    st.dataframe(g[[by, "Decided", "Lost", "Loss rate"]].sort_values("Lost", ascending=False), hide_index=True)
    with tabs[2]:
        L = x[x["lost"]]
        a, b, c, d = st.columns(4)
        a.metric("Higher-priced losses", num(int(L["price_position"].eq("HIGHER").sum())))
        b.metric("Lower-priced losses", num(int(L["price_position"].eq("LOWER").sum())))
        c.metric("Equal-price losses", num(int(L["price_position"].eq("EQUAL").sum())))
        d.metric("% of losses within 5%", pct(me["Near misses"] / max(me["Lost"], 1) * 100))
        chart(CH.histogram(L["price_gap_pct"], f"{name}: price gap on comparable losses"), "ib_hist")
        st.caption("Company-wide supplier limits or management pricing decisions are not attributed to an individual without evidence.")
    with tabs[3]:
        co = kpi.competitors(x)
        if len(co):
            chart(CH.hbar(co, "Wins against us", "Competitor", f"Competitors beating {name}", int(me["Lost"]), "lost bids",
                          color=CH.PURPLE), "ib_co")
            st.dataframe(co.drop(columns=["key"]), hide_index=True, **W)
        else:
            st.info("No known winners on this bidder's losses.")
    with tabs[4]:
        g = kpi.ordered(kpi.group(x[x["decided"]], "competition_level"), "competition_level", M.COMP_LEVELS)
        chart(CH.winloss_bars(g, "competition_level", f"{name}: win rate by competition level", int(g["Decided"].sum())), "ib_comp")
        g = kpi.ordered(kpi.group(x[x["decided"]], "value_band"), "value_band", M.VALUE_BANDS + ["Unknown"])
        chart(CH.winloss_bars(g, "value_band", f"{name}: win rate by contract value", int(g["Decided"].sum())), "ib_val")
        cl = insights.classify_naics(m)
        if len(cl):
            xx = x[x["decided"]].merge(cl[["naics", "Class"]], on="naics", how="left")
            g = kpi.group(xx, "Class")
            st.markdown("**Performance in company-strong vs weak NAICS**")
            st.dataframe(g[["Class", "Decided", "Won", "Win rate"]], hide_index=True)
        so = x[x["single_offer"] & x["decided"]]
        st.markdown(f"**Single-offer bids:** {int(so['won'].sum())} won of {len(so)}.")
    with tabs[5]:
        h = pd.DataFrame({"Habit": ["Avg response window (days)", "Supplier cost recorded %", "Compliance losses"],
                          name: [x["response_window_days"].mean(), x["procurement_cost"].notna().mean() * 100,
                                 me["COMPLIANCE losses"]],
                          "Team": [m["response_window_days"].mean(), m["procurement_cost"].notna().mean() * 100, None]})
        st.dataframe(h, hide_index=True, **W)
        if fb["data_needed"]:
            st.warning(" ".join(fb["data_needed"]))
    with tabs[6]:
        nm = reports.near_miss_table(x)
        table(nm, "ib_nm", f"{name}_near_misses")
    with tabs[7]:
        recs_view(fb)
    with tabs[8]:
        downloads(ctx, x, name, fb)


def recs_view(fb):
    st.markdown("**Keep doing (where you win, from our data)**")
    for s in fb.get("keep_doing") or ["Not enough wins yet to show a pattern."]:
        st.markdown(f"- ✅ {s}")
    if fb.get("actions"):
        st.markdown("**What to change (ranked by how many losses it addresses)**")
        for s in fb["actions"]:
            st.markdown(f"- 🔧 {s}")
    st.markdown("**Measurable strength**")
    for s in fb["strengths"]:
        st.markdown(f"- ✅ {s}")
    st.markdown("**Three improvement areas**")
    for s in fb["improve"]:
        st.markdown(f"- 🔧 {s}")
    st.markdown(f"**Recommended NAICS focus:** {fb['focus_naics']}  \n**Recommended agency focus:** {fb['focus_agency']}  \n"
                f"**Pricing:** {fb['pricing']}  \n**Sourcing:** {fb['sourcing']}  \n**Compliance:** {fb['compliance']}")
    st.markdown("**Targets for next period**")
    for t in fb["targets"]:
        st.markdown(f"- {t}")


def scorecard_sections(x, name, fb, k):
    me, team = fb["me"], fb["team"]
    sc = pd.DataFrame([
        ("Bids / Wins / Losses", f"{int(me['Bids'])} / {int(me['Won'])} / {int(me['Lost'])}", ""),
        ("Win rate", pct(me["Win rate"], 1), pct(team.get("Win rate"), 1)),
        ("Awarded value", money(me["Awarded value"]), ""),
        ("Near misses", num(me["Near misses"]), num(team.get("Near misses"), 1)),
        ("Average price gap", pct(me["Avg gap %"], 1), pct(team.get("Avg gap %"), 1)),
        ("Compliance losses", num(me["COMPLIANCE losses"]), ""),
        ("High-competition bid %", pct(me["High-competition %"]), pct(team.get("High-competition %"))),
    ], columns=["Measure", name, "Eligible-team average"])
    lt = kpi.loss_table(x, "loss_code")
    ng = kpi.group(x[x["decided"]], "naics", min_decided=2, drop_unknown=True).sort_values("Decided", ascending=False).head(6)
    return [{"h": "Scorecard", "table": sc},
            {"h": "Loss reasons", "table": lt[["loss_code", "Losses", "Strong evidence", "Moderate evidence", "Top reason"]] if len(lt) else pd.DataFrame()},
            {"h": "Win rate by NAICS", "table": ng[["naics", "Decided", "Won", "Win rate"]] if len(ng) else pd.DataFrame()},
            {"h": "Measurable strength", "p": fb["strengths"]}, {"h": "Three improvement areas", "p": fb["improve"]}]


def downloads(ctx, x, name, fb):
    from award_intel import quality
    draft = not quality.readiness(ctx.m, ctx.c)["validated"]
    hdr = [f"{ctx.c.name} — Individual Performance — {name}", ctx.period, "CONFIDENTIAL: for management and the named bidder only.",
           ctx.c.source]
    safe = "".join(ch for ch in name if ch.isalnum() or ch in " _-").strip().replace(" ", "_")
    if st.button("Prepare individual files", key="ib_prep"):
        st.session_state["ib_files"] = {
            "scorecard": reports.pdf(f"Performance scorecard — {name}", hdr, scorecard_sections(x, name, fb, ctx.k),
                                     confidential=True, draft=draft),
            "full": reports.pdf(f"Performance report — {name}", hdr, scorecard_sections(x, name, fb, ctx.k) + [
                {"h": "Near misses", "table": reports.near_miss_table(x), "break": True},
                {"h": "Competitors", "table": kpi.competitors(x).drop(columns=["key"], errors="ignore")},
                {"h": "Recommendations", "p": [fb["pricing"], fb["sourcing"], fb["compliance"],
                                               f"NAICS focus: {fb['focus_naics']}", f"Agency focus: {fb['focus_agency']}"]}],
                confidential=True, draft=draft),
            "plan": reports.pdf(f"Improvement plan — {name}", hdr, [{"h": "Improvement areas", "p": fb["improve"]},
                                                                    {"h": "Targets", "p": fb["targets"]},
                                                                    {"h": "Strength to keep", "p": fb["strengths"]},
                                                                    {"h": "Data still required", "p": fb["data_needed"] or ["None"]}],
                                confidential=True, draft=draft),
            "xlsx": reports.excel({"Bids": M.display_table(x), "Loss reasons": kpi.loss_table(x, "loss_code"),
                                   "Near misses": reports.near_miss_table(x), "NAICS": kpi.group(x, "naics"),
                                   "Competitors": kpi.competitors(x)}, hdr),
            "charts": reports.charts_zip(reports.company_charts(x, ctx.period)),
            "nm": reports.csv(reports.near_miss_table(x)), "name": name}
    f = st.session_state.get("ib_files")
    if f and f.get("name") == name:
        c1, c2, c3 = st.columns(3)
        c1.download_button("⬇ One-page scorecard (PDF)", f["scorecard"], f"{safe}_scorecard_CONFIDENTIAL.pdf")
        c1.download_button("⬇ Complete report (PDF)", f["full"], f"{safe}_report_CONFIDENTIAL.pdf")
        c2.download_button("⬇ Improvement plan (PDF)", f["plan"], f"{safe}_improvement_plan_CONFIDENTIAL.pdf")
        c2.download_button("⬇ Excel workbook", f["xlsx"], f"{safe}_performance_CONFIDENTIAL.xlsx")
        c3.download_button("⬇ Charts (ZIP of PNG)", f["charts"], f"{safe}_charts.zip")
        c3.download_button("⬇ Near-miss report (CSV)", f["nm"], f"{safe}_near_misses.csv")
    st.caption("Individual scorecards are never added to the team presentation.")
