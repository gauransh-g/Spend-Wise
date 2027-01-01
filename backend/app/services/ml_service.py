"""Categorisation, recurring-payment detection, anomaly detection and cash-flow forecasting."""
import calendar
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from statistics import median

import numpy as np

# ── Categorisation ────────────────────────────────────────────────────────────

KEYWORDS = {
    "Food": "swiggy zomato starbucks restaurant cafe dominos pizza burger biryani bakery dining kitchen diner mcdonalds kfc "
            "blinkit zepto instamart bigbasket freshmart grocery groceries supermarket dhaba canteen",
    "Transport": "uber ola rapido metro irctc petrol diesel fuel bpcl hpcl shell parking fastag indigo flight railway cab taxi",
    "Entertainment": "netflix spotify hotstar pvr inox cinema movie bookmyshow playstation steam concert theatre",
    "Shopping": "amazon flipkart myntra ajio nykaa zara croma dmart decathlon ikea meesho bazaar mall",
    "Bills": "airtel jio bescom electricity broadband wifi recharge rent insurance postpaid lpg indane",
    "Healthcare": "apollo medplus pharmacy pharmeasy hospital clinic doctor medicine dental practo",
    "Income": "salary payroll stipend freelance dividend",
}
_RULES = {word: cat for cat, words in KEYWORDS.items() for word in words.split()}

# Seed phrases for merchants the keyword table doesn't know. Income is left to rules and user choice.
_TRAINING = {
    "Food": ["dinner delivery order", "lunch with team", "coffee and snacks", "ice cream parlour", "vegetables and fruits",
             "tea stall", "sweets shop", "breakfast thali", "juice corner", "milk and bread", "paneer masala naan", "chinese noodles"],
    "Transport": ["airport ride", "auto rickshaw fare", "bus ticket", "train pass", "petrol pump", "car service garage",
                  "bike repair", "toll plaza", "scooter rental", "air ticket", "filling station", "driver payment"],
    "Entertainment": ["movie tickets", "music subscription", "gaming top up", "amusement park", "streaming plan", "bowling alley",
                      "comedy show", "museum entry", "video game", "club night", "premium music", "sports match ticket"],
    "Shopping": ["clothing store", "shoes and apparel", "mobile phone accessories", "electronics store", "furniture", "gift shop",
                 "mechanical keyboard", "jacket online purchase", "jewellery", "home decor", "headphones", "stationery books"],
    "Bills": ["house rent", "electricity bill payment", "internet monthly bill", "gas cylinder booking", "water bill",
              "mobile postpaid", "maintenance society charges", "insurance premium", "loan emi", "dth recharge", "property tax", "credit card bill"],
    "Healthcare": ["doctor consultation", "medicine purchase", "blood test lab", "dentist appointment", "eye checkup", "physiotherapy session",
                   "vaccination", "health checkup", "chemist shop", "diagnostic centre", "surgery bill", "tablets and syrup"],
}
ML_MIN_CONFIDENCE = 0.4


@lru_cache(maxsize=1)
def _classifier():
    # Imported lazily: scikit-learn is the slowest import in the app.
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    texts = [t for phrases in _TRAINING.values() for t in phrases]
    labels = [cat for cat, phrases in _TRAINING.items() for _ in phrases]
    for word, cat in _RULES.items():
        if cat != "Income":
            texts.append(word)
            labels.append(cat)
    model = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5)), LogisticRegression(C=20, max_iter=1000))
    return model.fit(texts, labels)


def categorize(merchant: str, description: str = "", history: dict[str, str] | None = None) -> tuple[str, str]:
    """Return (category name, how it was decided). `history` maps lowercase merchant → the user's own past choice."""
    if history and (known := history.get(merchant.strip().lower())):
        return known, "history"
    for text in (merchant, description or ""):
        for word in re.findall(r"[a-z]+", text.lower()):
            if word in _RULES:
                return _RULES[word], "rule"
    model = _classifier()
    probs = model.predict_proba([f"{merchant} {description or ''}".lower()])[0]
    best = int(np.argmax(probs))
    if probs[best] >= ML_MIN_CONFIDENCE:
        return str(model.classes_[best]), "ml"
    return "Other", "fallback"


# ── Transactions as plain data ────────────────────────────────────────────────

@dataclass(frozen=True)
class Tx:
    id: str
    day: date
    amount: float
    kind: str  # expense | income
    merchant: str
    category: str

    @property
    def key(self) -> tuple[str, str]:
        return self.merchant.strip().lower(), self.kind


# ── Recurring payments ────────────────────────────────────────────────────────

_FREQUENCIES = [("weekly", 6, 8, 3), ("monthly", 26, 35, 3), ("yearly", 350, 380, 2)]  # name, min/max gap, min occurrences


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def _occurrence(last: date, frequency: str, n: int) -> date:
    return last + timedelta(days=7 * n) if frequency == "weekly" else add_months(last, n if frequency == "monthly" else 12 * n)


def detect_recurring(txs: list[Tx], today: date) -> list[dict]:
    """Merchants charged at a steady interval for a similar amount, and not yet lapsed."""
    groups = defaultdict(list)
    for t in txs:
        groups[t.key].append(t)
    found = []
    for (_, kind), items in groups.items():
        items.sort(key=lambda t: t.day)
        days = sorted({t.day for t in items})
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        mid = median(t.amount for t in items)
        if not gaps or any(abs(t.amount - mid) > 0.35 * mid for t in items):
            continue
        for name, lo, hi, minimum in _FREQUENCIES:
            if len(days) >= minimum and all(lo <= g <= hi for g in gaps):
                if (today - days[-1]).days <= hi * 1.5:
                    found.append({
                        "merchant": items[-1].merchant, "category": items[-1].category, "type": kind,
                        "amount": round(mid, 2), "frequency": name, "occurrences": len(days),
                        "last_date": days[-1], "next_date": max(_occurrence(days[-1], name, 1), today),
                        "monthly_cost": round(mid * {"weekly": 52 / 12, "monthly": 1, "yearly": 1 / 12}[name], 2),
                    })
                break
    return sorted(found, key=lambda r: r["next_date"])


# ── Anomalies ─────────────────────────────────────────────────────────────────

def detect_anomalies(txs: list[Tx], today: date, window_days: int = 90) -> list[dict]:
    """Expenses far above the usual for their category.

    Uses a modified z-score (median / MAD on log amounts). Unlike mean/std it isn't dragged up by the outlier
    itself, and unlike Isolation Forest it doesn't have to flag a fixed share of transactions.
    """
    recurring = {(r["merchant"].strip().lower(), r["type"]) for r in detect_recurring(txs, today)}
    by_category = defaultdict(list)
    for t in txs:
        if t.kind == "expense" and t.key not in recurring:
            by_category[t.category].append(t)
    found = []
    for category, items in by_category.items():
        if len(items) < 6:  # too little history to call anything unusual
            continue
        logs = np.log([t.amount for t in items])
        centre = np.median(logs)
        spread = max(float(np.median(np.abs(logs - centre))), 0.15)
        typical = float(np.exp(centre))
        for t, value in zip(items, logs):
            z = 0.6745 * (value - centre) / spread
            if z > 3.5 and t.amount > 2 * typical and (today - t.day).days <= window_days:
                found.append({
                    "transaction_id": t.id, "merchant": t.merchant, "category": category, "amount": t.amount,
                    "date": t.day, "typical": round(typical, 2), "times_typical": round(t.amount / typical, 1),
                    "severity": "high" if z > 6 else "medium",
                })
    return sorted(found, key=lambda a: a["date"], reverse=True)


# ── Cash-flow forecast ────────────────────────────────────────────────────────

MIN_REGRESSION_DAYS = 42
HOLDOUT_DAYS = 14


def _features(days: list[date], origin: date, span: int) -> np.ndarray:
    weekday = np.eye(7)[[d.weekday() for d in days]]
    # Trend is capped at the training span, so a rising month isn't extrapolated forever.
    trend = np.array([[min((d - origin).days / span, 1.0)] for d in days])
    phase = np.array([2 * np.pi * d.day / 31 for d in days])
    return np.hstack([weekday, trend, np.sin(phase)[:, None], np.cos(phase)[:, None]])


def _fit_predict(train_days, y, future_days) -> np.ndarray:
    from sklearn.linear_model import Ridge

    span = max(len(train_days) - 1, 1)
    model = Ridge(alpha=1.0).fit(_features(train_days, train_days[0], span), y)
    return np.clip(model.predict(_features(future_days, train_days[0], span)), 0, None)


def forecast_cash_flow(balance: float, txs: list[Tx], today: date, days: int = 30) -> dict:
    """Project the balance day by day.

    Recurring income and bills are placed on their expected dates. Everything else ("variable spending") is
    predicted per day with ridge regression on weekday, trend and time of month. The regression is checked on the
    most recent two weeks and is only used if it beats a plain daily average there.
    """
    future = [today + timedelta(days=i) for i in range(1, days + 1)]
    recurring = detect_recurring(txs, today)
    fixed = {(r["merchant"].strip().lower(), r["type"]) for r in recurring}

    start = max(min((t.day for t in txs), default=today), today - timedelta(days=180))
    history = [start + timedelta(days=i) for i in range((today - start).days)]  # today is incomplete, so excluded
    daily = dict.fromkeys(history, 0.0)
    for t in txs:
        if t.kind == "expense" and t.key not in fixed and t.day in daily:
            daily[t.day] += t.amount
    y = np.array([daily[d] for d in history])
    if len(y):
        y = np.minimum(y, np.percentile(y, 97))  # one-off big purchases shouldn't set the daily rate

    method, backtest = "average", None
    level = float(y.mean()) if len(y) else 0.0
    spending = np.full(days, level)
    if len(y) >= MIN_REGRESSION_DAYS and y.any():
        cut = len(y) - HOLDOUT_DAYS
        reg_error = float(np.abs(_fit_predict(history[:cut], y[:cut], history[cut:]) - y[cut:]).mean())
        avg_error = float(np.abs(y[:cut].mean() - y[cut:]).mean())
        backtest = {"regression_mae": round(reg_error, 2), "average_mae": round(avg_error, 2), "holdout_days": HOLDOUT_DAYS}
        if reg_error < avg_error:
            method = "regression"
            spending = _fit_predict(history, y, future)
    noise = float(y.std()) if len(y) > 1 else 0.0

    scheduled = defaultdict(lambda: [0.0, 0.0])  # day → [expense, income]
    for r in recurring:
        n = 1
        while (due := _occurrence(r["last_date"], r["frequency"], n)) <= future[-1]:
            scheduled[max(due, future[0])][r["type"] == "income"] += r["amount"]
            n += 1

    points, running = [], balance
    for i, day in enumerate(future):
        bills, income = scheduled[day]
        expense = float(spending[i]) + bills
        running += income - expense
        margin = 1.28 * noise * (i + 1) ** 0.5  # ~80% band; daily errors accumulate
        points.append({
            "date": day, "balance": round(running, 2), "low": round(running - margin, 2), "high": round(running + margin, 2),
            "expenses": round(expense, 2), "income": round(income, 2),
        })
    lowest = min(points, key=lambda p: p["balance"])
    return {
        "method": method, "history_days": len(y), "backtest": backtest, "points": points,
        "starting_balance": round(balance, 2), "ending_balance": points[-1]["balance"],
        "lowest_balance": lowest["balance"], "lowest_date": lowest["date"],
    }
