from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.session_service import get_session
from app.storage.models import Series, ShootingSession

from app.services.analytics_service import (
    refresh_session_metrics,
)


class SeriesNotFoundError(LookupError):
    """Серия не найдена."""


class InvalidSeriesStateError(ValueError):
    """Операция недоступна в текущем состоянии серии."""


def get_series(
    db: Session,
    series_id: UUID,
    user_id: UUID,
) -> Series:

    statement = (
        select(Series)
        .join(ShootingSession)
        .where(
            Series.id == series_id,
            ShootingSession.user_id == user_id,
        )
    )

    series = db.scalars(statement).one_or_none()

    if series is None:
        raise SeriesNotFoundError(
            "Series not found"
        )

    return series


def get_locked_series(
    db: Session,
    series_id: UUID,
    user_id: UUID,
) -> tuple[ShootingSession, Series]:
    """
    Блокирует сначала сессию, затем серию.

    Единый порядок блокировок для операций записи.
    """

    session_id = db.scalar(
        select(Series.session_id)
        .join(ShootingSession)
        .where(
            Series.id == series_id,
            ShootingSession.user_id == user_id,
        )
    )

    if session_id is None:
        raise SeriesNotFoundError(
            "Series not found"
        )

    session = get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
        lock=True,
    )

    statement = (
        select(Series)
        .where(
            Series.id == series_id,
            Series.session_id == session.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    series = db.scalars(statement).one_or_none()

    if series is None:
        raise SeriesNotFoundError(
            "Series not found"
        )

    return session, series


def list_series(
    db: Session,
    session_id: UUID,
    user_id: UUID,
) -> list[Series]:

    get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
    )

    statement = (
        select(Series)
        .where(Series.session_id == session_id)
        .order_by(Series.number)
    )

    return list(db.scalars(statement).all())


def create_series(
    db: Session,
    session_id: UUID,
    user_id: UUID,
    planned_shots: int | None = None,
) -> Series:

    session = get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
        lock=True,
    )

    if session.status not in ("created", "processing"):
        raise InvalidSeriesStateError(
            "Cannot create a series in a closed session"
        )

    last_number = db.scalar(
        select(func.max(Series.number))
        .where(Series.session_id == session.id)
    )

    series = Series(
        session_id=session.id,
        number=(last_number or 0) + 1,
        planned_shots=planned_shots,
        status="created",
        revision=0,
    )

    db.add(series)
    db.flush()

    return series


def start_series(
    db: Session,
    series_id: UUID,
    user_id: UUID,
) -> Series:

    session, series = get_locked_series(
        db=db,
        series_id=series_id,
        user_id=user_id,
    )

    if session.status != "processing":
        raise InvalidSeriesStateError(
            "Session must be processing"
        )

    if series.status != "created":
        raise InvalidSeriesStateError(
            "Only created series can be started"
        )

    active_series = db.scalar(
        select(Series.id)
        .where(
            Series.session_id == session.id,
            Series.status == "active",
        )
        .limit(1)
    )

    if active_series is not None:
        raise InvalidSeriesStateError(
            "Another series is already active"
        )

    series.status = "active"
    series.started_at = datetime.now(timezone.utc)

    db.flush()

    return series


def finish_series(
    db: Session,
    series_id: UUID,
    user_id: UUID,
) -> Series:

    session, series = get_locked_series(
        db=db,
        series_id=series_id,
        user_id=user_id,
    )

    if session.status != "processing":
        raise InvalidSeriesStateError(
            "Session must be processing"
        )

    if series.status != "active":
        raise InvalidSeriesStateError(
            "Only active series can be completed"
        )

    series.status = "completed"
    series.finished_at = datetime.now(timezone.utc)

    db.flush()

    return series


def cancel_series(
    db: Session,
    series_id: UUID,
    user_id: UUID,
) -> Series:

    session, series = get_locked_series(
        db=db,
        series_id=series_id,
        user_id=user_id,
    )

    if session.status not in (
        "created",
        "processing",
    ):
        raise InvalidSeriesStateError(
            "Cannot cancel a series in a closed session"
        )

    if series.status not in (
        "created",
        "active",
    ):
        raise InvalidSeriesStateError(
            "Only unfinished series can be cancelled"
        )

    series.status = "cancelled"
    series.finished_at = datetime.now(timezone.utc)

    session.revision += 1

    db.flush()

    refresh_session_metrics(
        db=db,
        session_id=session.id,
    )

    return series