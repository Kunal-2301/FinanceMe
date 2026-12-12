"""Fictional transactions for trying the app. Rows are flagged is_sample so they can be removed safely."""

import random
from datetime import date

import database

MONTHS_OF_DATA = 3


def _months_back(today, n):
    """First day of the month `n` months before today's month."""
    year, month = today.year, today.month - n
    while month < 1:
        month += 12
        year -= 1
    return date(year, month, 1)


def make_sample_transactions(today=None):
    """Build fictional transactions for the last few months."""
    today = today or date.today()
    rng = random.Random(42)  # fixed seed: same data every time
    rows = []

    def add(day, description, amount, type, category):
        if day <= today:  # no future dates
            rows.append({
                "date": day.isoformat(),
                "description": description,
                "amount": round(amount, 2),
                "type": type,
                "category": category,
            })

    for n in reversed(range(MONTHS_OF_DATA)):
        first = _months_back(today, n)

        def on(day_number):
            return first.replace(day=day_number)

        add(on(1), "Monthly salary", 75000, "income", "Salary")
        if rng.random() < 0.5:
            add(on(rng.randint(10, 25)), "Freelance website project", rng.randint(5, 20) * 1000, "income", "Freelance")

        add(on(3), "House rent", 18000, "expense", "Rent")
        add(on(8), "Netflix subscription", 649, "expense", "Subscriptions")
        add(on(12), "Electricity bill", rng.randint(1200, 2600), "expense", "Bills & Utilities")
        add(on(14), "Mobile recharge", 349, "expense", "Bills & Utilities")

        for _ in range(rng.randint(5, 7)):
            shop = rng.choice(["BigBasket", "DMart", "Local kirana store"])
            add(on(rng.randint(1, 28)), f"{shop} groceries", rng.randint(400, 2200), "expense", "Groceries")
        for _ in range(rng.randint(6, 10)):
            app = rng.choice(["Swiggy", "Zomato"])
            add(on(rng.randint(1, 28)), f"{app} order", rng.randint(180, 650), "expense", "Food & Dining")
        for _ in range(rng.randint(4, 8)):
            add(on(rng.randint(1, 28)), rng.choice(["Uber ride", "Ola ride", "Metro card top-up"]),
                rng.randint(80, 450), "expense", "Transport")
        if rng.random() < 0.7:
            add(on(rng.randint(1, 28)), rng.choice(["Amazon order", "Myntra clothes", "Decathlon"]),
                rng.randint(800, 4500), "expense", "Shopping")
        if rng.random() < 0.6:
            add(on(rng.randint(1, 28)), rng.choice(["Movie tickets", "Concert tickets", "Bowling night"]),
                rng.randint(400, 1800), "expense", "Entertainment")
        if rng.random() < 0.3:
            add(on(rng.randint(1, 28)), "Pharmacy", rng.randint(200, 1500), "expense", "Health")

    return rows


def load_sample_data():
    """Save the sample transactions and return how many were added."""
    rows = make_sample_transactions()
    database.add_transactions(rows, is_sample=True)
    return len(rows)
