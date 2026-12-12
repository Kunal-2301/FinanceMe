"""Formatting helpers for money and months."""

from datetime import date

CURRENCY_SYMBOL = "₹"


def money(amount, decimals=2):
    sign = "-" if amount < 0 else ""
    return f"{sign}{CURRENCY_SYMBOL}{abs(amount):,.{decimals}f}"


def this_month():
    """Current month as 'YYYY-MM'."""
    return date.today().strftime("%Y-%m")


def month_label(month, short=False):
    """'2026-12' -> 'December 2026' (or 'Dec 2026' when short)."""
    year, month_number = month.split("-")
    return date(int(year), int(month_number), 1).strftime("%b %Y" if short else "%B %Y")
