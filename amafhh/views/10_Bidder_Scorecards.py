"""Bidder scorecards - one page per bidder, shared 1:1 (not in front of the team)."""
import io
import re
import zipfile

import streamlit as st

from core import deck as D
from core import master as M
from core import scorecard as S
from core import ui

ui.hero("Bidder scorecards | AMAFHH", "One page per bidder, against the team average. Private: share 1:1, not on the big screen.")

m = M.build(st.session_state["bids"], st.session_state.get("notices"))
lb = M.leaderboard(m)
names = list(lb.sort_values(["Compared", "Decided"], ascending=False)["bidder"])
if not names:
    st.info("No bids with a bidder name in the current filters.")
    st.stop()

label = {r.bidder: f"{r.bidder}  ({int(r.Decided)} decided{'' if r.Compared else ', under ' + str(M.MIN_DECIDED)})"
         for r in lb.itertuples()}
name = st.selectbox("Bidder", names, format_func=lambda n: label.get(n, n))
sc = S.build(m, name)
me, tm = sc["me"], sc["team"]

if not sc["compared"]:
    st.warning(f"{name} has {me['decided']} decided bids, fewer than {M.MIN_DECIDED}. The rules say not to compare "
               f"this bidder with others: use this page for coaching only.", icon=":material/info:")

ui.section("Results", f"Team average = average of the {tm['n_bidders']} bidders with {M.MIN_DECIDED}+ decided bids; "
                      "rates = whole team.")
c = st.columns(5)
ui.kpi(c[0], "Bids", f"{me['bids']:,}", f"team avg {tm['avg_bids']:.0f}" if tm["avg_bids"] == tm["avg_bids"] else "")
ui.kpi(c[1], "Wins", f"{me['won']:,}", f"team avg {tm['avg_won']:.1f}" if tm["avg_won"] == tm["avg_won"] else "", "good")
ui.kpi(c[2], "Losses", f"{me['lost']:,}", f"team avg {tm['avg_lost']:.1f}" if tm["avg_lost"] == tm["avg_lost"] else "", "bad")
ui.kpi(c[3], "Win rate", D.pct(me["win_rate"], 1), f"team {D.pct(tm['win_rate'], 1)}",
       "good" if me["win_rate"] >= tm["win_rate"] else "warn")
ui.kpi(c[4], "$ won", D.money(me["won_value"]), f"team avg {D.money(tm['avg_won_value'])}")
D.show(sc["figs"][0], f"scorecard_{name}_results")

l, r = st.columns(2)
with l:
    ui.section("Near misses and price gap")
    c2 = st.columns(2)
    ui.kpi(c2[0], "Lost by under 5%", f"{me['near_misses']}", f"team avg {tm['avg_near']:.1f}"
           if tm["avg_near"] == tm["avg_near"] else "", "warn")
    ui.kpi(c2[1], "Avg price gap on losses", D.pct(me["avg_gap"], 1), f"team {D.pct(tm['avg_gap'], 1)}")
    nm = m[m["bidder"].eq(name) & m["near_miss"]]
    if len(nm):
        st.dataframe(nm[["bid_id", "item", "gross_sales", "winning_price", "price_gap_pct", "first_winner"]],
                     hide_index=True, width="stretch", column_config={
                         **ui.table_config(), "first_winner": "Winner",
                         "winning_price": st.column_config.NumberColumn("Winning price", format="$%,.0f")})
with r:
    ui.section("Habits")
    for h in sc["habits"]:
        st.markdown(f"- {h}")

l, r = st.columns(2)
with l:
    ui.section("Loss pattern", f"Including {me['compliance']} compliance losses")
    D.show(sc["figs"][1], f"scorecard_{name}_losses")
with r:
    ui.section("Bid choice: win rate by NAICS")
    D.show(sc["figs"][2], f"scorecard_{name}_naics")

ui.section("Written feedback", "Draft from the numbers. Edit the wording before the 1:1.")
for i, t in enumerate(sc["improve"], 1):
    ui.rec(f"Improve {i}: {t}", tone="bad")
ui.rec(f"Strength: {sc['strength']}", tone="good")

safe = re.sub(r"[^A-Za-z0-9]+", "_", name)
l, r = st.columns(2)
l.download_button(f"Download {name}'s scorecard (printable page)", sc["html"], f"scorecard_{safe}.html",
                  mime="text/html", icon=":material/download:", width="stretch",
                  help="Open the file in a browser and press Ctrl+P to save it as a PDF.")
if r.button("Make all scorecards (zip)", icon=":material/folder_zip:", width="stretch"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.writestr(f"scorecard_{re.sub(r'[^A-Za-z0-9]+', '_', n)}.html", S.build(m, n)["html"])
    r.download_button("Download all scorecards", buf.getvalue(), "scorecards.zip", mime="application/zip",
                      icon=":material/download:", width="stretch")
