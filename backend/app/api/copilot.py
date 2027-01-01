from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import check_rate
from app.models.models import User
from app.schemas.schemas import CopilotQuery, CopilotResponse
from app.services.copilot_service import answer

router = APIRouter(prefix="/copilot", tags=["Copilot"])


@router.get("/status")
def status(user: User = Depends(get_current_user)):
    return {"engine": "gemini" if settings.GEMINI_API_KEY else "rules"}


@router.post("/query", response_model=CopilotResponse)
def query(data: CopilotQuery, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    check_rate(f"copilot:{user.id}", 15, 60)
    if settings.GEMINI_API_KEY:
        check_rate("copilot-all", 1000, 86_400)  # caps what a public demo can cost
    return answer(db, user, data.query, [t.model_dump() for t in data.history])
