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


def get_valid_subcategories(category: str) -> list[str]:
    if category in CATEGORY_MAP:
        return CATEGORY_MAP[category] + ["Uncategorized"]
    return ["Uncategorized"]


def enforce_subcategory_validity(df: pd.DataFrame) -> pd.DataFrame:
    """Ensures every row's Sub-Category belongs to its Category; resets invalid ones to 'Uncategorized'."""
    out = df.copy()
    for idx, row in out.iterrows():
        cat = row.get("Category", "Action Required")
        if cat not in ALL_CATEGORIES:
            cat = "Action Required"
            out.at[idx, "Category"] = cat
        allowed = set(get_valid_subcategories(cat))
        sub = row.get("Sub-Category", "Uncategorized")
        if sub not in allowed:
            out.at[idx, "Sub-Category"] = "Uncategorized"
    return out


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


def build_category_summary(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cat in ALL_CATEGORIES:
        sub_df = df[df["Category"] == cat]
        debit_sum = float(sub_df["Debit"].sum()) if not sub_df.empty else 0.0
        credit_sum = float(sub_df["Credit"].sum()) if not sub_df.empty else 0.0
        rows.append(
            {
                "Category": cat,
                "Transactions": len(sub_df),
                "Total Debit": debit_sum,
                "Total Credit": credit_sum,
                "Net (Credit - Debit)": credit_sum - debit_sum,
            }
        )
    return pd.DataFrame(rows)


def render_category_editor(df_full: pd.DataFrame, target_category: str, widget_key: str) -> pd.DataFrame:
    subset = df_full[df_full["Category"] == target_category].copy()
    if subset.empty:
        st.info(f"No transactions currently in **{target_category}**.")
        return df_full

    valid_subs = get_valid_subcategories(target_category)
    edited_sub = st.data_editor(
        subset,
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
                f"Sub-Category ({target_category})",
                options=valid_subs,
                required=True,
            ),
        },
        key=widget_key,
    )

    if not edited_sub.equals(subset):
        updated_full = df_full.copy()
        updated_full.loc[edited_sub.index, edited_sub.columns] = edited_sub
        return enforce_subcategory_validity(updated_full)

    return df_full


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

    st.markdown("### 📝 Categorize Transactions (Sub-Categories Filtered by Category)")
    tabs = st.tabs([f"{cat} ({len(df_view[df_view['Category'] == cat])})" for cat in ALL_CATEGORIES])

    new_df = df_view.copy()
    for tab, cat in zip(tabs, ALL_CATEGORIES):
        with tab:
            new_df = render_category_editor(new_df, cat, widget_key=f"editor_{cat}")

    if not new_df.equals(df_view):
        st.session_state["statement_df"] = new_df
        st.rerun()

    st.markdown("### 📊 Category Summary")
    cat_summary = build_category_summary(st.session_state["statement_df"])
    st.dataframe(
        cat_summary.style.format(
            {
                "Total Debit": "₹{:,.2f}",
                "Total Credit": "₹{:,.2f}",
                "Net (Credit - Debit)": "₹{:,.2f}",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("### 📂 Sub-Category Breakdown by Category")
    for cat in CATEGORY_MAP:
        cat_rows = st.session_state["statement_df"][
            st.session_state["statement_df"]["Category"] == cat
        ]
        with st.expander(f"{cat} — Sub-Category Totals ({len(cat_rows)} rows)"):
            if not cat_rows.empty:
                sub_table = (
                    cat_rows.groupby("Sub-Category", as_index=False)
                    .agg(
                        Transactions=("Description", "count"),
                        Total_Debit=("Debit", "sum"),
                        Total_Credit=("Credit", "sum"),
                    )
                    .sort_values(["Total_Debit", "Total_Credit"], ascending=False)
                )
                st.dataframe(
                    sub_table.style.format(
                        {
                            "Total_Debit": "₹{:,.2f}",
                            "Total_Credit": "₹{:,.2f}",
                        }
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("No transactions assigned to this category yet.")
else:
    st.info("Select your bank format in the sidebar, upload a CSV or XLSX statement, and click **Load Statement**.")
