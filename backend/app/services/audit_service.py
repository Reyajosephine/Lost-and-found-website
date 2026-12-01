import uuid
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog


def record_audit_log(
    db: Session,
    admin_id: uuid.UUID,
    action: str,
    resource_type: str,
    resource_id: str = "",
    details: Optional[Dict[str, Any]] = None,
    ip_address: str = "",
) -> AuditLog:
    """Append an immutable audit log entry for administrative actions."""
    log = AuditLog(
        admin_id=admin_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        details_json=details or {},
        ip_address=ip_address,
    )
    db.add(log)
    return log
