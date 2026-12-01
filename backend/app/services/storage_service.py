from pathlib import Path
from typing import Tuple

from fastapi import HTTPException, status

from app.config import get_settings
from app.services.supabase_client import supabase_auth_service
from app.utils.file_validation import ValidatedUpload


class StorageService:
    """Manages public-safe item images and private evidence/chat attachments."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def _local_path(self, bucket: str, object_path: str) -> Path:
        base = Path(self.settings.LOCAL_STORAGE_DIR).resolve()
        target = (base / bucket / object_path).resolve()
        if not str(target).startswith(str(base)):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path.")
        return target

    def upload_public_image(self, folder: str, file_data: ValidatedUpload) -> Tuple[str, str]:
        object_path = f"{folder}/{file_data.safe_filename}"
        bucket = self.settings.SUPABASE_PUBLIC_BUCKET

        if self.settings.is_supabase_configured:
            supabase_auth_service.service_client.storage.from_(bucket).upload(
                path=object_path,
                file=file_data.content,
                file_options={"content-type": file_data.mime_type, "upsert": "false"},
            )
            return bucket, object_path

        # Local development storage fallback (non-production)
        dest = self._local_path(bucket, object_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(file_data.content)
        return bucket, object_path

    def upload_private_file(self, folder: str, file_data: ValidatedUpload) -> Tuple[str, str]:
        object_path = f"{folder}/{file_data.safe_filename}"
        bucket = self.settings.SUPABASE_PRIVATE_BUCKET

        if self.settings.is_supabase_configured:
            supabase_auth_service.service_client.storage.from_(bucket).upload(
                path=object_path,
                file=file_data.content,
                file_options={"content-type": file_data.mime_type, "upsert": "false"},
            )
            return bucket, object_path

        dest = self._local_path(bucket, object_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(file_data.content)
        return bucket, object_path

    def get_public_image_url(self, bucket: str, object_path: str) -> str:
        if self.settings.is_supabase_configured:
            return supabase_auth_service.service_client.storage.from_(bucket).get_public_url(object_path)
        return f"/api/media/public/{object_path}"

    def read_public_local_bytes(self, object_path: str) -> bytes:
        target = self._local_path(self.settings.SUPABASE_PUBLIC_BUCKET, object_path)
        if not target.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")
        return target.read_bytes()

    def read_private_bytes(self, bucket: str, object_path: str) -> bytes:
        if self.settings.is_supabase_configured:
            try:
                return supabase_auth_service.service_client.storage.from_(bucket).download(object_path)
            except Exception:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence file not found.")

        target = self._local_path(bucket, object_path)
        if not target.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence file not found.")
        return target.read_bytes()


storage_service = StorageService()


def get_storage_service() -> StorageService:
    return storage_service
