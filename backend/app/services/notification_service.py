import uuid
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Notification, Profile


def create_notification(
    db: Session,
    user_id: uuid.UUID,
    title: str,
    message: str,
    notification_type: str,
    reference_id: Optional[uuid.UUID] = None,
) -> Notification:
    """Create a privacy-safe notification (never include PII in title/message)."""
    notif = Notification(
        user_id=user_id,
        title=title[:200],
        message=message,
        notification_type=notification_type,
        reference_id=reference_id,
    )
    db.add(notif)
    return notif


def notify_admins(
    db: Session,
    title: str,
    message: str,
    notification_type: str,
    reference_id: Optional[uuid.UUID] = None,
) -> None:
    admins = (
        db.query(Profile)
        .filter(Profile.role.in_(["admin", "super_admin"]), Profile.account_status == "active")
        .all()
    )
    for admin in admins:
        create_notification(
            db=db,
            user_id=admin.id,
            title=title,
            message=message,
            notification_type=notification_type,
            reference_id=reference_id,
        )
