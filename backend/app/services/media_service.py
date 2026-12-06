from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.sources import (
    Frame,
    decode_frame,
)
from app.services.session_service import get_session
from app.storage.media_storage import (
    build_storage_path,
    remove_media_file,
    resolve_storage_path,
    write_media_file,
)
from app.storage.models import MediaAsset


class MediaNotFoundError(LookupError):
    """Медиаматериал не найден."""


class InvalidMediaStateError(ValueError):
    """Операция недоступна в текущем состоянии."""


def save_image(
    db: Session,
    session_id: UUID,
    user_id: UUID,
    data: bytes,
    original_filename: str | None,
    root: Path,
    asset_type: str = "image",
) -> tuple[MediaAsset, Frame]:
    """
    Проверяет изображение, сохраняет файл
    и регистрирует его метаданные.

    Транзакция завершается вызывающим кодом.
    """

    if asset_type not in (
        "image",
        "frame",
    ):
        raise InvalidMediaStateError(
            "Unsupported media asset type"
        )

    # Проверяем доступ до декодирования изображения.
    get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
    )

    frame = decode_frame(data)

    session = get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
        lock=True,
    )

    if session.status not in (
        "created",
        "processing",
    ):
        raise InvalidMediaStateError(
            "Cannot upload media to a closed session"
        )

    asset_id = uuid4()

    storage_path = build_storage_path(
        session_id=session.id,
        asset_id=asset_id,
        extension=frame.extension,
    )

    if original_filename:
        original_filename = (
            original_filename
            .replace("\\", "/")
            .split("/")[-1][:255]
        )

    asset = MediaAsset(
        id=asset_id,
        session_id=session.id,
        asset_type=asset_type,
        storage_path=storage_path,
        original_filename=original_filename,
        mime_type=frame.mime_type,
        size_bytes=len(data),
        sha256=sha256(data).hexdigest(),
        uploaded_at=datetime.now(timezone.utc),
        retention_until=None,
        deleted_at=None,
    )

    write_media_file(
        root=root,
        storage_path=storage_path,
        data=data,
    )

    try:
        db.add(asset)
        db.flush()

    except Exception:
        remove_media_file(
            root=root,
            storage_path=storage_path,
        )

        raise

    return asset, frame


def list_media_assets(
    db: Session,
    session_id: UUID,
    user_id: UUID,
) -> list[MediaAsset]:
    """Возвращает медиаматериалы сессии."""

    get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
    )

    statement = (
        select(MediaAsset)
        .where(
            MediaAsset.session_id == session_id,
            MediaAsset.deleted_at.is_(None),
        )
        .order_by(
            MediaAsset.uploaded_at.desc(),
            MediaAsset.id.desc(),
        )
    )

    return list(
        db.scalars(statement).all()
    )


def get_media_asset(
    db: Session,
    session_id: UUID,
    asset_id: UUID,
    user_id: UUID,
) -> MediaAsset:
    """Получает метаданные доступного файла."""

    get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
    )

    statement = select(MediaAsset).where(
        MediaAsset.id == asset_id,
        MediaAsset.session_id == session_id,
        MediaAsset.deleted_at.is_(None),
    )

    asset = db.scalars(
        statement
    ).one_or_none()

    if asset is None:
        raise MediaNotFoundError(
            "Media asset not found"
        )

    return asset


def get_media_file(
    db: Session,
    session_id: UUID,
    asset_id: UUID,
    user_id: UUID,
    root: Path,
) -> tuple[MediaAsset, Path]:
    """Получает метаданные и путь существующего файла."""

    asset = get_media_asset(
        db=db,
        session_id=session_id,
        asset_id=asset_id,
        user_id=user_id,
    )

    path = resolve_storage_path(
        root=root,
        storage_path=asset.storage_path,
    )

    if not path.is_file():
        raise MediaNotFoundError(
            "Media file is missing"
        )

    return asset, path