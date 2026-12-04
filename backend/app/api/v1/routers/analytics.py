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
from app.api.v1.schemas.analytics import (
    MetricsSnapshotResponse,
    SessionMetricsSnapshotResponse,
)
from app.services.analytics_service import (
    MetricsNotAvailableError,
    SeriesNotFoundError,
    SessionNotFoundError as AnalyticsSessionNotFoundError,
    get_series_metrics,
    get_session_metrics,
)
from app.services.series_service import (
    SeriesNotFoundError as SeriesAccessError,
    get_series,
)
from app.services.session_service import (
    SessionNotFoundError,
    get_session,
)


router = APIRouter(
    tags=["Analytics"],
)


@router.get(
    "/series/{series_id}/metrics",
    response_model=MetricsSnapshotResponse,
    status_code=status.HTTP_200_OK,
)
def read_series_metrics(
    series_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> MetricsSnapshotResponse:

    try:
        get_series(
            db=db,
            series_id=series_id,
            user_id=current_user.id,
        )

        snapshot = get_series_metrics(
            db=db,
            series_id=series_id,
        )

    except (
        SeriesNotFoundError,
        SeriesAccessError,
    ) as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "series_not_found",
                "message": "Series not found",
            },
        ) from exc

    except MetricsNotAvailableError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "metrics_not_available",
                "message": str(exc),
            },
        ) from exc

    return MetricsSnapshotResponse.model_validate(
        snapshot
    )


@router.get(
    "/sessions/{session_id}/metrics",
    response_model=SessionMetricsSnapshotResponse,
    status_code=status.HTTP_200_OK,
)
def read_session_metrics(
    session_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> SessionMetricsSnapshotResponse:

    try:
        get_session(
            db=db,
            session_id=session_id,
            user_id=current_user.id,
        )

        snapshot = get_session_metrics(
            db=db,
            session_id=session_id,
        )

    except (
        SessionNotFoundError,
        AnalyticsSessionNotFoundError,
    ) as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "session_not_found",
                "message": "Session not found",
            },
        ) from exc

    except MetricsNotAvailableError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "metrics_not_available",
                "message": str(exc),
            },
        ) from exc

    return (
        SessionMetricsSnapshotResponse.model_validate(
            snapshot
        )
    )