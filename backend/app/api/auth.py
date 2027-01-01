import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limit import check_rate
from app.core.security import DUMMY_HASH, create_access_token, decode_access_token, get_password_hash, verify_password
from app.models.models import User
from app.schemas.schemas import AccountDelete, PasswordChange, Token, UserCreate, UserOut, UserUpdate
from app.services.user_service import create_demo_user, create_user, delete_user, purge_expired_demos

router = APIRouter(prefix="/auth", tags=["Auth"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    error = HTTPException(401, "Please sign in again", headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = decode_access_token(token)
    except jwt.InvalidTokenError:
        raise error from None
    user = db.get(User, payload["sub"])
    if not user or payload.get("ver") != user.token_version:
        raise error
    return user


def session_for(user: User) -> dict:
    return {"access_token": create_access_token(user.id, user.token_version), "user": user}


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", response_model=Token, status_code=201)
def register(data: UserCreate, request: Request, db: Session = Depends(get_db)):
    check_rate(f"register:{client_ip(request)}", 10, 3600)
    if db.scalar(select(User.id).where(User.email == data.email.lower())):
        raise HTTPException(409, "This email is already registered")
    try:
        user = create_user(db, data.email, data.password, data.full_name, data.currency)
        db.commit()
    except IntegrityError:  # two sign-ups raced
        raise HTTPException(409, "This email is already registered") from None
    return session_for(user)


@router.post("/token", response_model=Token)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    email = form.username.strip().lower()
    check_rate(f"login-ip:{client_ip(request)}", 30, 300)
    check_rate(f"login-email:{email}", 10, 300)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(form.password, user.hashed_password if user else DUMMY_HASH) or not user:
        raise HTTPException(401, "Incorrect email or password")
    return session_for(user)


@router.post("/demo", response_model=Token, status_code=201)
def start_demo(request: Request, db: Session = Depends(get_db)):
    """Create a private sandbox with sample data. It's deleted after DEMO_TTL_HOURS."""
    check_rate(f"demo-ip:{client_ip(request)}", 10, 3600)
    check_rate("demo-all", 200, 3600)
    purge_expired_demos(db)
    user = create_demo_user(db)
    db.commit()
    return session_for(user)


@router.get("/me", response_model=UserOut)
def read_me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(data: UserUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    return user


@router.post("/change-password", response_model=Token)
def change_password(data: PasswordChange, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Signs out every other session and returns a fresh token for this one."""
    check_rate(f"password:{user.id}", 10, 300)
    if not verify_password(data.current_password, user.hashed_password):
        raise HTTPException(400, "Current password is incorrect")
    user.hashed_password = get_password_hash(data.new_password)
    user.token_version += 1
    db.commit()
    return session_for(user)


@router.post("/delete-account", status_code=204)
def delete_account(data: AccountDelete, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    check_rate(f"password:{user.id}", 10, 300)
    if not user.is_demo and not verify_password(data.password, user.hashed_password):
        raise HTTPException(400, "Password is incorrect")
    delete_user(db, user)
    db.commit()
    return Response(status_code=204)
