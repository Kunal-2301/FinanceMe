"""MCP server (FastMCP) that lets AI agents read and manage transactions in the same database as the app.

    python mcp_server.py            # stdio: the agent app launches it
    python mcp_server.py --http     # HTTP on 127.0.0.1:8765/mcp (this computer only)

There is no authentication, so it must only be reachable locally.
"""

import argparse
from datetime import date
from typing import Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.lifespan import lifespan

import database
from helpers import CURRENCY_SYMBOL, this_month


@lifespan
async def prepare_database(server):
    # Runs on every start path, including `fastmcp run`, which never calls main().
    database.create_tables()
    yield {}


mcp = FastMCP(
    "finance-tracker",
    instructions=(
        "Tools for the user's personal finance tracker: add, list, change and delete "
        f"income and expense transactions, and see monthly totals. Money is in {CURRENCY_SYMBOL}. "
        "Dates look like 2026-11-05. Call list_categories first if you're unsure which "
        "category to use. Ask the user before deleting anything."
    ),
    lifespan=prepare_database,
    mask_error_details=True,  # unexpected errors are hidden; ToolError messages still get through
)

READ_ONLY = {"readOnlyHint": True}
CHANGES_DATA = {"readOnlyHint": False, "destructiveHint": False}
DELETES_DATA = {"readOnlyHint": False, "destructiveHint": True}


def clean_date(value):
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except ValueError:
        raise ToolError(f"'{value}' isn't a valid date. Use the form YYYY-MM-DD, like 2026-11-05.")


def clean_month(value):
    """Validate 'YYYY-MM'. Empty means all months."""
    if not value:
        return None
    try:
        year, month = str(value).strip().split("-")
        return date(int(year), int(month), 1).strftime("%Y-%m")
    except ValueError:
        raise ToolError(f"'{value}' isn't a valid month. Use the form YYYY-MM, like 2026-11.")


def check_or_explain(transaction):
    problem = database.check_transaction(transaction)
    if problem:
        if problem == "Pick a category.":
            # List the valid ones so the agent can correct itself.
            options = ", ".join(database.CATEGORIES[transaction["type"]])
            problem += f" Valid {transaction['type']} categories: {options}."
        raise ToolError(problem)


def find(transaction_id):
    found = database.get_transaction(transaction_id)
    if not found:
        raise ToolError(f"There's no transaction with id {transaction_id}.")
    return found


def public(transaction):
    """Drop the internal is_sample flag."""
    return {key: transaction[key] for key in ("id", "date", "description", "amount", "type", "category")}


def today():
    return date.today().isoformat()


@mcp.tool(annotations=READ_ONLY)
def list_categories() -> dict:
    """List the categories that transactions can use, for income and for expenses."""
    return database.CATEGORIES


@mcp.tool(annotations=READ_ONLY)
def list_transactions(month: str = "", category: str = "", search: str = "", limit: int = 50) -> dict:
    """List transactions, newest first.

    Args:
        month: only this month, like "2026-11". Leave empty for all months.
        category: only this category, like "Groceries". Leave empty for all.
        search: only transactions whose description contains this text.
        limit: the most to return (1 to 200).
    """
    matches = database.list_transactions(clean_month(month))
    if category:
        matches = [t for t in matches if t["category"].lower() == category.strip().lower()]
    if search:
        matches = [t for t in matches if search.strip().lower() in t["description"].lower()]

    limit = max(1, min(limit, 200))
    return {
        "total_matches": len(matches),
        "returned": min(len(matches), limit),
        "transactions": [public(t) for t in matches[:limit]],
    }


@mcp.tool(annotations=READ_ONLY)
def get_transaction(transaction_id: int) -> dict:
    """Get one transaction by its id."""
    return public(find(transaction_id))


@mcp.tool(annotations=CHANGES_DATA)
def add_transaction(
    description: str,
    amount: float,
    type: Literal["income", "expense"],
    category: str,
    date: str = "",
) -> dict:
    """Add a new transaction and return it, including its new id.

    Args:
        description: a short label, like "Lunch with Sam" (max 200 characters).
        amount: a positive number. Money in or out is set by `type`, not by a minus sign.
        type: "income" or "expense".
        category: must be one of the categories for that type (see list_categories).
        date: like "2026-11-05". Leave empty for today.
    """
    transaction = {
        "date": clean_date(date) if date else today(),
        "description": description.strip(),
        "amount": amount,
        "type": type,
        "category": category,
    }
    check_or_explain(transaction)
    return public(database.add_transaction(transaction))


@mcp.tool(annotations=CHANGES_DATA)
def update_transaction(
    transaction_id: int,
    description: str = "",
    amount: float = 0,
    type: Literal["income", "expense", ""] = "",
    category: str = "",
    date: str = "",
) -> dict:
    """Change an existing transaction. Only fill in what should change; empty (or 0 for amount) keeps the current value.

    If you change `type` (say, expense to income), also give a `category` that fits the new type.
    """
    current = find(transaction_id)
    changed = {
        "date": clean_date(date) if date else current["date"],
        "description": description.strip() or current["description"],
        "amount": amount or current["amount"],
        "type": type or current["type"],
        "category": category or current["category"],
    }
    check_or_explain(changed)
    return public(database.update_transaction(transaction_id, changed))


@mcp.tool(annotations=DELETES_DATA)
def delete_transaction(transaction_id: int) -> dict:
    """Permanently delete a transaction. This can't be undone, so confirm with the user first."""
    found = find(transaction_id)
    database.delete_transaction(transaction_id)
    return {"deleted": public(found)}


@mcp.tool(annotations=READ_ONLY)
def get_summary(month: str = "") -> dict:
    """Totals for one month: income, expenses, money saved and spending per category.

    Args:
        month: like "2026-11". Leave empty for the current month.
    """
    month = clean_month(month) or this_month()
    summary = database.get_summary(month)
    return {
        "month": month,
        "income": summary["income"],
        "expenses": summary["expenses"],
        "saved": summary["saved"],
        "spending_by_category": summary["spending_by_category"],
        "all_time_balance": summary["balance"],
    }


def main():
    parser = argparse.ArgumentParser(description="Finance Tracker MCP server")
    parser.add_argument("--http", action="store_true", help="serve over HTTP on 127.0.0.1 instead of stdio")
    parser.add_argument("--port", type=int, default=8765, help="HTTP port (default 8765)")
    args = parser.parse_args()

    if args.http:
        mcp.run(transport="http", host="127.0.0.1", port=args.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
