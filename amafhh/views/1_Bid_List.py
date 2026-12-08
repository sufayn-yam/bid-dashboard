"""Our bids - pick a status (Won, Lost, Open, Cancelled, Award Status Unknown) to list only those bids,
and reject a wrong award match."""
import pandas as pd
import streamlit as st

from core import data, ui
from core.data import STATUS_ORDER

b = st.session_state["bids"]
notices = st.session_state["notices"]
ui.hero("Our SAM.gov bids", "Pick a status to see only our bids with that result. Click a row for its SAM.gov history.")

counts = b["status"].value_counts().reindex(STATUS_ORDER, fill_value=0)
labels = {s: f"{s} ({counts[s]:,})" for s in STATUS_ORDER}
requested = st.session_state.pop("status_pick", None)
if requested is not None:
    st.session_state["status_pills"] = requested
    st.session_state.pop("unknown_reason_filter", None)
pick = st.pills("Status", STATUS_ORDER, selection_mode="multi", format_func=lambda s: labels[s],
                key="status_pills",
                help="Nothing selected = all bids")
f = b[b["status"].isin(pick)] if pick else b

if pick and set(pick) == {"Award Status Unknown"}:
    ui.section("Why award status is unknown", "Local evidence and research indicators — not confirmed procurement outcomes.")
    breakdown = f["unknown_category"].value_counts().rename_axis("Reason").reset_index(name="Bids")
    st.dataframe(breakdown, hide_index=True, width="stretch")
    reason_pick = st.multiselect("Filter by detailed reason", breakdown["Reason"].tolist(), key="unknown_reason_filter")
    if reason_pick:
        f = f[f["unknown_category"].isin(reason_pick)]

# ---- matches found by item search: reject a wrong one (saved in data/match_decisions.csv) -------------
allb = st.session_state["bids_all"]
candidates = data._load_csv("bid_results.csv")
if not candidates.empty:
    pm = candidates[candidates["match_method"].fillna("").ne("") & candidates["match_method"].ne("Solicitation #") & candidates["result"].isin(["Won", "Lost"])].copy()
    if len(pm):
        with st.expander(f"Inferred award matches — audit / corrections ({len(pm)})", icon=":material/fact_check:"):
            st.caption("Inferred competitor awards are counted as Lost under your approved policy, unless rejected, conflicting with an established win/cancellation, or failing award quality checks. Inferred wins still require confirmation. Reject an incorrect match to remove it from loss KPIs.")
            pm = pm[["bid_id", "sol_no", "result", "winner", "winning_price", "award_date", "match_method", "award_piid", "link"]].copy()
            previous = data.load_decisions()
            pm.insert(0, "decision", [previous.get((r.bid_id, str(r.award_piid)), "") for r in pm.itertuples()])
            ed = st.data_editor(pm, hide_index=True, width="stretch", column_config={"decision": st.column_config.SelectboxColumn("Decision", options=["", "Confirm", "Reject"])}, disabled=[c for c in pm.columns if c != "decision"], key="amaf_review")
            changes = {(r.bid_id, str(r.award_piid)): r.decision for r in ed.itertuples() if r.decision != previous.get((r.bid_id, str(r.award_piid)), "")}
            if st.button("Save award review", disabled=not changes):
                data.save_decisions(changes)
                st.rerun()
# ---- possible awards found by the word search: a person decides (prep/resolve_unknowns.py) ----------
ev = data._load_csv("award_evidence.csv")
if len(ev) and "level" in ev:
    dec0 = data.load_decisions()
    cand = ev[ev["level"].eq("Candidate")].fillna("")
    cand = cand[[(x.upper(), p) not in dec0 for x, p in zip(cand["bid_id"], cand["award_piid"])]]
    cand = cand[cand["bid_id"].str.upper().isin(allb.loc[allb.status.astype(str).isin(
        ["Award Status Unknown", "Not Awarded Yet"]), "bid_id"].str.upper())]
    if len(cand):
        with st.expander(f"Possible awards to confirm ({cand.bid_id.nunique()} bids)", icon=":material/help:"):
            st.caption("Found by item words, NSN or part # in the award records, not by solicitation #. Open the award. "
                       "Confirm only if it is the same buy: the bid then becomes Won or Lost with this award as proof. "
                       "Reject hides the candidate.")
            info = allb.assign(_k=allb.bid_id.str.upper()).drop_duplicates("_k").set_index("_k")
            t = cand.assign(item=cand.bid_id.str.upper().map(info["item"]), agent=cand.bid_id.str.upper().map(info["agent"]),
                            our_price=cand.bid_id.str.upper().map(info["gross_sales"]))
            t = t[["bid_id", "agent", "sol_no", "item", "our_price", "award_piid", "winner", "amount", "award_date",
                   "match_on", "link"]].copy()
            t.insert(0, "decision", "")
            cfg = ui.table_config()
            cfg.update({"decision": st.column_config.SelectboxColumn("Decision", options=["", "Confirm", "Reject"]),
                        "award_piid": "Award #", "winner": "Winner", "amount": "Award amount", "match_on": "Why it matched",
                        "our_price": st.column_config.NumberColumn("Our price", format="$%,.0f"),
                        "link": st.column_config.LinkColumn("Award", display_text="Open")})
            ed3 = st.data_editor(t.reset_index(drop=True), hide_index=True, width="stretch", column_config=cfg,
                                 disabled=[c for c in t.columns if c != "decision"], key=f"cand_{len(t)}")
            ch3 = {(r.bid_id.upper(), str(r.award_piid)): r.decision for r in ed3.itertuples() if r.decision}
            if st.button(f"Save decisions ({len(ch3)})", icon=":material/save:", type="primary", disabled=not ch3,
                         key="save_cand"):
                data.save_decisions(ch3)
                st.rerun()

dec = data.load_decisions()
if dec:
    with st.expander(f"Your rejected matches ({len(dec)})", icon=":material/history:"):
        d = pd.DataFrame([{"bid_id": k[0], "award_piid": k[1], "decision": v} for k, v in dec.items()])
        d["undo"] = False
        ed2 = st.data_editor(d, hide_index=True, width="stretch", disabled=["bid_id", "award_piid", "decision"],
                             column_config={"undo": st.column_config.CheckboxColumn("Undo")}, key=f"dec_{len(dec)}")
        undo = {(r.bid_id, r.award_piid): "" for r in ed2.itertuples() if r.undo}
        if st.button(f"Undo selected ({len(undo)})", disabled=not undo):
            data.save_decisions(undo)
            st.rerun()

with st.expander("Award and pricing quality review"):
    audit = st.session_state["bids_all"].copy()
    audit = audit[audit["award_quality"].fillna("").ne("") | audit["price_review"].fillna("").ne("")]
    fields = ["bid_id", "sol_no", "item", "agent", "status", "bid_date", "review_candidate_piid", "candidate_award_date", "candidate_award_description", "candidate_current_value", "candidate_award_link", "award_piid", "match_confidence", "award_quality", "price_review", "raw_award_amount", "award_total", "raw_price_gap_pct", "price_gap_pct"]
    st.caption("Only strongly contradictory inferred links are withheld; isolated discrepancies remain warnings. Price review does not prove an award is wrong. Uncorroborated inferred losses remain counted under the accepted policy, but their prices are withheld from benchmarks. Original input files are preserved.")
    priority = audit[~audit["status"].astype(str).isin(["Won", "Lost", "Cancelled"]) & audit["review_candidate_piid"].fillna("").ne("")].copy()
    priority["_impact"] = pd.to_numeric(priority["gross_sales"], errors="coerce").fillna(0)
    priority = priority.sort_values("_impact", ascending=False)
    st.write(f"{len(priority)} unresolved award candidates; remaining warnings are informational, not required manual tasks.")
    mode = st.radio("Audit scope", ["Priority unresolved candidates", "All quality warnings"], horizontal=True, key="quality_audit_scope")
    audit = priority if mode == "Priority unresolved candidates" else audit
    st.dataframe(audit.reindex(columns=fields), hide_index=True, width="stretch")
    ui.download(audit.reindex(columns=fields), "award_quality_review.csv")

cols = ["bid_id", "sol_no", "status", "item", "agent", "bid_date", "gross_sales", "gross_profit", "margin_pct",
        "agency", "naics", "set_aside", "deadline", "days_since_deadline", "winners", "award_total",
        "price_gap_pct", "match_method", "amount_source", "amount_missing_reason", "live_evidence", "unknown_category", "pending_reason", "offers_received", "price_position", "loss_reason", "win_reason", "note", "data_flag", "link"]
show = f.sort_values("bid_date", ascending=False)[cols].copy()
show["status"] = show["status"].astype(str)

c1, c2, c3, c4 = st.columns(4)
ui.kpi(c1, "Bids listed", f"{len(f):,}")
ui.kpi(c2, "Our bid value", ui.money(f.gross_sales.sum()))
ui.kpi(c3, "Gross profit", ui.money(f.gross_profit.sum()))
ui.kpi(c4, "Avg margin", ui.pct(f.margin_pct.mean(), 1))
st.write("")

ev = st.dataframe(show, hide_index=True, width="stretch", height=520, column_config=ui.table_config(),
                  on_select="rerun", selection_mode="single-row", key="bid_table")
name = "_".join(p.lower().replace(" ", "_") for p in pick) if pick else "all"
ui.download(show, f"sam_bids_{name}.csv")

rows = ev.selection.rows if ev and ev.selection else []
if rows:
    r = show.iloc[rows[0]]
    full = f.loc[show.index[rows[0]]]
    ui.section(f"{r.bid_id}  ·  {r.sol_no}", full.get("title") if isinstance(full.get("title"), str) else "")
    a, bb, c = st.columns(3)
    a.markdown(f"**Status:** {r.status}  \n**Agent:** {r.agent}  \n**Bid date:** "
               f"{'' if pd.isna(r.bid_date) else r.bid_date:%b %d, %Y}  \n**Item:** {r['item']}")
    bb.markdown(f"**Our price:** {ui.money(r.gross_sales, False)}  \n**Cost:** {ui.money(full.cost, False)}  \n"
                f"**Gross profit:** {ui.money(r.gross_profit, False)} ({ui.pct(r.margin_pct, 1)})")
    c.markdown(f"**Agency:** {r.agency}  \n**Office:** {full.get('office', '')}  \n**NAICS / PSC:** {r.naics} / "
               f"{full.get('psc', '')}  \n**Set-aside:** {r.set_aside}")
    if r.status == "Lost":
        st.warning(f"Won by **{r.winners}** for **{ui.money(r.award_total, False)}**. "
                   f"Price position: **{full.get('price_position', '')}** ({ui.pct(r.price_gap_pct, 1)} vs the award). "
                   f"Reason: **{r.loss_reason}**.",
                   icon=":material/emoji_events:")
    if r.status == "Won":
        st.success(f"Won: **{ui.money(full.award_total, False)}**"
                   + (f", {int(full.offers_received)} offer(s) received" if pd.notna(full.offers_received) else "")
                   + (f". Why: **{full.win_reason}**." if full.win_reason else "."), icon=":material/emoji_events:")
    if isinstance(full.get("award_source"), str) and full.award_source:
        st.caption(f"Match method: {full.award_source}")
    if full.get("pending_reason"):
        st.info(f"Status evidence / reason: {full.pending_reason}", icon=":material/hourglass_empty:")
    with st.form(f"note_{r.bid_id}", border=False):
        txt = st.text_area("Notes (your research / debrief answer)", value=r.note, height=90)
        if st.form_submit_button("Save note", icon=":material/save:"):
            data.save_notes({r.bid_id: txt})
            st.toast("Note saved", icon=":material/check:")
            st.rerun()
    if r.data_flag:
        st.error(f"Data problem in the sheet: {r.data_flag}", icon=":material/report:")
    h = notices[notices.sol_key == full.sol_key].sort_values("posted_date")
    if len(h):
        st.markdown("**SAM.gov notices for this solicitation**")
        st.dataframe(h[["posted_date", "notice_type", "title", "deadline", "awardee", "award_amount", "link"]],
                     hide_index=True, width="stretch", column_config={
                         "posted_date": st.column_config.DatetimeColumn("Posted", format="MMM D, YYYY"),
                         "notice_type": "Type", "title": "Title",
                         "deadline": st.column_config.DateColumn("Deadline", format="MMM D, YYYY"),
                         "awardee": "Awardee",
                         "award_amount": st.column_config.NumberColumn("Award $", format="$%,.0f"),
                         "link": st.column_config.LinkColumn("Link", display_text="Open")})
    else:
        st.info("This solicitation # was not found in the SAM.gov files.")
