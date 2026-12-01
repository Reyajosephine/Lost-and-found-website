import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional

import jwt
from fastapi import HTTPException, status
from jwt import PyJWKClient
from supabase import Client, create_client

from app.config import get_settings

logger = logging.getLogger("campusfind")


@dataclass
class VerifiedAuthUser:
    user_id: str
    email: str
    email_verified: bool
    user_metadata: Dict[str, Any]


class SupabaseAuthService:
    """Wrapper around Supabase Auth & JWT verification. Never uses fake auth."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._anon_client: Optional[Client] = None
        self._service_client: Optional[Client] = None
        self._jwk_client: Optional[PyJWKClient] = None

    def _require_configured(self) -> None:
        if not self.settings.is_supabase_configured:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Supabase authentication is not configured. "
                    "Please set SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, "
                    "and SUPABASE_JWT_SECRET in backend/.env."
                ),
            )

    @property
    def anon_client(self) -> Client:
        self._require_configured()
        if self._anon_client is None:
            self._anon_client = create_client(
                self.settings.SUPABASE_URL, self.settings.SUPABASE_ANON_KEY
            )
        return self._anon_client

    @property
    def service_client(self) -> Client:
        self._require_configured()
        if self._service_client is None:
            self._service_client = create_client(
                self.settings.SUPABASE_URL, self.settings.SUPABASE_SERVICE_ROLE_KEY
            )
        return self._service_client

    def sign_up(self, email: str, password: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
        self._require_configured()
        try:
            if not self.settings.REQUIRE_EMAIL_VERIFICATION:
                res = self.service_client.auth.admin.create_user(
                    {
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": metadata,
                    }
                )
            else:
                redirect_url = f"{self.settings.APP_BASE_URL.rstrip('/')}/verify-email"
                res = self.anon_client.auth.sign_up(
                    {
                        "email": email,
                        "password": password,
                        "options": {
                            "data": metadata,
                            "email_redirect_to": redirect_url,
                        },
                    }
                )
            if not res.user:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unable to register user with authentication provider.",
                )
            return {
                "user_id": str(res.user.id),
                "email": res.user.email or email,
                "email_confirmed_at": getattr(res.user, "email_confirmed_at", None),
            }
        except HTTPException:
            raise
        except Exception as exc:
            msg = str(exc)
            logger.warning("Supabase sign_up failed for %s: %s", email, msg)
            if "already registered" in msg.lower() or "already exists" in msg.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An account with this college email already exists.",
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Registration failed: {msg}" if msg else "Registration failed. Please verify your details and try again.",
            )

    def sign_in(self, email: str, password: str) -> Dict[str, Any]:
        self._require_configured()
        try:
            res = self.anon_client.auth.sign_in_with_password(
                {"email": email, "password": password}
            )
            if not res.user or not res.session:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid email or password.",
                )
            email_confirmed = bool(getattr(res.user, "email_confirmed_at", None))
            return {
                "user_id": str(res.user.id),
                "email": res.user.email or email,
                "email_verified": email_confirmed,
                "access_token": res.session.access_token,
                "refresh_token": res.session.refresh_token,
                "user_metadata": getattr(res.user, "user_metadata", {}) or {},
            }
        except HTTPException:
            raise
        except Exception as exc:
            msg = str(exc).lower()
            logger.warning("Supabase sign_in failed for %s: %s", email, exc)
            if "email not confirmed" in msg:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Please verify your college email address before signing in.",
                )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

    def _verified_user_from_payload(self, payload: Dict[str, Any]) -> VerifiedAuthUser:
        sub = payload.get("sub")
        email = payload.get("email", "")
        if not sub:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token.",
            )
        app_meta = payload.get("app_metadata", {}) or {}
        user_meta = payload.get("user_metadata", {}) or {}
        email_verified = bool(
            payload.get("email_confirmed_at")
            or user_meta.get("email_verified")
            or app_meta.get("provider")
        )
        return VerifiedAuthUser(
            user_id=str(sub),
            email=email,
            email_verified=email_verified,
            user_metadata=user_meta,
        )

    def verify_access_token(self, token: str) -> VerifiedAuthUser:
        self._require_configured()
        try:
            alg = jwt.get_unverified_header(token).get("alg", "")
        except jwt.InvalidTokenError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token.",
            )

        if (
            alg == "HS256"
            and self.settings.SUPABASE_JWT_SECRET
            and "YOUR_SUPABASE" not in self.settings.SUPABASE_JWT_SECRET
        ):
            try:
                payload = jwt.decode(
                    token,
                    self.settings.SUPABASE_JWT_SECRET,
                    algorithms=["HS256"],
                    audience="authenticated",
                )
                return self._verified_user_from_payload(payload)
            except jwt.ExpiredSignatureError:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Session expired. Please sign in again.",
                )
            except jwt.InvalidTokenError:
                pass

        if alg in ("ES256", "RS256") and self.settings.SUPABASE_URL:
            try:
                if self._jwk_client is None:
                    jwks_url = f"{self.settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
                    self._jwk_client = PyJWKClient(jwks_url)
                signing_key = self._jwk_client.get_signing_key_from_jwt(token)
                payload = jwt.decode(
                    token,
                    signing_key.key,
                    algorithms=[alg],
                    audience="authenticated",
                )
                return self._verified_user_from_payload(payload)
            except jwt.ExpiredSignatureError:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Session expired. Please sign in again.",
                )
            except HTTPException:
                raise
            except Exception:
                pass

        # Fallback: verify token via Supabase Auth API
        try:
            res = self.anon_client.auth.get_user(token)
            if not res or not res.user:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid authentication token.",
                )
            return VerifiedAuthUser(
                user_id=str(res.user.id),
                email=res.user.email or "",
                email_verified=bool(getattr(res.user, "email_confirmed_at", None)),
                user_metadata=getattr(res.user, "user_metadata", {}) or {},
            )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication verification failed.",
            )

    def send_password_reset(self, email: str) -> None:
        self._require_configured()
        redirect_url = f"{self.settings.APP_BASE_URL.rstrip('/')}/reset-password"
        self.anon_client.auth.reset_password_for_email(
            email, options={"redirect_to": redirect_url}
        )

    def update_password_with_token(self, access_token: str, new_password: str) -> None:
        self._require_configured()
        verified = self.verify_access_token(access_token)
        self.service_client.auth.admin.update_user_by_id(
            verified.user_id, {"password": new_password}
        )

    def update_password_for_user(self, user_id: str, new_password: str) -> None:
        self._require_configured()
        self.service_client.auth.admin.update_user_by_id(
            user_id, {"password": new_password}
        )

    def ensure_admin_user(self, email: str, password: str, full_name: str) -> Optional[str]:
        """Create a confirmed Supabase Auth user for the default admin, or return existing user_id."""
        self._require_configured()
        normalized = email.strip().lower()
        try:
            res = self.service_client.auth.admin.create_user(
                {
                    "email": normalized,
                    "password": password,
                    "email_confirm": True,
                    "user_metadata": {
                        "full_name": full_name,
                        "user_type": "staff",
                    },
                }
            )
            if res and res.user:
                return str(res.user.id)
        except Exception as exc:
            logger.warning("create_user for default admin %s fell back to lookup: %s", normalized, exc)
            # User likely already exists in Supabase Auth; look up by email and sync password
            try:
                users = self.service_client.auth.admin.list_users()
                for u in users or []:
                    if (getattr(u, "email", "") or "").lower() == normalized:
                        uid = str(u.id)
                        self.service_client.auth.admin.update_user_by_id(
                            uid,
                            {"password": password, "email_confirm": True},
                        )
                        return uid
            except Exception as lookup_exc:
                logger.warning("Failed to sync existing default admin %s: %s", normalized, lookup_exc)
                return None
        return None


supabase_auth_service = SupabaseAuthService()


def get_auth_service() -> SupabaseAuthService:
    return supabase_auth_service
