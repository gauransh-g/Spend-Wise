import csv
import io
import re
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.core.config import today
from app.core.database import get_db
from app.models.models import Account, Category, Transaction, User
from app.schemas.schemas import (
    AccountCreate,
    AccountOut,
    CategoryOut,
    ImportResult,
    TransactionCreate,
    TransactionOut,
    TransactionPage,
)
from app.services import finance
from app.services.ml_service import add_months, categorize

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.get("/accounts", response_model=list[AccountOut])
def get_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Account).where(Account.user_id == user.id).order_by(Account.created_at)).all()


@router.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(data: AccountCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    account = Account(user_id=user.id, **data.model_dump())
    db.add(account)
    db.commit()
    return account


@router.patch("/accounts/{account_id}", response_model=AccountOut)
def update_account(account_id: str, data: AccountCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Rename an account or correct its balance to match the bank."""
    account = owned_account(db, user, account_id)
    for field, value in data.model_dump().items():
        setattr(account, field, value)
    db.commit()
    return account


@router.get("/categories", response_model=list[CategoryOut])
def get_categories(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return list(finance.user_categories(db, user).values())


def owned_account(db: Session, user: User, account_id: str | None) -> Account:
    """The given account (locked, so concurrent balance updates queue up), or the user's first one."""
    q = select(Account).where(Account.user_id == user.id).order_by(Account.created_at).limit(1).with_for_update()
    account = db.scalar(q.where(Account.id == account_id) if account_id else q)
    if not account:
        raise HTTPException(404, "Account not found")
    return account


def resolve_category(db: Session, user: User, data: TransactionCreate) -> Category:
    categories = finance.user_categories(db, user)
    if data.category_id:
        if chosen := next((c for c in categories.values() if c.id == data.category_id), None):
            return chosen
        raise HTTPException(404, "Category not found")
    if data.transaction_type == "income":
        return categories["Income"]
    name, _ = categorize(data.merchant, data.description or "", finance.merchant_history(db, user))
    return categories.get(name) or categories["Other"]


def check_date(day: date) -> date:
    if day > today() + timedelta(days=1):  # one day of slack for users east of the app timezone
        raise HTTPException(422, "The date can't be in the future")
    return day


def add_transaction(db: Session, user: User, data: TransactionCreate) -> Transaction:
    """Create a transaction and update its account balance. The caller commits."""
    account = owned_account(db, user, data.account_id)
    category = resolve_category(db, user, data)
    tx = Transaction(
        user_id=user.id, account_id=account.id, category_id=category.id, amount=round(data.amount, 2), merchant=data.merchant,
        description=data.description, transaction_type=data.transaction_type, transaction_date=check_date(data.transaction_date or today()))
    db.add(tx)
    finance.post_to_account(account, tx.transaction_type, tx.amount)
    db.flush()
    return tx


@router.post("/", response_model=TransactionOut, status_code=201)
def create_transaction(data: TransactionCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = add_transaction(db, user, data)
    db.commit()
    return tx


@router.get("/", response_model=TransactionPage)
def list_transactions(
    search: str | None = Query(None, max_length=100),
    category_id: str | None = None,
    transaction_type: Literal["income", "expense"] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    where = [Transaction.user_id == user.id]
    if search:
        where.append(or_(Transaction.merchant.icontains(search, autoescape=True), Transaction.description.icontains(search, autoescape=True)))
    if category_id:
        where.append(Transaction.category_id == category_id)
    if transaction_type:
        where.append(Transaction.transaction_type == transaction_type)
    if start_date:
        where.append(Transaction.transaction_date >= start_date)
    if end_date:
        where.append(Transaction.transaction_date <= end_date)

    def total(kind):
        return func.coalesce(func.sum(case((Transaction.transaction_type == kind, Transaction.amount), else_=0)), 0)
    count, income, expenses = db.execute(select(func.count(), total("income"), total("expense")).where(*where)).one()
    items = db.scalars(select(Transaction).where(*where).order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc())
                       .limit(limit).offset(offset)).all()
    return {"items": items, "total": count, "income": round(float(income), 2), "expenses": round(float(expenses), 2)}


def get_owned(db: Session, user: User, tx_id: str) -> Transaction:
    tx = db.scalar(select(Transaction).where(Transaction.id == tx_id, Transaction.user_id == user.id))
    if not tx:
        raise HTTPException(404, "Transaction not found")
    return tx


@router.put("/{tx_id}", response_model=TransactionOut)
def update_transaction(tx_id: str, data: TransactionCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = get_owned(db, user, tx_id)
    category = resolve_category(db, user, data)
    if tx.account_id:
        finance.post_to_account(owned_account(db, user, tx.account_id), tx.transaction_type, tx.amount, sign=-1)
    account = owned_account(db, user, data.account_id or tx.account_id)
    tx.account_id, tx.category = account.id, category
    tx.amount, tx.merchant, tx.description = round(data.amount, 2), data.merchant, data.description
    tx.transaction_type = data.transaction_type
    tx.transaction_date = check_date(data.transaction_date or tx.transaction_date)
    finance.post_to_account(account, tx.transaction_type, tx.amount)
    db.commit()
    return tx


@router.delete("/{tx_id}", status_code=204)
def delete_transaction(tx_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = get_owned(db, user, tx_id)
    if tx.account_id:
        finance.post_to_account(owned_account(db, user, tx.account_id), tx.transaction_type, tx.amount, sign=-1)
    db.delete(tx)
    db.commit()
    return Response(status_code=204)


@router.get("/summary/monthly")
def monthly_summary(month: int | None = Query(None, ge=1, le=12), year: int | None = Query(None, ge=2000, le=2100),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = today()
    start, end = finance.month_bounds(date(year or now.year, month or now.month, 1))
    income, expenses, count = finance.totals(db, user, start, end)
    trend = []
    for i in range(5, -1, -1):
        s, e = finance.month_bounds(add_months(start, -i))
        m_income, m_expenses, _ = (income, expenses, 0) if i == 0 else finance.totals(db, user, s, e)
        trend.append({"month": s.strftime("%b"), "income": m_income, "expenses": m_expenses})
    return {
        "month": start.month, "year": start.year, "income": income, "expenses": expenses, "transactions": count,
        "savings": round(income - expenses, 2), "savings_rate": round((income - expenses) / income * 100, 1) if income else None,
        "total_balance": finance.total_balance(db, user),
        "category_breakdown": finance.spending_by_category(db, user, start, end), "trend": trend,
    }


# ── CSV ───────────────────────────────────────────────────────────────────────

def _csv_safe(value: str) -> str:
    # Spreadsheets run cells that start with these characters as formulas.
    return "'" + value if value[:1] in "=+-@\t\r" else value


@router.get("/export/csv")
def export_csv(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date", "merchant", "category", "type", "amount", "note"])
    for t in db.scalars(select(Transaction).where(Transaction.user_id == user.id).order_by(Transaction.transaction_date)):
        writer.writerow([t.transaction_date, _csv_safe(t.merchant), _csv_safe(t.category_name), t.transaction_type,
                         f"{t.amount:.2f}", _csv_safe(t.description or "")])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv",  # BOM: Excel needs it to read UTF-8
                    headers={"Content-Disposition": 'attachment; filename="spendwise-transactions.csv"'})


_COLUMNS = {
    "date": ("date", "transaction date", "txn date", "value date"),
    "merchant": ("merchant", "description", "narration", "particulars", "details", "payee"),
    "amount": ("amount", "amount (inr)"),
    "debit": ("debit", "withdrawal", "withdrawal amt.", "withdrawal amt", "debit amount"),
    "credit": ("credit", "deposit", "deposit amt.", "deposit amt", "credit amount"),
    "type": ("type", "transaction type", "dr/cr"),
    "category": ("category",),
    "note": ("note", "notes"),
}
MAX_IMPORT_ROWS = 2000


def _number(raw: str | None) -> float:
    cleaned = re.sub(r"[^\d.\-]", "", raw or "")
    return float(cleaned) if cleaned else 0.0


def _csv_date(raw: str) -> date:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unrecognised date '{raw[:20]}'")


@router.post("/import/csv", response_model=ImportResult)
def import_csv(file: UploadFile, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Import a bank statement or a SpendWise export. Rows already present are skipped."""
    raw = file.file.read(2_000_001)
    if len(raw) > 2_000_000:
        raise HTTPException(413, "CSV files can be up to 2 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    headers = {(h or "").strip().lower(): h for h in reader.fieldnames or []}
    cols = {key: next((headers[a] for a in aliases if a in headers), None) for key, aliases in _COLUMNS.items()}
    if not cols["date"] or not cols["merchant"] or not (cols["amount"] or cols["debit"] or cols["credit"]):
        raise HTTPException(422, "The CSV needs a date column, a description or merchant column, and an amount or debit/credit column")

    account = owned_account(db, user, None)
    categories = finance.user_categories(db, user)
    by_name = {n.lower(): c for n, c in categories.items()}
    history = finance.merchant_history(db, user)
    # Count duplicates, so two genuine ₹20 teas on one day in the file both survive a first import.
    existing: dict[tuple, int] = {}
    for row in db.execute(select(Transaction.transaction_date, func.lower(Transaction.merchant), Transaction.amount, Transaction.transaction_type)
                          .where(Transaction.user_id == user.id)):
        existing[tuple(row)] = existing.get(tuple(row), 0) + 1

    imported, skipped, errors = 0, 0, []
    for line, row in enumerate(reader, start=2):
        if line > MAX_IMPORT_ROWS + 1:
            errors.append(f"Only the first {MAX_IMPORT_ROWS} rows were read")
            break
        try:
            def cell(key, row=row):
                return (row.get(cols[key]) or "").strip() if cols[key] else ""
            day = _csv_date(cell("date"))
            amount, kind = _number(cell("amount")), cell("type").lower()
            if amount:
                is_income = kind in ("income", "credit", "cr", "cr.") or (not kind and amount > 0 and bool(cols["debit"] or cols["credit"]))
            else:
                debit, credit = _number(cell("debit")), _number(cell("credit"))
                amount, is_income = (credit, True) if credit else (debit, False)
            data = TransactionCreate(merchant=cell("merchant").lstrip("'")[:200], amount=round(abs(amount), 2), description=cell("note") or None,
                                     transaction_type="income" if is_income else "expense", transaction_date=day)
            if day > today() + timedelta(days=1):
                raise ValueError("date is in the future")
        except ValidationError:
            errors.append(f"Row {line}: missing merchant or invalid amount")
            continue
        except ValueError as e:
            errors.append(f"Row {line}: {e}")
            continue
        key = (day, data.merchant.lower(), data.amount, data.transaction_type)
        if existing.get(key):
            existing[key] -= 1
            skipped += 1
            continue
        category = by_name.get(cell("category").lower())
        if not category:
            name = "Income" if is_income else categorize(data.merchant, data.description or "", history)[0]
            category = categories.get(name) or categories["Other"]
        db.add(Transaction(user_id=user.id, account_id=account.id, category_id=category.id, amount=data.amount, merchant=data.merchant,
                           description=data.description, transaction_type=data.transaction_type, transaction_date=day))
        finance.post_to_account(account, data.transaction_type, data.amount)
        imported += 1
    db.commit()
    return {"imported": imported, "skipped": skipped, "errors": errors[:20]}
