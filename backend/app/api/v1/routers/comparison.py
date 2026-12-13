from base64 import b64encode
from uuid import UUID

import cv2
import numpy as np

from fastapi import (
    APIRouter,
    HTTPException,
)

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)

from app.api.v1.schemas.comparison import (
    ImageComparisonRequest,
    ImageComparisonResponse,
)

from app.domain.image_comparison import (
    ImageComparisonError,
    compare_images,
)

from app.domain.sources import (
    FrameTooLargeError,
    InvalidFrameError,
    MAX_FRAME_BYTES,
    decode_frame,
)

from app.services.media_service import (
    MediaNotFoundError,
    get_media_file,
)

from app.services.session_service import (
    SessionNotFoundError,
    get_session,
)

from app.storage.media_storage import (
    get_media_root,
)


router = APIRouter(
    prefix="/sessions/{session_id}/comparison",
    tags=["Image comparison"],
)


def encode_image(
    image: np.ndarray,
) -> str:
    """
    Кодирование результирующего изображения
    для передачи в JSON.
    """

    success, buffer = cv2.imencode(
        ".png",
        image,
    )

    if not success:
        raise HTTPException(
            status_code=500,
            detail="Ошибка кодирования изображения.",
        )

    return b64encode(
        buffer.tobytes()
    ).decode("ascii")


def load_image(
    db: DatabaseSession,
    session_id: UUID,
    asset_id: UUID,
    user_id: UUID,
) -> np.ndarray:
    """
    Получение изображения из хранилища.
    """

    asset, path = get_media_file(
        db=db,
        session_id=session_id,
        asset_id=asset_id,
        user_id=user_id,
        root=get_media_root(),
    )

    if asset.asset_type != "image":
        raise HTTPException(
            status_code=422,
            detail="Выбранный файл не является изображением.",
        )

    try:
        with path.open("rb") as file:
            data = file.read(
                MAX_FRAME_BYTES + 1
            )

    except FileNotFoundError as exc:
        raise MediaNotFoundError(
            "Изображение отсутствует."
        ) from exc

    frame = decode_frame(data)

    return frame.image


@router.post(
    "",
    response_model=ImageComparisonResponse,
)
def compare_session_images(
    session_id: UUID,
    data: ImageComparisonRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        session = get_session(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
        )

        if session.status not in (
            "created",
            "processing",
        ):
            raise HTTPException(
                status_code=409,
                detail="Сессия закрыта.",
            )

        reference = load_image(
            db=db,
            session_id=session_id,
            asset_id=data.reference_id,
            user_id=current_user.id,
        )

        current = load_image(
            db=db,
            session_id=session_id,
            asset_id=data.current_id,
            user_id=current_user.id,
        )

        result = compare_images(
            reference=reference,
            current=current,
            threshold=data.threshold,
            min_area=data.min_area,
        )

        return ImageComparisonResponse(
            reference_id=data.reference_id,
            current_id=data.current_id,

            width=result.width,
            height=result.height,

            region_count=result.region_count,
            changed_pixels=result.changed_pixels,

            changed_percent=round(
                result.changed_percent,
                5,
            ),

            mae=round(result.mae, 4),
            rmse=round(result.rmse, 4),

            visualization_base64=encode_image(
                result.visualization
            ),

            mask_base64=encode_image(
                result.mask
            ),
        )

    except SessionNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="Сессия не найдена.",
        ) from exc

    except MediaNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="Изображение не найдено.",
        ) from exc

    except FrameTooLargeError as exc:
        raise HTTPException(
            status_code=413,
            detail="Слишком большое изображение.",
        ) from exc

    except InvalidFrameError as exc:
        raise HTTPException(
            status_code=422,
            detail="Некорректное изображение.",
        ) from exc

    except ImageComparisonError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc