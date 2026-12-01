import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ConversationOut(BaseModel):
    id: uuid.UUID
    claim_id: uuid.UUID
    claim_reference: str
    item_id: uuid.UUID
    item_name: str
    item_type: str
    status: str
    reporter_consent: str
    other_party_role: str
    other_party_department: str
    is_reporter: bool
    unread_count: int = 0
    last_message_preview: str = ""
    created_at: datetime
    closed_at: Optional[datetime] = None


class MessageCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    sender_role: str
    is_mine: bool
    content: str
    attachment_url: Optional[str] = None
    is_system_message: bool
    is_flagged: bool
    created_at: datetime
    read_at: Optional[datetime] = None


class ReportConversationRequest(BaseModel):
    message_id: Optional[uuid.UUID] = None
    reason: str = Field(..., min_length=5, max_length=1000)
