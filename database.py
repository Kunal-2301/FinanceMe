"""SQLite storage for transactions, plus the totals used by the dashboard and the assistant."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).parent / "finance.db"

CATEGORIES = {
    "expense": [
        "Food & Dining",
        "Groceries",
        "Transport",
        "Shopping",
        "Bills & Utilities",
        "Rent",
        "Health",
        "Entertainment",
        "Education",
        "Travel",
        "Subscriptions",
        "Other",
    ],
    "income": ["Salary", "Freelance", "Interest", "Gifts", "Other Income"],
}


@contextmanager
def get_connection():
    """Open the database, commit on success, always close."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def create_tables():
    """Create the transactions table if needed. Safe to call on every start."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                date        TEXT    NOT NULL,           -- 'YYYY-MM-DD'
                description TEXT    NOT NULL,
                amount      REAL    NOT NULL,           -- always positive; type gives the direction
                type        TEXT    NOT NULL,           -- 'income' | 'expense'
                category    TEXT    NOT NULL,
                is_sample   INTEGER NOT NULL DEFAULT 0
            )
            """
        )


def check_transaction(t):
    """Return what's wrong with transaction `t`, or None if it's valid."""
    if t["type"] not in CATEGORIES:
        return "Type must be 'income' or 'expense'."
    if t["amount"] is None or t["amount"] <= 0:
        return "Enter an amount greater than 0."
    if not t["description"].strip():
        return "Add a short description."
    if len(t["description"]) > 200:
        return "Keep the description under 200 characters."
    if t["category"] not in CATEGORIES[t["type"]]:
        return "Pick a category."
    return None


def list_transactions(month=None):
    """Transactions, newest first. month='YYYY-MM' limits it to one month."""
    sql = "SELECT * FROM transactions"
    params = []
    if month:
        sql += " WHERE date LIKE ?"
        params.append(f"{month}-%")
    sql += " ORDER BY date DESC, id DESC"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def get_transaction(transaction_id):
    """One transaction as a dict, or None."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (transaction_id,)).fetchone()
    return dict(row) if row else None


def add_transactions(transactions, is_sample=False):
    """Insert several transactions in one go."""
    rows = [
        (t["date"], t["description"], t["amount"], t["type"], t["category"], int(is_sample))
        for t in transactions
    ]
    with get_connection() as conn:
        conn.executemany(
            "INSERT INTO transactions (date, description, amount, type, category, is_sample) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )


def add_transaction(t):
    """Insert a transaction and return it with its new id."""
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO transactions (date, description, amount, type, category) "
            "VALUES (?, ?, ?, ?, ?)",
            (t["date"], t["description"], t["amount"], t["type"], t["category"]),
        )
        new_id = cursor.lastrowid
    return get_transaction(new_id)


def update_transaction(transaction_id, t):
    """Update a transaction. Returns it, or None if the id doesn't exist."""
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE transactions SET date = ?, description = ?, amount = ?, type = ?, category = ? "
            "WHERE id = ?",
            (t["date"], t["description"], t["amount"], t["type"], t["category"], transaction_id),
        )
    if cursor.rowcount == 0:
        return None
    return get_transaction(transaction_id)


def delete_transaction(transaction_id):
    """Delete a transaction. Returns True if a row was removed."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
    return cursor.rowcount > 0


def delete_sample_data():
    """Delete only the sample rows."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM transactions WHERE is_sample = 1")
    return cursor.rowcount


# Amounts are stored as REAL, so sums can drift (0.1 + 0.2 = 0.30000000000000004).
# Every total below is rounded to 2 decimals.


def months_with_data():
    """Months that have transactions, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT substr(date, 1, 7) AS month FROM transactions ORDER BY month DESC"
        ).fetchall()
    return [row["month"] for row in rows]


def monthly_totals(up_to_month=None, limit=None):
    """Income and expenses per month, oldest first.
    up_to_month skips later months; limit keeps only the most recent ones."""
    sql = """
        SELECT substr(date, 1, 7) AS month,
               SUM(CASE WHEN type = 'income'  THEN amount ELSE 0 END) AS income,
               SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END) AS expenses
        FROM transactions
    """
    params = []
    if up_to_month:
        sql += " WHERE substr(date, 1, 7) <= ?"
        params.append(up_to_month)
    sql += " GROUP BY month ORDER BY month DESC"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    months = [
        {
            "month": row["month"],
            "income": round(row["income"], 2),
            "expenses": round(row["expenses"], 2),
            "saved": round(row["income"] - row["expenses"], 2),
        }
        for row in rows
    ]
    months.reverse()
    return months


def spending_by_category(month):
    """Spending per category for one month, biggest first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT category, SUM(amount) AS total
            FROM transactions
            WHERE type = 'expense' AND date LIKE ?
            GROUP BY category
            ORDER BY total DESC
            """,
            (f"{month}-%",),
        ).fetchall()
    return [{"category": row["category"], "total": round(row["total"], 2)} for row in rows]


def get_summary(month):
    """Everything the dashboard shows for one month."""
    this_month = monthly_totals(up_to_month=month, limit=1)
    # monthly_totals returns the latest month with data up to `month`;
    # if that isn't `month` itself, the month is empty.
    if this_month and this_month[0]["month"] == month:
        totals = this_month[0]
    else:
        totals = {"income": 0, "expenses": 0, "saved": 0}

    with get_connection() as conn:
        overall = conn.execute(
            """
            SELECT COUNT(*) AS count,
                   SUM(CASE WHEN type = 'income' THEN amount ELSE -amount END) AS balance,
                   SUM(is_sample) AS sample_count
            FROM transactions
            """
        ).fetchone()

    return {
        "month": month,
        "income": totals["income"],
        "expenses": totals["expenses"],
        "saved": totals["saved"],
        "spending_by_category": spending_by_category(month),
        "last_6_months": monthly_totals(up_to_month=month, limit=6),
        "balance": round(overall["balance"] or 0, 2),  # SUM over no rows is NULL
        "transaction_count": overall["count"],
        "has_sample_data": bool(overall["sample_count"]),
    }
