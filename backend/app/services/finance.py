"""User-scoped queries shared by the API routes and the copilot."""
from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.config import today
from app.models.models import Account, Budget, Category, Group, GroupMember, Transaction, User
from app.services.ml_service import Tx, add_months
from app.services.split_service import net_balances

DEFAULT_CATEGORIES = [
    ("Food", "Utensils", "#f59e0b"), ("Shopping", "ShoppingBag", "#ec4899"), ("Transport", "Car", "#3b82f6"),
    ("Entertainment", "Film", "#8b5cf6"), ("Bills", "Receipt", "#ef4444"), ("Healthcare", "HeartPulse", "#10b981"),
    ("Income", "DollarSign", "#22c55e"), ("Other", "Tag", "#6b7280"),
]


def month_bounds(d: date) -> tuple[date, date]:
    first = d.replace(day=1)
    return first, add_months(first, 1) - timedelta(days=1)


def load_txs(db: Session, user: User, since: date | None = None) -> list[Tx]:
    q = (select(Transaction.id, Transaction.transaction_date, Transaction.amount, Transaction.transaction_type,
                Transaction.merchant, func.coalesce(Category.name, "Uncategorized"))
         .outerjoin(Category, Transaction.category_id == Category.id)
         .where(Transaction.user_id == user.id, Transaction.transaction_date >= (since or today() - timedelta(days=400))))
    return [Tx(*row) for row in db.execute(q)]


def totals(db: Session, user: User, start: date, end: date) -> tuple[float, float, int]:
    """(income, expenses, count) for an inclusive date range."""
    def total(kind):
        return func.coalesce(func.sum(case((Transaction.transaction_type == kind, Transaction.amount), else_=0)), 0)
    income, expenses, count = db.execute(
        select(total("income"), total("expense"), func.count()).where(
            Transaction.user_id == user.id, Transaction.transaction_date.between(start, end))).one()
    return round(float(income), 2), round(float(expenses), 2), count


def spending_by_category(db: Session, user: User, start: date, end: date) -> list[dict]:
    amount = func.sum(Transaction.amount)
    rows = db.execute(
        select(func.coalesce(Category.name, "Uncategorized"), amount, func.count())
        .select_from(Transaction).outerjoin(Category, Transaction.category_id == Category.id)
        .where(Transaction.user_id == user.id, Transaction.transaction_type == "expense",
               Transaction.transaction_date.between(start, end))
        .group_by(Category.name).order_by(amount.desc()))
    return [{"category": c, "amount": round(float(a), 2), "count": n} for c, a, n in rows]


def total_balance(db: Session, user: User) -> float:
    return round(float(db.scalar(select(func.coalesce(func.sum(Account.balance), 0)).where(Account.user_id == user.id))), 2)


def budget_status(db: Session, user: User) -> list[dict]:
    now = today()
    start, end = month_bounds(now)
    spent = {c["category"]: c["amount"] for c in spending_by_category(db, user, start, end)}
    out = []
    for b in db.scalars(select(Budget).where(Budget.user_id == user.id)):
        used = spent.get(b.category.name, 0.0)
        out.append({
            "id": b.id, "category_id": b.category_id, "category_name": b.category.name, "amount_limit": b.amount_limit,
            "spent": used, "percentage": round(used / b.amount_limit * 100, 1),
            "projected": round(used / now.day * end.day, 2),
        })
    return sorted(out, key=lambda b: -b["percentage"])


def merchant_history(db: Session, user: User) -> dict[str, str]:
    """Lowercase merchant → category the user last used for it."""
    rows = db.execute(
        select(func.lower(Transaction.merchant), Category.name).join(Category, Transaction.category_id == Category.id)
        .where(Transaction.user_id == user.id, Category.name != "Other").order_by(Transaction.created_at))
    return {m.strip(): c for m, c in rows}


def user_categories(db: Session, user: User) -> dict[str, Category]:
    return {c.name: c for c in db.scalars(select(Category).where(Category.user_id == user.id).order_by(Category.name))}


def group_net(group: Group) -> dict[str, int]:
    return net_balances(
        [{"paid_by": e.paid_by, "amount": e.amount, "splits": {s.member_id: s.amount_owed for s in e.splits}} for e in group.expenses],
        [{"payer_id": s.payer_id, "payee_id": s.payee_id, "amount": s.amount} for s in group.settlements],
        [m.id for m in group.members],
    )


def user_groups(db: Session, user: User) -> list[tuple[Group, GroupMember]]:
    rows = db.execute(select(Group, GroupMember).join(GroupMember, GroupMember.group_id == Group.id)
                      .where(GroupMember.user_id == user.id).order_by(Group.created_at.desc()))
    return [(g, m) for g, m in rows]


def post_to_account(account: Account | None, kind: str, amount: float, sign: int = 1) -> None:
    """Apply (sign=1) or undo (sign=-1) a transaction's effect on its account balance."""
    if account:
        delta = amount if kind == "income" else -amount
        account.balance = round(account.balance + sign * delta, 2)
