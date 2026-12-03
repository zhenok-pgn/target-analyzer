from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from app.api.v1.schemas.analytics import (
    MetricsSnapshotResponse,
)
from app.services.analytics_service import (
    MetricsNotAvailableError,
    SeriesNotFoundError,
    get_series_metrics,
)
from app.services.series_service import (
    SeriesNotFoundError as SeriesAccessError,
    get_series,
)


router = APIRouter(
    prefix="/series",
    tags=["Analytics"],
)


@router.get(
    "/{series_id}/metrics",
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

    except (SeriesNotFoundError, SeriesAccessError) as exc:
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