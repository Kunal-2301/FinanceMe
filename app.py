"""Entry point. Run with: streamlit run app.py"""

import streamlit as st
from dotenv import load_dotenv

import database

load_dotenv()
database.create_tables()

st.set_page_config(page_title="AI Finance Tracker", page_icon="💰", layout="wide")

# The page folder is "app_pages", not "pages": Streamlit treats a folder named
# "pages" specially and can skip this file, which breaks the navigation.
page = st.navigation([
    st.Page("app_pages/dashboard.py", title="Dashboard", icon="📊", default=True),
    st.Page("app_pages/transactions.py", title="Transactions", icon="🧾"),
    st.Page("app_pages/assistant_chat.py", title="AI Assistant", icon="🤖"),
])
page.run()
