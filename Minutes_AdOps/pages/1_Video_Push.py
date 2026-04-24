"""
pages/1_Video_Push.py  —  Video Push Streamlit page
"""

from __future__ import annotations

import pandas as pd
import requests
import streamlit as st
import urllib3

from core.meta_video import process_row, get_ig_accounts

urllib3.disable_warnings()

st.set_page_config(page_title="Video Push", page_icon="📹", layout="wide")

ID_COLS       = ["campaign_id", "adset_id", "product_set_id"]
REQUIRED_COLS = {
    "creator_name", "cta_type", "cta_app_install_link",
    "cta_app_landing_link", "campaign_id", "adset_id",
    "ad_name", "product_set_id",
}
MEDIA_COLS = {"ad_code", "instagram_media_id"}
STATUS_EMOJI = {
    "pending": "⏳", "running": "🔄", "success": "✅",
    "failed": "❌", "ineligible": "⚠️", "skipped": "⏭️",
}

with st.sidebar:
    st.header("⚙️ Account Config")
    st.caption("Pre-filled with Minutes defaults.")
    ad_account_id    = st.text_input("Ad Account ID",        value="1549883851784009")
    facebook_page_id = st.text_input("Facebook Page ID",     value="336701269535125")
    ig_account_id    = st.text_input("Instagram Account ID", value="17841467737662719")
    st.divider()
    st.caption("**Required CSV columns**")
    st.code("creator_name · cta_type\ncta_app_install_link\ncta_app_landing_link\ncampaign_id · adset_id\nad_name · product_set_id", language=None)
    st.caption("**+ one of:** `ad_code` or `instagram_media_id`")

st.title("📹 Video Push")
st.caption("Push creator partnership ads to Meta ad sets via CSV.")

with st.expander("🔍 Verify Account Config (run first)", expanded=False):
    verify_token = st.text_input("Token for verification", type="password", key="verify_token")
    if st.button("Verify Accounts"):
        if not verify_token:
            st.warning("Enter a token first.")
        else:
            me = requests.get("https://graph.facebook.com/v23.0/me",
                              params={"access_token": verify_token, "fields": "id,name"}, verify=False)
            if me.status_code != 200:
                st.error(f"Token invalid: {me.json()}")
            else:
                st.success(f"Token OK — {me.json().get('name')} ({me.json().get('id')})")
                pg = requests.get(f"https://graph.facebook.com/v23.0/{facebook_page_id}",
                                  params={"access_token": verify_token,
                                          "fields": "name,instagram_business_account"}, verify=False).json()
                st.write("**Facebook Page:**", pg.get("name", "-"))
                ig_from_page = pg.get("instagram_business_account", {}).get("id")
                st.write("**IG linked to page:**", ig_from_page or "None found")
                aa = requests.get(f"https://graph.facebook.com/v23.0/act_{ad_account_id}",
                                  params={"access_token": verify_token,
                                          "fields": "name,instagram_accounts{id,name,username}"}, verify=False).json()
                ig_list = aa.get("instagram_accounts", {}).get("data", [])
                if ig_list:
                    for a in ig_list:
                        st.code(f"ID: {a.get('id')}  @{a.get('username','?')}")
                else:
                    st.write("**IG via ad account:** None found")

st.subheader("Step 1 — Upload CSV")
uploaded = st.file_uploader("Upload creator CSV", type=["csv"], label_visibility="collapsed")
if not uploaded:
    st.info("Upload a CSV to get started.")
    st.stop()

try:
    df = pd.read_csv(uploaded, dtype={c: str for c in ID_COLS})
except Exception as e:
    st.error(f"Could not read CSV: {e}")
    st.stop()

for col in df.select_dtypes(include="object").columns:
    df[col] = df[col].str.strip()

missing = REQUIRED_COLS - set(df.columns)
if missing:
    st.error(f"Missing columns: {', '.join(sorted(missing))}")
    st.stop()

if not (MEDIA_COLS & set(df.columns)):
    st.error("CSV must have `ad_code` or `instagram_media_id`.")
    st.stop()

df = df[~df["product_set_id"].fillna("").str.lower().isin(["error", "eror", "", "nan", "none"])]
if df.empty:
    st.warning("No valid rows after filtering.")
    st.stop()

st.success(f"✅ {len(df)} rows loaded")
with st.expander("Preview", expanded=True):
    st.dataframe(df, use_container_width=True)

st.divider()
st.subheader("Step 2 — Access Token")
token = st.text_input("Meta Access Token", type="password",
                      placeholder="Paste token here...", label_visibility="collapsed")
if not token:
    st.info("Enter your Meta access token.")
    st.stop()
st.success("✅ Token received.")

st.divider()
st.subheader("Step 3 — Push to Meta")
run = st.button("🚀 Push Videos to Meta", type="primary", use_container_width=True)
if not run:
    st.stop()

config = {
    "access_token": token, "ad_account_id": ad_account_id,
    "facebook_page_id": facebook_page_id, "ig_account_id": ig_account_id,
    "use_eligibility_api": False,
}

rows     = df.to_dict("records")
total    = len(rows)
results  = []
live     = [{"ad_name": r.get("ad_name", ""), "status": "pending",
             "published_ad_id": None, "creative_id": None,
             "video_id": None, "error_message": ""} for r in rows]

progress = st.progress(0, text="Starting...")
tbl_ph   = st.empty()


def render(ph, statuses):
    ph.dataframe(pd.DataFrame([{
        "Ad Name":      s["ad_name"],
        "Status":       f"{STATUS_EMOJI.get(s['status'], '')} {s['status'].capitalize()}",
        "Published Ad": s.get("published_ad_id") or "-",
        "Creative ID":  s.get("creative_id") or "-",
        "Error":        s.get("error_message") or "",
    } for s in statuses]), use_container_width=True, hide_index=True)


render(tbl_ph, live)

for i, row in enumerate(rows):
    progress.progress(i / total, text=f"Processing {row.get('ad_name', f'Row {i+1}')} ({i+1}/{total})...")
    live[i]["status"] = "running"
    render(tbl_ph, live)
    result = process_row(row, config)
    results.append(result)
    live[i].update({
        "status": result.get("status", "failed"),
        "published_ad_id": result.get("published_ad_id"),
        "creative_id": result.get("creative_id"),
        "video_id": result.get("video_id"),
        "error_message": result.get("error_message", ""),
    })
    render(tbl_ph, live)

progress.progress(1.0, text="Done!")

st.divider()
result_df = pd.DataFrame(results)
c1, c2, c3 = st.columns(3)
c1.metric("✅ Success",    int((result_df["status"] == "success").sum()))
c2.metric("❌ Failed",     int((result_df["status"] == "failed").sum()))
c3.metric("⚠️ Ineligible", int((result_df["status"] == "ineligible").sum()))

out_cols  = ["creator_name", "ad_name", "campaign_id", "adset_id",
             "published_ad_id", "creative_id", "video_id", "status", "error_message", "ad_code", "cta_type"]
out_df    = result_df[[c for c in out_cols if c in result_df.columns]]
csv_bytes = out_df.to_csv(index=False).encode("utf-8")

st.download_button("⬇️ Download Results CSV", data=csv_bytes,
                   file_name=f"video_push_results_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.csv",
                   mime="text/csv", type="primary")
