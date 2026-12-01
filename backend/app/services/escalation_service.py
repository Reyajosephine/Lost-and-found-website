from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Claim, Conversation, Message
from app.services.notification_service import create_notification, notify_admins


def escalate_timed_out_claims(db: Session) -> int:
    """
    Escalate claims in 'awaiting_reporter' whose response_deadline_at has passed.
    Returns the number of escalated claims.
    """
    now = datetime.now(timezone.utc)
    overdue_claims = (
        db.query(Claim)
        .filter(
            Claim.status == "awaiting_reporter",
            Claim.response_deadline_at <= now,
        )
        .all()
    )

    escalated_count = 0
    for claim in overdue_claims:
        claim.status = "admin_assistance_required"
        claim.escalated_at = now
        claim.escalation_reason = "Reporter did not respond within the configured consent timeout window."

        conv = db.query(Conversation).filter(Conversation.claim_id == claim.id).first()
        if conv and conv.status == "awaiting_reporter":
            conv.status = "escalated_to_admin"
            sys_msg = Message(
                conversation_id=conv.id,
                sender_id=claim.reporter_id,
                sender_role="system",
                content=(
                    "This recovery request has been automatically escalated to college administrators "
                    "because the response window elapsed."
                ),
                is_system_message=True,
            )
            db.add(sys_msg)

        create_notification(
            db=db,
            user_id=claim.claimant_id,
            title="Claim Escalated to Administrator",
            message=(
                f"Ownership claim {claim.claim_reference} was automatically forwarded to a "
                "CampusFind administrator after the response timeout."
            ),
            notification_type="admin_escalation",
            reference_id=claim.id,
        )
        create_notification(
            db=db,
            user_id=claim.reporter_id,
            title="Claim Escalated to Administrator",
            message=(
                f"Ownership claim {claim.claim_reference} was escalated to a CampusFind "
                "administrator because no response was recorded in time."
            ),
            notification_type="admin_escalation",
            reference_id=claim.id,
        )
        notify_admins(
            db=db,
            title="Timed-Out Claim Escalated",
            message=f"Claim {claim.claim_reference} exceeded response timeout and requires admin assistance.",
            notification_type="admin_escalation",
            reference_id=claim.id,
        )
        escalated_count += 1

    if escalated_count > 0:
        db.commit()
    return escalated_count
