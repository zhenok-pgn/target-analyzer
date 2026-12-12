from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.schemas.session import SessionCreate
from app.services.profile_service import get_profile_version
from app.storage.models import Series, ShootingSession


class SessionNotFoundError(LookupError):
    """Сессия не найдена."""


class InvalidSessionStateError(ValueError):
    """Операция недоступна в текущем состоянии сессии."""


def get_session(
    db: Session,
    session_id: UUID,
    user_id: UUID,
    *,
    lock: bool = False,
) -> ShootingSession:
    statement = select(ShootingSession).where(
        ShootingSession.id == session_id,
        ShootingSession.user_id == user_id,
    )

    if lock:
        statement = (
            statement
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    session = db.scalars(statement).one_or_none()

    if session is None:
        raise SessionNotFoundError("Shooting session not found")

    return session


def list_sessions(
    db: Session,
    user_id: UUID,
) -> list[ShootingSession]:
    statement = (
        select(ShootingSession)
        .where(ShootingSession.user_id == user_id)
        .order_by(ShootingSession.created_at.desc())
    )

    return list(db.scalars(statement).all())


def create_session(
    db: Session,
    user_id: UUID,
    data: SessionCreate,
) -> ShootingSession:
    get_profile_version(
        db=db,
        profile_version_id=data.profile_version_id,
        user_id=user_id,
    )

    session = ShootingSession(
        user_id=user_id,
        **data.model_dump(),
        status="created",
        revision=0,
    )

    db.add(session)
    db.flush()
    return session


def start_session(
    db: Session,
    session_id: UUID,
    user_id: UUID,
) -> ShootingSession:
    # series_service сам использует get_session из этого модуля.
    # Локальный импорт позволяет переиспользовать его операции.
    from app.services.series_service import create_series, start_series

    session = get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
        lock=True,
    )

    if session.status not in ("created", "processing"):
        raise InvalidSessionStateError("A closed session cannot be started")

    if session.status == "created":
        session.status = "processing"
        session.started_at = datetime.now(timezone.utc)
        db.flush()

    active_id = db.scalar(
        select(Series.id)
        .where(
            Series.session_id == session.id,
            Series.status == "active",
        )
        .limit(1)
    )

    if active_id is not None:
        return session

    # В прежней версии пользователь мог создать серию до запуска камеры.
    # В таком случае используем первую подготовленную серию.
    series_id = db.scalar(
        select(Series.id)
        .where(
            Series.session_id == session.id,
            Series.status == "created",
        )
        .order_by(Series.number)
        .limit(1)
    )

    if series_id is None:
        series = create_series(
            db=db,
            session_id=session.id,
            user_id=user_id,
        )
        series_id = series.id

    start_series(
        db=db,
        series_id=series_id,
        user_id=user_id,
    )

    return session


def finish_session(
    db: Session,
    session_id: UUID,
    user_id: UUID,
) -> ShootingSession:
    from app.services.series_service import cancel_series, finish_series

    session = get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
        lock=True,
    )

    # Повторный запрос возможен, если сервер успел сохранить результат,
    # а клиент потерял соединение до получения ответа.
    if session.status == "completed":
        return session

    if session.status != "processing":
        raise InvalidSessionStateError(
            "Only processing sessions can be completed"
        )

    unfinished = db.execute(
        select(Series.id, Series.status)
        .where(
            Series.session_id == session.id,
            Series.status.in_(("created", "active")),
        )
        .order_by(Series.number)
    ).all()

    for series_id, series_status in unfinished:
        if series_status == "active":
            finish_series(
                db=db,
                series_id=series_id,
                user_id=user_id,
            )
        else:
            # Совместимость со старыми сессиями: заготовленная серия,
            # которую ни разу не запускали, закрывается как отменённая.
            cancel_series(
                db=db,
                series_id=series_id,
                user_id=user_id,
            )

    session.status = "completed"
    session.finished_at = datetime.now(timezone.utc)

    db.flush()
    return session