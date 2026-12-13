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

ALL_CATEGORIES = list(CATEGORY_MAP.keys())


def get_subcategories(category: str) -> list[str]:
    return CATEGORY_MAP.get(category, [])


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
    std["Amount"] = std["Credit"] - std["Debit"]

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
        std["Calculated Balance"] = opening_balance + std["Amount"].cumsum()

    # None = not yet answered by user (no auto-fill)
    std["Category"] = None
    std["Sub-Category"] = None
    std = std.reset_index(drop=True)

    summary = {
        "opening_balance": opening_balance,
        "closing_balance": closing_balance,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "net_flow": total_credit - total_debit,
    }
    return std, summary


def build_summary_tables(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    cat_rows = []
    for cat in ALL_CATEGORIES:
        sub_df = df[df["Category"] == cat]
        cat_rows.append(
            {
                "Category": cat,
                "Items": len(sub_df),
                "Debit": float(sub_df["Debit"].sum()) if not sub_df.empty else 0.0,
                "Credit": float(sub_df["Credit"].sum()) if not sub_df.empty else 0.0,
                "Amount (Cr - Dr)": float(sub_df["Amount"].sum()) if not sub_df.empty else 0.0,
            }
        )

    untagged = df[df["Category"].isna()]
    if not untagged.empty:
        cat_rows.append(
            {
                "Category": "Pending",
                "Items": len(untagged),
                "Debit": float(untagged["Debit"].sum()),
                "Credit": float(untagged["Credit"].sum()),
                "Amount (Cr - Dr)": float(untagged["Amount"].sum()),
            }
        )

    tagged = df[df["Category"].notna() & df["Sub-Category"].notna()]
    if not tagged.empty:
        sub_summary = (
            tagged.groupby(["Category", "Sub-Category"], as_index=False)
            .agg(
                Items=("Description", "count"),
                Debit=("Debit", "sum"),
                Credit=("Credit", "sum"),
                Amount=("Amount", "sum"),
            )
            .sort_values(["Category", "Debit", "Credit"], ascending=[True, False, False])
        )
    else:
        sub_summary = pd.DataFrame(columns=["Category", "Sub-Category", "Items", "Debit", "Credit", "Amount"])

    return pd.DataFrame(cat_rows), sub_summary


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
                st.session_state["current_idx"] = 0
                st.session_state["show_summary"] = False
                st.rerun()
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
    total_rows = len(df_view)
    cur_idx = int(st.session_state.get("current_idx", 0))
    cur_idx = max(0, min(cur_idx, total_rows - 1))
    st.session_state["current_idx"] = cur_idx

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Opening Balance", f"₹{summary['opening_balance']:,.2f}")
    m2.metric("Total Debit", f"₹{summary['total_debit']:,.2f}")
    m3.metric("Total Credit", f"₹{summary['total_credit']:,.2f}")
    m4.metric(
        "Closing Balance",
        f"₹{summary['closing_balance']:,.2f}",
        delta=f"₹{summary['net_flow']:,.2f} net",
    )

    answered_count = int((df_view["Category"].notna() & df_view["Sub-Category"].notna()).sum())
    all_done = answered_count == total_rows

    if not st.session_state.get("show_summary", False) and not all_done:
        row = df_view.iloc[cur_idx]
        st.progress(answered_count / total_rows if total_rows else 1.0)
        st.caption(f"Line item **{cur_idx + 1} of {total_rows}**  |  Completed: **{answered_count}/{total_rows}**")

        st.markdown("#### Line Item Details")
        d1, d2, d3, d4, d5 = st.columns([1.5, 3.5, 1.5, 1.5, 1.5])
        d1.write(f"**Date:** {row['Date']}")
        d2.write(f"**Description:** {row['Description']}")
        d3.write(f"**Debit:** ₹{row['Debit']:,.2f}")
        d4.write(f"**Credit:** ₹{row['Credit']:,.2f}")
        d5.write(f"**Amount:** ₹{row['Amount']:,.2f}")

        existing_cat = row["Category"] if row["Category"] in ALL_CATEGORIES else None
        cat_index = ALL_CATEGORIES.index(existing_cat) if existing_cat is not None else None

        c1, c2 = st.columns(2)
        with c1:
            chosen_cat = st.selectbox(
                "Select Category",
                options=ALL_CATEGORIES,
                index=cat_index,
                placeholder="Choose a category...",
                key=f"cat_picker_{cur_idx}",
            )
        with c2:
            valid_subs = get_subcategories(chosen_cat) if chosen_cat else []
            existing_sub = row["Sub-Category"] if row["Sub-Category"] in valid_subs else None
            sub_index = valid_subs.index(existing_sub) if existing_sub is not None else None
            chosen_sub = st.selectbox(
                "Select Sub-Category",
                options=valid_subs,
                index=sub_index,
                placeholder="Choose a sub-category..." if chosen_cat else "Select Category first...",
                disabled=not chosen_cat,
                key=f"sub_picker_{cur_idx}",
            )

        n1, n2, n3, n4 = st.columns([1, 1, 2, 1.5])
        with n1:
            if st.button("⬅️ Previous", use_container_width=True, disabled=cur_idx == 0):
                st.session_state["current_idx"] = cur_idx - 1
                st.rerun()
        with n2:
            if st.button("Next ➡️", use_container_width=True, disabled=cur_idx >= total_rows - 1):
                st.session_state["current_idx"] = cur_idx + 1
                st.rerun()
        with n3:
            if st.button("Save & Next", type="primary", use_container_width=True):
                if not chosen_cat or not chosen_sub:
                    st.warning("Please select both a Category and a Sub-Category.")
                else:
                    updated = df_view.copy()
                    updated.at[cur_idx, "Category"] = chosen_cat
                    updated.at[cur_idx, "Sub-Category"] = chosen_sub
                    st.session_state["statement_df"] = updated

                    new_done = int((updated["Category"].notna() & updated["Sub-Category"].notna()).sum())
                    if new_done == total_rows:
                        st.session_state["show_summary"] = True
                    elif cur_idx < total_rows - 1:
                        st.session_state["current_idx"] = cur_idx + 1
                    st.rerun()
        with n4:
            if st.button("View Summary", use_container_width=True):
                st.session_state["show_summary"] = True
                st.rerun()
    else:
        st.success(f"Summary ready ({answered_count}/{total_rows} line items categorized).")
        if not all_done:
            if st.button("↩️ Continue Line-by-Line Items"):
                st.session_state["show_summary"] = False
                st.rerun()

        cat_sum_df, sub_sum_df = build_summary_tables(df_view)

        st.markdown("### 📊 Category Summary")
        st.dataframe(
            cat_sum_df.style.format(
                {
                    "Debit": "₹{:,.2f}",
                    "Credit": "₹{:,.2f}",
                    "Amount (Cr - Dr)": "₹{:,.2f}",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )

        st.markdown("### 📂 Sub-Category Summary")
        st.dataframe(
            sub_sum_df.style.format(
                {
                    "Debit": "₹{:,.2f}",
                    "Credit": "₹{:,.2f}",
                    "Amount": "₹{:,.2f}",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )

        st.markdown("### 📋 All Line Items")
        st.dataframe(
            df_view.style.format(
                {
                    "Debit": "₹{:,.2f}",
                    "Credit": "₹{:,.2f}",
                    "Amount": "₹{:,.2f}",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )
else:
    st.info("Select your bank format in the sidebar, upload a CSV or XLSX statement, and click **Load Statement**.")
