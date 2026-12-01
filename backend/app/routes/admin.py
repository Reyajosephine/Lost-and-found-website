import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import get_db
from app.dependencies.auth import require_admin, require_super_admin
from app.middleware.rate_limit import get_client_ip
from app.models import (
    AdminAssignment,
    AuditLog,
    Category,
    Claim,
    Conversation,
    Item,
    ItemReturn,
    Message,
    Profile,
    SystemSetting,
    UserReport,
)
from app.routes.conversations import serialize_message
from app.routes.items import serialize_public_item
from app.schemas.admin import (
    AdminClaimApproveRequest,
    AdminClaimAssignRequest,
    AdminClaimRejectRequest,
    AdminMessageRequest,
    AdminReportUpdateRequest,
    AdminRequestEvidenceRequest,
    AdminReturnCreateRequest,
    AdminReturnVerifyRequest,
    AdminUserRoleRequest,
    AdminUserStatusRequest,
    AuditLogOut,
    SystemSettingsUpdateRequest,
)
from app.schemas.auth import ProfileOut
from app.schemas.claim import AdminClaimOut, ClaimEvidenceOut
from app.schemas.item import AdminItemOut, AdminPrivateDetailsOut
from app.services.audit_service import record_audit_log
from app.services.escalation_service import escalate_timed_out_claims
from app.services.notification_service import create_notification
from app.services.seed_service import get_setting_value
from app.services.storage_service import StorageService, get_storage_service
from app.utils.security import generate_collection_code, hash_code, sanitize_text, verify_code

router = APIRouter(prefix="/api/admin", tags=["Admin Portal"])
settings = get_settings()


def _serialize_admin_item(item: Item, admin_user: Profile, storage: StorageService) -> AdminItemOut:
    pub = serialize_public_item(item, admin_user, storage)
    priv = None
    if item.private_details:
        priv = AdminPrivateDetailsOut(
            phone_number=item.private_details.phone_number,
            exact_location=item.private_details.exact_location,
            private_identifying_details=item.private_details.private_identifying_details,
            current_storage_location=item.private_details.current_storage_location,
            additional_remarks=item.private_details.additional_remarks,
            internal_admin_notes=item.private_details.internal_admin_notes,
        )
    return AdminItemOut(
        **pub.model_dump(),
        reporter_id=item.reporter_id,
        reporter_name=item.reporter.full_name if item.reporter else "Unknown",
        reporter_email=item.reporter.email if item.reporter else "",
        reporter_department=item.reporter.department if item.reporter else "",
        duplicate_of_item_id=item.duplicate_of_item_id,
        private_details=priv,
    )


def _serialize_admin_claim(claim: Claim) -> AdminClaimOut:
    latest_assign = claim.assignments[-1] if claim.assignments else None
    evidence_out = [
        ClaimEvidenceOut(
            id=ev.id,
            file_name=ev.file_name,
            mime_type=ev.mime_type,
            file_size_bytes=ev.file_size_bytes,
            download_url=f"/api/claims/{claim.id}/evidence/{ev.id}/download",
            created_at=ev.created_at,
        )
        for ev in claim.evidence
    ]
    return AdminClaimOut(
        id=claim.id,
        claim_reference=claim.claim_reference,
        item_id=claim.item_id,
        item_name=claim.item.item_name if claim.item else "Item",
        item_type=claim.item.item_type if claim.item else "found",
        item_status=claim.item.status if claim.item else "",
        claimant_id=claim.claimant_id,
        claimant_name=claim.claimant.full_name if claim.claimant else "Unknown",
        claimant_email=claim.claimant.email if claim.claimant else "",
        claimant_department=claim.claimant.department if claim.claimant else "",
        reporter_id=claim.reporter_id,
        reporter_name=claim.reporter.full_name if claim.reporter else "Unknown",
        reporter_email=claim.reporter.email if claim.reporter else "",
        status=claim.status,
        ownership_explanation=claim.ownership_explanation,
        lost_location=claim.lost_location,
        approximate_loss_date=claim.approximate_loss_date,
        identifying_features=claim.identifying_features,
        additional_answers=claim.additional_answers,
        rejection_reason=claim.rejection_reason,
        allow_resubmit=claim.allow_resubmit,
        response_deadline_at=claim.response_deadline_at,
        escalated_at=claim.escalated_at,
        escalation_reason=claim.escalation_reason,
        conversation_id=claim.conversation.id if claim.conversation else None,
        conversation_status=claim.conversation.status if claim.conversation else None,
        assigned_admin_name=(
            latest_assign.assignee.full_name if latest_assign and latest_assign.assignee else None
        ),
        evidence=evidence_out,
        created_at=claim.created_at,
        updated_at=claim.updated_at,
    )


@router.get("/dashboard")
def get_admin_dashboard(
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    escalate_timed_out_claims(db)

    all_items = (
        db.query(Item)
        .options(joinedload(Item.category), joinedload(Item.images), joinedload(Item.reporter))
        .order_by(Item.created_at.desc())
        .all()
    )
    all_claims = (
        db.query(Claim)
        .options(
            joinedload(Claim.item),
            joinedload(Claim.claimant),
            joinedload(Claim.reporter),
            joinedload(Claim.conversation),
            joinedload(Claim.evidence),
            joinedload(Claim.assignments).joinedload(AdminAssignment.assignee),
        )
        .order_by(Claim.created_at.desc())
        .all()
    )

    total_reports = len(all_items)
    lost_reports = sum(1 for i in all_items if i.item_type == "lost")
    found_reports = sum(1 for i in all_items if i.item_type == "found")
    returned_items = sum(1 for i in all_items if i.status == "returned")
    unclaimed_items = sum(1 for i in all_items if i.status == "active")
    pending_review_reports = sum(1 for i in all_items if i.status == "pending_review")

    pending_claims_count = sum(
        1
        for c in all_claims
        if c.status in ("pending", "awaiting_reporter", "under_verification", "admin_assistance_required")
    )
    admin_assisted_count = sum(1 for c in all_claims if c.status == "admin_assistance_required")
    active_conversations = db.query(Conversation).filter(Conversation.status == "active").count()

    # Monthly reports chart (group by YYYY-MM)
    monthly_lost: dict[str, int] = defaultdict(int)
    monthly_found: dict[str, int] = defaultdict(int)
    for item in all_items:
        ym = item.created_at.strftime("%Y-%m")
        if item.item_type == "lost":
            monthly_lost[ym] += 1
        else:
            monthly_found[ym] += 1
    months_sorted = sorted(set(list(monthly_lost.keys()) + list(monthly_found.keys())))[-6:]
    monthly_chart = {
        "labels": months_sorted,
        "lost": [monthly_lost[m] for m in months_sorted],
        "found": [monthly_found[m] for m in months_sorted],
    }

    # Category distribution
    cat_counts = Counter((i.category.name if i.category else "Other") for i in all_items)
    category_chart = {
        "labels": list(cat_counts.keys()),
        "counts": list(cat_counts.values()),
    }

    # Frequent locations
    loc_counts = Counter(i.public_location for i in all_items if i.public_location)
    frequent_locations = [
        {"location": loc, "count": cnt} for loc, cnt in loc_counts.most_common(6)
    ]

    recent_reports = [_serialize_admin_item(i, admin_user, storage) for i in all_items[:6]]
    pending_claims = [
        _serialize_admin_claim(c)
        for c in all_claims
        if c.status in ("awaiting_reporter", "admin_assistance_required", "under_verification", "pending")
    ][:6]

    recent_returns = (
        db.query(ItemReturn)
        .options(joinedload(ItemReturn.item), joinedload(ItemReturn.claimant))
        .order_by(ItemReturn.created_at.desc())
        .limit(5)
        .all()
    )
    recovery_activity = [
        {
            "id": str(r.id),
            "item_name": r.item.item_name if r.item else "Item",
            "collection_location": r.collection_location,
            "verification_status": r.verification_status,
            "returned_at": r.returned_at.isoformat() if r.returned_at else None,
            "created_at": r.created_at.isoformat(),
        }
        for r in recent_returns
    ]

    return {
        "stats": {
            "total_reports": total_reports,
            "lost_reports": lost_reports,
            "found_reports": found_reports,
            "pending_review_reports": pending_review_reports,
            "pending_claims": pending_claims_count,
            "active_conversations": active_conversations,
            "admin_assisted_requests": admin_assisted_count,
            "returned_items": returned_items,
            "unclaimed_items": unclaimed_items,
        },
        "recent_reports": recent_reports,
        "pending_claims": pending_claims,
        "recovery_activity": recovery_activity,
        "charts": {
            "monthly": monthly_chart,
            "categories": category_chart,
            "frequent_locations": frequent_locations,
        },
    }


@router.get("/reports", response_model=list[AdminItemOut])
def admin_list_reports(
    item_type: Optional[str] = Query(default=None),
    item_status: Optional[str] = Query(default=None, alias="status"),
    q: Optional[str] = Query(default=None),
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    query = db.query(Item).options(
        joinedload(Item.category),
        joinedload(Item.images),
        joinedload(Item.reporter),
        joinedload(Item.private_details),
    )
    if item_type:
        query = query.filter(Item.item_type == item_type)
    if item_status:
        query = query.filter(Item.status == item_status)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(Item.item_name.ilike(term) | Item.description.ilike(term))
    items = query.order_by(Item.created_at.desc()).all()
    return [_serialize_admin_item(i, admin_user, storage) for i in items]


@router.get("/reports/{item_id}", response_model=AdminItemOut)
def admin_get_report_detail(
    item_id: uuid.UUID,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
    ip_address: str = Depends(get_client_ip),
):
    item = (
        db.query(Item)
        .options(
            joinedload(Item.category),
            joinedload(Item.images),
            joinedload(Item.reporter),
            joinedload(Item.private_details),
        )
        .filter(Item.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item report not found.")

    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="SENSITIVE_RECORD_ACCESS",
        resource_type="item_private_details",
        resource_id=str(item.id),
        details={"item_name": item.item_name},
        ip_address=ip_address,
    )
    db.commit()
    return _serialize_admin_item(item, admin_user, storage)


@router.patch("/reports/{item_id}", response_model=AdminItemOut)
def admin_moderate_report(
    item_id: uuid.UUID,
    payload: AdminReportUpdateRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
    ip_address: str = Depends(get_client_ip),
):
    item = (
        db.query(Item)
        .options(
            joinedload(Item.category),
            joinedload(Item.images),
            joinedload(Item.reporter),
            joinedload(Item.private_details),
        )
        .filter(Item.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item report not found.")

    action_map = {
        "approve": ("active", "REPORT_APPROVED"),
        "reject": ("rejected", "REPORT_REJECTED"),
        "archive": ("archived", "REPORT_ARCHIVED"),
        "mark_duplicate": ("duplicate", "REPORT_MARKED_DUPLICATE"),
        "edit": (item.status, "REPORT_EDITED"),
    }
    new_status, audit_action = action_map[payload.action]
    item.status = new_status

    if payload.item_name:
        item.item_name = sanitize_text(payload.item_name)
    if payload.description:
        item.description = sanitize_text(payload.description)
    if payload.public_location:
        item.public_location = sanitize_text(payload.public_location)
    if payload.action == "mark_duplicate" and payload.duplicate_of_item_id:
        item.duplicate_of_item_id = payload.duplicate_of_item_id
    if payload.internal_admin_notes is not None and item.private_details:
        item.private_details.internal_admin_notes = sanitize_text(payload.internal_admin_notes)

    if payload.action in ("approve", "reject"):
        create_notification(
            db=db,
            user_id=item.reporter_id,
            title=f"Report {payload.action.title()}d",
            message=f"Your report '{item.item_name}' was {payload.action}d by an administrator.",
            notification_type=f"report_{payload.action}d",
            reference_id=item.id,
        )

    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action=audit_action,
        resource_type="item",
        resource_id=str(item.id),
        details={"action": payload.action, "new_status": new_status},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(item)
    return _serialize_admin_item(item, admin_user, storage)


@router.delete("/reports/{item_id}")
def admin_delete_report(
    item_id: uuid.UUID,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item report not found.")
    item_name = item.item_name
    db.delete(item)
    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="REPORT_REMOVED",
        resource_type="item",
        resource_id=str(item_id),
        details={"item_name": item_name},
        ip_address=ip_address,
    )
    db.commit()
    return {"message": "Report permanently removed."}


@router.get("/claims", response_model=list[AdminClaimOut])
def admin_list_claims(
    claim_status: Optional[str] = Query(default=None, alias="status"),
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
):
    escalate_timed_out_claims(db)
    query = db.query(Claim).options(
        joinedload(Claim.item),
        joinedload(Claim.claimant),
        joinedload(Claim.reporter),
        joinedload(Claim.conversation),
        joinedload(Claim.evidence),
        joinedload(Claim.assignments).joinedload(AdminAssignment.assignee),
    )
    if claim_status:
        query = query.filter(Claim.status == claim_status)
    rows = query.order_by(Claim.created_at.desc()).all()
    return [_serialize_admin_claim(c) for c in rows]


@router.post("/claims/{claim_id}/approve", response_model=AdminClaimOut)
def admin_approve_claim(
    claim_id: uuid.UUID,
    payload: AdminClaimApproveRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    claim = (
        db.query(Claim)
        .options(
            joinedload(Claim.item),
            joinedload(Claim.claimant),
            joinedload(Claim.reporter),
            joinedload(Claim.conversation),
            joinedload(Claim.evidence),
            joinedload(Claim.assignments).joinedload(AdminAssignment.assignee),
        )
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    claim.status = "approved"
    if claim.item:
        claim.item.status = "claimed"

    create_notification(
        db=db,
        user_id=claim.claimant_id,
        title="Ownership Claim Approved",
        message=(
            f"Your ownership claim {claim.claim_reference} has been approved by an administrator. "
            "Watch for collection instructions."
        ),
        notification_type="claim_approved",
        reference_id=claim.id,
    )
    create_notification(
        db=db,
        user_id=claim.reporter_id,
        title="Claim Approved for Handover",
        message=f"Claim {claim.claim_reference} has been approved for return processing.",
        notification_type="claim_approved",
        reference_id=claim.id,
    )
    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="CLAIM_APPROVED",
        resource_type="claim",
        resource_id=str(claim.id),
        details={"claim_reference": claim.claim_reference, "notes": sanitize_text(payload.notes)},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(claim)
    return _serialize_admin_claim(claim)


@router.post("/claims/{claim_id}/reject", response_model=AdminClaimOut)
def admin_reject_claim(
    claim_id: uuid.UUID,
    payload: AdminClaimRejectRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    claim = (
        db.query(Claim)
        .options(
            joinedload(Claim.item),
            joinedload(Claim.claimant),
            joinedload(Claim.reporter),
            joinedload(Claim.conversation),
            joinedload(Claim.evidence),
            joinedload(Claim.assignments).joinedload(AdminAssignment.assignee),
        )
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    claim.status = "rejected"
    claim.rejection_reason = sanitize_text(payload.reason)
    claim.allow_resubmit = payload.allow_resubmit
    if claim.conversation and claim.conversation.status != "closed":
        claim.conversation.status = "closed"
        claim.conversation.closed_at = datetime.now(timezone.utc)
        claim.conversation.closed_by = admin_user.id

    create_notification(
        db=db,
        user_id=claim.claimant_id,
        title="Ownership Claim Rejected",
        message=f"Claim {claim.claim_reference} was rejected: {claim.rejection_reason}",
        notification_type="claim_rejected",
        reference_id=claim.id,
    )
    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="CLAIM_REJECTED",
        resource_type="claim",
        resource_id=str(claim.id),
        details={
            "claim_reference": claim.claim_reference,
            "reason": claim.rejection_reason,
            "allow_resubmit": payload.allow_resubmit,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(claim)
    return _serialize_admin_claim(claim)


@router.post("/claims/{claim_id}/request-evidence", response_model=AdminClaimOut)
def admin_request_more_evidence(
    claim_id: uuid.UUID,
    payload: AdminRequestEvidenceRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    claim = (
        db.query(Claim)
        .options(
            joinedload(Claim.item),
            joinedload(Claim.claimant),
            joinedload(Claim.reporter),
            joinedload(Claim.conversation),
            joinedload(Claim.evidence),
            joinedload(Claim.assignments).joinedload(AdminAssignment.assignee),
        )
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    claim.status = "under_verification"
    create_notification(
        db=db,
        user_id=claim.claimant_id,
        title="Additional Ownership Verification Requested",
        message=f"Admin note on {claim.claim_reference}: {sanitize_text(payload.message)}",
        notification_type="claim_verification",
        reference_id=claim.id,
    )
    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="CLAIM_EVIDENCE_REQUESTED",
        resource_type="claim",
        resource_id=str(claim.id),
        details={"message": sanitize_text(payload.message)},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(claim)
    return _serialize_admin_claim(claim)


@router.post("/claims/{claim_id}/assign")
def admin_assign_claim(
    claim_id: uuid.UUID,
    payload: AdminClaimAssignRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    claim = db.query(Claim).filter(Claim.id == claim_id).first()
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    assignee = (
        db.query(Profile)
        .filter(Profile.id == payload.assigned_to, Profile.role.in_(["admin", "super_admin"]))
        .first()
    )
    if not assignee:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Assignee must be an active admin.")

    assignment = AdminAssignment(
        claim_id=claim.id,
        assigned_to=assignee.id,
        assigned_by=admin_user.id,
        notes=sanitize_text(payload.notes),
        status="assigned",
    )
    db.add(assignment)
    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="CLAIM_ASSIGNED",
        resource_type="claim",
        resource_id=str(claim.id),
        details={"assigned_to": str(assignee.id), "assignee_email": assignee.email},
        ip_address=ip_address,
    )
    db.commit()
    return {"message": f"Claim assigned to {assignee.full_name}."}


@router.get("/communications")
def admin_list_communications(
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
):
    escalate_timed_out_claims(db)
    convs = (
        db.query(Conversation)
        .options(
            joinedload(Conversation.claim).joinedload(Claim.item),
            joinedload(Conversation.reporter),
            joinedload(Conversation.claimant),
            joinedload(Conversation.messages),
        )
        .order_by(Conversation.created_at.desc())
        .all()
    )
    reports = (
        db.query(UserReport)
        .options(joinedload(UserReport.reporter_user), joinedload(UserReport.reported_user))
        .order_by(UserReport.created_at.desc())
        .all()
    )
    reported_conv_ids = {r.conversation_id for r in reports if r.conversation_id}

    threads = []
    for c in convs:
        is_reported = c.id in reported_conv_ids or any(m.is_flagged for m in c.messages)
        if c.status in ("declined", "escalated_to_admin", "closed") or is_reported:
            threads.append(
                {
                    "id": str(c.id),
                    "claim_id": str(c.claim_id),
                    "claim_reference": c.claim.claim_reference if c.claim else "",
                    "item_name": c.claim.item.item_name if c.claim and c.claim.item else "Item",
                    "status": c.status,
                    "reporter_consent": c.reporter_consent,
                    "reporter_name": c.reporter.full_name if c.reporter else "Unknown",
                    "claimant_name": c.claimant.full_name if c.claimant else "Unknown",
                    "escalation_reason": c.claim.escalation_reason if c.claim else "",
                    "is_reported": is_reported,
                    "message_count": len(c.messages),
                    "created_at": c.created_at.isoformat(),
                }
            )
    return {
        "threads": threads,
        "abuse_reports": [
            {
                "id": str(r.id),
                "conversation_id": str(r.conversation_id) if r.conversation_id else None,
                "reporter_name": r.reporter_user.full_name if r.reporter_user else "Unknown",
                "reported_name": r.reported_user.full_name if r.reported_user else "Unknown",
                "reason": r.reason,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
            for r in reports
        ],
    }


@router.get("/communications/{conversation_id}/messages")
def admin_view_conversation_history(
    conversation_id: uuid.UUID,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    conv = (
        db.query(Conversation)
        .options(joinedload(Conversation.messages), joinedload(Conversation.claim))
        .filter(Conversation.id == conversation_id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    has_abuse_report = (
        db.query(UserReport).filter(UserReport.conversation_id == conv.id).first() is not None
    )
    if conv.status == "active" and not has_abuse_report:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins may only inspect escalated, declined, closed, or reported conversations.",
        )

    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="CONVERSATION_MODERATION_VIEW",
        resource_type="conversation",
        resource_id=str(conv.id),
        details={"claim_reference": conv.claim.claim_reference if conv.claim else ""},
        ip_address=ip_address,
    )
    db.commit()
    return [serialize_message(m, admin_user.id, conv.id) for m in conv.messages]


@router.post("/communications/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
def admin_send_intervention_message(
    conversation_id: uuid.UUID,
    payload: AdminMessageRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    clean_content = sanitize_text(payload.content)
    msg = Message(
        conversation_id=conv.id,
        sender_id=admin_user.id,
        sender_role="admin",
        content=clean_content,
    )
    db.add(msg)

    for uid in (conv.reporter_id, conv.claimant_id):
        create_notification(
            db=db,
            user_id=uid,
            title="Administrator Message",
            message="A CampusFind administrator posted an update regarding your recovery case.",
            notification_type="admin_message",
            reference_id=conv.id,
        )

    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="CONVERSATION_ADMIN_MESSAGE",
        resource_type="conversation",
        resource_id=str(conv.id),
        details={"preview": clean_content[:80]},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(msg)
    return serialize_message(msg, admin_user.id, conv.id)


@router.get("/users", response_model=list[ProfileOut])
def admin_list_users(
    q: Optional[str] = Query(default=None),
    role: Optional[str] = Query(default=None),
    account_status: Optional[str] = Query(default=None),
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
):
    query = db.query(Profile)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(
            Profile.full_name.ilike(term)
            | Profile.email.ilike(term)
            | Profile.department.ilike(term)
        )
    if role:
        query = query.filter(Profile.role == role)
    if account_status:
        query = query.filter(Profile.account_status == account_status)
    return query.order_by(Profile.created_at.desc()).all()


@router.patch("/users/{user_id}/status", response_model=ProfileOut)
def admin_update_user_status(
    user_id: uuid.UUID,
    payload: AdminUserStatusRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    target = db.query(Profile).filter(Profile.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if target.id == admin_user.id and payload.account_status == "suspended":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot suspend yourself.")
    if target.role in ("admin", "super_admin") and payload.account_status == "suspended":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrator accounts cannot be suspended.",
        )

    old_status = target.account_status
    target.account_status = payload.account_status
    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="USER_STATUS_CHANGED",
        resource_type="profile",
        resource_id=str(target.id),
        details={
            "email": target.email,
            "old_status": old_status,
            "new_status": payload.account_status,
            "reason": sanitize_text(payload.reason),
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(target)
    return ProfileOut.model_validate(target)


@router.patch("/users/{user_id}/role", response_model=ProfileOut)
def super_admin_update_user_role(
    user_id: uuid.UUID,
    payload: AdminUserRoleRequest,
    super_admin: Profile = Depends(require_super_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    target = db.query(Profile).filter(Profile.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    old_role = target.role
    target.role = payload.role
    record_audit_log(
        db=db,
        admin_id=super_admin.id,
        action="PERMISSION_CHANGED",
        resource_type="profile",
        resource_id=str(target.id),
        details={"email": target.email, "old_role": old_role, "new_role": payload.role},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(target)
    return ProfileOut.model_validate(target)


@router.get("/returns")
def admin_list_returns(
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ItemReturn)
        .options(
            joinedload(ItemReturn.item),
            joinedload(ItemReturn.claim),
            joinedload(ItemReturn.claimant),
            joinedload(ItemReturn.reporter),
            joinedload(ItemReturn.admin_verifier),
        )
        .order_by(ItemReturn.created_at.desc())
        .all()
    )
    result = []
    for r in rows:
        is_found_item = (r.item.item_type if r.item else "found") == "found"
        giver = r.reporter if is_found_item else r.claimant
        requester = r.claimant if is_found_item else r.reporter
        result.append(
            {
                "id": str(r.id),
                "item_id": str(r.item_id),
                "item_name": r.item.item_name if r.item else "Item",
                "item_type": r.item.item_type if r.item else "found",
                "claim_id": str(r.claim_id),
                "claim_reference": r.claim.claim_reference if r.claim else "",
                "claimant_name": r.claimant.full_name if r.claimant else "",
                "reporter_name": r.reporter.full_name if r.reporter else "",
                "giver_name": giver.full_name if giver else "",
                "giver_email": giver.email if giver else "",
                "requester_name": requester.full_name if requester else "",
                "requester_email": requester.email if requester else "",
                "admin_name": r.admin_verifier.full_name if r.admin_verifier else "",
                "collection_location": r.collection_location,
                "proof_image_url": f"/api/admin/returns/{r.id}/proof" if r.proof_image_path else None,
                "verification_status": r.verification_status,
                "returned_at": r.returned_at.isoformat() if r.returned_at else None,
                "created_at": r.created_at.isoformat(),
            }
        )
    return result


@router.get("/returns/{return_id}/proof")
def admin_get_return_proof(
    return_id: uuid.UUID,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    ret = db.query(ItemReturn).filter(ItemReturn.id == return_id).first()
    if not ret or not ret.proof_image_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return proof image not found.")
    data = storage.read_private_bytes(settings.SUPABASE_PRIVATE_BUCKET, ret.proof_image_path)
    media_type = "image/jpeg"
    if ret.proof_image_path.endswith(".png"):
        media_type = "image/png"
    elif ret.proof_image_path.endswith(".webp"):
        media_type = "image/webp"
    return Response(content=data, media_type=media_type)


@router.post("/returns", status_code=status.HTTP_201_CREATED)
def admin_schedule_return(
    payload: AdminReturnCreateRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item))
        .filter(Claim.id == payload.claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    if claim.status not in ("approved", "chat_active", "under_verification", "admin_assistance_required"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Claim is not eligible for return scheduling.",
        )

    existing = db.query(ItemReturn).filter(ItemReturn.claim_id == claim.id).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A return handover record already exists for this claim.",
        )

    raw_code = generate_collection_code()
    ret = ItemReturn(
        item_id=claim.item_id,
        claim_id=claim.id,
        claimant_id=claim.claimant_id,
        reporter_id=claim.reporter_id,
        verified_by=admin_user.id,
        collection_location=sanitize_text(payload.collection_location),
        verification_code_hash=hash_code(raw_code),
        verification_status="scheduled",
    )
    db.add(ret)
    claim.status = "approved"
    if claim.item:
        claim.item.status = "claimed"

    create_notification(
        db=db,
        user_id=claim.claimant_id,
        title="Item Ready for Collection",
        message=(
            f"Collect your item for claim {claim.claim_reference} at {ret.collection_location}. "
            f"Your one-time verification code is: {raw_code}"
        ),
        notification_type="collection_scheduled",
        reference_id=claim.id,
    )
    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="RETURN_SCHEDULED",
        resource_type="item_return",
        resource_id=str(claim.id),
        details={"collection_location": ret.collection_location},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(ret)
    return {
        "id": str(ret.id),
        "claim_id": str(claim.id),
        "collection_location": ret.collection_location,
        "verification_code": raw_code,
        "verification_status": ret.verification_status,
    }


@router.post("/returns/{return_id}/verify")
def admin_confirm_return(
    return_id: uuid.UUID,
    payload: AdminReturnVerifyRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    ret = (
        db.query(ItemReturn)
        .options(joinedload(ItemReturn.claim), joinedload(ItemReturn.item))
        .filter(ItemReturn.id == return_id)
        .first()
    )
    if not ret:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return record not found.")
    if ret.verification_status == "completed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Return already completed.")

    if not verify_code(payload.verification_code, ret.verification_code_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid one-time collection verification code.",
        )

    now = datetime.now(timezone.utc)
    ret.verification_status = "completed"
    ret.returned_at = now
    ret.verified_by = admin_user.id

    if ret.claim:
        ret.claim.status = "returned"
        if ret.claim.conversation and ret.claim.conversation.status != "closed":
            ret.claim.conversation.status = "closed"
            ret.claim.conversation.closed_at = now
            ret.claim.conversation.closed_by = admin_user.id
    if ret.item:
        ret.item.status = "returned"

    for uid in (ret.claimant_id, ret.reporter_id):
        create_notification(
            db=db,
            user_id=uid,
            title="Item Successfully Returned",
            message=f"Return confirmed for '{ret.item.item_name if ret.item else 'item'}'. Thank you for using CampusFind!",
            notification_type="item_returned",
            reference_id=ret.item_id,
        )

    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="RETURN_CONFIRMED",
        resource_type="item_return",
        resource_id=str(ret.id),
        details={"item_id": str(ret.item_id), "claim_id": str(ret.claim_id)},
        ip_address=ip_address,
    )
    db.commit()
    return {"message": "Item return verified and completed.", "returned_at": now.isoformat()}


@router.get("/audit-logs", response_model=list[AuditLogOut])
def admin_list_audit_logs(
    limit: int = Query(default=100, ge=1, le=300),
    action: Optional[str] = Query(default=None),
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
):
    query = db.query(AuditLog).options(joinedload(AuditLog.admin))
    if action:
        query = query.filter(AuditLog.action == action)
    rows = query.order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [
        AuditLogOut(
            id=row.id,
            admin_id=row.admin_id,
            admin_name=row.admin.full_name if row.admin else "Admin",
            admin_email=row.admin.email if row.admin else "",
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            details_json=row.details_json,
            ip_address=row.ip_address,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.get("/settings")
def admin_get_settings(
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return {
        "claim_response_timeout_hours": int(
            get_setting_value(db, "claim_response_timeout_hours", str(settings.CLAIM_RESPONSE_TIMEOUT_HOURS))
        ),
        "allowed_email_domains": get_setting_value(
            db, "allowed_email_domains", settings.ALLOWED_EMAIL_DOMAINS
        ),
        "require_admin_approval_for_items": (
            get_setting_value(
                db,
                "require_admin_approval_for_items",
                "true" if settings.REQUIRE_ADMIN_APPROVAL_FOR_ITEMS else "false",
            ).lower()
            == "true"
        ),
    }


@router.patch("/settings")
def admin_update_settings(
    payload: SystemSettingsUpdateRequest,
    admin_user: Profile = Depends(require_admin),
    db: Session = Depends(get_db),
    ip_address: str = Depends(get_client_ip),
):
    updates = {
        "claim_response_timeout_hours": str(payload.claim_response_timeout_hours),
        "allowed_email_domains": payload.allowed_email_domains.strip(),
        "require_admin_approval_for_items": "true" if payload.require_admin_approval_for_items else "false",
    }
    for key, val in updates.items():
        row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if row:
            row.value = val
            row.updated_by = admin_user.id
        else:
            db.add(SystemSetting(key=key, value=val, updated_by=admin_user.id))

    record_audit_log(
        db=db,
        admin_id=admin_user.id,
        action="SETTINGS_UPDATED",
        resource_type="system_settings",
        resource_id="global",
        details=updates,
        ip_address=ip_address,
    )
    db.commit()
    return {"message": "System settings updated.", **updates}
