"""
pages/2_Budget_Automation.py  —  Budget Automation Streamlit page
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from core.meta_budget import (
    BudgetRow,
    extract_rows,
    find_date_column,
    load_budget_csv,
    rows_to_df,
    run_budget_automation,
)

st.set_page_config(page_title="Budget Automation", page_icon="💰", layout="wide")

STATUS_EMOJI = {
    "PENDING": "⏳", "APPLIED": "✅", "FAILED": "❌",
    "SKIPPED": "⏭️", "HOLD": "🚨", "RUNNING": "🔄",
}


def _fmt(s: str) -> str:
    return f"{STATUS_EMOJI.get(s, '')} {s}"


for key, default in {
    "budget_rows": None, "budget_results": None,
    "emergency_stop": False, "date_cols": [], "raw_df": None,
}.items():
    if key not in st.session_state:
        st.session_state[key] = default

with st.sidebar:
    st.header("⚙️ Config")
    token = st.text_input("Meta Access Token", type="password",
                          placeholder="Paste token here...", help="Session-only, never stored.")
    st.divider()
    st.caption("**Expected CSV columns**")
    st.code("Run_Flag\nPlatform\nAd_Account_ID\nLevel\n"
            "Entity_ID\nEntity_Name\nSTATUS\nERROR\n"
            "2026-03-17  ... date cols ...  2026-04-30", language=None)
    st.caption("Run_Flag = **RUN** or **YES** · Platform = **META**")

st.title("💰 Budget Automation")
st.caption("Applies daily budgets from your Budget_Control sheet to Meta campaigns and ad sets.")

st.subheader("Step 1 — Upload Budget_Control CSV")
uploaded = st.file_uploader("Export from Sheets and upload here",
                             type=["csv"], label_visibility="collapsed")
if not uploaded:
    st.info("Upload your Budget_Control CSV to get started.")
    st.stop()

try:
    df, date_cols, _ = load_budget_csv(uploaded)
    st.session_state.raw_df    = df
    st.session_state.date_cols = date_cols
except Exception as e:
    st.error(f"Could not parse CSV: {e}")
    st.stop()

st.success(f"✅ {len(df)} rows loaded · {len(date_cols)} date columns found")
with st.expander("Preview data", expanded=False):
    st.dataframe(df, use_container_width=True)

st.divider()
st.subheader("Step 2 — Select date & confirm token")

col_date, col_tok = st.columns([1, 2])
with col_date:
    target_date = st.date_input("Target date", value=date.today(),
                                help="Defaults to today. Change to back-fill or test a future date.")
with col_tok:
    if not token:
        st.warning("Enter your Meta access token in the sidebar.")

matched_col = find_date_column(date_cols, target_date)
if matched_col:
    st.success(f"Found column **{matched_col}** in CSV")
else:
    available = ", ".join(date_cols[:8]) or "none found"
    st.error(f"No column for **{target_date}**. Available: {available}")
    st.stop()

rows, err = extract_rows(df, date_cols, target_date)
if err:
    st.error(err)
    st.stop()

st.session_state.budget_rows = rows

run_rows  = [r for r in rows if r.run_flag in ("RUN", "YES") and r.platform == "META" and r.budget is not None]
skip_rows = len(rows) - len(run_rows)

c1, c2, c3 = st.columns(3)
c1.metric("Will process", len(run_rows))
c2.metric("Will skip",    skip_rows)
c3.metric("Total budget", f"Rs.{sum(r.budget for r in run_rows):,.0f}" if run_rows else "-")

if run_rows:
    with st.expander("Rows to be processed", expanded=False):
        st.dataframe(pd.DataFrame([{
            "Entity_ID":   r.entity_id,
            "Entity_Name": r.entity_name,
            "Level":       r.level,
            "Budget":      f"{r.budget:,.0f}" if r.budget else "-",
        } for r in run_rows]), use_container_width=True, hide_index=True)

st.divider()
st.subheader("Step 3 — Run")

col_dry, col_live, col_stop = st.columns(3)
with col_dry:
    dry_run_btn = st.button("🔍 DRY RUN", use_container_width=True,
                            help="Simulates — no API calls made.")
with col_live:
    live_run_btn = st.button("🚀 LIVE RUN", type="primary", use_container_width=True,
                             disabled=not token, help="Applies budgets via Meta API.")
with col_stop:
    stop_btn = st.button("🚨 EMERGENCY STOP", use_container_width=True,
                         help="Halts all processing immediately.")

if stop_btn:
    st.session_state.emergency_stop = True
    st.error("Emergency stop activated — all rows will be held.")

if dry_run_btn or live_run_btn:
    if not token and live_run_btn:
        st.error("Enter your Meta access token in the sidebar first.")
        st.stop()
    if not st.session_state.budget_rows:
        st.error("No rows to process.")
        st.stop()

    is_dry = dry_run_btn
    st.session_state.emergency_stop = False
    results: list[BudgetRow] = []

    st.divider()
    st.subheader(f"{'🔍 DRY RUN' if is_dry else '🚀 LIVE RUN'} in progress...")
    if is_dry:
        st.info("Dry run — no budgets will actually change.")

    total    = len(st.session_state.budget_rows)
    progress = st.progress(0, text="Starting...")
    tbl_ph   = st.empty()

    def _render(done: list[BudgetRow]):
        if not done:
            return
        tbl_ph.dataframe(pd.DataFrame([{
            "Entity Name": r.entity_name or r.entity_id,
            "Level":       r.level,
            "Budget":      f"Rs.{r.budget:,.0f}" if r.budget else "-",
            "Status":      _fmt(r.status),
            "Note":        r.error,
        } for r in done]), use_container_width=True, hide_index=True)

    for i, row in enumerate(run_budget_automation(
        st.session_state.budget_rows,
        token=token or "",
        dry_run=is_dry,
        emergency_stop=st.session_state.emergency_stop,
    )):
        results.append(row)
        progress.progress((i + 1) / total,
                          text=f"{row.entity_name or row.entity_id} -> {row.status}")
        _render(results)

    progress.progress(1.0, text="Done!")
    st.session_state.budget_results = results

    applied = sum(1 for r in results if r.status == "APPLIED")
    failed  = sum(1 for r in results if r.status == "FAILED")
    skipped = sum(1 for r in results if r.status in ("SKIPPED", "HOLD"))

    st.divider()
    m1, m2, m3 = st.columns(3)
    m1.metric("✅ Applied",  applied)
    m2.metric("❌ Failed",   failed)
    m3.metric("⏭️ Skipped",  skipped)

    if failed:
        st.warning("Some rows failed. Check the Error column in the download.")

if st.session_state.budget_results:
    st.divider()
    st.subheader("Step 4 — Download results")
    out_df    = rows_to_df(st.session_state.budget_results)
    csv_bytes = out_df.to_csv(index=False).encode("utf-8")
    st.download_button("⬇️ Download Results CSV", data=csv_bytes,
                       file_name=f"budget_results_{target_date}.csv",
                       mime="text/csv", type="primary", use_container_width=True)
