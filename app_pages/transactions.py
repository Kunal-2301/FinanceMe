"""Transactions: list, add, edit and delete."""

from datetime import date

import streamlit as st

import database
from helpers import CURRENCY_SYMBOL, money, month_label


def transaction_form(existing=None):
    """Render the add/edit form. Returns the transaction once submitted and valid, else None."""
    existing = existing or {}

    # Outside the form so changing the type updates the category list immediately.
    kind = st.radio("Type", ["expense", "income"], horizontal=True, format_func=str.capitalize,
                    index=1 if existing.get("type") == "income" else 0)

    with st.form("transaction"):
        left, right = st.columns(2)
        amount = left.number_input(f"Amount ({CURRENCY_SYMBOL})", min_value=0.0, step=100.0, format="%.2f",
                                   value=existing.get("amount"))
        day = right.date_input("Date", value=date.fromisoformat(existing["date"]) if existing else "today")
        description = st.text_input("Description", value=existing.get("description", ""), max_chars=200,
                                    placeholder="e.g. Groceries at DMart" if kind == "expense" else "e.g. Monthly salary")
        options = database.CATEGORIES[kind]
        category = st.selectbox("Category", options, placeholder="Choose a category",
                                index=options.index(existing["category"]) if existing.get("category") in options else None)
        clicked = st.form_submit_button("Save changes" if existing else "Add transaction", type="primary")

    if not clicked:
        return None

    transaction = {
        "date": day.isoformat(),
        "description": description.strip(),
        "amount": round(amount, 2) if amount else amount,
        "type": kind,
        "category": category,
    }
    problem = database.check_transaction(transaction)
    if problem:
        st.error(problem)
        return None
    return transaction


@st.dialog("Add a transaction")
def add_dialog():
    new = transaction_form()
    if new:
        database.add_transaction(new)
        st.rerun()


@st.dialog("Edit transaction")
def edit_dialog(transaction):
    changed = transaction_form(transaction)
    if changed:
        database.update_transaction(transaction["id"], changed)
        st.rerun()

    st.divider()
    sure = st.checkbox("I want to delete this transaction")
    if st.button("Delete", disabled=not sure):
        database.delete_transaction(transaction["id"])
        st.rerun()


st.title("🧾 Transactions")

if st.button("Add a transaction", icon="➕", type="primary"):
    add_dialog()

months = database.months_with_data()
month = st.selectbox("Show", [None] + months, format_func=lambda m: "All months" if m is None else month_label(m))
transactions = database.list_transactions(month)

if not transactions:
    st.info("No transactions yet. Click **Add a transaction** to add your first one.")
    st.stop()

rows = []
for t in transactions:
    sign = "+" if t["type"] == "income" else "-"
    rows.append({
        "Date": t["date"],
        "Description": t["description"] + ("  (sample)" if t["is_sample"] else ""),
        "Category": t["category"],
        "Amount": sign + money(t["amount"]),
    })

st.caption(f"{len(rows)} transactions. Click a row to edit or delete it.")
table = st.dataframe(rows, hide_index=True, on_select="rerun", selection_mode="single-row",
                     column_config={"Amount": st.column_config.TextColumn(alignment="right")})

selected = table.selection.rows
if selected and selected[0] < len(transactions):
    chosen = transactions[selected[0]]
    if st.button(f"Edit or delete “{chosen['description']}”", icon="✏️"):
        edit_dialog(chosen)
