import io
import uuid
from dataclasses import dataclass
from typing import Set

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps

ALLOWED_IMAGE_MIMES: Set[str] = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_EVIDENCE_MIMES: Set[str] = {"image/jpeg", "image/png", "image/webp", "application/pdf"}


@dataclass
class ValidatedUpload:
    content: bytes
    mime_type: str
    extension: str
    safe_filename: str
    size_bytes: int


def _detect_magic_mime(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    return "application/octet-stream"


def _strip_exif_and_reencode(data: bytes, mime_type: str) -> bytes:
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            out = io.BytesIO()
            if mime_type == "image/jpeg":
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                img.save(out, format="JPEG", quality=88, optimize=True)
            elif mime_type == "image/png":
                img.save(out, format="PNG", optimize=True)
            elif mime_type == "image/webp":
                img.save(out, format="WEBP", quality=88)
            else:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail="Unsupported image format.",
                )
            return out.getvalue()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is corrupted or not a valid image.",
        )


async def validate_upload_file(
    upload: UploadFile,
    max_bytes: int,
    allow_pdf: bool = False,
) -> ValidatedUpload:
    raw = await upload.read(max_bytes + 1)
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
        )

    detected_mime = _detect_magic_mime(raw)
    allowed = ALLOWED_EVIDENCE_MIMES if allow_pdf else ALLOWED_IMAGE_MIMES
    if detected_mime not in allowed:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file type. Allowed types: JPEG, PNG, WEBP"
            + (", PDF" if allow_pdf else "")
            + ".",
        )

    ext_map = {
        "image/jpeg": "jpg",
        "image/png": "png",
        "image/webp": "webp",
        "application/pdf": "pdf",
    }
    ext = ext_map[detected_mime]

    if detected_mime.startswith("image/"):
        cleaned_bytes = _strip_exif_and_reencode(raw, detected_mime)
    else:
        cleaned_bytes = raw

    safe_name = f"{uuid.uuid4().hex}.{ext}"
    return ValidatedUpload(
        content=cleaned_bytes,
        mime_type=detected_mime,
        extension=ext,
        safe_filename=safe_name,
        size_bytes=len(cleaned_bytes),
    )
