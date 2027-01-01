import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(UTC)


def Money():
    # Stored exactly as DECIMAL(14,2); surfaced as float for the API.
    return Numeric(14, 2, asdecimal=False)


def fk(target: str, ondelete: str, **kw) -> Column:
    return Column(String(36), ForeignKey(target, ondelete=ondelete), index=True, **kw)


def created() -> Column:
    return Column(DateTime(timezone=True), default=utcnow, nullable=False)


class User(Base):
    __tablename__ = "users"
    id = Column(String(36), primary_key=True, default=new_id)
    email = Column(String(320), unique=True, index=True, nullable=False)
    hashed_password = Column(String(100), nullable=False)
    full_name = Column(String(100), nullable=False)
    currency = Column(String(3), default="INR", nullable=False)
    is_demo = Column(Boolean, default=False, nullable=False)
    token_version = Column(Integer, default=0, nullable=False)  # bumped to sign out every session
    created_at = created()


class Account(Base):
    __tablename__ = "accounts"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = fk("users.id", "CASCADE", nullable=False)
    name = Column(String(100), nullable=False)
    account_type = Column(String(20), default="savings", nullable=False)
    balance = Column(Money(), default=0, nullable=False)
    created_at = created()


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = fk("users.id", "CASCADE", nullable=False)
    name = Column(String(50), nullable=False)
    icon = Column(String(50), default="Tag", nullable=False)
    color = Column(String(9), default="#6366f1", nullable=False)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_user_date", "user_id", "transaction_date"),
        CheckConstraint("amount > 0", name="ck_transactions_amount_positive"),
    )
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id = fk("accounts.id", "SET NULL", nullable=True)
    category_id = fk("categories.id", "SET NULL", nullable=True)
    amount = Column(Money(), nullable=False)
    merchant = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    transaction_type = Column(String(10), default="expense", nullable=False)  # expense | income
    transaction_date = Column(Date, nullable=False)
    created_at = created()
    category = relationship("Category", lazy="joined")

    @property
    def category_name(self) -> str:
        return self.category.name if self.category else "Uncategorized"


class Receipt(Base):
    """A scanned receipt. It stays a draft until the user confirms it into a transaction."""
    __tablename__ = "receipts"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = fk("users.id", "CASCADE", nullable=False)
    transaction_id = fk("transactions.id", "SET NULL", nullable=True)
    filename = Column(String(255), nullable=True)
    merchant = Column(String(200), nullable=False)
    total = Column(Money(), nullable=False)
    status = Column(String(10), default="draft", nullable=False)  # draft | saved
    raw_text = Column(Text, nullable=False)
    parsed = Column(Text, nullable=False)  # JSON from the parser
    created_at = created()


class Group(Base):
    __tablename__ = "groups"
    id = Column(String(36), primary_key=True, default=new_id)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    invite_code = Column(String(32), unique=True, index=True, nullable=False)
    created_by = fk("users.id", "SET NULL", nullable=True)
    created_at = created()
    members = relationship("GroupMember", cascade="all, delete-orphan", order_by="GroupMember.joined_at", passive_deletes=True)
    expenses = relationship("GroupExpense", cascade="all, delete-orphan", order_by="GroupExpense.created_at.desc()", passive_deletes=True)
    settlements = relationship("Settlement", cascade="all, delete-orphan", order_by="Settlement.settled_at.desc()", passive_deletes=True)


class GroupMember(Base):
    """Members need no account: user_id stays empty until someone claims the seat with the invite code."""
    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("group_id", "user_id"),)
    id = Column(String(36), primary_key=True, default=new_id)
    group_id = fk("groups.id", "CASCADE", nullable=False)
    user_id = fk("users.id", "SET NULL", nullable=True)
    name = Column(String(100), nullable=False)
    joined_at = created()


class GroupExpense(Base):
    __tablename__ = "group_expenses"
    id = Column(String(36), primary_key=True, default=new_id)
    group_id = fk("groups.id", "CASCADE", nullable=False)
    paid_by = fk("group_members.id", "CASCADE", nullable=False)
    amount = Column(Money(), nullable=False)
    description = Column(String(200), nullable=False)
    created_at = created()
    splits = relationship("Split", cascade="all, delete-orphan", passive_deletes=True)


class Split(Base):
    __tablename__ = "splits"
    id = Column(String(36), primary_key=True, default=new_id)
    expense_id = fk("group_expenses.id", "CASCADE", nullable=False)
    member_id = fk("group_members.id", "CASCADE", nullable=False)
    amount_owed = Column(Money(), nullable=False)


class Settlement(Base):
    __tablename__ = "settlements"
    id = Column(String(36), primary_key=True, default=new_id)
    group_id = fk("groups.id", "CASCADE", nullable=False)
    payer_id = fk("group_members.id", "CASCADE", nullable=False)
    payee_id = fk("group_members.id", "CASCADE", nullable=False)
    amount = Column(Money(), nullable=False)
    settled_at = created()


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (UniqueConstraint("user_id", "category_id"),)
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = fk("users.id", "CASCADE", nullable=False)
    category_id = fk("categories.id", "CASCADE", nullable=False)
    amount_limit = Column(Money(), nullable=False)
    category = relationship("Category", lazy="joined")
