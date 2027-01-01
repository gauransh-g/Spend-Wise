"""Creating, seeding and deleting users."""
import random
import secrets
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings, today
from app.core.security import get_password_hash
from app.models.models import (
    Account,
    Budget,
    Category,
    Group,
    GroupExpense,
    GroupMember,
    Split,
    Transaction,
    User,
    utcnow,
)
from app.services.finance import DEFAULT_CATEGORIES, post_to_account
from app.services.ml_service import add_months
from app.services.split_service import equal_split


def create_user(db: Session, email: str, password: str, full_name: str, currency: str = "INR", is_demo: bool = False) -> User:
    user = User(email=email.lower(), hashed_password=get_password_hash(password), full_name=full_name, currency=currency, is_demo=is_demo)
    db.add(user)
    db.flush()
    db.add(Account(user_id=user.id, name="Primary account", balance=0))
    db.add_all(Category(user_id=user.id, name=n, icon=i, color=c) for n, i, c in DEFAULT_CATEGORIES)
    db.flush()
    return user


def delete_user(db: Session, user: User) -> None:
    """Delete a user. Groups nobody else has joined go too; in shared ones their seat stays, unlinked, so balances still add up."""
    for group in db.scalars(select(Group).join(GroupMember).where(GroupMember.user_id == user.id)).all():
        if not any(m.user_id and m.user_id != user.id for m in group.members):
            db.delete(group)
    db.flush()
    db.execute(delete(User).where(User.id == user.id))


def purge_expired_demos(db: Session) -> None:
    cutoff = utcnow() - timedelta(hours=settings.DEMO_TTL_HOURS)
    for user in db.scalars(select(User).where(User.is_demo, User.created_at < cutoff).limit(50)).all():
        delete_user(db, user)


def create_demo_user(db: Session) -> User:
    """A private sandbox per visitor, filled with five months of sample data."""
    tag = secrets.token_hex(6)
    user = create_user(db, f"demo-{tag}@demo.example.com", secrets.token_urlsafe(24), "Alex Mercer", is_demo=True)
    rng = random.Random(7)  # every sandbox looks the same
    now = today()
    account = db.scalar(select(Account).where(Account.user_id == user.id))
    account.balance = 60_000
    cats = {c.name: c.id for c in db.scalars(select(Category).where(Category.user_id == user.id))}
    txs = []

    def add(day, merchant, amount, category, note=None, kind="expense"):
        if day <= now:
            txs.append(Transaction(user_id=user.id, account_id=account.id, category_id=cats[category], merchant=merchant,
                                   amount=round(amount, 2), description=note, transaction_type=kind, transaction_date=day))
            post_to_account(account, kind, round(amount, 2))

    first = add_months(now.replace(day=1), -5)
    for i in range(6):
        month = add_months(first, i)
        add(month, "Tech Corp Salary", 80_000, "Income", "Monthly salary", "income")
        add(month + timedelta(days=2), "Prestige Rent", 25_000, "Bills", "House rent")
        add(month + timedelta(days=4), "Airtel Broadband", 999, "Bills")
        add(month + timedelta(days=9), "BESCOM Electricity", rng.uniform(1300, 1700), "Bills")
        add(month + timedelta(days=11), "Netflix", 649, "Entertainment", "Premium plan")
        add(month + timedelta(days=17), "Spotify", 119, "Entertainment")
        add(month + timedelta(days=rng.randint(5, 25)), "Apollo Pharmacy", rng.uniform(250, 900), "Healthcare")
    day = first
    while day <= now:
        weekend = day.weekday() >= 5
        if rng.random() < (0.85 if weekend else 0.5):
            add(day, rng.choice(["Swiggy", "Zomato", "Starbucks", "Blinkit"]), rng.uniform(450, 1100) if weekend else rng.uniform(150, 420), "Food")
        if not weekend and rng.random() < 0.55:
            add(day, rng.choice(["Uber", "Namma Metro", "Ola"]), rng.uniform(60, 380), "Transport")
        if rng.random() < (0.3 if weekend else 0.06):
            add(day, rng.choice(["Amazon", "Myntra", "Flipkart", "DMart"]), rng.uniform(500, 2200), "Shopping")
        if weekend and rng.random() < 0.25:
            add(day, "PVR Cinemas", rng.uniform(350, 900), "Entertainment", "Movie tickets")
        day += timedelta(days=1)
    add(now - timedelta(days=6), "Croma Electronics", 18_500, "Shopping", "4K monitor")
    db.add_all(txs)
    for name, limit in [("Food", 12_000), ("Shopping", 15_000), ("Transport", 4_000), ("Entertainment", 3_000)]:
        db.add(Budget(user_id=user.id, category_id=cats[name], amount_limit=limit))

    group = Group(name="🌴 Goa Trip", description="Long weekend with friends", created_by=user.id, invite_code=secrets.token_urlsafe(12))
    db.add(group)
    db.flush()
    members = [GroupMember(group_id=group.id, user_id=user.id, name="Alex Mercer"),
               *(GroupMember(group_id=group.id, name=n, joined_at=utcnow() + timedelta(seconds=i)) for i, n in enumerate(["Rahul", "Aman", "Priya"], 1))]
    db.add_all(members)
    db.flush()
    for payer, amount, what in [(1, 8_000, "Beach resort"), (0, 4_000, "Seafood dinner"), (3, 2_500, "Scooter rental")]:
        expense = GroupExpense(group_id=group.id, paid_by=members[payer].id, amount=amount, description=what)
        expense.splits = [Split(member_id=m, amount_owed=a) for m, a in equal_split(amount, [m.id for m in members]).items()]
        db.add(expense)
    db.flush()
    return user
