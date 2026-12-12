"""Dashboard: monthly totals, spending by category, income vs expenses."""

import altair as alt
import streamlit as st

import database
import sample_data
from helpers import money, month_label, this_month

st.title("📊 Dashboard")

months = database.months_with_data()
if not months:
    st.subheader("Welcome! 👋")
    st.write("Add your income and expenses to see where your money goes. "
             "Or load some made-up sample data to look around first.")
    st.page_link("app_pages/transactions.py", label="Add a transaction", icon="🧾")
    if st.button("Load sample data"):
        sample_data.load_sample_data()
        st.rerun()
    st.stop()

choices = sorted(set(months) | {this_month()}, reverse=True)
month = st.selectbox("Month", choices, format_func=month_label)
summary = database.get_summary(month)

if summary["has_sample_data"]:
    with st.container(border=True):
        st.write("🧪 You're looking at made-up sample data.")
        if st.button("Remove sample data"):
            database.delete_sample_data()
            st.rerun()

col1, col2, col3, col4 = st.columns(4)
col1.metric("Income", money(summary["income"], decimals=0), border=True)
col2.metric("Expenses", money(summary["expenses"], decimals=0), border=True)
col3.metric("Saved this month", money(summary["saved"], decimals=0), border=True)
col4.metric("Total balance (all time)", money(summary["balance"], decimals=0), border=True)

left, right = st.columns(2)

with left:
    st.subheader("Where your money went")
    categories = summary["spending_by_category"]
    if categories:
        st.bar_chart(categories, x="category", y="total", horizontal=True, sort="-total",
                     x_label="", y_label="", color="#0d9488")
        biggest = categories[0]
        share = biggest["total"] / summary["expenses"] * 100
        st.caption(f"Your biggest expense was **{biggest['category']}**: "
                   f"{money(biggest['total'])}, or {share:.0f}% of this month's spending.")
    else:
        st.info("No expenses this month.")

with right:
    st.subheader("Income vs expenses")
    # st.bar_chart rotates the month labels; Altair lets us keep them upright.
    bars = []
    for m in summary["last_6_months"]:
        month_name = month_label(m["month"], short=True)
        bars.append({"Month": month_name, "Type": "Income", "Amount": m["income"]})
        bars.append({"Month": month_name, "Type": "Expenses", "Amount": m["expenses"]})

    chart = alt.Chart(alt.Data(values=bars)).mark_bar().encode(
        x=alt.X("Month:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
        xOffset=alt.XOffset("Type:N", sort=["Income", "Expenses"]),
        y=alt.Y("Amount:Q", title=None),
        color=alt.Color("Type:N", title=None, legend=alt.Legend(orient="bottom"),
                        scale=alt.Scale(domain=["Income", "Expenses"], range=["#10b981", "#f43f5e"])),
        tooltip=["Month:N", "Type:N", alt.Tooltip("Amount:Q", format=",.2f")],
    )
    st.altair_chart(chart)
    st.caption("The last 6 months that have transactions.")
