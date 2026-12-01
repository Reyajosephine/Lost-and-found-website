import uuid
from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class ClaimEvidenceOut(BaseModel):
    id: uuid.UUID
    file_name: str
    mime_type: str
    file_size_bytes: int
    download_url: str
    created_at: datetime


class ClaimDecisionRequest(BaseModel):
    decision: Literal["accept", "decline"]
    note: str = Field(default="", max_length=500)


class ClaimEscalateRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


class ClaimOut(BaseModel):
    """Participant-safe claim schema (never exposes reporter/claimant personal contact info)."""
    id: uuid.UUID
    claim_reference: str
    item_id: uuid.UUID
    item_name: str
    item_type: str
    item_public_location: str
    status: str
    ownership_explanation: str
    lost_location: str
    approximate_loss_date: Optional[date] = None
    identifying_features: str
    additional_answers: str
    rejection_reason: str
    response_deadline_at: datetime
    escalated_at: Optional[datetime] = None
    escalation_reason: str
    conversation_id: Optional[uuid.UUID] = None
    conversation_status: Optional[str] = None
    reporter_consent: Optional[str] = None
    is_reporter: bool
    is_claimant: bool
    is_giver: bool = False
    is_requester: bool = False
    handover_status: Optional[str] = None
    handover_location: Optional[str] = None
    evidence: List[ClaimEvidenceOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class HandoverVerifyRequest(BaseModel):
    otp: str = Field(..., min_length=4, max_length=20)


class AdminClaimOut(BaseModel):
    id: uuid.UUID
    claim_reference: str
    item_id: uuid.UUID
    item_name: str
    item_type: str
    item_status: str
    claimant_id: uuid.UUID
    claimant_name: str
    claimant_email: str
    claimant_department: str
    reporter_id: uuid.UUID
    reporter_name: str
    reporter_email: str
    status: str
    ownership_explanation: str
    lost_location: str
    approximate_loss_date: Optional[date] = None
    identifying_features: str
    additional_answers: str
    rejection_reason: str
    allow_resubmit: bool
    response_deadline_at: datetime
    escalated_at: Optional[datetime] = None
    escalation_reason: str
    conversation_id: Optional[uuid.UUID] = None
    conversation_status: Optional[str] = None
    assigned_admin_name: Optional[str] = None
    evidence: List[ClaimEvidenceOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
