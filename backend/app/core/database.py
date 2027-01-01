from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings

is_sqlite = settings.DATABASE_URL.startswith("sqlite")
engine = create_engine(
    settings.DATABASE_URL,
    **({"connect_args": {"check_same_thread": False}} if is_sqlite
       # No server-side prepared statements: they break behind transaction poolers such as Neon's or Supabase's.
       else {"connect_args": {"prepare_threshold": None}, "pool_pre_ping": True, "pool_size": 5, "max_overflow": 5, "pool_recycle": 280}),
)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _enforce_foreign_keys(conn, _):
        # SQLite ignores foreign keys by default, which hides bugs that Postgres would reject.
        conn.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
