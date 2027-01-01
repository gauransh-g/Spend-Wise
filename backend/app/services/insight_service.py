from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import today
from app.models.models import User
from app.services import finance
from app.services.ml_service import add_months

SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


def money(amount: float, currency: str) -> str:
    sign = "-" if amount < 0 else ""
    whole, frac = f"{abs(amount):.2f}".split(".")
    if currency == "INR" and len(whole) > 3:  # 12,34,567 grouping
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while head:
            parts.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(parts + [tail])
    elif currency != "INR":
        whole = f"{int(whole):,}"
    return f"{sign}{SYMBOLS.get(currency, '')}{whole}" + ("" if frac == "00" else f".{frac}")


def build_insights(db: Session, user: User) -> list[dict]:
    now = today()
    start, _ = finance.month_bounds(now)
    income, expenses, count = finance.totals(db, user, start, now)
    prev_start = add_months(start, -1)
    # Compare like with like: the same number of days into last month.
    prev_end = min(prev_start + timedelta(days=now.day - 1), start - timedelta(days=1))
    _, prev_expenses, _ = finance.totals(db, user, prev_start, prev_end)

    def fmt(x):
        return money(x, user.currency)

    out = []
    for b in finance.budget_status(db, user):
        if b["spent"] > b["amount_limit"]:
            out.append({"severity": "warning", "title": f"{b['category_name']} is over budget",
                        "description": f"{fmt(b['spent'])} spent of {fmt(b['amount_limit'])}."})
        elif now.day >= 7 and b["projected"] > b["amount_limit"]:
            out.append({"severity": "warning", "title": f"{b['category_name']} may go over budget",
                        "description": f"At this pace you'll reach {fmt(b['projected'])} against a limit of {fmt(b['amount_limit'])}."})
    # Ratios from the first few days of a month are noise (payday alone reads as a 100% savings rate).
    if income > 0 and now.day >= 5:
        rate = (income - expenses) / income * 100
        out.append({"severity": "success" if rate >= 20 else "warning", "title": f"Savings rate {rate:.0f}%",
                    "description": f"{fmt(income)} in and {fmt(expenses)} out so far this month."})
    if prev_expenses > 0 and count and now.day >= 5:
        change = (expenses - prev_expenses) / prev_expenses * 100
        if abs(change) >= 10:
            out.append({"severity": "warning" if change > 0 else "success",
                        "title": f"Spending {'up' if change > 0 else 'down'} {abs(change):.0f}%",
                        "description": f"{fmt(expenses)} versus {fmt(prev_expenses)} at this point last month."})
    top = finance.spending_by_category(db, user, start, now)
    if top:
        out.append({"severity": "info", "title": f"{top[0]['category']} is your top category",
                    "description": f"{fmt(top[0]['amount'])} across {top[0]['count']} transaction{'s' * (top[0]['count'] != 1)} this month."})
    if not out:
        out.append({"severity": "info", "title": "Nothing to report yet",
                    "description": "Add a transaction or scan a receipt to start seeing insights."})
    return out[:6]
