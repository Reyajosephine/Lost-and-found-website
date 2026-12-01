import secrets
import uuid
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Profile
from app.services.supabase_client import SupabaseAuthService, get_auth_service

ACCESS_COOKIE_NAME = "cf_access_token"
CSRF_COOKIE_NAME = "cf_csrf_token"
STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_EXEMPT_PATHS = {
    "/api/auth/login",
    "/api/auth/admin-login",
    "/api/auth/register",
    "/api/auth/forgot-password",
    "/api/auth/reset-password",
}


def _extract_token(request: Request) -> tuple[Optional[str], bool]:
    """Returns (token, from_cookie)."""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token, False
    cookie_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if cookie_token:
        return cookie_token, True
    return None, False


def _verify_csrf_if_cookie_auth(request: Request, from_cookie: bool) -> None:
    if not from_cookie:
        return
    if request.method.upper() not in STATE_CHANGING_METHODS:
        return
    if request.url.path in CSRF_EXEMPT_PATHS:
        return
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
    csrf_header = request.headers.get("x-csrf-token", "")
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed. Please refresh the page and try again.",
        )


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    auth_service: SupabaseAuthService = Depends(get_auth_service),
) -> Profile:
    settings = get_settings()
    token, from_cookie = _extract_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    _verify_csrf_if_cookie_auth(request, from_cookie)

    verified = auth_service.verify_access_token(token)
    if settings.REQUIRE_EMAIL_VERIFICATION and not verified.email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email verification is required before accessing CampusFind.",
        )

    try:
        uid = uuid.UUID(verified.user_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identifier in token.",
        )

    profile = db.query(Profile).filter(Profile.id == uid).first()
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User profile not found. Please complete registration.",
        )

    if profile.account_status == "suspended":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been suspended by an administrator.",
        )

    if profile.account_status == "pending_verification":
        if verified.email_verified:
            profile.account_status = "active"
            db.commit()
            db.refresh(profile)
        else:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account pending email verification.",
            )

    return profile


def get_optional_user(
    request: Request,
    db: Session = Depends(get_db),
    auth_service: SupabaseAuthService = Depends(get_auth_service),
) -> Optional[Profile]:
    token, _ = _extract_token(request)
    if not token:
        return None
    try:
        verified = auth_service.verify_access_token(token)
        uid = uuid.UUID(verified.user_id)
        profile = db.query(Profile).filter(Profile.id == uid).first()
        if not profile or profile.account_status == "suspended":
            return None
        if profile.account_status == "pending_verification" and not verified.email_verified:
            return None
        return profile
    except Exception:
        return None


def require_admin(current_user: Profile = Depends(get_current_user)) -> Profile:
    if current_user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return current_user


def require_super_admin(current_user: Profile = Depends(get_current_user)) -> Profile:
    if current_user.role != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super-administrator privileges required for role management.",
        )
    return current_user
