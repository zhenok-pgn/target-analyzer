from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
    status,
)

from starlette.concurrency import run_in_threadpool

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)

from app.api.v1.schemas.media import (
    MediaAssetResponse,
    MediaUploadResponse,
)

from app.domain.sources import (
    FrameTooLargeError,
    InvalidFrameError,
    MAX_FRAME_BYTES,
)

from app.services.media_service import (
    InvalidMediaStateError,
    save_image,
)

from app.services.session_service import (
    SessionNotFoundError,
)

from app.storage.media_storage import (
    get_media_root,
    remove_media_file,
)


router = APIRouter(
    prefix="/sessions/{session_id}/media",
    tags=["Media"],
)


def save_binary_image(
    db: DatabaseSession,
    session_id: UUID,
    user_id: UUID,
    data: bytes,
    filename: str,
) -> MediaUploadResponse:
    """
    Сохранение изображения через существующий
    сервис хранения медиаматериалов.
    """

    root = get_media_root()
    asset = None

    try:
        asset, frame = save_image(
            db=db,
            session_id=session_id,
            user_id=user_id,
            data=data,
            original_filename=filename,
            root=root,
            asset_type="image",
        )

        response = MediaUploadResponse(
            **MediaAssetResponse.model_validate(
                asset
            ).model_dump(),
            width=frame.width,
            height=frame.height,
        )

    except SessionNotFoundError as exc:
        db.rollback()

        raise HTTPException(
            status_code=404,
            detail="Сессия не найдена.",
        ) from exc

    except InvalidMediaStateError as exc:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Сессия закрыта.",
        ) from exc

    except FrameTooLargeError as exc:
        db.rollback()

        raise HTTPException(
            status_code=413,
            detail="Превышен допустимый размер изображения.",
        ) from exc

    except InvalidFrameError as exc:
        db.rollback()

        raise HTTPException(
            status_code=422,
            detail="Некорректное изображение.",
        ) from exc

    except Exception:
        storage_path = (
            asset.storage_path
            if asset is not None
            else None
        )

        db.rollback()

        if storage_path is not None:
            remove_media_file(
                root=root,
                storage_path=storage_path,
            )

        raise

    try:
        db.commit()

    except Exception:
        db.rollback()
        raise

    return response


@router.post(
    "/binary",
    response_model=MediaUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_binary_image(
    session_id: UUID,
    request: Request,
    db: DatabaseSession,
    current_user: CurrentUser,

    filename: Annotated[
        str,
        Query(
            min_length=1,
            max_length=255,
        ),
    ] = "image.jpg",
):
    """
    Приём бинарного содержимого изображения.
    """

    content_type = (
        request.headers
        .get("content-type", "")
        .split(";")[0]
        .strip()
        .lower()
    )

    if content_type not in (
        "image/jpeg",
        "image/png",
        "application/octet-stream",
    ):
        raise HTTPException(
            status_code=415,
            detail="Поддерживаются только JPEG и PNG.",
        )

    buffer = bytearray()

    async for chunk in request.stream():
        if len(buffer) + len(chunk) > MAX_FRAME_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Превышен допустимый размер файла.",
            )

        buffer.extend(chunk)

    if not buffer:
        raise HTTPException(
            status_code=422,
            detail="Получен пустой файл.",
        )

    return await run_in_threadpool(
        save_binary_image,
        db=db,
        session_id=session_id,
        user_id=current_user.id,
        data=bytes(buffer),
        filename=filename,
    )