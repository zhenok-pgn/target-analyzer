from uuid import UUID

from fastapi import (
    APIRouter,
    HTTPException,
    status,
)

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from app.api.v1.schemas.calibration import (
    CalibrationCreate,
    CalibrationResponse,
)
from app.domain.calibration import (
    InvalidGeometryError,
)
from app.services.calibration_service import (
    CalibrationNotFoundError,
    CalibrationPrecisionError,
    InvalidCalibrationStateError,
    create_calibration,
    get_calibration,
    get_latest_calibration,
    list_calibrations,
)
from app.services.session_service import (
    SessionNotFoundError,
)


router = APIRouter(
    prefix="/sessions/{session_id}/calibrations",
    tags=["Calibration"],
)


NOT_FOUND_ERRORS = (
    SessionNotFoundError,
    CalibrationNotFoundError,
)


@router.post(
    "",
    response_model=CalibrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_calibration(
    session_id: UUID,
    data: CalibrationCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        calibration = create_calibration(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
            data=data,
        )

        response = (
            CalibrationResponse.model_validate(
                calibration
            )
        )

        db.commit()

        return response

    except NOT_FOUND_ERRORS as exc:
        db.rollback()

        raise HTTPException(
            status_code=404,
            detail={
                "code": "resource_not_found",
                "message": str(exc),
            },
        ) from exc

    except InvalidCalibrationStateError as exc:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail={
                "code": "invalid_calibration_state",
                "message": str(exc),
            },
        ) from exc

    except (
        InvalidGeometryError,
        CalibrationPrecisionError,
    ) as exc:
        db.rollback()

        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_calibration",
                "message": str(exc),
            },
        ) from exc

    except Exception:
        db.rollback()
        raise


@router.get(
    "",
    response_model=list[CalibrationResponse],
)
def read_calibrations(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return list_calibrations(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
        )

    except NOT_FOUND_ERRORS as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.get(
    "/latest",
    response_model=CalibrationResponse,
)
def read_latest_calibration(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return get_latest_calibration(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
        )

    except NOT_FOUND_ERRORS as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.get(
    "/{calibration_id}",
    response_model=CalibrationResponse,
)
def read_calibration(
    session_id: UUID,
    calibration_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return get_calibration(
            db=db,
            session_id=session_id,
            calibration_id=calibration_id,
            user_id=current_user.id,
        )

    except NOT_FOUND_ERRORS as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc