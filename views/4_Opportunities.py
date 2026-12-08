"""Buckets & advice - where to bid more, where to stop, where the margin is, and what to do next."""
import plotly.express as px
import streamlit as st

from core import advice, insights, ui

b = st.session_state["bids"]
ui.hero("Buckets & recommendations", "Based only on our own SAM.gov bids: results, price gaps and margins")

GROUPS = {"NAICS": "naics", "Agency": "agency", "Sub-agency": "sub_tier", "PSC code": "psc", "Set-aside": "set_aside"}
c1, c2 = st.columns([1, 3])
by_label = c1.selectbox("Group bids by", list(GROUPS), key="bucket_by")
by = GROUPS[by_label]
m = b.margin_pct.dropna()
with c2.expander("Bucket rules (change if you like)"):
    a, bb, c, d, e = st.columns(5)
    min_bids = a.number_input("Min bids in group", 1, 50, 3)
    close_gap = bb.number_input("Go for: price gap up to %", 0.0, 100.0, 5.0)
    far_gap = c.number_input("Stay away: gap at least %", 0.0, 500.0, 15.0)
    hi = d.number_input("High margin from %", 0.0, 100.0, float(round(m.quantile(.75), 1)) if len(m) else 10.0)
    lo = e.number_input("Low margin up to %", 0.0, 100.0, float(round(m.quantile(.25), 1)) if len(m) else 5.0)
    st.caption("Go for = we won at least once, or lost with our price within the gap % of the winner (higher or lower). "
               "Stay away = lost 2+ times, never won, and our price was far above the winners. "
               "Margin buckets compare the group's average margin with all our bids.")

g = insights.buckets(insights.group_stats(b.assign(sub_tier=b.sub_tier.fillna("Unknown")), by),
                     min_bids, close_gap, far_gap, hi, lo)
g = g.rename(columns={by: by_label})

cols = [by_label, "Example", "Bids", "Won", "Lost", "Pending", "Win_rate", "Median_gap", "Avg_margin", "Bid_value", "Top_winner", "Why"]
cfg = {"Win_rate": st.column_config.NumberColumn("Win rate", format="%.0f%%"),
       "Median_gap": st.column_config.NumberColumn("Our gap %", format="%+.1f%%"),
       "Avg_margin": st.column_config.NumberColumn("Avg margin", format="%.1f%%"),
       "Bid_value": st.column_config.NumberColumn("Bid value", format="$%,.0f"),
       "Top_winner": "Main competitor", "Example": "Example item we bid"}
tabs = st.tabs([f"Go for ({(g.Bucket == 'Go for').sum()})", f"Stay away ({(g.Bucket == 'Stay away').sum()})",
                f"High margin ({(g.Margin_bucket == 'High margin').sum()})",
                f"Low margin ({(g.Margin_bucket == 'Low margin').sum()})", "All groups"])
for tab, (col, val, note) in zip(tabs, [
        ("Bucket", "Go for", "We win here or come close on price. Bid more of these."),
        ("Bucket", "Stay away", "We lose here by a wide price margin and never win. Bid only if you can cut cost."),
        ("Margin_bucket", "High margin", "Our best-margin areas. Protect these and look for more like them."),
        ("Margin_bucket", "Low margin", "Thin margins. Check if the effort is worth it, or raise prices where we win."),
        (None, None, "Every group, with its bucket.")]):
    with tab:
        st.caption(note)
        t = g if col is None else g[g[col] == val]
        t = t.sort_values(["Bids"], ascending=False)
        st.dataframe(t[cols + (["Bucket", "Margin_bucket"] if col is None else [])], hide_index=True,
                     width="stretch", column_config=cfg)
        ui.download(t, f"bucket_{(val or 'all').lower().replace(' ', '_')}_{by}.csv")

ui.section("Map of groups", "Right = we price higher than winners. Up = higher margin. Bubble size = number of bids.")
p = g[g.Bids >= min_bids].copy()
p["x"] = p.Median_gap.fillna(0).clip(-100, 200)
fig = px.scatter(p, x="x", y="Avg_margin", size="Bids", color="Bucket", hover_name=by_label,
                 hover_data={"Bids": True, "Won": True, "Lost": True, "Why": True, "x": False},
                 color_discrete_map={"Go for": "#0f9d74", "Stay away": "#e4572e", "Watch": "#8a94a6"},
                 labels={"x": "Our median price gap vs winner % (0 = no lost bids yet)", "Avg_margin": "Avg margin %"})
fig.add_vline(x=close_gap, line_dash="dot", line_color="#0f9d74")
fig.add_vline(x=far_gap, line_dash="dot", line_color="#e4572e")
st.plotly_chart(ui.style(fig, 420), width="stretch")

# ---------------------------------------------------------------------------
# Recommendations (written from the numbers above)
# ---------------------------------------------------------------------------
ui.section("Recommendations")
lost = b[b.status == "Lost"]
won = (b.status == "Won").sum()

if len(lost):
    pos = lost.price_position.value_counts()
    st.markdown(f"**From our lost bids** ({pos.get('Higher price', 0)} higher price, "
                f"{pos.get('Close on price', 0)} close on price, {pos.get('Lower price', 0)} lower price, "
                f"{pos.get('No price', 0)} no price)")
    for title, why, tone in advice.loss_recommendations(lost):
        ui.rec(title, why, tone)
won_b = b[b.status == "Won"]
wrecs = advice.win_recommendations(won_b, lost)
if wrecs:
    st.markdown(f"**From our wins** ({len(won_b)} won bids)")
    for title, why, tone in wrecs:
        ui.rec(title, why, tone)
if len(lost) or wrecs:
    st.markdown("**Where to bid, competitors and follow-ups**")
go = g[g.Bucket == "Go for"].sort_values("Bids", ascending=False)
if len(go):
    ui.rec(f"Bid more in: {', '.join(go[by_label].astype(str).head(6))}",
           "These are the " + by_label + " groups where we win or come close on price.", "good")
stay = g[g.Bucket == "Stay away"].sort_values("Lost", ascending=False)
if len(stay):
    ui.rec(f"Stop or re-price in: {', '.join(stay[by_label].astype(str).head(6))}",
           "We lost repeatedly here with prices well above the winners. Only bid with a better supplier price.", "bad")
hm = g[g.Margin_bucket == "High margin"].sort_values("Bids", ascending=False)
if len(hm):
    ui.rec(f"Best margins: {', '.join(hm[by_label].astype(str).head(6))}",
           "Look for more solicitations like these on SAM.gov (same " + by_label + ").", "good")

comp = lost.winners.str.split("; ").explode().value_counts()
comp = comp[comp.index != ""]
if len(comp) and comp.iat[0] >= 2:
    ui.rec(f"Watch these repeat competitors: {', '.join(f'{n} ({c})' for n, c in comp.head(5).items())}",
           "Check their past awards on SAM.gov / USAspending to learn their price level before bidding against them.", "warn")

nay = b[b.status.isin(["Not Awarded Yet", "Award Status Unknown"])]
if len(nay):
    why = nay.pending_reason.str.split(":").str[0].value_counts()
    ui.rec(f"{len(nay)} bids have unresolved award outcomes. Main reasons: "
           + "; ".join(f"{k} ({v})" for k, v in why.head(3).items()),
           "For 'No local award match', email the contracting officer and record the answer "
           "in the Notes column. Load newer USAspending files for bids after your latest award date.", "warn")
loose = b[b.match_method.str.contains("Office", na=False) & b.status.isin(["Won", "Lost"])]
if len(loose):
    ui.rec(f"{len(loose)} results were found by office + item / NAICS search (not by solicitation #).",
           "They are counted. Spot-check them on 'Our bids' > 'Award matches found by item search' and reject "
           "any wrong one.", "")

sp = b[b.set_aside.str.contains("8\\(a\\)|SDVOSB|Service-Disabled|HUBZone|Women|WOSB|EDWOSB", case=False, na=False)]
if len(sp):
    sw = (sp.status == "Won").sum(); sl = (sp.status == "Lost").sum()
    ui.rec(f"{len(sp)} bids were on special set-asides (8(a), SDVOSB, HUBZone, WOSB): {sw} won, {sl} lost.",
           "Bid on these only if YAM TECH holds that certification, otherwise the offer can be rejected.", "warn")

ag = b.groupby("agent").agg(n=("bid_id", "count"), m=("margin_pct", "mean"),
                            l=("status", lambda s: (s == "Lost").sum()))
ag = ag[ag.n >= 10]
if len(ag):
    low = ag.sort_values("m").head(3)
    ui.rec(f"Lowest average margin agents: {', '.join(f'{i} ({r.m:.1f}%)' for i, r in low.iterrows())}",
           "Review their pricing approach with them, or pair them with the agents who win.", "")

nf = b.pending_reason.str.contains("not found on SAM|Not a SAM.gov|No solicitation", case=False, na=False).sum(); fl = (b.data_flag != "").sum()
if nf or fl:
    ui.rec(f"Clean the sheet: {fl} rows have data problems, {nf} solicitation numbers are not found on SAM.gov.",
           "Wrong totals in Gross Profit and typos in solicitation # hide wins/losses and skew margins. "
           "Use 'Only rows with data problems' in the sidebar to list them.", "warn")
if won <= 5:
    st.caption(f"Note: only {won} confirmed wins so far, so buckets lean on price gaps and margins more than win rate. "
               "They will sharpen as more award notices come in.")
