from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from app.api.v1.schemas.series import (
    SeriesCreate,
    SeriesResponse,
)
from app.services.series_service import (
    InvalidSeriesStateError,
    SeriesNotFoundError,
    cancel_series,
    create_series,
    finish_series,
    get_series,
    list_series,
    start_series,
)
from app.services.session_service import SessionNotFoundError


router = APIRouter(tags=["Series"])


@router.get(
    "/sessions/{session_id}/series",
    response_model=list[SeriesResponse],
)
def read_session_series(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return list_series(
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
    "/sessions/{session_id}/series",
    response_model=SeriesResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_series(
    session_id: UUID,
    data: SeriesCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        series = create_series(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
            planned_shots=data.planned_shots,
        )

        db.commit()

    except SessionNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except InvalidSeriesStateError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return series


@router.get(
    "/series/{series_id}",
    response_model=SeriesResponse,
)
def read_series(
    series_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return get_series(
            db=db,
            series_id=series_id,
            user_id=current_user.id,
        )

    except SeriesNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.post(
    "/series/{series_id}/start",
    response_model=SeriesResponse,
)
def activate_series(
    series_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        series = start_series(
            db=db,
            series_id=series_id,
            user_id=current_user.id,
        )

        db.commit()

    except (SeriesNotFoundError, SessionNotFoundError) as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except InvalidSeriesStateError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return series


@router.post(
    "/series/{series_id}/finish",
    response_model=SeriesResponse,
)
def complete_series(
    series_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        series = finish_series(
            db=db,
            series_id=series_id,
            user_id=current_user.id,
        )

        db.commit()

    except (SeriesNotFoundError, SessionNotFoundError) as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except InvalidSeriesStateError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return series


@router.post(
    "/series/{series_id}/cancel",
    response_model=SeriesResponse,
)
def abort_series(
    series_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        series = cancel_series(
            db=db,
            series_id=series_id,
            user_id=current_user.id,
        )

        db.commit()

    except (SeriesNotFoundError, SessionNotFoundError) as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except InvalidSeriesStateError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return series