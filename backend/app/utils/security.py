import re
import secrets
from datetime import datetime, timezone
from typing import Iterable, Optional

import bcrypt

EMAIL_REGEX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_REGEX = re.compile(
    r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4})(?!\d)"
)


def validate_college_email(email: str, allowed_domains: Iterable[str]) -> bool:
    normalized = email.strip().lower()
    if "@" not in normalized:
        return False
    domain = normalized.rsplit("@", 1)[1]
    allowed = {d.strip().lower().lstrip("@") for d in allowed_domains if d.strip()}
    return domain in allowed


def sanitize_text(value: str) -> str:
    if not value:
        return ""
    cleaned = value.replace("\x00", "")
    cleaned = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)
    return cleaned.strip()


def contains_restricted_contact_info(text: str) -> Optional[str]:
    """Return reason string if text contains an email or phone number."""
    if EMAIL_REGEX.search(text):
        return "Sharing email addresses in recovery chat is not permitted for privacy protection."
    if PHONE_REGEX.search(text):
        return "Sharing phone numbers in recovery chat is not permitted for privacy protection."
    return None


def generate_claim_reference() -> str:
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    rand_part = secrets.token_hex(3).upper()
    return f"CF-{date_part}-{rand_part}"


def generate_collection_code() -> str:
    # 8-character unambiguous uppercase alphanumeric code
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def hash_code(raw_code: str) -> str:
    return bcrypt.hashpw(raw_code.strip().upper().encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_code(raw_code: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(raw_code.strip().upper().encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)
