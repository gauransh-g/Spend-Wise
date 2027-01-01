from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.core.config import today
from app.core.database import get_db
from app.models.models import Budget, Category, User
from app.schemas.schemas import BudgetSet, BudgetStatus
from app.services import finance
from app.services.insight_service import build_insights
from app.services.ml_service import detect_anomalies, detect_recurring, forecast_cash_flow

router = APIRouter(prefix="/intelligence", tags=["Budgets & Analytics"])


@router.get("/anomalies")
def anomalies(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return detect_anomalies(finance.load_txs(db, user), today())


@router.get("/recurring")
def recurring(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return detect_recurring(finance.load_txs(db, user), today())


@router.get("/forecast")
def forecast(days: int = Query(30, ge=7, le=90), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return forecast_cash_flow(finance.total_balance(db, user), finance.load_txs(db, user), today(), days)


@router.get("/insights")
def insights(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return build_insights(db, user)


@router.get("/budgets", response_model=list[BudgetStatus])
def list_budgets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return finance.budget_status(db, user)


@router.put("/budgets", response_model=list[BudgetStatus])
def set_budget(data: BudgetSet, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Create or change the monthly limit for a category."""
    category = db.scalar(select(Category).where(Category.id == data.category_id, Category.user_id == user.id))
    if not category:
        raise HTTPException(404, "Category not found")
    budget = db.scalar(select(Budget).where(Budget.user_id == user.id, Budget.category_id == category.id))
    if budget:
        budget.amount_limit = data.amount_limit
    else:
        db.add(Budget(user_id=user.id, **data.model_dump()))
    db.commit()
    return finance.budget_status(db, user)


@router.delete("/budgets/{budget_id}", status_code=204)
def delete_budget(budget_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    budget = db.scalar(select(Budget).where(Budget.id == budget_id, Budget.user_id == user.id))
    if not budget:
        raise HTTPException(404, "Budget not found")
    db.delete(budget)
    db.commit()
    return Response(status_code=204)
