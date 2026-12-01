from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.v1.schemas.analytics import (
    MetricsSnapshotResponse,
)
from app.services.analytics_service import (
    MetricsNotAvailableError,
    SeriesNotFoundError,
    get_series_metrics,
)
from app.storage.database import get_db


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
    db: Annotated[Session, Depends(get_db)],
) -> MetricsSnapshotResponse:
    """Получение актуальных метрик серии."""

    try:
        snapshot = get_series_metrics(
            db=db,
            series_id=series_id,
        )

    except SeriesNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "series_not_found",
                "message": str(exc),
            },
        ) from exc

    except MetricsNotAvailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "metrics_not_available",
                "message": str(exc),
            },
        ) from exc

    return MetricsSnapshotResponse.model_validate(
        snapshot
    )