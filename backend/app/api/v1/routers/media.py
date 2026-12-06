from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from app.api.v1.schemas.media import (
    AssetType,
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
    MediaNotFoundError,
    get_media_asset,
    get_media_file,
    list_media_assets,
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


NOT_FOUND_ERRORS = (
    SessionNotFoundError,
    MediaNotFoundError,
)


@router.post(
    "",
    response_model=MediaUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_media(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
    file: Annotated[UploadFile, File()],
    asset_type: Annotated[AssetType, Form()] = "image",
):
    root = get_media_root()

    asset = None

    try:
        data = file.file.read(
            MAX_FRAME_BYTES + 1
        )

        asset, frame = save_image(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
            data=data,
            original_filename=file.filename,
            root=root,
            asset_type=asset_type,
        )

        response = MediaUploadResponse(
            **MediaAssetResponse.model_validate(
                asset
            ).model_dump(),
            width=frame.width,
            height=frame.height,
        )

    except NOT_FOUND_ERRORS as exc:
        db.rollback()

        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except InvalidMediaStateError as exc:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except FrameTooLargeError as exc:
        db.rollback()

        raise HTTPException(
            status_code=413,
            detail=str(exc),
        ) from exc

    except InvalidFrameError as exc:
        db.rollback()

        raise HTTPException(
            status_code=422,
            detail=str(exc),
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

    finally:
        file.file.close()

    # Отдельный блок: при неопределённом
    # результате COMMIT файл не удаляем.
    try:
        db.commit()

    except Exception:
        db.rollback()
        raise

    return response


@router.get(
    "",
    response_model=list[MediaAssetResponse],
)
def read_media_assets(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return list_media_assets(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
        )

    except NOT_FOUND_ERRORS as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.get(
    "/{asset_id}",
    response_model=MediaAssetResponse,
)
def read_media_asset(
    session_id: UUID,
    asset_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return get_media_asset(
            db=db,
            session_id=session_id,
            asset_id=asset_id,
            user_id=current_user.id,
        )

    except NOT_FOUND_ERRORS as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.get(
    "/{asset_id}/content",
)
def read_media_content(
    session_id: UUID,
    asset_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        asset, path = get_media_file(
            db=db,
            session_id=session_id,
            asset_id=asset_id,
            user_id=current_user.id,
            root=get_media_root(),
        )

    except NOT_FOUND_ERRORS as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    return FileResponse(
        path=path,
        media_type=asset.mime_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )