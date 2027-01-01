from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-secret-do-not-use-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "SpendWise"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"  # development | production

    SECRET_KEY: str = DEV_SECRET
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    DATABASE_URL: str = "sqlite:///./spendwise_local.db"
    # Comma-separated. Only needed when the frontend is served from another origin.
    CORS_ORIGINS: str = ""
    TIMEZONE: str = "Asia/Kolkata"

    # Optional: without a key the copilot uses the built-in rule engine.
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"

    RATE_LIMIT_ENABLED: bool = True
    DEMO_TTL_HOURS: int = 24
    MAX_UPLOAD_MB: int = 8

    @field_validator("DATABASE_URL")
    @classmethod
    def use_psycopg3(cls, url: str) -> str:
        """Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @model_validator(mode="after")
    def require_real_secret(self):
        if self.ENVIRONMENT == "production" and (self.SECRET_KEY == DEV_SECRET or len(self.SECRET_KEY) < 32):
            raise ValueError("SECRET_KEY must be set to a random value of 32+ characters in production")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()


def today() -> date:
    """Calendar date in the app's timezone (servers usually run in UTC)."""
    return datetime.now(ZoneInfo(settings.TIMEZONE)).date()
