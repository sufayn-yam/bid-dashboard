"""
app.py - starts the SAM.gov Bid Analysis dashboard.   Run:  streamlit run app.py
(or double-click start_dashboard.bat)

Loads the data, draws the sidebar filters once (so they stay the same on every page)
and builds the menu. The pages live in pages/.
"""
import streamlit as st
import uuid
from core import live_awards

from core import data, ui

from company_config import DATA, identity
ui.setup("AMAFHH | SAM.gov Bid Analysis")
st.sidebar.markdown("**AMAFHH | Bid Analysis**")
try:
    legal, _, _ = identity()
except (ValueError, OSError) as exc:
    st.error(str(exc))
    st.stop()
st.sidebar.caption(legal)
st.sidebar.caption("v3.0 · Multi-evidence matching")
if "research_session" not in st.session_state:
    st.session_state["research_session"] = uuid.uuid4().hex
st.sidebar.metric("USAspending calls this session", live_awards.count(st.session_state["research_session"]))
st.sidebar.caption("SAM.gov API calls: 0 · Award Intelligence: max 5 per run")
st.sidebar.caption("Not Awarded Yet includes unresolved bids 1–90 days after response deadline; this is an internal rule, not official confirmation.")
st.sidebar.caption("Inferred competitor awards count as Lost unless contradictory evidence requires review. Award outcomes depend on available evidence. Pricing and win/loss explanations are hypotheses, not verified debrief findings.")
if (DATA / "build_in_progress.flag").exists():
    st.error("AMAFHH build incomplete or failed. Run amafhh/update_data.bat successfully before using these results.")
    st.stop()
if not all((DATA / name).exists() for name in ("sam_bids.csv", "sam_records.csv")):
    st.info("Populate data/amafhh/input/Submitted_Bids.xlsx, then run amafhh/update_data.bat.")
    st.stop()

bids, notices, award_links = data.get()
if bids.empty:
    st.info("No SAM.gov bids found. Check the AMAFHH input and rebuild.")
    st.stop()
st.session_state["bids_all"] = bids
st.session_state["notices"] = notices
st.session_state["award_links"] = award_links
st.session_state["bids"] = ui.filters(bids)

nav = st.navigation([
    st.Page("views/0_Overview.py", title="Overview", icon=":material/dashboard:", default=True),
    st.Page("views/9_Award_Presentation.py", title="Award Presentation", icon=":material/slideshow:"),
    st.Page("views/10_Bidder_Scorecards.py", title="Bidder scorecards", icon=":material/badge:"),
    st.Page("views/7_Data_Quality.py", title="Submitted Bid Quality", icon=":material/fact_check:"),
    st.Page("views/1_Bid_List.py", title="Our bids", icon=":material/table_view:"),
    st.Page("views/5_Won_Bids.py", title="Won bids", icon=":material/emoji_events:"),
    st.Page("views/2_Lost_vs_Winner.py", title="Lost bids vs winner", icon=":material/compare_arrows:"),
    st.Page("views/3_Competitors.py", title="Competitors", icon=":material/groups:"),
    st.Page("views/6_Award_Research.py", title="Award Intelligence", icon=":material/manage_search:"),
    st.Page("views/4_Opportunities.py", title="Buckets & advice", icon=":material/lightbulb:"),
    st.Page("views/8_Award_Presentation.py", title="Award Presentation (old)", icon=":material/monitoring:", url_path="award_presentation_old"),
])
nav.run()
