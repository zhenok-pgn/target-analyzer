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

from app.api.v1.schemas.image_analysis import (
    DetectedShotResponse,
    ImageAnalysisRequest,
    ImageAnalysisResponse,
    ShotMetricsResponse,
)

from app.domain.image_processing import (
    AnalysisParams,
    ImageAnalysisError,
    SheetSpec,
    analyze_target_image,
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
    prefix="/sessions/{session_id}/image-analysis",
    tags=["Image analysis"],
)


DEFAULT_BULLET_DIAMETER_MM = 9.0


def encode_image(
    image: np.ndarray,
) -> str:
    """Кодирование изображения для передачи в JSON."""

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
    """Получение изображения из хранилища."""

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

    return decode_frame(data).image


@router.post(
    "",
    response_model=ImageAnalysisResponse,
)
def analyze_session_images(
    session_id: UUID,
    data: ImageAnalysisRequest,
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

        profile = session.profile_version

        sheet = SheetSpec(
            width_mm=float(profile.sheet_width_mm),
            height_mm=float(profile.sheet_height_mm),
            aim_x_mm=float(profile.aim_x_mm),
            aim_y_mm=float(profile.aim_y_mm),
        )

        bullet_diameter_mm = (
            data.bullet_diameter_mm
            or (
                float(session.caliber_mm)
                if session.caliber_mm is not None
                else DEFAULT_BULLET_DIAMETER_MM
            )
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

        result = analyze_target_image(
            reference_bgr=reference,
            current_bgr=current,
            params=AnalysisParams(
                mm_per_pixel=data.mm_per_pixel,
                bullet_diameter_mm=bullet_diameter_mm,
                min_hole_diameter_mm=data.min_hole_diameter_mm,
                max_hole_diameter_mm=data.max_hole_diameter_mm,
                min_circularity=data.min_circularity,
                min_intensity_drop=data.min_intensity_drop,
            ),
            sheet=sheet,
        )

        metrics = result.metrics

        return ImageAnalysisResponse(
            reference_id=data.reference_id,
            current_id=data.current_id,

            width=result.width,
            height=result.height,

            mm_per_pixel=round(result.mm_per_pixel, 6),
            scale_source=result.scale_source,

            alignment_method=result.alignment_method,
            alignment_inliers=result.alignment_inliers,

            shots=[
                DetectedShotResponse(
                    number=shot.number,
                    x_mm=round(shot.x_mm, 3),
                    y_mm=round(shot.y_mm, 3),
                    x_px=round(shot.x_px, 1),
                    y_px=round(shot.y_px, 1),
                    radius_mm=round(shot.radius_mm, 3),
                    confidence=shot.confidence,
                )
                for shot in result.shots
            ],

            metrics=(
                None
                if metrics is None
                else ShotMetricsResponse(
                    shot_count=metrics.shot_count,
                    mean_x_mm=round(metrics.mean_x_mm, 3),
                    mean_y_mm=round(metrics.mean_y_mm, 3),
                    std_x_mm=round(metrics.std_x_mm, 3),
                    std_y_mm=round(metrics.std_y_mm, 3),
                    mean_radius_mm=round(metrics.mean_radius_mm, 3),
                    extreme_spread_mm=round(
                        metrics.extreme_spread_mm, 3
                    ),
                    r50_mm=round(metrics.r50_mm, 3),
                    displacement_mm=round(
                        metrics.displacement_mm, 3
                    ),
                    azimuth_deg=round(metrics.azimuth_deg, 2),
                )
            ),

            notes=result.notes,

            overlay_base64=encode_image(result.overlay),
            mask_base64=encode_image(result.mask),
            aligned_base64=encode_image(result.aligned),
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

    except ImageAnalysisError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
