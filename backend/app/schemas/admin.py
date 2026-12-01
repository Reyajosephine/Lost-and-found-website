import uuid
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class NotificationOut(BaseModel):
    id: uuid.UUID
    title: str
    message: str
    notification_type: str
    reference_id: Optional[uuid.UUID] = None
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminReportUpdateRequest(BaseModel):
    action: Literal["approve", "reject", "archive", "mark_duplicate", "edit"]
    item_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    description: Optional[str] = Field(default=None, min_length=5, max_length=3000)
    public_location: Optional[str] = Field(default=None, max_length=200)
    duplicate_of_item_id: Optional[uuid.UUID] = None
    internal_admin_notes: Optional[str] = Field(default=None, max_length=2000)


class AdminClaimApproveRequest(BaseModel):
    notes: str = Field(default="", max_length=1000)


class AdminClaimRejectRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=1000)
    allow_resubmit: bool = False


class AdminClaimAssignRequest(BaseModel):
    assigned_to: uuid.UUID
    notes: str = Field(default="", max_length=1000)


class AdminRequestEvidenceRequest(BaseModel):
    message: str = Field(..., min_length=5, max_length=1000)


class AdminUserStatusRequest(BaseModel):
    account_status: Literal["active", "suspended", "pending_verification"]
    reason: str = Field(default="", max_length=500)


class AdminUserRoleRequest(BaseModel):
    role: Literal["student", "staff", "admin", "super_admin"]


class AdminReturnCreateRequest(BaseModel):
    claim_id: uuid.UUID
    collection_location: str = Field(..., min_length=3, max_length=255)


class AdminReturnVerifyRequest(BaseModel):
    verification_code: str = Field(..., min_length=4, max_length=20)


class AdminMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)


class SystemSettingsUpdateRequest(BaseModel):
    claim_response_timeout_hours: int = Field(..., ge=1, le=168)
    allowed_email_domains: str = Field(..., min_length=3, max_length=500)
    require_admin_approval_for_items: bool


class AuditLogOut(BaseModel):
    id: uuid.UUID
    admin_id: uuid.UUID
    admin_name: str
    admin_email: str
    action: str
    resource_type: str
    resource_id: str
    details_json: dict
    ip_address: str
    created_at: datetime
