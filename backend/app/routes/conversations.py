import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import SessionLocal, get_db
from app.dependencies.auth import ACCESS_COOKIE_NAME, get_current_user
from app.middleware.rate_limit import enforce_rate_limit
from app.models import Claim, Conversation, Message, Profile, UserReport
from app.schemas.chat import (
    ConversationOut,
    MessageCreateRequest,
    MessageOut,
    ReportConversationRequest,
)
from app.services.notification_service import create_notification, notify_admins
from app.services.storage_service import StorageService, get_storage_service
from app.services.supabase_client import supabase_auth_service
from app.utils.file_validation import validate_upload_file
from app.utils.security import contains_restricted_contact_info, sanitize_text

router = APIRouter(tags=["Recovery Messaging"])
settings = get_settings()


class ChatConnectionManager:
    def __init__(self) -> None:
        self._connections: Dict[str, List[WebSocket]] = defaultdict(list)

    async def connect(self, conversation_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[conversation_id].append(websocket)

    def disconnect(self, conversation_id: str, websocket: WebSocket) -> None:
        conns = self._connections.get(conversation_id, [])
        if websocket in conns:
            conns.remove(websocket)

    async def broadcast(self, conversation_id: str, payload: dict) -> None:
        for ws in list(self._connections.get(conversation_id, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(conversation_id, ws)


ws_manager = ChatConnectionManager()


def _verify_conversation_participant(conv: Conversation, user: Profile) -> None:
    if user.id not in (conv.reporter_id, conv.claimant_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not an authorized participant of this conversation.",
        )


def serialize_message(msg: Message, viewer_id: uuid.UUID, conv_id: uuid.UUID) -> MessageOut:
    attachment_url = None
    if msg.attachment_path:
        filename = msg.attachment_path.rsplit("/", 1)[-1]
        attachment_url = f"/api/conversations/{conv_id}/attachments/{filename}"
    return MessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        sender_role=msg.sender_role,
        is_mine=(msg.sender_id == viewer_id and not msg.is_system_message),
        content=msg.content,
        attachment_url=attachment_url,
        is_system_message=msg.is_system_message,
        is_flagged=msg.is_flagged,
        created_at=msg.created_at,
        read_at=msg.read_at,
    )


@router.get("/api/conversations", response_model=list[ConversationOut])
def list_conversations(
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    convs = (
        db.query(Conversation)
        .options(
            joinedload(Conversation.claim).joinedload(Claim.item),
            joinedload(Conversation.reporter),
            joinedload(Conversation.claimant),
            joinedload(Conversation.messages),
        )
        .filter(
            (Conversation.reporter_id == current_user.id)
            | (Conversation.claimant_id == current_user.id)
        )
        .order_by(Conversation.created_at.desc())
        .all()
    )

    result: list[ConversationOut] = []
    for conv in convs:
        is_reporter = conv.reporter_id == current_user.id
        other = conv.claimant if is_reporter else conv.reporter
        unread = sum(
            1
            for m in conv.messages
            if m.sender_id != current_user.id and m.read_at is None and not m.is_system_message
        )
        last_preview = conv.messages[-1].content[:80] if conv.messages else ""
        result.append(
            ConversationOut(
                id=conv.id,
                claim_id=conv.claim_id,
                claim_reference=conv.claim.claim_reference if conv.claim else "",
                item_id=conv.claim.item_id if conv.claim else conv.id,
                item_name=conv.claim.item.item_name if conv.claim and conv.claim.item else "Item",
                item_type=conv.claim.item.item_type if conv.claim and conv.claim.item else "found",
                status=conv.status,
                reporter_consent=conv.reporter_consent,
                other_party_role="Claimant" if is_reporter else "Reporter",
                other_party_department=other.department if other else "Campus Member",
                is_reporter=is_reporter,
                unread_count=unread,
                last_message_preview=last_preview,
                created_at=conv.created_at,
                closed_at=conv.closed_at,
            )
        )
    return result


@router.get("/api/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def get_conversation_messages(
    conversation_id: uuid.UUID,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = (
        db.query(Conversation)
        .options(joinedload(Conversation.messages))
        .filter(Conversation.id == conversation_id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    _verify_conversation_participant(conv, current_user)

    now = datetime.now(timezone.utc)
    updated = False
    for msg in conv.messages:
        if msg.sender_id != current_user.id and msg.read_at is None:
            msg.read_at = now
            updated = True
    if updated:
        db.commit()

    return [serialize_message(m, current_user.id, conv.id) for m in conv.messages]


@router.post(
    "/api/conversations/{conversation_id}/messages",
    status_code=status.HTTP_201_CREATED,
    response_model=MessageOut,
    dependencies=[Depends(enforce_rate_limit("chat_message", settings.RATE_LIMIT_MESSAGE_PER_MINUTE))],
)
async def send_message(
    conversation_id: uuid.UUID,
    payload: MessageCreateRequest,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = (
        db.query(Conversation)
        .options(joinedload(Conversation.claim))
        .filter(Conversation.id == conversation_id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    _verify_conversation_participant(conv, current_user)

    if conv.status == "awaiting_reporter":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reporter consent is required before sending messages.",
        )
    if conv.status == "declined":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Direct chat was declined by the reporter. This case is handled by an administrator.",
        )
    if conv.status == "closed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This conversation is closed.",
        )

    clean_content = sanitize_text(payload.content)
    if not clean_content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message cannot be empty.")

    pii_violation = contains_restricted_contact_info(clean_content)
    if pii_violation:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pii_violation)

    sender_role = "reporter" if current_user.id == conv.reporter_id else "claimant"
    msg = Message(
        conversation_id=conv.id,
        sender_id=current_user.id,
        sender_role=sender_role,
        content=clean_content,
    )
    db.add(msg)

    recipient_id = conv.claimant_id if current_user.id == conv.reporter_id else conv.reporter_id
    create_notification(
        db=db,
        user_id=recipient_id,
        title="New Recovery Message",
        message=f"You have a new message on claim {conv.claim.claim_reference if conv.claim else ''}.",
        notification_type="new_message",
        reference_id=conv.id,
    )

    db.commit()
    db.refresh(msg)

    out = serialize_message(msg, current_user.id, conv.id)
    await ws_manager.broadcast(
        str(conv.id),
        {
            "event": "new_message",
            "message_id": str(msg.id),
            "conversation_id": str(conv.id),
            "sender_id": str(current_user.id),
            "sender_role": sender_role,
            "content": msg.content,
            "attachment_url": out.attachment_url,
            "is_system_message": False,
            "created_at": msg.created_at.isoformat(),
        },
    )
    return out


@router.post(
    "/api/conversations/{conversation_id}/attachments",
    status_code=status.HTTP_201_CREATED,
    response_model=MessageOut,
    dependencies=[Depends(enforce_rate_limit("chat_attachment", settings.RATE_LIMIT_UPLOAD_PER_MINUTE))],
)
async def upload_chat_attachment(
    conversation_id: uuid.UUID,
    file: UploadFile = File(...),
    caption: str = "",
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    conv = (
        db.query(Conversation)
        .options(joinedload(Conversation.claim))
        .filter(Conversation.id == conversation_id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    _verify_conversation_participant(conv, current_user)

    if conv.status not in ("active", "escalated_to_admin") or (
        conv.status == "escalated_to_admin" and conv.reporter_consent != "accepted"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Attachments are only allowed in consented active conversations.",
        )

    validated = await validate_upload_file(file, max_bytes=settings.max_upload_bytes, allow_pdf=False)
    _bucket, obj_path = storage.upload_private_file(f"chat/{conv.id}", validated)

    clean_caption = sanitize_text(caption) or "Shared an image attachment"
    pii_violation = contains_restricted_contact_info(clean_caption)
    if pii_violation:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pii_violation)

    sender_role = "reporter" if current_user.id == conv.reporter_id else "claimant"
    msg = Message(
        conversation_id=conv.id,
        sender_id=current_user.id,
        sender_role=sender_role,
        content=clean_caption,
        attachment_path=obj_path,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)

    out = serialize_message(msg, current_user.id, conv.id)
    await ws_manager.broadcast(
        str(conv.id),
        {
            "event": "new_message",
            "message_id": str(msg.id),
            "conversation_id": str(conv.id),
            "sender_id": str(current_user.id),
            "sender_role": sender_role,
            "content": msg.content,
            "attachment_url": out.attachment_url,
            "is_system_message": False,
            "created_at": msg.created_at.isoformat(),
        },
    )
    return out


@router.get("/api/conversations/{conversation_id}/attachments/{filename}")
def get_chat_attachment(
    conversation_id: uuid.UUID,
    filename: str,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    is_participant = current_user.id in (conv.reporter_id, conv.claimant_id)
    is_admin = current_user.role in ("admin", "super_admin")
    if not is_participant and not is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    safe_name = filename.split("/")[-1].split("\\")[-1]
    obj_path = f"chat/{conv.id}/{safe_name}"
    msg = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id, Message.attachment_path == obj_path)
        .first()
    )
    if not msg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")

    data = storage.read_private_bytes(settings.SUPABASE_PRIVATE_BUCKET, obj_path)
    media_type = "image/jpeg"
    if safe_name.endswith(".png"):
        media_type = "image/png"
    elif safe_name.endswith(".webp"):
        media_type = "image/webp"
    return Response(content=data, media_type=media_type)


@router.post("/api/conversations/{conversation_id}/close")
def close_conversation(
    conversation_id: uuid.UUID,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    if current_user.id not in (conv.reporter_id, conv.claimant_id) and current_user.role not in (
        "admin",
        "super_admin",
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    if conv.status == "closed":
        return {"message": "Conversation already closed."}

    conv.status = "closed"
    conv.closed_at = datetime.now(timezone.utc)
    conv.closed_by = current_user.id
    db.add(
        Message(
            conversation_id=conv.id,
            sender_id=current_user.id,
            sender_role="system",
            content="This conversation has been closed.",
            is_system_message=True,
        )
    )
    db.commit()
    return {"message": "Conversation closed successfully."}


@router.post("/api/conversations/{conversation_id}/report", status_code=status.HTTP_201_CREATED)
def report_conversation_abuse(
    conversation_id: uuid.UUID,
    payload: ReportConversationRequest,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    _verify_conversation_participant(conv, current_user)

    other_user_id = conv.claimant_id if current_user.id == conv.reporter_id else conv.reporter_id

    if payload.message_id:
        msg = (
            db.query(Message)
            .filter(Message.id == payload.message_id, Message.conversation_id == conv.id)
            .first()
        )
        if msg:
            msg.is_flagged = True

    report = UserReport(
        reporter_user_id=current_user.id,
        reported_user_id=other_user_id,
        conversation_id=conv.id,
        message_id=payload.message_id,
        reason=sanitize_text(payload.reason),
    )
    db.add(report)
    notify_admins(
        db=db,
        title="Conversation Moderation Report",
        message="A participant reported an inappropriate message in a recovery conversation.",
        notification_type="moderation_report",
        reference_id=conv.id,
    )
    db.commit()
    return {"message": "Report submitted to college administrators for review."}


@router.websocket("/ws/conversations/{conversation_id}")
async def conversation_websocket(websocket: WebSocket, conversation_id: uuid.UUID):
    token = websocket.cookies.get(ACCESS_COOKIE_NAME) or websocket.query_params.get("token")
    if not token:
        await websocket.close(code=4401)
        return

    db = SessionLocal()
    try:
        verified = supabase_auth_service.verify_access_token(token)
        uid = uuid.UUID(verified.user_id)
        user = db.query(Profile).filter(Profile.id == uid, Profile.account_status == "active").first()
        conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
        if not user or not conv or user.id not in (conv.reporter_id, conv.claimant_id):
            await websocket.close(code=4403)
            return
    except Exception:
        await websocket.close(code=4401)
        return
    finally:
        db.close()

    conv_key = str(conversation_id)
    await ws_manager.connect(conv_key, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(conv_key, websocket)
