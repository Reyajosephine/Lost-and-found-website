import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import ROOT_DIR, get_settings
from app.dependencies.auth import get_optional_user
from app.models import Profile

TEMPLATES_DIR = ROOT_DIR / "frontend" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
settings = get_settings()

router = APIRouter(tags=["Pages"])


def _base_context(request: Request, user: Optional[Profile], page_title: str, active_nav: str = "") -> dict:
    return {
        "request": request,
        "user": user,
        "page_title": page_title,
        "active_nav": active_nav,
        "app_name": settings.APP_NAME,
    }


def _require_user_page(user: Optional[Profile]):
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    return None


def _require_admin_page(user: Optional[Profile]):
    if not user:
        return RedirectResponse(url="/admin/login", status_code=302)
    if user.role not in ("admin", "super_admin"):
        return RedirectResponse(url="/dashboard", status_code=302)
    return None


@router.get("/", response_class=HTMLResponse)
def landing_or_redirect(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    if user:
        if user.role in ("admin", "super_admin"):
            return RedirectResponse(url="/admin/dashboard", status_code=302)
        return RedirectResponse(url="/dashboard", status_code=302)
    return RedirectResponse(url="/login", status_code=302)


# --- Auth Pages ---

@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    if user:
        return RedirectResponse(url="/dashboard", status_code=302)
    return templates.TemplateResponse(request, "auth/login.html", _base_context(request, None, "Sign In"))


@router.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    if user and user.role in ("admin", "super_admin"):
        return RedirectResponse(url="/admin/dashboard", status_code=302)
    return templates.TemplateResponse(
        request, "auth/admin_login.html", _base_context(request, None, "Admin Portal Sign In")
    )


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    if user:
        return RedirectResponse(url="/dashboard", status_code=302)
    return templates.TemplateResponse(
        request,
        "auth/register.html",
        {
            **_base_context(request, None, "Create College Account"),
            "allowed_domains": settings.ALLOWED_EMAIL_DOMAINS,
        },
    )


@router.get("/verify-email", response_class=HTMLResponse)
def verify_email_page(request: Request):
    return templates.TemplateResponse(
        request, "auth/verify_email.html", _base_context(request, None, "Verify College Email")
    )


@router.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request):
    return templates.TemplateResponse(
        request, "auth/forgot_password.html", _base_context(request, None, "Forgot Password")
    )


@router.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(request: Request):
    return templates.TemplateResponse(
        request, "auth/reset_password.html", _base_context(request, None, "Reset Password")
    )


# --- User Portal Pages ---

@router.get("/dashboard", response_class=HTMLResponse)
def user_dashboard_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "user/dashboard.html", _base_context(request, user, "Dashboard", "dashboard")
    )


@router.get("/browse", response_class=HTMLResponse)
def user_browse_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "user/browse.html", _base_context(request, user, "Browse Items", "browse")
    )


@router.get("/items/{item_id}", response_class=HTMLResponse)
def user_item_details_page(
    request: Request, item_id: uuid.UUID, user: Optional[Profile] = Depends(get_optional_user)
):
    redir = _require_user_page(user)
    if redir:
        return redir
    ctx = _base_context(request, user, "Item Details", "browse")
    ctx["item_id"] = str(item_id)
    return templates.TemplateResponse(request, "user/item_details.html", ctx)


@router.get("/report-lost", response_class=HTMLResponse)
def user_report_lost_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "user/report_lost.html", _base_context(request, user, "Report Lost Item", "report_lost")
    )


@router.get("/report-found", response_class=HTMLResponse)
def user_report_found_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "user/report_found.html", _base_context(request, user, "Report Found Item", "report_found")
    )


@router.get("/my-activity", response_class=HTMLResponse)
def user_activity_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "user/my_activity.html", _base_context(request, user, "My Activity", "activity")
    )


@router.get("/claims", response_class=HTMLResponse)
def user_claims_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "user/claims.html", _base_context(request, user, "Recovery Requests", "claims")
    )


@router.get("/messages", response_class=HTMLResponse)
def user_messages_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "user/messages.html", _base_context(request, user, "Recovery Messages", "messages")
    )


@router.get("/notifications", response_class=HTMLResponse)
def user_notifications_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request,
        "user/notifications.html",
        _base_context(request, user, "Notifications", "notifications"),
    )


@router.get("/profile", response_class=HTMLResponse)
def user_profile_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_user_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "user/profile.html", _base_context(request, user, "My Profile", "profile")
    )


# --- Admin Portal Pages ---

@router.get("/admin/dashboard", response_class=HTMLResponse)
def admin_dashboard_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "admin/dashboard.html", _base_context(request, user, "Admin Dashboard", "admin_dashboard")
    )


@router.get("/admin/reports", response_class=HTMLResponse)
def admin_reports_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "admin/reports.html", _base_context(request, user, "Lost & Found Reports", "admin_reports")
    )


@router.get("/admin/claims", response_class=HTMLResponse)
def admin_claims_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "admin/claims.html", _base_context(request, user, "Recovery Requests", "admin_claims")
    )


@router.get("/admin/communication", response_class=HTMLResponse)
def admin_communication_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request,
        "admin/communication.html",
        _base_context(request, user, "Communication Management", "admin_communication"),
    )


@router.get("/admin/users", response_class=HTMLResponse)
def admin_users_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "admin/users.html", _base_context(request, user, "User Management", "admin_users")
    )


@router.get("/admin/returns", response_class=HTMLResponse)
def admin_returns_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "admin/returns.html", _base_context(request, user, "Return Management", "admin_returns")
    )


@router.get("/admin/notifications", response_class=HTMLResponse)
def admin_notifications_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request,
        "admin/notifications.html",
        _base_context(request, user, "Admin Notifications", "admin_notifications"),
    )


@router.get("/admin/analytics", response_class=HTMLResponse)
def admin_analytics_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "admin/analytics.html", _base_context(request, user, "Analytics", "admin_analytics")
    )


@router.get("/admin/audit-logs", response_class=HTMLResponse)
def admin_audit_logs_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "admin/audit_logs.html", _base_context(request, user, "Audit Logs", "admin_audit_logs")
    )


@router.get("/admin/settings", response_class=HTMLResponse)
def admin_settings_page(request: Request, user: Optional[Profile] = Depends(get_optional_user)):
    redir = _require_admin_page(user)
    if redir:
        return redir
    return templates.TemplateResponse(
        request, "admin/settings.html", _base_context(request, user, "System Settings", "admin_settings")
    )
