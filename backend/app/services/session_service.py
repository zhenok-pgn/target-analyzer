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
        raise SessionNotFoundError(
            "Shooting session not found"
        )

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

    session = get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
        lock=True,
    )

    if session.status != "created":
        raise InvalidSessionStateError(
            "Only created sessions can be started"
        )

    session.status = "processing"
    session.started_at = datetime.now(timezone.utc)

    db.flush()

    return session


def finish_session(
    db: Session,
    session_id: UUID,
    user_id: UUID,
) -> ShootingSession:

    session = get_session(
        db=db,
        session_id=session_id,
        user_id=user_id,
        lock=True,
    )

    if session.status != "processing":
        raise InvalidSessionStateError(
            "Only processing sessions can be completed"
        )

    unfinished_series = db.scalar(
        select(Series.id)
        .where(
            Series.session_id == session.id,
            Series.status.in_(["created", "active"]),
        )
        .limit(1)
    )

    if unfinished_series is not None:
        raise InvalidSessionStateError(
            "Complete or cancel all unfinished series first"
        )

    session.status = "completed"
    session.finished_at = datetime.now(timezone.utc)

    db.flush()

    return session