import json
import os
import numpy as np
import pandas as pd
import streamlit as st

RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")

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

# --- 2. EXACT TAXONOMY ---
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


def get_valid_subcategories(category: str) -> list[str]:
    if category in CATEGORY_MAP:
        return CATEGORY_MAP[category] + ["Uncategorized"]
    return ["Uncategorized"]


def enforce_subcategory_validity(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for idx in out.index:
        cat = out.at[idx, "Category"]
        if cat not in ALL_CATEGORIES:
            cat = "Action Required"
            out.at[idx, "Category"] = cat
        allowed = set(get_valid_subcategories(cat))
        sub = out.at[idx, "Sub-Category"]
        if sub not in allowed:
            out.at[idx, "Sub-Category"] = "Uncategorized"
    return out


# --- 3. SAVED RULES PERSISTENCE ---
def load_saved_rules() -> dict[str, dict[str, str]]:
    if not os.path.exists(RULES_FILE):
        return {}
    try:
        with open(RULES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        cleaned: dict[str, dict[str, str]] = {}
        for desc, rule in data.items():
            if not isinstance(rule, dict):
                continue
            cat = rule.get("Category", "Action Required")
            sub = rule.get("Sub-Category", "Uncategorized")
            if cat in ALL_CATEGORIES and sub in set(get_valid_subcategories(cat)):
                cleaned[str(desc).strip()] = {"Category": cat, "Sub-Category": sub}
        return cleaned
    except Exception:
        return {}


def save_rules(rules: dict[str, dict[str, str]]) -> None:
    with open(RULES_FILE, "w", encoding="utf-8") as f:
        json.dump(rules, f, indent=2, ensure_ascii=False)


def apply_rules_to_df(df: pd.DataFrame, rules: dict[str, dict[str, str]]) -> pd.DataFrame:
    out = df.copy()
    if "Category" not in out.columns:
        out["Category"] = "Action Required"
    if "Sub-Category" not in out.columns:
        out["Sub-Category"] = "Uncategorized"

    for idx in out.index:
        desc = str(out.at[idx, "Description"]).strip()
        if desc in rules:
            out.at[idx, "Category"] = rules[desc]["Category"]
            out.at[idx, "Sub-Category"] = rules[desc]["Sub-Category"]
    return enforce_subcategory_validity(out)


# --- 4. BANK COLUMN MAPPINGS & EXTRACTION ---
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
    rules: dict[str, dict[str, str]] | None = None,
    use_saved_rules: bool = True,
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

    std["Category"] = "Action Required"
    std["Sub-Category"] = "Uncategorized"
    if use_saved_rules and rules:
        std = apply_rules_to_df(std, rules)

    std = std.reset_index(drop=True)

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


# Initialize saved rules in session state
if "saved_rules" not in st.session_state:
    st.session_state["saved_rules"] = load_saved_rules()

# --- 5. SIDEBAR UPLOADER & RULES ---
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

    use_saved_rules = st.checkbox(
        f"Auto-apply saved rules ({len(st.session_state['saved_rules'])} saved)",
        value=True,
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
                    rules=st.session_state["saved_rules"],
                    use_saved_rules=use_saved_rules,
                )
                st.session_state["statement_df"] = statement_df
                st.session_state["balance_summary"] = balance_summary
                st.session_state["uploaded_filename"] = uploaded_file.name
                st.success("Statement loaded.")
            except Exception as exc:
                st.error(f"Could not process file: {exc}")

    if st.session_state["saved_rules"]:
        with st.expander(f"💾 Saved Rules ({len(st.session_state['saved_rules'])})"):
            rules_preview = [
                {"Description": k, "Category": v["Category"], "Sub-Category": v["Sub-Category"]}
                for k, v in st.session_state["saved_rules"].items()
            ]
            st.dataframe(pd.DataFrame(rules_preview), use_container_width=True, hide_index=True)
            if st.button("🗑️ Clear Saved Rules", use_container_width=True):
                st.session_state["saved_rules"] = {}
                save_rules({})
                st.rerun()

# --- 6. MAIN VIEW ---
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

    # Grouped Description Tagging (fastest way to clear repeated descriptions)
    st.markdown("### ⚡ Tag by Unique Description")
    pending_df = df_view[df_view["Category"] == "Action Required"]
    desc_source = pending_df if not pending_df.empty else df_view

    grouped_counts = (
        desc_source.groupby("Description", as_index=False)
        .agg(Count=("Description", "count"), Total_Debit=("Debit", "sum"), Total_Credit=("Credit", "sum"))
        .sort_values(["Count", "Total_Debit"], ascending=[False, False])
    )

    if not grouped_counts.empty:
        desc_options = grouped_counts["Description"].tolist()
        desc_labels = {
            row["Description"]: (
                f"{row['Description']}  —  ({row['Count']}x | Dr ₹{row['Total_Debit']:,.0f} | Cr ₹{row['Total_Credit']:,.0f})"
            )
            for _, row in grouped_counts.iterrows()
        }

        g1, g2, g3 = st.columns([3, 1.5, 1.5])
        with g1:
            selected_desc = st.selectbox(
                "Select Description (sorted by frequency)",
                options=desc_options,
                format_func=lambda x: desc_labels.get(x, x),
                key="grouped_desc_select",
            )
        with g2:
            bulk_cat = st.selectbox("Category", ALL_CATEGORIES, key="bulk_cat_select")
        with g3:
            valid_bulk_subs = get_valid_subcategories(bulk_cat)
            bulk_sub = st.selectbox(
                f"Sub-Category ({bulk_cat})",
                valid_bulk_subs,
                key="bulk_sub_select",
            )

        b1, b2 = st.columns([2, 1])
        with b1:
            remember_rule = st.checkbox("Save this rule to `rules.json` for future statements", value=True)
        with b2:
            if st.button("✅ Tag All Matching Rows", use_container_width=True):
                updated = df_view.copy()
                mask = updated["Description"].astype(str).str.strip() == str(selected_desc).strip()
                updated.loc[mask, "Category"] = bulk_cat
                updated.loc[mask, "Sub-Category"] = bulk_sub
                updated = enforce_subcategory_validity(updated)
                st.session_state["statement_df"] = updated

                if remember_rule and bulk_cat != "Action Required":
                    rules_copy = dict(st.session_state["saved_rules"])
                    rules_copy[str(selected_desc).strip()] = {
                        "Category": bulk_cat,
                        "Sub-Category": updated.loc[mask, "Sub-Category"].iloc[0],
                    }
                    st.session_state["saved_rules"] = rules_copy
                    save_rules(rules_copy)

                st.rerun()
    else:
        st.success("All transactions have been categorized!")

    # Single unified table for viewing and inline tweaking
    st.markdown("### 📝 Master Statement Editor")
    filter_cat = st.selectbox("Filter Table by Category", ["All"] + ALL_CATEGORIES, key="table_filter_cat")
    table_to_show = df_view if filter_cat == "All" else df_view[df_view["Category"] == filter_cat]

    edited_df = st.data_editor(
        table_to_show,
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
        key="master_statement_editor",
    )

    if not edited_df.equals(table_to_show):
        merged = df_view.copy()
        merged.loc[edited_df.index, edited_df.columns] = edited_df
        st.session_state["statement_df"] = enforce_subcategory_validity(merged)
        st.rerun()

    # Category Summary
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

    # Sub-Category Summary per Category
    st.markdown("### 📂 Sub-Category Summary")
    for cat in CATEGORY_MAP:
        cat_rows = st.session_state["statement_df"][
            st.session_state["statement_df"]["Category"] == cat
        ]
        with st.expander(f"{cat} ({len(cat_rows)} rows)"):
            if not cat_rows.empty:
                sub_summary = (
                    cat_rows.groupby("Sub-Category", as_index=False)
                    .agg(
                        Transactions=("Description", "count"),
                        Total_Debit=("Debit", "sum"),
                        Total_Credit=("Credit", "sum"),
                    )
                    .sort_values(["Total_Debit", "Total_Credit"], ascending=False)
                )
                st.dataframe(
                    sub_summary.style.format(
                        {
                            "Total_Debit": "₹{:,.2f}",
                            "Total_Credit": "₹{:,.2f}",
                        }
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("No transactions assigned yet.")
else:
    st.info("Select your bank format in the sidebar, upload a CSV or XLSX statement, and click **Load Statement**.")
