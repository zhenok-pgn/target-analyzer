from contextlib import contextmanager
from collections.abc import Iterator
from uuid import UUID

from fastapi import (
    APIRouter,
    HTTPException,
    status,
)
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from app.api.v1.schemas.shot import (
    ShotCreate,
    ShotUpdate,
    ShotResponse,
    ShotRevisionResponse,
)
from app.services.series_service import (
    SeriesNotFoundError,
)
from app.services.session_service import (
    SessionNotFoundError,
)
from app.services.shot_service import (
    ShotNotFoundError,
    InvalidShotStateError,
    InvalidCalibrationError,
    create_shot,
    update_shot,
    get_shot,
    list_shots,
    list_shot_revisions,
)


router = APIRouter(
    prefix="/series/{series_id}/shots",
    tags=["Shots"],
)


NOT_FOUND_ERRORS = (
    SeriesNotFoundError,
    SessionNotFoundError,
    ShotNotFoundError,
)


@contextmanager
def _operation(
    db: Session,
    *,
    write: bool = False,
) -> Iterator[None]:
    """
    Преобразует прикладные исключения
    в HTTP-ошибки и управляет транзакцией.
    """

    try:
        yield

        if write:
            db.commit()

    except NOT_FOUND_ERRORS as exc:
        if write:
            db.rollback()

        raise HTTPException(
            status_code=404,
            detail={
                "code": "resource_not_found",
                "message": str(exc),
            },
        ) from exc

    except InvalidShotStateError as exc:
        if write:
            db.rollback()

        raise HTTPException(
            status_code=409,
            detail={
                "code": "invalid_shot_state",
                "message": str(exc),
            },
        ) from exc

    except InvalidCalibrationError as exc:
        if write:
            db.rollback()

        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_calibration",
                "message": str(exc),
            },
        ) from exc

    except Exception:
        if write:
            db.rollback()

        raise


@router.get(
    "",
    response_model=list[ShotResponse],
)
def read_shots(
    series_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
    include_false: bool = False,
):
    with _operation(db):
        return list_shots(
            db=db,
            series_id=series_id,
            user_id=current_user.id,
            include_false=include_false,
        )


@router.post(
    "",
    response_model=ShotResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_shot(
    series_id: UUID,
    data: ShotCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    with _operation(db, write=True):
        return create_shot(
            db=db,
            series_id=series_id,
            user_id=current_user.id,
            data=data,
        )


@router.get(
    "/{shot_id}",
    response_model=ShotResponse,
)
def read_shot(
    series_id: UUID,
    shot_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    with _operation(db):
        return get_shot(
            db=db,
            series_id=series_id,
            shot_id=shot_id,
            user_id=current_user.id,
        )


@router.patch(
    "/{shot_id}",
    response_model=ShotResponse,
)
def edit_shot(
    series_id: UUID,
    shot_id: UUID,
    data: ShotUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    with _operation(db, write=True):
        return update_shot(
            db=db,
            series_id=series_id,
            shot_id=shot_id,
            user_id=current_user.id,
            data=data,
        )


@router.get(
    "/{shot_id}/revisions",
    response_model=list[ShotRevisionResponse],
)
def read_shot_revisions(
    series_id: UUID,
    shot_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    with _operation(db):
        return list_shot_revisions(
            db=db,
            series_id=series_id,
            shot_id=shot_id,
            user_id=current_user.id,
        )