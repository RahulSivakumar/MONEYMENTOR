import os
import numpy as np
import pandas as pd
import streamlit as st

# --- 1. PAGE CONFIG & THEME ---
st.set_page_config(page_title="MoneyMentor Pro", layout="wide", page_icon="⚡")

st.markdown(
    """
    <style>
    .stApp { background-color: #0a0a0a; color: #FFD700; }
    [data-testid="stSidebar"] { background: #111111; border-right: 1px solid #FFD700; }
    .dashboard-title {
        background: #1a1a1a; padding: 25px; border-radius: 15px;
        box-shadow: 0 0 20px rgba(255, 215, 0, 0.1);
        border-bottom: 4px solid #FFD700; margin-bottom: 25px; text-align: center;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- 2. BANK COLUMN MAPPINGS & EXTRACTION ---
MAPPINGS = {
    "HDFC Bank": {
        "date": "Date",
        "description": "Narration",
        "debit": "Withdrawal Amt.",
        "credit": "Deposit Amt.",
    },
    "ICICI Bank": {
        "date": "Value Date",
        "description": "Description",
        "debit": "Debit",
        "credit": "Credit",
    },
    "SBI": {
        "date": "Date",
        "description": "Description",
        "debit": "Debit",
        "credit": "Credit",
    },
}


def process_initial_data(df: pd.DataFrame, mapping: dict[str, str]) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    missing_cols = [col for col in mapping.values() if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing expected columns for selected bank format: {', '.join(missing_cols)}")

    std = pd.DataFrame()
    std["Date"] = df[mapping["date"]]
    std["Description"] = df[mapping["description"]].astype(str).str.strip()

    for target_col, map_key in [("Debit", "debit"), ("Credit", "credit")]:
        raw_series = (
            df[mapping[map_key]]
            .astype(str)
            .str.replace(r"[₹,\s]", "", regex=True)
            .replace({"": np.nan, "nan": np.nan, "None": np.nan})
        )
        std[target_col] = pd.to_numeric(raw_series, errors="coerce").fillna(0.0)

    return std


# --- 3. SIDEBAR UPLOADER ---
with st.sidebar:
    st.markdown("### 🛠️ Statement Upload")
    bank_choice = st.selectbox("Select Bank Format", list(MAPPINGS.keys()))
    uploaded_file = st.file_uploader("Upload Statement File", type=["csv", "xlsx"])

    if uploaded_file is not None:
        if st.button("📥 Load Statement", use_container_width=True):
            try:
                ext = os.path.splitext(uploaded_file.name)[1].lower()
                raw_df = pd.read_csv(uploaded_file) if ext == ".csv" else pd.read_excel(uploaded_file)
                st.session_state["statement_df"] = process_initial_data(raw_df, MAPPINGS[bank_choice])
                st.session_state["uploaded_filename"] = uploaded_file.name
                st.success("Statement loaded.")
            except Exception as exc:
                st.error(f"Could not process file: {exc}")

# --- 4. MAIN VIEW ---
st.markdown(
    """<div class="dashboard-title"><h1>⚡ MoneyMentor <span style='color:#FFD700;'>Pro</span></h1></div>""",
    unsafe_allow_html=True,
)

if "statement_df" in st.session_state:
    df_view = st.session_state["statement_df"]
    st.caption(f"Loaded file: **{st.session_state.get('uploaded_filename', 'Statement')}** ({len(df_view)} rows)")

    col1, col2, col3 = st.columns(3)
    col1.metric("Total Debit", f"₹{df_view['Debit'].sum():,.2f}")
    col2.metric("Total Credit", f"₹{df_view['Credit'].sum():,.2f}")
    col3.metric("Net Flow (Credit - Debit)", f"₹{(df_view['Credit'].sum() - df_view['Debit'].sum()):,.2f}")

    st.dataframe(df_view, use_container_width=True)
else:
    st.info("Select your bank format in the sidebar, upload a CSV or XLSX statement, and click **Load Statement**.")
