import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import get_db
from app.dependencies.auth import get_current_user
from app.middleware.rate_limit import enforce_rate_limit, get_client_ip
from app.models import Claim, ClaimEvidence, Conversation, Item, ItemReturn, Message, Profile
from app.schemas.claim import (
    ClaimDecisionRequest,
    ClaimEscalateRequest,
    ClaimEvidenceOut,
    ClaimOut,
    HandoverVerifyRequest,
)
from app.services.audit_service import record_audit_log
from app.services.escalation_service import escalate_timed_out_claims
from app.services.notification_service import create_notification, notify_admins
from app.services.seed_service import get_setting_value
from app.services.storage_service import StorageService, get_storage_service
from app.utils.file_validation import validate_upload_file
from app.utils.security import (
    generate_claim_reference,
    generate_collection_code,
    hash_code,
    sanitize_text,
    verify_code,
)

router = APIRouter(prefix="/api/claims", tags=["Claims & Consent"])
settings = get_settings()

ACTIVE_CLAIM_STATUSES = (
    "pending",
    "awaiting_reporter",
    "chat_active",
    "admin_assistance_required",
    "under_verification",
    "approved",
)


def serialize_claim(claim: Claim, current_user: Profile) -> ClaimOut:
    is_claimant = claim.claimant_id == current_user.id
    is_reporter = claim.reporter_id == current_user.id
    is_admin = current_user.role in ("admin", "super_admin")

    evidence_out = []
    # Only the claimant who uploaded evidence or an admin can see private evidence links
    if is_claimant or is_admin:
        for ev in claim.evidence:
            evidence_out.append(
                ClaimEvidenceOut(
                    id=ev.id,
                    file_name=ev.file_name,
                    mime_type=ev.mime_type,
                    file_size_bytes=ev.file_size_bytes,
                    download_url=f"/api/claims/{claim.id}/evidence/{ev.id}/download",
                    created_at=ev.created_at,
                )
            )

    item_type = claim.item.item_type if claim.item else "found"
    giver_id = claim.reporter_id if item_type == "found" else claim.claimant_id
    requester_id = claim.claimant_id if item_type == "found" else claim.reporter_id
    ret = claim.item_return

    return ClaimOut(
        id=claim.id,
        claim_reference=claim.claim_reference,
        item_id=claim.item_id,
        item_name=claim.item.item_name if claim.item else "Item",
        item_type=item_type,
        item_public_location=claim.item.public_location if claim.item else "",
        status=claim.status,
        ownership_explanation=claim.ownership_explanation,
        lost_location=claim.lost_location,
        approximate_loss_date=claim.approximate_loss_date,
        identifying_features=claim.identifying_features,
        additional_answers=claim.additional_answers,
        rejection_reason=claim.rejection_reason,
        response_deadline_at=claim.response_deadline_at,
        escalated_at=claim.escalated_at,
        escalation_reason=claim.escalation_reason,
        conversation_id=claim.conversation.id if claim.conversation else None,
        conversation_status=claim.conversation.status if claim.conversation else None,
        reporter_consent=claim.conversation.reporter_consent if claim.conversation else None,
        is_reporter=is_reporter,
        is_claimant=is_claimant,
        is_giver=(current_user.id == giver_id),
        is_requester=(current_user.id == requester_id),
        handover_status=ret.verification_status if ret else None,
        handover_location=ret.collection_location if ret else None,
        evidence=evidence_out,
        created_at=claim.created_at,
        updated_at=claim.updated_at,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ClaimOut,
    dependencies=[Depends(enforce_rate_limit("create_claim", settings.RATE_LIMIT_UPLOAD_PER_MINUTE))],
)
async def submit_claim(
    item_id: uuid.UUID = Form(...),
    ownership_explanation: str = Form(..., min_length=10, max_length=3000),
    lost_location: str = Form(default="", max_length=200),
    approximate_loss_date: Optional[date] = Form(default=None),
    identifying_features: str = Form(default="", max_length=2000),
    additional_answers: str = Form(default="", max_length=2000),
    proof: Optional[UploadFile] = File(default=None),
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")

    if item.reporter_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot submit an ownership recovery request on your own report.",
        )

    if item.status not in ("active", "claimed"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This item is not currently open for recovery requests.",
        )

    existing_active = (
        db.query(Claim)
        .filter(
            Claim.item_id == item.id,
            Claim.claimant_id == current_user.id,
            Claim.status.in_(ACTIVE_CLAIM_STATUSES),
        )
        .first()
    )
    if existing_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have an active recovery request for this item.",
        )

    # Check if previously rejected without admin permission to resubmit
    last_rejected = (
        db.query(Claim)
        .filter(
            Claim.item_id == item.id,
            Claim.claimant_id == current_user.id,
            Claim.status == "rejected",
        )
        .order_by(Claim.created_at.desc())
        .first()
    )
    if last_rejected and not last_rejected.allow_resubmit:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Your previous claim for this item was rejected. Administrator permission is required to resubmit.",
        )

    validated_proof = None
    if proof is not None and proof.filename:
        validated_proof = await validate_upload_file(
            proof, max_bytes=settings.max_upload_bytes, allow_pdf=True
        )

    timeout_hours = int(
        get_setting_value(db, "claim_response_timeout_hours", str(settings.CLAIM_RESPONSE_TIMEOUT_HOURS))
    )
    now = datetime.now(timezone.utc)
    deadline = now + timedelta(hours=timeout_hours)

    claim = Claim(
        claim_reference=generate_claim_reference(),
        item_id=item.id,
        claimant_id=current_user.id,
        reporter_id=item.reporter_id,
        ownership_explanation=sanitize_text(ownership_explanation),
        lost_location=sanitize_text(lost_location),
        approximate_loss_date=approximate_loss_date,
        identifying_features=sanitize_text(identifying_features),
        additional_answers=sanitize_text(additional_answers),
        status="awaiting_reporter",
        response_deadline_at=deadline,
    )
    db.add(claim)
    db.flush()

    conversation = Conversation(
        claim_id=claim.id,
        reporter_id=item.reporter_id,
        claimant_id=current_user.id,
        status="awaiting_reporter",
        reporter_consent="pending",
    )
    db.add(conversation)

    if validated_proof:
        bucket, path = storage.upload_private_file(f"claims/{claim.id}", validated_proof)
        db.add(
            ClaimEvidence(
                claim_id=claim.id,
                uploaded_by=current_user.id,
                storage_bucket=bucket,
                storage_path=path,
                file_name=validated_proof.safe_filename,
                mime_type=validated_proof.mime_type,
                file_size_bytes=validated_proof.size_bytes,
            )
        )

    # Privacy-safe notifications (no personal contact info)
    create_notification(
        db=db,
        user_id=item.reporter_id,
        title="New Ownership Recovery Request",
        message=(
            f"A verified campus member submitted recovery request {claim.claim_reference} "
            f"for '{item.item_name}'. Please accept chat or forward to an administrator."
        ),
        notification_type="new_claim",
        reference_id=claim.id,
    )
    create_notification(
        db=db,
        user_id=current_user.id,
        title="Recovery Request Submitted",
        message=(
            f"Your request {claim.claim_reference} for '{item.item_name}' has been submitted "
            "and is awaiting reporter consent."
        ),
        notification_type="claim_submitted",
        reference_id=claim.id,
    )

    db.commit()
    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item), joinedload(Claim.conversation), joinedload(Claim.evidence))
        .filter(Claim.id == claim.id)
        .first()
    )
    return serialize_claim(claim, current_user)


@router.get("/my", response_model=list[ClaimOut])
def get_my_claims(
    scope: str = Query(default="all", pattern="^(all|submitted|received)$"),
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    escalate_timed_out_claims(db)

    query = db.query(Claim).options(
        joinedload(Claim.item), joinedload(Claim.conversation), joinedload(Claim.evidence)
    )
    if scope == "submitted":
        query = query.filter(Claim.claimant_id == current_user.id)
    elif scope == "received":
        query = query.filter(Claim.reporter_id == current_user.id)
    else:
        query = query.filter(
            (Claim.claimant_id == current_user.id) | (Claim.reporter_id == current_user.id)
        )

    rows = query.order_by(Claim.created_at.desc()).all()
    return [serialize_claim(c, current_user) for c in rows]


@router.get("/{claim_id}", response_model=ClaimOut)
def get_claim_detail(
    claim_id: uuid.UUID,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    escalate_timed_out_claims(db)

    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item), joinedload(Claim.conversation), joinedload(Claim.evidence))
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    is_participant = current_user.id in (claim.claimant_id, claim.reporter_id)
    is_admin = current_user.role in ("admin", "super_admin")
    if not is_participant and not is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this claim.")

    return serialize_claim(claim, current_user)


@router.get("/{claim_id}/evidence/{evidence_id}/download")
def download_claim_evidence(
    claim_id: uuid.UUID,
    evidence_id: uuid.UUID,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
    request_ip: str = Depends(get_client_ip),
):
    evidence = (
        db.query(ClaimEvidence)
        .filter(ClaimEvidence.id == evidence_id, ClaimEvidence.claim_id == claim_id)
        .first()
    )
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence file not found.")

    is_uploader = evidence.uploaded_by == current_user.id
    is_admin = current_user.role in ("admin", "super_admin")
    if not is_uploader and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the uploading claimant or an authorized administrator may access private evidence.",
        )

    if is_admin and not is_uploader:
        record_audit_log(
            db=db,
            admin_id=current_user.id,
            action="VIEW_PRIVATE_EVIDENCE",
            resource_type="claim_evidence",
            resource_id=str(evidence.id),
            details={"claim_id": str(claim_id), "file_name": evidence.file_name},
            ip_address=request_ip,
        )
        db.commit()

    content = storage.read_private_bytes(evidence.storage_bucket, evidence.storage_path)
    return Response(
        content=content,
        media_type=evidence.mime_type,
        headers={"Content-Disposition": f'inline; filename="{evidence.file_name}"'},
    )


@router.post("/{claim_id}/decision", response_model=ClaimOut)
def decide_claim_consent(
    claim_id: uuid.UUID,
    payload: ClaimDecisionRequest,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item), joinedload(Claim.conversation), joinedload(Claim.evidence))
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    if claim.reporter_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the item reporter may accept or decline a communication request.",
        )

    if claim.status != "awaiting_reporter":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot record consent decision when claim status is '{claim.status}'.",
        )

    conv = claim.conversation
    now = datetime.now(timezone.utc)

    if payload.decision == "accept":
        claim.status = "chat_active"
        if conv:
            conv.status = "active"
            conv.reporter_consent = "accepted"
            db.add(
                Message(
                    conversation_id=conv.id,
                    sender_id=current_user.id,
                    sender_role="system",
                    content=(
                        f"Reporter accepted the communication request for claim {claim.claim_reference}. "
                        "Please coordinate safely on campus without sharing phone numbers or emails."
                    ),
                    is_system_message=True,
                )
            )
        create_notification(
            db=db,
            user_id=claim.claimant_id,
            title="Recovery Chat Accepted",
            message=(
                f"The reporter accepted your communication request for claim {claim.claim_reference}. "
                "You may now message privately in CampusFind."
            ),
            notification_type="reporter_accepted",
            reference_id=conv.id if conv else claim.id,
        )
    else:
        claim.status = "admin_assistance_required"
        claim.escalated_at = now
        claim.escalation_reason = (
            sanitize_text(payload.note) or "Reporter declined direct chat and forwarded to administrator."
        )
        if conv:
            conv.status = "declined"
            conv.reporter_consent = "declined"
            db.add(
                Message(
                    conversation_id=conv.id,
                    sender_id=current_user.id,
                    sender_role="system",
                    content=(
                        "Reporter declined direct chat and forwarded this recovery request "
                        "to a college administrator."
                    ),
                    is_system_message=True,
                )
            )
        create_notification(
            db=db,
            user_id=claim.claimant_id,
            title="Forwarded to College Administrator",
            message=(
                f"Claim {claim.claim_reference} has been forwarded to an administrator for assisted verification."
            ),
            notification_type="reporter_declined",
            reference_id=claim.id,
        )
        notify_admins(
            db=db,
            title="Declined Chat Escalated to Admin",
            message=f"Claim {claim.claim_reference} requires administrative assistance.",
            notification_type="admin_escalation",
            reference_id=claim.id,
        )

    db.commit()
    db.refresh(claim)
    return serialize_claim(claim, current_user)


@router.post("/{claim_id}/escalate", response_model=ClaimOut)
def escalate_claim_to_admin(
    claim_id: uuid.UUID,
    payload: ClaimEscalateRequest,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item), joinedload(Claim.conversation), joinedload(Claim.evidence))
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    if current_user.id not in (claim.claimant_id, claim.reporter_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only participants may request administrative assistance.",
        )

    if claim.status in ("approved", "rejected", "returned", "cancelled"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Completed or closed claims cannot be escalated.",
        )

    now = datetime.now(timezone.utc)
    claim.status = "admin_assistance_required"
    claim.escalated_at = now
    claim.escalation_reason = sanitize_text(payload.reason)

    conv = claim.conversation
    if conv:
        conv.status = "escalated_to_admin"
        db.add(
            Message(
                conversation_id=conv.id,
                sender_id=current_user.id,
                sender_role="system",
                content=f"Admin assistance requested: {claim.escalation_reason}",
                is_system_message=True,
            )
        )

    other_user_id = claim.reporter_id if current_user.id == claim.claimant_id else claim.claimant_id
    create_notification(
        db=db,
        user_id=other_user_id,
        title="Admin Assistance Requested",
        message=f"Claim {claim.claim_reference} has been escalated to a CampusFind administrator.",
        notification_type="admin_escalation",
        reference_id=claim.id,
    )
    notify_admins(
        db=db,
        title="Recovery Admin Assistance Requested",
        message=f"Claim {claim.claim_reference} requested admin intervention.",
        notification_type="admin_escalation",
        reference_id=claim.id,
    )

    db.commit()
    db.refresh(claim)
    return serialize_claim(claim, current_user)


@router.post("/{claim_id}/cancel", response_model=ClaimOut)
def cancel_claim(
    claim_id: uuid.UUID,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item), joinedload(Claim.conversation), joinedload(Claim.evidence))
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    if claim.claimant_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the claimant may cancel their recovery request.",
        )

    if claim.status not in ("pending", "awaiting_reporter", "chat_active"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This claim can no longer be cancelled.",
        )

    claim.status = "cancelled"
    if claim.conversation and claim.conversation.status != "closed":
        claim.conversation.status = "closed"
        claim.conversation.closed_at = datetime.now(timezone.utc)
        claim.conversation.closed_by = current_user.id

    db.commit()
    db.refresh(claim)
    return serialize_claim(claim, current_user)


@router.post("/{claim_id}/generate-otp", status_code=status.HTTP_201_CREATED)
def generate_handover_otp(
    claim_id: uuid.UUID,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item), joinedload(Claim.item_return))
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim or not claim.item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    requester_id = claim.claimant_id if claim.item.item_type == "found" else claim.reporter_id
    if current_user.id != requester_id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the person receiving the item can generate the handover OTP.",
        )

    if claim.status in ("rejected", "cancelled", "returned"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP cannot be generated for this claim.",
        )

    otp = generate_collection_code()
    ret = claim.item_return
    if ret:
        if ret.verification_status == "verified":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This handover has already been verified.",
            )
        ret.verification_code_hash = hash_code(otp)
        ret.verification_status = "scheduled"
    else:
        ret = ItemReturn(
            item_id=claim.item_id,
            claim_id=claim.id,
            claimant_id=claim.claimant_id,
            reporter_id=claim.reporter_id,
            verified_by=current_user.id,
            collection_location="Admin Office (Centralized)",
            proof_image_path="",
            verification_code_hash=hash_code(otp),
            verification_status="scheduled",
        )
        db.add(ret)

    db.commit()
    return {
        "message": "Handover OTP generated. Share this OTP with the giver only when you receive the item.",
        "collection_code": otp,
    }


@router.post("/{claim_id}/handover", status_code=status.HTTP_201_CREATED)
async def report_handover(
    claim_id: uuid.UUID,
    collection_location: str = Form(default="Admin Office (Centralized)", min_length=2, max_length=255),
    otp: str = Form(..., min_length=4, max_length=20),
    proof: UploadFile = File(...),
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item), joinedload(Claim.item_return))
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim or not claim.item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    giver_id = claim.reporter_id if claim.item.item_type == "found" else claim.claimant_id
    requester_id = claim.claimant_id if claim.item.item_type == "found" else claim.reporter_id
    if current_user.id != giver_id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the person returning the item can report handover.",
        )

    if claim.status in ("rejected", "cancelled", "returned"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Handover cannot be reported for this claim.",
        )

    ret = claim.item_return
    if not ret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ask the receiver to generate a Handover OTP first.",
        )
    if ret.verification_status == "verified":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This handover has already been verified.",
        )
    if not verify_code(otp, ret.verification_code_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP. Please ask the receiver for the correct Handover OTP.",
        )

    validated = await validate_upload_file(proof, max_bytes=settings.max_upload_bytes, allow_pdf=False)
    _bucket, obj_path = storage.upload_private_file(f"returns/{claim.id}", validated)

    clean_location = sanitize_text(collection_location) or "Admin Office (Centralized)"
    now = datetime.now(timezone.utc)
    ret.collection_location = clean_location
    ret.proof_image_path = obj_path
    ret.verification_status = "verified"
    ret.verified_by = current_user.id
    ret.returned_at = now
    claim.status = "returned"
    claim.item.status = "returned"

    create_notification(
        db=db,
        user_id=requester_id,
        title="Item Return Completed",
        message=f"Handover of '{claim.item.item_name}' at {clean_location} was verified and completed.",
        notification_type="item_returned",
        reference_id=claim.id,
    )
    notify_admins(
        db=db,
        title="Item Return Verified via OTP",
        message=f"Claim {claim.claim_reference} return verified at {clean_location} with proof image.",
        notification_type="item_returned",
        reference_id=claim.id,
    )
    db.commit()
    return {
        "message": "Handover verified and marked as returned!",
        "collection_location": clean_location,
    }


@router.post("/{claim_id}/verify-handover")
def verify_handover_otp(
    claim_id: uuid.UUID,
    payload: HandoverVerifyRequest,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = (
        db.query(Claim)
        .options(joinedload(Claim.item), joinedload(Claim.item_return))
        .filter(Claim.id == claim_id)
        .first()
    )
    if not claim or not claim.item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    giver_id = claim.reporter_id if claim.item.item_type == "found" else claim.claimant_id
    requester_id = claim.claimant_id if claim.item.item_type == "found" else claim.reporter_id
    if current_user.id != requester_id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester can verify receipt with the OTP.",
        )

    ret = claim.item_return
    if not ret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No handover has been reported for this claim yet.",
        )
    if ret.verification_status == "verified":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Handover has already been verified.",
        )
    if not verify_code(payload.otp, ret.verification_code_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP. Please check with the giver and try again.",
        )

    now = datetime.now(timezone.utc)
    ret.verification_status = "verified"
    ret.returned_at = now
    claim.status = "returned"
    claim.item.status = "returned"

    create_notification(
        db=db,
        user_id=giver_id,
        title="Item Return Verified",
        message=f"The requester verified receipt of '{claim.item.item_name}' via OTP.",
        notification_type="item_returned",
        reference_id=claim.id,
    )
    notify_admins(
        db=db,
        title="Item Return Verified via OTP",
        message=f"Claim {claim.claim_reference} return verified at {ret.collection_location}.",
        notification_type="item_returned",
        reference_id=claim.id,
    )
    db.commit()
    return {"message": "Receipt verified! Item marked as returned."}
