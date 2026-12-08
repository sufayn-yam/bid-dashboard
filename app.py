"""
app.py - starts the SAM.gov Bid Analysis dashboard.   Run:  streamlit run app.py
(or double-click start_dashboard.bat)

Loads the data, draws the sidebar filters once (so they stay the same on every page)
and builds the menu. The pages live in pages/.
"""
import streamlit as st

from core import data, ui

ui.setup("SAM.gov Bid Analysis")

bids, notices, award_links = data.get()
st.session_state["bids_all"] = bids
st.session_state["notices"] = notices
st.session_state["award_links"] = award_links
st.session_state["bids"] = ui.filters(bids)

nav = st.navigation([
    st.Page("views/0_Overview.py", title="Overview", icon=":material/dashboard:", default=True),
    st.Page("views/1_Bid_List.py", title="Our bids", icon=":material/table_view:"),
    st.Page("views/5_Won_Bids.py", title="Won bids", icon=":material/emoji_events:"),
    st.Page("views/2_Lost_vs_Winner.py", title="Lost bids vs winner", icon=":material/compare_arrows:"),
    st.Page("views/3_Competitors.py", title="Competitors", icon=":material/groups:"),
    st.Page("views/4_Opportunities.py", title="Buckets & advice", icon=":material/lightbulb:"),
    st.Page("views/6_Data_Quality.py", title="Submitted Bid Quality", icon=":material/fact_check:"),
    st.Page("views/7_Award_Presentation.py", title="Award presentation", icon=":material/slideshow:"),
    st.Page("views/8_Bidder_Scorecards.py", title="Bidder scorecards", icon=":material/badge:"),
])
nav.run()
