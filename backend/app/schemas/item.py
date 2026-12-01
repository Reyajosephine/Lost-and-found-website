import uuid
from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class CategoryOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    icon: str
    description: str

    model_config = {"from_attributes": True}


class ItemImageOut(BaseModel):
    id: uuid.UUID
    url: str
    is_primary: bool


class PublicItemOut(BaseModel):
    """Strictly public-safe item representation. Never includes reporter PII or private details."""
    id: uuid.UUID
    item_name: str
    item_type: str
    category_id: uuid.UUID
    category_name: str
    brand: str
    description: str
    public_location: str
    department: str
    lost_or_found_date: date
    approximate_time: str
    status: str
    images: List[ItemImageOut] = Field(default_factory=list)
    is_owner: bool = False
    has_active_claim_by_user: bool = False
    created_at: datetime
    updated_at: datetime


class OwnerPrivateDetailsOut(BaseModel):
    phone_number: str
    exact_location: str
    private_identifying_details: str
    current_storage_location: str
    additional_remarks: str


class OwnerItemOut(PublicItemOut):
    private_details: Optional[OwnerPrivateDetailsOut] = None


class AdminPrivateDetailsOut(OwnerPrivateDetailsOut):
    internal_admin_notes: str


class AdminItemOut(PublicItemOut):
    reporter_id: uuid.UUID
    reporter_name: str
    reporter_email: str
    reporter_department: str
    duplicate_of_item_id: Optional[uuid.UUID] = None
    private_details: Optional[AdminPrivateDetailsOut] = None


class ItemUpdateRequest(BaseModel):
    item_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    category_id: Optional[uuid.UUID] = None
    brand: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, min_length=10, max_length=3000)
    public_location: Optional[str] = Field(default=None, min_length=2, max_length=200)
    department: Optional[str] = Field(default=None, max_length=120)
    lost_or_found_date: Optional[date] = None
    approximate_time: Optional[str] = Field(default=None, max_length=50)
    phone_number: Optional[str] = Field(default=None, max_length=30)
    exact_location: Optional[str] = Field(default=None, max_length=255)
    private_identifying_details: Optional[str] = Field(default=None, max_length=2000)
    current_storage_location: Optional[str] = Field(default=None, max_length=255)
    additional_remarks: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("item_name", "brand", "public_location", "department", "approximate_time")
    @classmethod
    def clean_short(cls, v: Optional[str]) -> Optional[str]:
        return " ".join(v.strip().split()) if v is not None else None


class PaginatedItemsOut(BaseModel):
    items: List[PublicItemOut]
    total: int
    page: int
    page_size: int
    total_pages: int
