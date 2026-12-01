import logging
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies.auth import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    get_current_user,
)
from app.middleware.rate_limit import enforce_rate_limit, get_client_ip
from app.models import AuditLog, Claim, Conversation, Item, Profile
from app.schemas.auth import (
    AuthSessionOut,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileOut,
    ProfileUpdateRequest,
    RegisterRequest,
    ResetPasswordRequest,
)
from app.services.audit_service import record_audit_log
from app.services.seed_service import get_setting_value
from app.services.supabase_client import SupabaseAuthService, get_auth_service
from app.utils.security import generate_csrf_token, sanitize_text, validate_college_email

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
settings = get_settings()
logger = logging.getLogger("campusfind")


def _set_auth_cookies(response: Response, access_token: str) -> str:
    csrf_token = generate_csrf_token()
    max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=max_age,
        path="/",
    )
    return csrf_token


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit("auth_register", settings.RATE_LIMIT_AUTH_PER_MINUTE))],
)
def register(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    auth_service: SupabaseAuthService = Depends(get_auth_service),
):
    domains_raw = get_setting_value(db, "allowed_email_domains", settings.ALLOWED_EMAIL_DOMAINS)
    allowed_domains = [d.strip().lower() for d in domains_raw.split(",") if d.strip()]
    email = payload.email.strip().lower()

    if not validate_college_email(email, allowed_domains):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Only approved college email addresses are permitted to register "
                f"({', '.join(allowed_domains)})."
            ),
        )

    existing = db.query(Profile).filter(Profile.email == email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this college email already exists.",
        )

    # Security rule: students/staff can NEVER register themselves as admin
    assigned_role = payload.user_type  # 'student' or 'staff'

    auth_result = auth_service.sign_up(
        email=email,
        password=payload.password,
        metadata={
            "full_name": sanitize_text(payload.full_name),
            "department": sanitize_text(payload.department),
            "year_of_study": sanitize_text(payload.year_of_study),
            "user_type": assigned_role,
        },
    )

    uid = uuid.UUID(auth_result["user_id"])
    is_confirmed = bool(auth_result.get("email_confirmed_at")) or not settings.REQUIRE_EMAIL_VERIFICATION
    profile = Profile(
        id=uid,
        full_name=sanitize_text(payload.full_name),
        email=email,
        department=sanitize_text(payload.department),
        year_of_study=sanitize_text(payload.year_of_study),
        user_type=assigned_role,
        role=assigned_role,
        account_status="active" if is_confirmed else "pending_verification",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    return {
        "message": (
            "Registration successful. Please check your college inbox and verify your email "
            "before signing in."
        ),
        "requires_email_verification": not is_confirmed,
        "user": ProfileOut.model_validate(profile),
    }


def _authenticate_user(
    payload: LoginRequest,
    response: Response,
    db: Session,
    auth_service: SupabaseAuthService,
    require_admin_role: bool = False,
    ip_address: str = "",
) -> AuthSessionOut:
    email = payload.email.strip().lower()
    auth_res = auth_service.sign_in(email=email, password=payload.password)

    if settings.REQUIRE_EMAIL_VERIFICATION and not auth_res.get("email_verified"):
        logger.warning("Login blocked (403 email unverified) for %s", email)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your college email address before signing in.",
        )

    uid = uuid.UUID(auth_res["user_id"])
    profile = db.query(Profile).filter(Profile.id == uid).first()
    if not profile:
        logger.warning("Login blocked (403 profile not found for uid=%s, email=%s)", uid, email)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account profile not found. Contact an administrator.",
        )

    if profile.account_status == "suspended":
        logger.warning("Login blocked (403 suspended) for %s", email)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been suspended. Contact a college administrator.",
        )

    if profile.account_status == "pending_verification" and auth_res.get("email_verified"):
        profile.account_status = "active"
        db.commit()
        db.refresh(profile)

    if require_admin_role and profile.role not in ("admin", "super_admin"):
        logger.warning("Admin login blocked (403 role=%s) for %s", profile.role, email)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Administrator credentials required for the Admin Portal.",
        )

    csrf_token = _set_auth_cookies(response, auth_res["access_token"])

    if require_admin_role:
        record_audit_log(
            db=db,
            admin_id=profile.id,
            action="ADMIN_LOGIN",
            resource_type="auth",
            resource_id=str(profile.id),
            details={"email": profile.email, "role": profile.role},
            ip_address=ip_address,
        )
        db.commit()

    return AuthSessionOut(
        user=ProfileOut.model_validate(profile),
        csrf_token=csrf_token,
        message="Signed in successfully.",
    )


@router.post(
    "/login",
    response_model=AuthSessionOut,
    dependencies=[Depends(enforce_rate_limit("auth_login", settings.RATE_LIMIT_AUTH_PER_MINUTE))],
)
def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
    auth_service: SupabaseAuthService = Depends(get_auth_service),
):
    return _authenticate_user(
        payload=payload,
        response=response,
        db=db,
        auth_service=auth_service,
        require_admin_role=False,
        ip_address=get_client_ip(request),
    )


@router.post(
    "/admin-login",
    response_model=AuthSessionOut,
    dependencies=[Depends(enforce_rate_limit("auth_admin_login", settings.RATE_LIMIT_AUTH_PER_MINUTE))],
)
def admin_login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
    auth_service: SupabaseAuthService = Depends(get_auth_service),
):
    return _authenticate_user(
        payload=payload,
        response=response,
        db=db,
        auth_service=auth_service,
        require_admin_role=True,
        ip_address=get_client_ip(request),
    )


@router.get("/me", response_model=ProfileOut)
def get_me(current_user: Profile = Depends(get_current_user)):
    return ProfileOut.model_validate(current_user)


@router.patch("/profile", response_model=ProfileOut)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    current_user.full_name = sanitize_text(payload.full_name)
    current_user.department = sanitize_text(payload.department)
    current_user.year_of_study = sanitize_text(payload.year_of_study)
    db.commit()
    db.refresh(current_user)
    return ProfileOut.model_validate(current_user)


@router.get("/activity-summary")
def get_account_activity(
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lost_count = (
        db.query(Item)
        .filter(Item.reporter_id == current_user.id, Item.item_type == "lost")
        .count()
    )
    found_count = (
        db.query(Item)
        .filter(Item.reporter_id == current_user.id, Item.item_type == "found")
        .count()
    )
    claims_submitted = db.query(Claim).filter(Claim.claimant_id == current_user.id).count()
    claims_received = db.query(Claim).filter(Claim.reporter_id == current_user.id).count()
    active_chats = (
        db.query(Conversation)
        .filter(
            (Conversation.reporter_id == current_user.id)
            | (Conversation.claimant_id == current_user.id),
            Conversation.status == "active",
        )
        .count()
    )
    return {
        "lost_reports": lost_count,
        "found_reports": found_count,
        "claims_submitted": claims_submitted,
        "claims_received": claims_received,
        "active_chats": active_chats,
    }


@router.post("/logout")
def logout(response: Response):
    _clear_auth_cookies(response)
    return {"message": "Signed out successfully."}


@router.post(
    "/forgot-password",
    dependencies=[Depends(enforce_rate_limit("auth_forgot", settings.RATE_LIMIT_AUTH_PER_MINUTE))],
)
def forgot_password(
    payload: ForgotPasswordRequest,
    auth_service: SupabaseAuthService = Depends(get_auth_service),
):
    # Always return generic message to avoid account enumeration
    try:
        auth_service.send_password_reset(payload.email.strip().lower())
    except HTTPException:
        raise
    except Exception:
        pass
    return {
        "message": "If an account exists for that college email, a password reset link has been sent."
    }


@router.post(
    "/reset-password",
    dependencies=[Depends(enforce_rate_limit("auth_reset", settings.RATE_LIMIT_AUTH_PER_MINUTE))],
)
def reset_password(
    payload: ResetPasswordRequest,
    auth_service: SupabaseAuthService = Depends(get_auth_service),
):
    auth_service.update_password_with_token(payload.access_token, payload.new_password)
    return {"message": "Password updated successfully. You may now sign in."}


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: Profile = Depends(get_current_user),
    auth_service: SupabaseAuthService = Depends(get_auth_service),
):
    # Verify current password before changing
    auth_service.sign_in(email=current_user.email, password=payload.current_password)
    auth_service.update_password_for_user(str(current_user.id), payload.new_password)
    return {"message": "Password changed successfully."}
