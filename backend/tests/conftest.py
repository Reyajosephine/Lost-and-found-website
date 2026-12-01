import io
import os
import sys
import uuid
from pathlib import Path
from typing import Dict

import jwt
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Configure isolated test environment BEFORE importing app
TEST_DB_PATH = BACKEND_DIR / "test_campusfind.db"
TEST_STORAGE_DIR = BACKEND_DIR / "test_local_storage"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["LOCAL_STORAGE_DIR"] = str(TEST_STORAGE_DIR)
os.environ["SECRET_KEY"] = "test-only-secret-key-at-least-32-characters"
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_ANON_KEY"] = ""
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = ""
os.environ["SUPABASE_JWT_SECRET"] = ""
os.environ["APP_ENV"] = "test"
os.environ["ALLOWED_EMAIL_DOMAINS"] = "college.edu,campus.edu"
os.environ["RATE_LIMIT_AUTH_PER_MINUTE"] = "200"
os.environ["RATE_LIMIT_API_PER_MINUTE"] = "500"

from app.database import Base, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.middleware.rate_limit import rate_limiter  # noqa: E402
from app.models import Profile  # noqa: E402
from app.services.seed_service import ensure_seed_data  # noqa: E402
from app.services.supabase_client import VerifiedAuthUser, get_auth_service  # noqa: E402

TEST_JWT_SECRET = "test-only-hs256-jwt-secret-key-min-32-bytes"


class MockSupabaseAuthAdapter:
    """In-test auth adapter simulating Supabase Auth + signed HS256 JWT tokens."""

    def __init__(self) -> None:
        self.users: Dict[str, dict] = {}

    def register_direct(self, user_id: str, email: str, password: str, confirmed: bool = True):
        self.users[email.lower()] = {
            "user_id": user_id,
            "email": email.lower(),
            "password": password,
            "confirmed": confirmed,
        }

    def sign_up(self, email: str, password: str, metadata: dict) -> dict:
        from fastapi import HTTPException, status

        em = email.lower()
        if em in self.users:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this college email already exists.",
            )
        uid = str(uuid.uuid4())
        self.users[em] = {
            "user_id": uid,
            "email": em,
            "password": password,
            "confirmed": False,
            "metadata": metadata,
        }
        return {"user_id": uid, "email": em, "email_confirmed_at": None}

    def sign_in(self, email: str, password: str) -> dict:
        from fastapi import HTTPException, status

        em = email.lower()
        rec = self.users.get(em)
        if not rec or rec["password"] != password:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
        token = self.issue_token(rec["user_id"], em, rec["confirmed"])
        return {
            "user_id": rec["user_id"],
            "email": em,
            "email_verified": rec["confirmed"],
            "access_token": token,
            "refresh_token": "mock-refresh",
            "user_metadata": rec.get("metadata", {}),
        }

    def issue_token(self, user_id: str, email: str, email_verified: bool = True) -> str:
        return jwt.encode(
            {
                "sub": user_id,
                "email": email,
                "aud": "authenticated",
                "email_confirmed_at": "2026-01-01T00:00:00Z" if email_verified else None,
                "user_metadata": {"email_verified": email_verified},
            },
            TEST_JWT_SECRET,
            algorithm="HS256",
        )

    def verify_access_token(self, token: str) -> VerifiedAuthUser:
        from fastapi import HTTPException, status

        try:
            payload = jwt.decode(
                token, TEST_JWT_SECRET, algorithms=["HS256"], audience="authenticated"
            )
            return VerifiedAuthUser(
                user_id=payload["sub"],
                email=payload.get("email", ""),
                email_verified=bool(payload.get("email_confirmed_at")),
                user_metadata=payload.get("user_metadata", {}),
            )
        except Exception:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token.")

    def send_password_reset(self, email: str) -> None:
        return None

    def update_password_with_token(self, access_token: str, new_password: str) -> None:
        verified = self.verify_access_token(access_token)
        rec = self.users.get(verified.email.lower())
        if rec:
            rec["password"] = new_password

    def update_password_for_user(self, user_id: str, new_password: str) -> None:
        for rec in self.users.values():
            if rec["user_id"] == user_id:
                rec["password"] = new_password


@pytest.fixture()
def test_ctx(tmp_path):
    db_file = tmp_path / "test_campusfind.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    ensure_seed_data(db)
    db.close()

    mock_auth = MockSupabaseAuthAdapter()
    app = create_app()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_auth_service] = lambda: mock_auth
    rate_limiter.reset()

    with TestClient(app) as client:
        yield {
            "client": client,
            "db_factory": TestingSessionLocal,
            "auth": mock_auth,
            "app": app,
        }

    engine.dispose()
    from app.database import engine as app_engine

    app_engine.dispose()


def create_test_user(
    ctx,
    email: str,
    full_name: str = "Test Student",
    role: str = "student",
    user_type: str = "student",
    department: str = "Computer Science",
    password: str = "StrongPass123",
    confirmed: bool = True,
    account_status: str = "active",
) -> tuple[Profile, dict]:
    db = ctx["db_factory"]()
    uid = uuid.uuid4()
    profile = Profile(
        id=uid,
        full_name=full_name,
        email=email.lower(),
        department=department,
        year_of_study="3rd Year" if user_type == "student" else "",
        user_type=user_type,
        role=role,
        account_status=account_status,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    db.close()

    ctx["auth"].register_direct(str(uid), email, password, confirmed=confirmed)
    token = ctx["auth"].issue_token(str(uid), email, email_verified=confirmed)
    return profile, {"Authorization": f"Bearer {token}"}


def make_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(18, 107, 69))
    img.save(buf, format="PNG")
    return buf.getvalue()
