"""
Home.py — Minutes AdOps Platform entry point.
Streamlit multi-page app home screen.
"""

import streamlit as st

st.set_page_config(
    page_title="Minutes AdOps Platform",
    page_icon="⚡",
    layout="wide",
)

st.title("⚡ Minutes AdOps Platform")
st.caption("Internal automation tools for Flipkart Minutes paid media operations.")

st.divider()

col1, col2 = st.columns(2, gap="large")

with col1:
    st.markdown("### 📹 Video Push")
    st.markdown(
        "Upload your creator CSV and push partnership ads directly "
        "into Meta ad sets — row by row with live status."
    )
    st.page_link("pages/1_Video_Push.py", label="Open Video Push →", icon="📹")

with col2:
    st.markdown("### 💰 Budget Automation")
    st.markdown(
        "Upload your Budget_Control CSV and apply daily budgets "
        "to Meta campaigns and ad sets. Dry run before going live."
    )
    st.page_link("pages/2_Budget_Automation.py", label="Open Budget Automation →", icon="💰")

st.divider()
st.caption("All tokens are session-only and never stored. Ads are created PAUSED by default.")
