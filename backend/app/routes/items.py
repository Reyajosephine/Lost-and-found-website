import math
import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import get_db
from app.dependencies.auth import get_current_user
from app.middleware.rate_limit import enforce_rate_limit
from app.models import (
    Category,
    Claim,
    Conversation,
    Item,
    ItemImage,
    ItemPrivateDetail,
    Notification,
    Profile,
)
from app.schemas.item import (
    CategoryOut,
    ItemImageOut,
    ItemUpdateRequest,
    OwnerItemOut,
    OwnerPrivateDetailsOut,
    PaginatedItemsOut,
    PublicItemOut,
)
from app.services.notification_service import notify_admins
from app.services.seed_service import get_setting_value
from app.services.storage_service import StorageService, get_storage_service
from app.utils.file_validation import validate_upload_file
from app.utils.security import sanitize_text

router = APIRouter(prefix="/api", tags=["Items & Dashboard"])
settings = get_settings()

PUBLIC_VISIBLE_STATUSES = ("active", "claimed", "returned")


def serialize_public_item(
    item: Item,
    current_user: Profile,
    storage: StorageService,
    active_claim_item_ids: Optional[set] = None,
) -> PublicItemOut:
    images_out = [
        ItemImageOut(
            id=img.id,
            url=storage.get_public_image_url(img.storage_bucket, img.storage_path),
            is_primary=img.is_primary,
        )
        for img in item.images
    ]
    return PublicItemOut(
        id=item.id,
        item_name=item.item_name,
        item_type=item.item_type,
        category_id=item.category_id,
        category_name=item.category.name if item.category else "Other",
        brand=item.brand,
        description=item.description,
        public_location=item.public_location,
        department=item.department,
        lost_or_found_date=item.lost_or_found_date,
        approximate_time=item.approximate_time,
        status=item.status,
        images=images_out,
        is_owner=(item.reporter_id == current_user.id),
        has_active_claim_by_user=(
            item.id in active_claim_item_ids if active_claim_item_ids else False
        ),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(
    _: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(Category).order_by(Category.name.asc()).all()


@router.get("/media/public/{object_path:path}")
def serve_local_public_image(
    object_path: str,
    storage: StorageService = Depends(get_storage_service),
):
    """Serves local non-production public item images when Supabase Storage is not configured."""
    data = storage.read_public_local_bytes(object_path)
    media_type = "image/jpeg"
    if object_path.endswith(".png"):
        media_type = "image/png"
    elif object_path.endswith(".webp"):
        media_type = "image/webp"
    return Response(content=data, media_type=media_type)


@router.get("/user/dashboard")
def get_user_dashboard(
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    my_lost = (
        db.query(Item)
        .filter(Item.reporter_id == current_user.id, Item.item_type == "lost")
        .count()
    )
    my_found = (
        db.query(Item)
        .filter(Item.reporter_id == current_user.id, Item.item_type == "found")
        .count()
    )
    pending_requests = (
        db.query(Claim)
        .filter(
            (Claim.claimant_id == current_user.id) | (Claim.reporter_id == current_user.id),
            Claim.status.in_(
                ["pending", "awaiting_reporter", "chat_active", "admin_assistance_required", "under_verification"]
            ),
        )
        .count()
    )
    recovered_items = (
        db.query(Claim)
        .filter(
            (Claim.claimant_id == current_user.id) | (Claim.reporter_id == current_user.id),
            Claim.status == "returned",
        )
        .count()
    )

    recent_found_rows = (
        db.query(Item)
        .options(joinedload(Item.category), joinedload(Item.images))
        .filter(Item.item_type == "found", Item.status.in_(PUBLIC_VISIBLE_STATUSES))
        .order_by(Item.created_at.desc())
        .limit(4)
        .all()
    )
    recent_lost_rows = (
        db.query(Item)
        .options(joinedload(Item.category), joinedload(Item.images))
        .filter(Item.item_type == "lost", Item.status.in_(PUBLIC_VISIBLE_STATUSES))
        .order_by(Item.created_at.desc())
        .limit(4)
        .all()
    )
    my_reports_rows = (
        db.query(Item)
        .options(joinedload(Item.category), joinedload(Item.images))
        .filter(Item.reporter_id == current_user.id)
        .order_by(Item.created_at.desc())
        .limit(5)
        .all()
    )
    unread_notifications = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .count()
    )
    active_conversations = (
        db.query(Conversation)
        .filter(
            (Conversation.reporter_id == current_user.id)
            | (Conversation.claimant_id == current_user.id),
            Conversation.status == "active",
        )
        .count()
    )

    return {
        "stats": {
            "my_lost_reports": my_lost,
            "my_found_reports": my_found,
            "pending_recovery_requests": pending_requests,
            "successfully_recovered_items": recovered_items,
            "unread_notifications": unread_notifications,
            "active_conversations": active_conversations,
        },
        "recent_found": [serialize_public_item(i, current_user, storage) for i in recent_found_rows],
        "recent_lost": [serialize_public_item(i, current_user, storage) for i in recent_lost_rows],
        "my_recent_reports": [serialize_public_item(i, current_user, storage) for i in my_reports_rows],
    }


@router.get("/items", response_model=PaginatedItemsOut)
def browse_items(
    item_type: Optional[str] = Query(default=None, pattern="^(lost|found)$"),
    category_id: Optional[uuid.UUID] = Query(default=None),
    location: Optional[str] = Query(default=None, max_length=120),
    department: Optional[str] = Query(default=None, max_length=120),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    item_status: Optional[str] = Query(default=None, alias="status"),
    q: Optional[str] = Query(default=None, max_length=120),
    sort: str = Query(default="newest", pattern="^(newest|oldest)$"),
    mine_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=12, ge=1, le=50),
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    query = db.query(Item).options(joinedload(Item.category), joinedload(Item.images))

    if mine_only:
        query = query.filter(Item.reporter_id == current_user.id)
        if item_status:
            query = query.filter(Item.status == item_status)
    else:
        if item_status and item_status in PUBLIC_VISIBLE_STATUSES:
            query = query.filter(Item.status == item_status)
        else:
            query = query.filter(Item.status.in_(PUBLIC_VISIBLE_STATUSES))

    if item_type:
        query = query.filter(Item.item_type == item_type)
    if category_id:
        query = query.filter(Item.category_id == category_id)
    if location:
        query = query.filter(Item.public_location.ilike(f"%{location.strip()}%"))
    if department:
        query = query.filter(Item.department.ilike(f"%{department.strip()}%"))
    if date_from:
        query = query.filter(Item.lost_or_found_date >= date_from)
    if date_to:
        query = query.filter(Item.lost_or_found_date <= date_to)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(Item.item_name.ilike(term), Item.description.ilike(term), Item.brand.ilike(term))
        )

    total = query.count()
    order_col = desc(Item.created_at) if sort == "newest" else asc(Item.created_at)
    rows = query.order_by(order_col).offset((page - 1) * page_size).limit(page_size).all()

    active_claim_item_ids = {
        c.item_id
        for c in db.query(Claim.item_id)
        .filter(
            Claim.claimant_id == current_user.id,
            Claim.status.in_(
                ["pending", "awaiting_reporter", "chat_active", "admin_assistance_required", "under_verification", "approved"]
            ),
        )
        .all()
    }

    total_pages = max(1, math.ceil(total / page_size))
    return PaginatedItemsOut(
        items=[serialize_public_item(i, current_user, storage, active_claim_item_ids) for i in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/items/{item_id}")
def get_item_detail(
    item_id: uuid.UUID,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    item = (
        db.query(Item)
        .options(joinedload(Item.category), joinedload(Item.images), joinedload(Item.private_details))
        .filter(Item.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")

    is_owner = item.reporter_id == current_user.id
    is_admin = current_user.role in ("admin", "super_admin")
    if item.status not in PUBLIC_VISIBLE_STATUSES and not is_owner and not is_admin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not available.")

    active_claim = (
        db.query(Claim)
        .filter(
            Claim.item_id == item.id,
            Claim.claimant_id == current_user.id,
            Claim.status.in_(
                ["pending", "awaiting_reporter", "chat_active", "admin_assistance_required", "under_verification", "approved"]
            ),
        )
        .first()
    )
    active_ids = {item.id} if active_claim else set()

    if is_owner and item.private_details:
        pub = serialize_public_item(item, current_user, storage, active_ids)
        return OwnerItemOut(
            **pub.model_dump(),
            private_details=OwnerPrivateDetailsOut(
                phone_number=item.private_details.phone_number,
                exact_location=item.private_details.exact_location,
                private_identifying_details=item.private_details.private_identifying_details,
                current_storage_location=item.private_details.current_storage_location,
                additional_remarks=item.private_details.additional_remarks,
            ),
        )

    return serialize_public_item(item, current_user, storage, active_ids)


async def _create_item_report(
    item_type: str,
    item_name: str,
    category_id: uuid.UUID,
    description: str,
    public_location: str,
    lost_or_found_date: date,
    approximate_time: str,
    brand: str,
    department: str,
    phone_number: str,
    exact_location: str,
    private_identifying_details: str,
    current_storage_location: str,
    additional_remarks: str,
    photo: Optional[UploadFile],
    current_user: Profile,
    db: Session,
    storage: StorageService,
):
    category = db.query(Category).filter(Category.id == category_id).first()
    if not category:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid item category.")

    if item_type == "found" and photo is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A photograph is required when reporting a found item.",
        )

    require_approval = (
        get_setting_value(
            db,
            "require_admin_approval_for_items",
            "true" if settings.REQUIRE_ADMIN_APPROVAL_FOR_ITEMS else "false",
        ).lower()
        == "true"
    )
    initial_status = "pending_review" if require_approval else "active"

    validated_img = None
    if photo is not None and photo.filename:
        validated_img = await validate_upload_file(
            photo, max_bytes=settings.max_upload_bytes, allow_pdf=False
        )
    elif item_type == "found":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid photograph is required when reporting a found item.",
        )

    item = Item(
        reporter_id=current_user.id,
        item_name=sanitize_text(item_name),
        item_type=item_type,
        category_id=category.id,
        brand=sanitize_text(brand),
        description=sanitize_text(description),
        public_location=sanitize_text(public_location),
        department=sanitize_text(department or current_user.department),
        lost_or_found_date=lost_or_found_date,
        approximate_time=sanitize_text(approximate_time),
        status=initial_status,
    )
    db.add(item)
    db.flush()

    private_details = ItemPrivateDetail(
        item_id=item.id,
        reporter_id=current_user.id,
        phone_number=sanitize_text(phone_number),
        exact_location=sanitize_text(exact_location),
        private_identifying_details=sanitize_text(private_identifying_details),
        current_storage_location=sanitize_text(current_storage_location),
        additional_remarks=sanitize_text(additional_remarks),
    )
    db.add(private_details)

    if validated_img:
        bucket, path = storage.upload_public_image(f"items/{item.id}", validated_img)
        db.add(
            ItemImage(
                item_id=item.id,
                storage_bucket=bucket,
                storage_path=path,
                is_primary=True,
                uploaded_by=current_user.id,
            )
        )

    if require_approval:
        notify_admins(
            db=db,
            title=f"New {item_type.title()} Item Pending Review",
            message=f"Report '{item.item_name}' requires moderation approval.",
            notification_type="report_pending_review",
            reference_id=item.id,
        )

    db.commit()
    db.refresh(item)
    item = (
        db.query(Item)
        .options(joinedload(Item.category), joinedload(Item.images))
        .filter(Item.id == item.id)
        .first()
    )
    return serialize_public_item(item, current_user, storage)


@router.post(
    "/items/lost",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit("upload_item", settings.RATE_LIMIT_UPLOAD_PER_MINUTE))],
)
async def report_lost_item(
    item_name: str = Form(..., min_length=2, max_length=200),
    category_id: uuid.UUID = Form(...),
    description: str = Form(..., min_length=10, max_length=3000),
    last_seen_location: str = Form(..., min_length=2, max_length=200),
    lost_date: date = Form(...),
    approximate_time: str = Form(..., min_length=1, max_length=50),
    brand: str = Form(default="", max_length=120),
    department: str = Form(default="", max_length=120),
    identifying_features: str = Form(default="", max_length=2000),
    additional_information: str = Form(default="", max_length=2000),
    phone_number: str = Form(default="", max_length=30),
    exact_location: str = Form(default="", max_length=255),
    photo: Optional[UploadFile] = File(default=None),
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    return await _create_item_report(
        item_type="lost",
        item_name=item_name,
        category_id=category_id,
        description=description,
        public_location=last_seen_location,
        lost_or_found_date=lost_date,
        approximate_time=approximate_time,
        brand=brand,
        department=department,
        phone_number=phone_number,
        exact_location=exact_location,
        private_identifying_details=identifying_features,
        current_storage_location="",
        additional_remarks=additional_information,
        photo=photo,
        current_user=current_user,
        db=db,
        storage=storage,
    )


@router.post(
    "/items/found",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit("upload_item", settings.RATE_LIMIT_UPLOAD_PER_MINUTE))],
)
async def report_found_item(
    item_name: str = Form(..., min_length=2, max_length=200),
    category_id: uuid.UUID = Form(...),
    description: str = Form(..., min_length=10, max_length=3000),
    found_location: str = Form(..., min_length=2, max_length=200),
    found_date: date = Form(...),
    found_time: str = Form(..., min_length=1, max_length=50),
    current_item_location: str = Form(..., min_length=2, max_length=255),
    brand: str = Form(default="", max_length=120),
    department: str = Form(default="", max_length=120),
    private_identifying_details: str = Form(default="", max_length=2000),
    additional_remarks: str = Form(default="", max_length=2000),
    phone_number: str = Form(default="", max_length=30),
    exact_location: str = Form(default="", max_length=255),
    photo: UploadFile = File(...),
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    return await _create_item_report(
        item_type="found",
        item_name=item_name,
        category_id=category_id,
        description=description,
        public_location=found_location,
        lost_or_found_date=found_date,
        approximate_time=found_time,
        brand=brand,
        department=department,
        phone_number=phone_number,
        exact_location=exact_location,
        private_identifying_details=private_identifying_details,
        current_storage_location=current_item_location,
        additional_remarks=additional_remarks,
        photo=photo,
        current_user=current_user,
        db=db,
        storage=storage,
    )


@router.patch("/items/{item_id}")
def update_own_item(
    item_id: uuid.UUID,
    payload: ItemUpdateRequest,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    item = (
        db.query(Item)
        .options(joinedload(Item.category), joinedload(Item.images), joinedload(Item.private_details))
        .filter(Item.id == item_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    if item.reporter_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You may only edit your own reports.")
    if item.status not in ("pending_review", "active"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only pending or active reports may be edited.",
        )

    for field in ("item_name", "brand", "description", "public_location", "department", "approximate_time"):
        val = getattr(payload, field)
        if val is not None:
            setattr(item, field, sanitize_text(val))
    if payload.category_id is not None:
        cat = db.query(Category).filter(Category.id == payload.category_id).first()
        if not cat:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid category.")
        item.category_id = payload.category_id
    if payload.lost_or_found_date is not None:
        item.lost_or_found_date = payload.lost_or_found_date

    if item.private_details:
        for pfield in (
            "phone_number",
            "exact_location",
            "private_identifying_details",
            "current_storage_location",
            "additional_remarks",
        ):
            val = getattr(payload, pfield)
            if val is not None:
                setattr(item.private_details, pfield, sanitize_text(val))

    db.commit()
    db.refresh(item)
    return serialize_public_item(item, current_user, storage)


@router.delete("/items/{item_id}")
def delete_own_item(
    item_id: uuid.UUID,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    if item.reporter_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You may only delete your own reports.")
    if item.status not in ("pending_review", "active"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reports with active claims or returns cannot be deleted.",
        )
    db.delete(item)
    db.commit()
    return {"message": "Item report deleted successfully."}
