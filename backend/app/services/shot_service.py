from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.schemas.shot import (
    ShotCreate,
    ShotUpdate,
)
from app.services.analytics_service import (
    refresh_series_metrics,
    refresh_session_metrics,
)
from app.services.series_service import (
    get_locked_series,
    get_series,
)
from app.storage.models import (
    Calibration,
    Series,
    ShootingSession,
    Shot,
    ShotRevision,
)


class ShotNotFoundError(LookupError):
    """Попадание не найдено."""


class InvalidShotStateError(ValueError):
    """Операция недоступна в текущем состоянии."""


class InvalidCalibrationError(ValueError):
    """Калибровка не принадлежит сессии."""


def _get_shot(
    db: Session,
    series_id: UUID,
    shot_id: UUID,
) -> Shot:
    """Получает попадание указанной серии."""

    statement = (
        select(Shot)
        .where(
            Shot.id == shot_id,
            Shot.series_id == series_id,
        )
        .execution_options(populate_existing=True)
    )

    shot = db.scalars(
        statement
    ).one_or_none()

    if shot is None:
        raise ShotNotFoundError(
            "Shot not found"
        )

    return shot


def _ensure_create_allowed(
    session: ShootingSession,
    series: Series,
) -> None:
    """Проверяет возможность добавления."""

    if session.status != "processing":
        raise InvalidShotStateError(
            "Session must be processing"
        )

    if series.status != "active":
        raise InvalidShotStateError(
            "Series must be active"
        )


def _ensure_update_allowed(
    session: ShootingSession,
    series: Series,
) -> None:
    """Проверяет возможность корректировки."""

    if session.status not in (
        "processing",
        "completed",
    ):
        raise InvalidShotStateError(
            "Session cannot be edited"
        )

    if series.status not in (
        "active",
        "completed",
    ):
        raise InvalidShotStateError(
            "Series cannot be edited"
        )


def _validate_calibration(
    db: Session,
    session_id: UUID,
    calibration_id: UUID | None,
) -> None:

    if calibration_id is None:
        return

    statement = select(Calibration.id).where(
        Calibration.id == calibration_id,
        Calibration.session_id == session_id,
    )

    if db.scalar(statement) is None:
        raise InvalidCalibrationError(
            "Calibration does not belong "
            "to this session"
        )


def _json_value(value: Any) -> Any:
    """
    Преобразует значения в JSON-совместимый формат.

    Decimal хранится строкой для сохранения точности.
    """

    if isinstance(value, (Decimal, UUID)):
        return str(value)

    return value


def _serialize_values(
    values: dict[str, Any],
) -> dict[str, Any]:

    return {
        field: _json_value(value)
        for field, value in values.items()
    }


def _append_revision(
    db: Session,
    shot_id: UUID,
    user_id: UUID,
    previous_values: dict[str, Any],
    new_values: dict[str, Any],
) -> ShotRevision:
    """Добавляет запись истории изменения."""

    last_revision = db.scalar(
        select(
            func.max(
                ShotRevision.revision_number
            )
        )
        .where(
            ShotRevision.shot_id == shot_id
        )
    )

    revision = ShotRevision(
        shot_id=shot_id,
        user_id=user_id,
        revision_number=(last_revision or 0) + 1,
        changed_fields={
            field: True
            for field in new_values
        },
        previous_values=_serialize_values(
            previous_values
        ),
        new_values=_serialize_values(
            new_values
        ),
        created_at=datetime.now(timezone.utc),
    )

    db.add(revision)

    return revision


def _refresh_after_change(
    db: Session,
    session: ShootingSession,
    series: Series,
) -> None:
    """
    Увеличивает ревизии и обновляет аналитику.

    Сессия и серия должны быть предварительно
    заблокированы вызывающей функцией.
    """

    series.revision += 1
    session.revision += 1

    # В БД должны быть записаны изменения попадания,
    # его история и новые номера ревизий до расчёта.
    db.flush()

    refresh_series_metrics(
        db=db,
        series_id=series.id,
    )

    refresh_session_metrics(
        db=db,
        session_id=session.id,
    )


def _persist_new_shot(
    db: Session,
    session: ShootingSession,
    series: Series,
    shot: Shot,
    user_id: UUID,
) -> Shot:
    """
    Общий механизм сохранения нового попадания.

    Вызывается после проверки доступа,
    состояния и связанных сущностей.
    """

    last_number = db.scalar(
        select(func.max(Shot.shot_number))
        .where(
            Shot.series_id == series.id
        )
    )

    shot.series_id = series.id
    shot.shot_number = (last_number or 0) + 1

    db.add(shot)
    db.flush()

    _append_revision(
        db=db,
        shot_id=shot.id,
        user_id=user_id,
        previous_values={},
        new_values={
            "x_mm": shot.x_mm,
            "y_mm": shot.y_mm,
            "status": shot.status,
            "source_type": shot.source_type,
            "calibration_id": shot.calibration_id,
            "model_version_id": shot.model_version_id,
            "media_asset_id": shot.media_asset_id,
            "shot_time_ms": shot.shot_time_ms,
            "confidence": shot.confidence,
            "hole_diameter_mm": shot.hole_diameter_mm,
            "is_double_hit": shot.is_double_hit,
        },
    )

    _refresh_after_change(
        db=db,
        session=session,
        series=series,
    )

    return shot


def create_shot(
    db: Session,
    series_id: UUID,
    user_id: UUID,
    data: ShotCreate,
) -> Shot:
    """Создаёт ручное попадание."""

    session, series = get_locked_series(
        db=db,
        series_id=series_id,
        user_id=user_id,
    )

    _ensure_create_allowed(
        session=session,
        series=series,
    )

    _validate_calibration(
        db=db,
        session_id=session.id,
        calibration_id=data.calibration_id,
    )

    shot = Shot(
        x_mm=data.x_mm,
        y_mm=data.y_mm,
        calibration_id=data.calibration_id,
        shot_time_ms=data.shot_time_ms,
        hole_diameter_mm=data.hole_diameter_mm,
        is_double_hit=data.is_double_hit,
        source_type="manual",
        status="active",
    )

    return _persist_new_shot(
        db=db,
        session=session,
        series=series,
        shot=shot,
        user_id=user_id,
    )


def update_shot(
    db: Session,
    series_id: UUID,
    shot_id: UUID,
    user_id: UUID,
    data: ShotUpdate,
) -> Shot:
    """Изменяет ранее сохранённое попадание."""

    session, series = get_locked_series(
        db=db,
        series_id=series_id,
        user_id=user_id,
    )

    _ensure_update_allowed(
        session=session,
        series=series,
    )

    shot = _get_shot(
        db=db,
        series_id=series.id,
        shot_id=shot_id,
    )

    requested_changes = data.model_dump(
        exclude_unset=True,
    )

    previous_values = {}
    new_values = {}

    for field, new_value in requested_changes.items():
        old_value = getattr(shot, field)

        if old_value == new_value:
            continue

        previous_values[field] = old_value
        new_values[field] = new_value

    # Идентичное изменение не создаёт
    # дополнительных записей истории.
    if not new_values:
        return shot

    for field, value in new_values.items():
        setattr(shot, field, value)

    _append_revision(
        db=db,
        shot_id=shot.id,
        user_id=user_id,
        previous_values=previous_values,
        new_values=new_values,
    )

    _refresh_after_change(
        db=db,
        session=session,
        series=series,
    )

    return shot


def get_shot(
    db: Session,
    series_id: UUID,
    shot_id: UUID,
    user_id: UUID,
) -> Shot:

    get_series(
        db=db,
        series_id=series_id,
        user_id=user_id,
    )

    return _get_shot(
        db=db,
        series_id=series_id,
        shot_id=shot_id,
    )


def list_shots(
    db: Session,
    series_id: UUID,
    user_id: UUID,
    include_false: bool = False,
) -> list[Shot]:

    get_series(
        db=db,
        series_id=series_id,
        user_id=user_id,
    )

    statement = select(Shot).where(
        Shot.series_id == series_id
    )

    if not include_false:
        statement = statement.where(
            Shot.status == "active"
        )

    statement = statement.order_by(
        Shot.shot_number
    )

    return list(
        db.scalars(statement).all()
    )


def list_shot_revisions(
    db: Session,
    series_id: UUID,
    shot_id: UUID,
    user_id: UUID,
) -> list[ShotRevision]:

    shot = get_shot(
        db=db,
        series_id=series_id,
        shot_id=shot_id,
        user_id=user_id,
    )

    statement = (
        select(ShotRevision)
        .where(
            ShotRevision.shot_id == shot.id
        )
        .order_by(
            ShotRevision.revision_number
        )
    )

    return list(
        db.scalars(statement).all()
    )