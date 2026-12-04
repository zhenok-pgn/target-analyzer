from decimal import Decimal
from uuid import UUID

import numpy as np

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.schemas.calibration import (
    CalibrationCreate,
)
from app.domain.calibration import (
    InvalidGeometryError,
    calculate_homography,
    reprojection_error,
    sheet_corners,
    validate_projection,
)
from app.services.session_service import get_session
from app.storage.models import (
    Calibration,
    CalibrationPoint,
)


class CalibrationNotFoundError(LookupError):
    """Калибровка не найдена."""


class InvalidCalibrationStateError(ValueError):
    """Создание калибровки недоступно."""


class CalibrationPrecisionError(ValueError):
    """Результат нельзя корректно сохранить в БД."""


MATRIX_FIELDS = (
    "h11", "h12", "h13",
    "h21", "h22", "h23",
    "h31", "h32", "h33",
)


MAX_REPROJECTION_ERROR_MM = 0.05


def _to_numeric(
    value: float,
    precision: int,
    scale: int,
) -> Decimal:
    """Проверяет соответствие типу PostgreSQL Numeric."""

    if not np.isfinite(value):
        raise CalibrationPrecisionError(
            "Value must be finite"
        )

    limit = Decimal(10) ** (
        precision - scale
    )

    decimal_value = Decimal(str(value))

    if abs(decimal_value) >= limit:
        raise CalibrationPrecisionError(
            "Numeric value is out of range"
        )

    quantum = Decimal(1).scaleb(-scale)

    result = decimal_value.quantize(
        quantum
    )

    if abs(result) >= limit:
        raise CalibrationPrecisionError(
            "Rounded numeric value is out of range"
        )

    return result


def calibration_matrix(
    calibration: Calibration,
) -> np.ndarray:
    """
    Восстанавливает матрицу гомографии
    из сохранённой ORM-модели.
    """

    return np.array(
        [
            float(
                getattr(calibration, field)
            )
            for field in MATRIX_FIELDS
        ],
        dtype=np.float64,
    ).reshape(3, 3)


def _calibration_statement():
    """
    Общий запрос с предварительной
    загрузкой опорных точек.
    """

    return select(Calibration).options(
        selectinload(Calibration.points)
    )


def create_calibration(
    db: Session,
    session_id: UUID,
    user_id: UUID,
    data: CalibrationCreate,
) -> Calibration:
    """Создаёт новую версию калибровки."""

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
        raise InvalidCalibrationStateError(
            "Session cannot be calibrated"
        )

    profile_version = session.profile_version

    if profile_version.coordinate_system != (
        "sheet_xy_down"
    ):
        raise InvalidGeometryError(
            "Unsupported profile coordinate system"
        )

    width_mm = float(
        profile_version.sheet_width_mm
    )

    height_mm = float(
        profile_version.sheet_height_mm
    )

    pixel_points = np.array(
        [
            [
                float(point.pixel_x),
                float(point.pixel_y),
            ]
            for point in data.points
        ],
        dtype=np.float64,
    )

    result = calculate_homography(
        pixel_points=pixel_points,
        width_mm=width_mm,
        height_mm=height_mm,
    )

    matrix_values = {
        field: _to_numeric(
            value=float(value),
            precision=18,
            scale=12,
        )
        for field, value in zip(
            MATRIX_FIELDS,
            result.matrix.ravel(),
        )
    }

    # Проверяем именно ту матрицу,
    # которая будет сохранена в PostgreSQL.
    stored_matrix = np.array(
        [
            float(matrix_values[field])
            for field in MATRIX_FIELDS
        ],
        dtype=np.float64,
    ).reshape(3, 3)

    validate_projection(
        stored_matrix,
        pixel_points,
    )

    destination = sheet_corners(
        width_mm=width_mm,
        height_mm=height_mm,
    )

    stored_error = reprojection_error(
        matrix=stored_matrix,
        source=pixel_points,
        destination=destination,
    )

    if (
        not np.isfinite(stored_error)
        or stored_error > MAX_REPROJECTION_ERROR_MM
    ):
        raise CalibrationPrecisionError(
            "Stored matrix loses too much precision"
        )

    scale = _to_numeric(
        value=result.mm_per_pixel,
        precision=12,
        scale=8,
    )

    if scale <= 0:
        raise CalibrationPrecisionError(
            "Rounded scale must be positive"
        )

    last_version = db.scalar(
        select(
            func.max(Calibration.version)
        )
        .where(
            Calibration.session_id == session.id
        )
    )

    calibration = Calibration(
        session_id=session.id,
        version=(last_version or 0) + 1,
        **matrix_values,
        mm_per_pixel=scale,
        calibration_error=_to_numeric(
            value=stored_error,
            precision=12,
            scale=6,
        ),
    )

    calibration.points = [
        CalibrationPoint(
            point_number=index,
            pixel_x=point.pixel_x,
            pixel_y=point.pixel_y,
        )
        for index, point in enumerate(
            data.points,
            start=1,
        )
    ]

    db.add(calibration)
    db.flush()

    return calibration


def list_calibrations(
    db: Session,
    session_id: UUID,
    user_id: UUID,
) -> list[Calibration]:
    """Возвращает все версии калибровки сессии."""

    get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
    )

    statement = (
        _calibration_statement()
        .where(
            Calibration.session_id == session_id
        )
        .order_by(
            Calibration.version.desc()
        )
    )

    return list(
        db.scalars(statement).all()
    )


def get_calibration(
    db: Session,
    session_id: UUID,
    calibration_id: UUID,
    user_id: UUID,
) -> Calibration:
    """Получает указанную версию калибровки."""

    get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
    )

    statement = (
        _calibration_statement()
        .where(
            Calibration.id == calibration_id,
            Calibration.session_id == session_id,
        )
    )

    calibration = db.scalars(
        statement
    ).one_or_none()

    if calibration is None:
        raise CalibrationNotFoundError(
            "Calibration not found"
        )

    return calibration


def get_latest_calibration(
    db: Session,
    session_id: UUID,
    user_id: UUID,
) -> Calibration:
    """Возвращает последнюю версию калибровки."""

    get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
    )

    statement = (
        _calibration_statement()
        .where(
            Calibration.session_id == session_id
        )
        .order_by(
            Calibration.version.desc()
        )
        .limit(1)
    )

    calibration = db.scalars(
        statement
    ).one_or_none()

    if calibration is None:
        raise CalibrationNotFoundError(
            "Session has no calibration"
        )

    return calibration