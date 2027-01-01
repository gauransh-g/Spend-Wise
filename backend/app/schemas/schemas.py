from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Amount = Annotated[float, Field(gt=0, le=1_000_000_000, allow_inf_nan=False)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Merchant = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Password = Annotated[str, Field(min_length=8, max_length=72)]
Currency = Literal["INR", "USD", "EUR", "GBP"]
TxType = Literal["expense", "income"]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ── Auth ──
class UserCreate(BaseModel):
    email: EmailStr
    password: Password
    full_name: Name
    currency: Currency = "INR"


class UserOut(Out):
    id: str
    email: str
    full_name: str
    currency: str
    is_demo: bool
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserUpdate(BaseModel):
    full_name: Name | None = None
    currency: Currency | None = None


class PasswordChange(BaseModel):
    current_password: str
    new_password: Password


class AccountDelete(BaseModel):
    password: str = ""


# ── Money ──
class AccountCreate(BaseModel):
    name: Name
    account_type: Literal["savings", "checking", "credit_card", "cash"] = "savings"
    balance: float = Field(0, ge=-1e9, le=1e9, allow_inf_nan=False)


class AccountOut(Out):
    id: str
    name: str
    account_type: str
    balance: float


class CategoryOut(Out):
    id: str
    name: str
    icon: str
    color: str


class TransactionCreate(BaseModel):
    merchant: Merchant
    amount: Amount
    transaction_type: TxType = "expense"
    account_id: str | None = None
    category_id: str | None = None  # omitted → auto-categorised
    description: str | None = Field(None, max_length=1000)
    transaction_date: date | None = None


class TransactionOut(Out):
    id: str
    account_id: str | None
    category_id: str | None
    category_name: str
    amount: float
    merchant: str
    description: str | None
    transaction_type: str
    transaction_date: date


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    total: int
    income: float
    expenses: float


class ImportResult(BaseModel):
    imported: int
    skipped: int
    errors: list[str]


# ── Budgets ──
class BudgetSet(BaseModel):
    category_id: str
    amount_limit: Amount


class BudgetStatus(BaseModel):
    id: str
    category_id: str
    category_name: str
    amount_limit: float
    spent: float
    percentage: float
    projected: float


# ── Groups ──
class GroupCreate(BaseModel):
    name: Name
    description: str | None = Field(None, max_length=500)
    member_names: list[Name] = Field(default_factory=list, max_length=49)


class MemberAdd(BaseModel):
    name: Name


class JoinGroup(BaseModel):
    invite_code: str = Field(max_length=32)
    member_id: str | None = None  # claim an existing seat; otherwise a new one is added


class MemberOut(Out):
    id: str
    name: str
    user_id: str | None


class SplitIn(BaseModel):
    member_id: str
    amount_owed: float = Field(ge=0, le=1_000_000_000, allow_inf_nan=False)


class GroupExpenseCreate(BaseModel):
    paid_by: str
    amount: Amount
    description: Merchant
    splits: list[SplitIn] = Field(default_factory=list, max_length=50)  # empty → equal split


class SplitOut(Out):
    member_id: str
    amount_owed: float


class GroupExpenseOut(Out):
    id: str
    paid_by: str
    amount: float
    description: str
    created_at: datetime
    splits: list[SplitOut]


class SettlementCreate(BaseModel):
    payer_id: str
    payee_id: str
    amount: Amount


class SettlementOut(Out):
    id: str
    payer_id: str
    payee_id: str
    amount: float
    settled_at: datetime


class SuggestedPayment(BaseModel):
    payer_id: str
    payer_name: str
    payee_id: str
    payee_name: str
    amount: float


class GroupSummary(BaseModel):
    id: str
    name: str
    description: str | None
    member_count: int
    total_spent: float
    my_balance: float


class GroupDetail(BaseModel):
    id: str
    name: str
    description: str | None
    invite_code: str
    my_member_id: str
    is_owner: bool
    members: list[MemberOut]
    balances: dict[str, float]
    suggested: list[SuggestedPayment]
    expenses: list[GroupExpenseOut]
    settlements: list[SettlementOut]


class InvitePreview(BaseModel):
    group_name: str
    already_member: bool
    open_seats: list[MemberOut]


# ── Receipts ──
class ReceiptItem(BaseModel):
    name: str
    quantity: float
    unit_price: float
    total_price: float


class ParsedReceipt(BaseModel):
    merchant: str
    date: str
    date_found: bool
    subtotal: float
    tax: float
    total: float
    category: str
    items: list[ReceiptItem]
    warnings: list[str]


class ReceiptOut(BaseModel):
    id: str
    filename: str | None
    status: str
    transaction_id: str | None
    raw_text: str
    parsed: ParsedReceipt
    created_at: datetime


# ── Copilot ──
class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class CopilotQuery(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    history: list[ChatTurn] = Field(default_factory=list, max_length=10)


class Proposal(BaseModel):
    merchant: str
    amount: float
    transaction_type: TxType
    category: str
    transaction_date: date


class CopilotResponse(BaseModel):
    answer: str
    engine: Literal["gemini", "rules"]
    proposal: Proposal | None = None  # shown for confirmation; the copilot never writes by itself
