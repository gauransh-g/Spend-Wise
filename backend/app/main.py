import logging
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api import auth, copilot, groups, intelligence, receipts, transactions
from app.core.config import settings
from app.core.database import engine

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("spendwise")

BACKEND = Path(__file__).resolve().parent.parent
FRONTEND = BACKEND.parent / "frontend" / "dist"


def run_migrations() -> None:
    config = Config()
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(config, "head")


@asynccontextmanager
async def lifespan(_: FastAPI):
    run_migrations()
    yield


app = FastAPI(title=settings.PROJECT_NAME, description="Personal finance, receipt scanning and group expense splitting",
              version="3.0.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)
if settings.cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["Authorization", "Content-Type"])

CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       "img-src 'self' data: blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.ENVIRONMENT == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path not in ("/docs", "/redoc"):  # the API docs load their UI from a CDN
        response.headers["Content-Security-Policy"] = CSP
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    log.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=500)


for module in (auth, transactions, groups, receipts, intelligence, copilot):
    app.include_router(module.router, prefix=settings.API_V1_STR)


@app.get("/health", tags=["Health"])
def health():
    """Liveness only. It leaves the database alone so frequent checks don't keep a serverless Postgres awake."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
def ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        log.exception("Database check failed")
        raise HTTPException(503, "Database unavailable") from None
    return {"status": "ready"}


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_api_route(path: str):
    raise HTTPException(404, "Not found")


# In production the same server hosts the built frontend, so there is one URL and no CORS.
if FRONTEND.is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        file = (FRONTEND / path).resolve()
        if path and file.is_file() and file.is_relative_to(FRONTEND):
            return FileResponse(file)
        return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})
