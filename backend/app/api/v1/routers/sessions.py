from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from app.api.v1.schemas.session import (
    SessionCreate,
    SessionResponse,
)
from app.services.profile_service import ProfileNotFoundError
from app.services.session_service import (
    InvalidSessionStateError,
    SessionNotFoundError,
    create_session,
    finish_session,
    get_session,
    list_sessions,
    start_session,
)


router = APIRouter(
    prefix="/sessions",
    tags=["Sessions"],
)


@router.get(
    "",
    response_model=list[SessionResponse],
)
def read_sessions(
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return list_sessions(
        db=db,
        user_id=current_user.id,
    )


@router.post(
    "",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_session(
    data: SessionCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        session = create_session(
            db=db,
            user_id=current_user.id,
            data=data,
        )

        db.commit()

    except ProfileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    return session


@router.get(
    "/{session_id}",
    response_model=SessionResponse,
)
def read_session(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return get_session(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
        )

    except SessionNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.post(
    "/{session_id}/start",
    response_model=SessionResponse,
)
def activate_session(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        session = start_session(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
        )

        db.commit()

    except SessionNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except InvalidSessionStateError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return session


@router.post(
    "/{session_id}/finish",
    response_model=SessionResponse,
)
def complete_session(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        session = finish_session(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
        )

        db.commit()

    except SessionNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except InvalidSessionStateError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return session