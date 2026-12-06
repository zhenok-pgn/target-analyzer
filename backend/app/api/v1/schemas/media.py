from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


AssetType = Literal["image", "frame"]


class MediaAssetResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    session_id: UUID

    asset_type: str

    original_filename: str | None

    mime_type: str
    size_bytes: int

    sha256: str | None

    uploaded_at: datetime
    retention_until: datetime | None
    deleted_at: datetime | None


class MediaUploadResponse(MediaAssetResponse):
    width: int
    height: int