from dataclasses import asdict
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.analytics import ShotPoint, compute_metrics
from app.storage.models import (
    MetricsSnapshot,
    Series,
    ShootingSession,
    Shot,
)


class SeriesNotFoundError(LookupError):
    """Серия не найдена."""


class SessionNotFoundError(LookupError):
    """Сессия не найдена."""


class MetricsNotAvailableError(LookupError):
    """Актуальные метрики отсутствуют."""


def _save_snapshot(
    db: Session,
    shots: Sequence[Shot],
    revision: int,
    *,
    series_id: UUID | None = None,
    session_id: UUID | None = None,
) -> MetricsSnapshot:
    """
    Рассчитывает метрики и сохраняет их снимок.

    Снимок должен принадлежать либо серии,
    либо сессии, но не обеим одновременно.
    """

    if (series_id is None) == (session_id is None):
        raise ValueError(
            "Exactly one snapshot owner is required"
        )

    if not shots:
        owner_id = (
            series_id
            if series_id is not None
            else session_id
        )

        raise MetricsNotAvailableError(
            f"No active shots for {owner_id}"
        )

    points = [
        ShotPoint(
            x_mm=float(shot.x_mm),
            y_mm=float(shot.y_mm),
        )
        for shot in shots
    ]

    metrics = compute_metrics(points)

    metrics_data = asdict(metrics)

    variance_x, variance_y, covariance_xy = (
        metrics.covariance
    )

    metrics_data["covariance"] = {
        "variance_x": variance_x,
        "variance_y": variance_y,
        "covariance_xy": covariance_xy,
    }

    snapshot = MetricsSnapshot(
        series_id=series_id,
        session_id=session_id,
        revision=revision,
        metrics=metrics_data,
    )

    db.add(snapshot)
    db.flush()

    return snapshot


def calculate_series_metrics(
    db: Session,
    series_id: UUID,
) -> MetricsSnapshot:
    """Рассчитывает актуальные метрики серии."""

    statement = (
        select(Series)
        .where(Series.id == series_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    series = db.execute(
        statement
    ).scalar_one_or_none()

    if series is None:
        raise SeriesNotFoundError(
            f"Series {series_id} not found"
        )

    shots = db.scalars(
        select(Shot)
        .where(
            Shot.series_id == series.id,
            Shot.status == "active",
        )
        .order_by(Shot.shot_number)
    ).all()

    return _save_snapshot(
        db=db,
        shots=shots,
        revision=series.revision,
        series_id=series.id,
    )


def calculate_session_metrics(
    db: Session,
    session_id: UUID,
) -> MetricsSnapshot:
    """
    Рассчитывает метрики по действительным
    попаданиям всех неотменённых серий сессии.
    """

    statement = (
        select(ShootingSession)
        .where(
            ShootingSession.id == session_id
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    session = db.execute(
        statement
    ).scalar_one_or_none()

    if session is None:
        raise SessionNotFoundError(
            f"Session {session_id} not found"
        )

    shots = db.scalars(
        select(Shot)
        .join(
            Series,
            Shot.series_id == Series.id,
        )
        .where(
            Series.session_id == session.id,
            Series.status != "cancelled",
            Shot.status == "active",
        )
        .order_by(
            Series.number,
            Shot.shot_number,
        )
    ).all()

    return _save_snapshot(
        db=db,
        shots=shots,
        revision=session.revision,
        session_id=session.id,
    )


def get_series_metrics(
    db: Session,
    series_id: UUID,
) -> MetricsSnapshot:
    """Получает последний актуальный снимок серии."""

    statement = (
        select(Series.id, MetricsSnapshot)
        .outerjoin(
            MetricsSnapshot,
            (
                MetricsSnapshot.series_id
                == Series.id
            )
            & (
                MetricsSnapshot.revision
                == Series.revision
            ),
        )
        .where(Series.id == series_id)
        .order_by(
            MetricsSnapshot.calculated_at.desc(),
            MetricsSnapshot.id.desc(),
        )
        .limit(1)
    )

    result = db.execute(statement).first()

    if result is None:
        raise SeriesNotFoundError(
            f"Series {series_id} not found"
        )

    _, snapshot = result

    if snapshot is None:
        raise MetricsNotAvailableError(
            f"Metrics for series {series_id} "
            "are not available"
        )

    return snapshot


def get_session_metrics(
    db: Session,
    session_id: UUID,
) -> MetricsSnapshot:
    """Получает последний актуальный снимок сессии."""

    statement = (
        select(
            ShootingSession.id,
            MetricsSnapshot,
        )
        .outerjoin(
            MetricsSnapshot,
            (
                MetricsSnapshot.session_id
                == ShootingSession.id
            )
            & (
                MetricsSnapshot.revision
                == ShootingSession.revision
            ),
        )
        .where(
            ShootingSession.id == session_id
        )
        .order_by(
            MetricsSnapshot.calculated_at.desc(),
            MetricsSnapshot.id.desc(),
        )
        .limit(1)
    )

    result = db.execute(statement).first()

    if result is None:
        raise SessionNotFoundError(
            f"Session {session_id} not found"
        )

    _, snapshot = result

    if snapshot is None:
        raise MetricsNotAvailableError(
            f"Metrics for session {session_id} "
            "are not available"
        )

    return snapshot


def refresh_series_metrics(
    db: Session,
    series_id: UUID,
) -> MetricsSnapshot | None:
    """
    Пересчитывает метрики серии.

    Отсутствие действительных попаданий
    является допустимым состоянием.
    """

    try:
        return calculate_series_metrics(
            db=db,
            series_id=series_id,
        )

    except MetricsNotAvailableError:
        return None


def refresh_session_metrics(
    db: Session,
    session_id: UUID,
) -> MetricsSnapshot | None:
    """Пересчитывает метрики непустой сессии."""

    try:
        return calculate_session_metrics(
            db=db,
            session_id=session_id,
        )

    except MetricsNotAvailableError:
        return None