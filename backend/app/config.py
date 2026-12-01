import os
from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
ROOT_DIR = BASE_DIR.parent  # workspace root
IS_VERCEL = bool(os.getenv("VERCEL"))


def _resolve_frontend_dir() -> Path:
    candidates = [
        ROOT_DIR / "frontend",
        BASE_DIR / "frontend",
        Path.cwd() / "frontend",
        Path("/var/task/frontend"),
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return ROOT_DIR / "frontend"


FRONTEND_DIR = _resolve_frontend_dir()
STATIC_DIR = FRONTEND_DIR / "static"
TEMPLATES_DIR = FRONTEND_DIR / "templates"

ENV_FILE = BASE_DIR / ".env" if (BASE_DIR / ".env").exists() else ROOT_DIR / ".env"
if os.getenv("APP_ENV", "").lower() != "test" and ENV_FILE.exists():
    load_dotenv(dotenv_path=ENV_FILE, override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if os.getenv("APP_ENV", "").lower() != "test" else None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "CampusFind"
    APP_ENV: str = "development"
    DEBUG: bool = False
    SECRET_KEY: str = Field(default_factory=lambda: os.getenv("SECRET_KEY", ""))
    APP_BASE_URL: str = "http://127.0.0.1:8000"
    CORS_ORIGINS: str = "http://127.0.0.1:8000,http://localhost:8000"

    # College Domain & Policy Settings
    ALLOWED_EMAIL_DOMAINS: str = "gmail.com"
    REQUIRE_EMAIL_VERIFICATION: bool = True
    REQUIRE_ADMIN_APPROVAL_FOR_ITEMS: bool = True
    CLAIM_RESPONSE_TIMEOUT_HOURS: int = 24
    ESCALATION_SWEEP_INTERVAL_SECONDS: int = 300
    MAX_UPLOAD_SIZE_MB: int = 5

    # Database (loaded from .env)
    DATABASE_URL: str = Field(default_factory=lambda: os.getenv("DATABASE_URL", ""))

    # Supabase Credentials (loaded from .env)
    SUPABASE_URL: str = Field(default_factory=lambda: os.getenv("SUPABASE_URL", ""))
    SUPABASE_ANON_KEY: str = Field(default_factory=lambda: os.getenv("SUPABASE_ANON_KEY", ""))
    SUPABASE_SERVICE_ROLE_KEY: str = Field(
        default_factory=lambda: os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    )
    SUPABASE_JWT_SECRET: str = Field(default_factory=lambda: os.getenv("SUPABASE_JWT_SECRET", ""))

    # Default Admin Seed (optional; created on startup when both email and password are set)
    DEFAULT_ADMIN_EMAIL: str = ""
    DEFAULT_ADMIN_PASSWORD: str = ""
    DEFAULT_ADMIN_NAME: str = "CampusFind Super Admin"

    # Storage Buckets
    SUPABASE_PUBLIC_BUCKET: str = "item-images"
    SUPABASE_PRIVATE_BUCKET: str = "private-evidence"
    LOCAL_STORAGE_DIR: str = "/tmp/campusfind_local_storage" if IS_VERCEL else str(BASE_DIR / "local_storage")

    # Cookie & Session Security
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Rate Limiting
    RATE_LIMIT_AUTH_PER_MINUTE: int = 15
    RATE_LIMIT_API_PER_MINUTE: int = 120
    RATE_LIMIT_UPLOAD_PER_MINUTE: int = 20
    RATE_LIMIT_MESSAGE_PER_MINUTE: int = 40

    @field_validator("DATABASE_URL")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        url = v.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg2://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg2://" + url[len("postgresql://"):]
        return url

    @field_validator("CLAIM_RESPONSE_TIMEOUT_HOURS")
    @classmethod
    def validate_timeout_hours(cls, v: int) -> int:
        if v < 1 or v > 168:
            raise ValueError("CLAIM_RESPONSE_TIMEOUT_HOURS must be between 1 and 168")
        return v

    @model_validator(mode="after")
    def validate_required_env_secrets(self):
        if self.APP_ENV.lower() == "test":
            return self
        missing = []
        if not self.SECRET_KEY or "replace-with" in self.SECRET_KEY:
            missing.append("SECRET_KEY")
        if not self.DATABASE_URL:
            missing.append("DATABASE_URL")
        if not self.SUPABASE_URL or "YOUR_PROJECT_REF" in self.SUPABASE_URL:
            missing.append("SUPABASE_URL")
        if not self.SUPABASE_ANON_KEY or "YOUR_SUPABASE" in self.SUPABASE_ANON_KEY:
            missing.append("SUPABASE_ANON_KEY")
        if not self.SUPABASE_SERVICE_ROLE_KEY or "YOUR_SUPABASE" in self.SUPABASE_SERVICE_ROLE_KEY:
            missing.append("SUPABASE_SERVICE_ROLE_KEY")
        if not self.SUPABASE_JWT_SECRET or "YOUR_SUPABASE" in self.SUPABASE_JWT_SECRET:
            missing.append("SUPABASE_JWT_SECRET")
        if missing:
            raise ValueError(
                f"Missing required keys/secrets in .env ({ENV_FILE}): {', '.join(missing)}"
            )
        return self

    @property
    def allowed_domains_list(self) -> List[str]:
        return [
            d.strip().lower().lstrip("@")
            for d in self.ALLOWED_EMAIL_DOMAINS.split(",")
            if d.strip()
        ]

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def is_supabase_configured(self) -> bool:
        return (
            bool(self.SUPABASE_URL)
            and "YOUR_PROJECT_REF" not in self.SUPABASE_URL
            and bool(self.SUPABASE_ANON_KEY)
            and "YOUR_SUPABASE" not in self.SUPABASE_ANON_KEY
            and bool(self.SUPABASE_SERVICE_ROLE_KEY)
            and "YOUR_SUPABASE" not in self.SUPABASE_SERVICE_ROLE_KEY
        )

    @property
    def is_postgres(self) -> bool:
        return self.DATABASE_URL.startswith("postgresql")


@lru_cache()
def get_settings() -> Settings:
    return Settings()
