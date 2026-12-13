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

# --- 2. EXACT TAXONOMY (NO AUTO-FILLS) ---
CATEGORY_MAP: dict[str, list[str]] = {
    "Income": [
        "Salary",
        "Other Credits",
        "Stake Income",
        "Investment Returns",
        "House",
        "Happay Reimb",
        "Jaipur Trip",
        "Interbank Fund Transfer",
        "Cash deposit",
    ],
    "Expenses": [
        "Food",
        "Fuel",
        "House exp",
        "Personal",
        "Stake Expense",
        "Misc",
        "Jaipur Trip",
        "Happay Exp",
        "House exp new",
        "Sports",
        "Interbank Fund Transfer",
    ],
    "Investments": [
        "Mutual Funds",
        "Stock",
        "FNO",
        "Gold",
        "Investment Capital Return",
        "FNO Return",
        "ETF",
        "Mutual Funds before tracking",
        "Mutual Funds new",
    ],
    "Savings": [
        "Salary Amt",
        "Extra income",
        "Savings Withdrawn",
        "Slice Account",
    ],
}

ALL_CATEGORIES = list(CATEGORY_MAP.keys()) + ["Action Required"]
ALL_SUB_CATEGORIES = sorted(
    {sub for subs in CATEGORY_MAP.values() for sub in subs} | {"Uncategorized"}
)


def init_blank_categories(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["Category"] = "Action Required"
    out["Sub-Category"] = "Uncategorized"
    return out


# --- 3. BANK COLUMN MAPPINGS & EXTRACTION ---
MAPPINGS = {
    "HDFC Bank": {
        "date": "Date",
        "description": "Narration",
        "debit": "Withdrawal Amt.",
        "credit": "Deposit Amt.",
        "balance": "Closing Balance",
    },
    "ICICI Bank": {
        "date": "Value Date",
        "description": "Description",
        "debit": "Debit",
        "credit": "Credit",
        "balance": "Balance",
    },
    "SBI": {
        "date": "Date",
        "description": "Description",
        "debit": "Debit",
        "credit": "Credit",
        "balance": "Balance",
    },
}


def _clean_numeric_col(series: pd.Series) -> pd.Series:
    cleaned = (
        series.astype(str)
        .str.replace(r"[₹,\s]", "", regex=True)
        .replace({"": np.nan, "nan": np.nan, "None": np.nan})
    )
    return pd.to_numeric(cleaned, errors="coerce")


def process_initial_data(
    df: pd.DataFrame,
    mapping: dict[str, str | None],
    manual_opening_balance: float = 0.0,
    use_manual_opening: bool = False,
) -> tuple[pd.DataFrame, dict[str, float]]:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    required_keys = ["date", "description", "debit", "credit"]
    missing_cols = [mapping[k] for k in required_keys if mapping.get(k) not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing expected columns for selected bank format: {', '.join(missing_cols)}")

    std = pd.DataFrame()
    std["Date"] = df[mapping["date"]]
    std["Description"] = df[mapping["description"]].astype(str).str.strip()
    std["Debit"] = _clean_numeric_col(df[mapping["debit"]]).fillna(0.0)
    std["Credit"] = _clean_numeric_col(df[mapping["credit"]]).fillna(0.0)

    total_debit = float(std["Debit"].sum())
    total_credit = float(std["Credit"].sum())

    bal_col_name = mapping.get("balance")
    has_statement_balance = bool(bal_col_name and bal_col_name in df.columns)

    if has_statement_balance and not use_manual_opening:
        bal_series = _clean_numeric_col(df[bal_col_name]).dropna()
        if bal_series.empty:
            raise ValueError(f"Balance column '{bal_col_name}' has no valid numeric values.")
        std["Statement Balance"] = _clean_numeric_col(df[bal_col_name])
        closing_balance = float(bal_series.iloc[-1])
        first_bal = float(bal_series.iloc[0])
        first_debit = float(std["Debit"].iloc[0])
        first_credit = float(std["Credit"].iloc[0])
        opening_balance = first_bal - first_credit + first_debit
    else:
        opening_balance = float(manual_opening_balance)
        closing_balance = opening_balance + total_credit - total_debit
        std["Calculated Balance"] = opening_balance + (std["Credit"] - std["Debit"]).cumsum()

    std = init_blank_categories(std)

    summary = {
        "opening_balance": opening_balance,
        "closing_balance": closing_balance,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "net_flow": total_credit - total_debit,
    }
    return std, summary


# --- 4. SIDEBAR UPLOADER ---
with st.sidebar:
    st.markdown("### 🛠️ Statement Upload")
    bank_choice = st.selectbox("Select Bank Format", list(MAPPINGS.keys()))

    use_manual_opening = st.checkbox("Enter Opening Balance manually", value=False)
    manual_opening = st.number_input(
        "Opening Balance (₹)",
        value=0.0,
        step=100.0,
        format="%.2f",
        disabled=not use_manual_opening,
    )

    uploaded_file = st.file_uploader("Upload Statement File", type=["csv", "xlsx"])

    if uploaded_file is not None:
        if st.button("📥 Load Statement", use_container_width=True):
            try:
                ext = os.path.splitext(uploaded_file.name)[1].lower()
                raw_df = pd.read_csv(uploaded_file) if ext == ".csv" else pd.read_excel(uploaded_file)
                statement_df, balance_summary = process_initial_data(
                    raw_df,
                    MAPPINGS[bank_choice],
                    manual_opening_balance=manual_opening,
                    use_manual_opening=use_manual_opening,
                )
                st.session_state["statement_df"] = statement_df
                st.session_state["balance_summary"] = balance_summary
                st.session_state["uploaded_filename"] = uploaded_file.name
                st.success("Statement loaded.")
            except Exception as exc:
                st.error(f"Could not process file: {exc}")

# --- 5. MAIN VIEW ---
st.markdown(
    """<div class="dashboard-title"><h1>⚡ MoneyMentor <span style='color:#FFD700;'>Pro</span></h1></div>""",
    unsafe_allow_html=True,
)

if "statement_df" in st.session_state:
    df_view = st.session_state["statement_df"]
    summary = st.session_state["balance_summary"]

    st.caption(f"Loaded file: **{st.session_state.get('uploaded_filename', 'Statement')}** ({len(df_view)} rows)")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Opening Balance", f"₹{summary['opening_balance']:,.2f}")
    m2.metric("Total Debit", f"₹{summary['total_debit']:,.2f}")
    m3.metric("Total Credit", f"₹{summary['total_credit']:,.2f}")
    m4.metric(
        "Closing Balance",
        f"₹{summary['closing_balance']:,.2f}",
        delta=f"₹{summary['net_flow']:,.2f} net",
    )

    st.markdown("### 📝 Transactions & Categories")
    edited_df = st.data_editor(
        df_view,
        use_container_width=True,
        num_rows="fixed",
        column_config={
            "Debit": st.column_config.NumberColumn("Debit (₹)", format="₹%.2f"),
            "Credit": st.column_config.NumberColumn("Credit (₹)", format="₹%.2f"),
            "Category": st.column_config.SelectboxColumn(
                "Category",
                options=ALL_CATEGORIES,
                required=True,
            ),
            "Sub-Category": st.column_config.SelectboxColumn(
                "Sub-Category",
                options=ALL_SUB_CATEGORIES,
                required=True,
            ),
        },
        key="statement_editor",
    )

    if not edited_df.equals(df_view):
        st.session_state["statement_df"] = edited_df
        st.rerun()

    st.markdown("### 📂 Expense Breakdown by Sub-Category")
    expenses_df = st.session_state["statement_df"][
        st.session_state["statement_df"]["Category"] == "Expenses"
    ]
    if not expenses_df.empty:
        sub_summary = (
            expenses_df.groupby("Sub-Category", as_index=False)["Debit"]
            .agg(Transactions="count", Total_Expense="sum")
            .sort_values("Total_Expense", ascending=False)
        )
        st.dataframe(
            sub_summary.style.format({"Total_Expense": "₹{:,.2f}"}),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No rows currently categorized under **Expenses**.")
else:
    st.info("Select your bank format in the sidebar, upload a CSV or XLSX statement, and click **Load Statement**.")
