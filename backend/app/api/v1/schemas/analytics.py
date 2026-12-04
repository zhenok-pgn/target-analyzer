from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class CovarianceResponse(BaseModel):
    variance_x: float
    variance_y: float
    covariance_xy: float


class ShotMetricsResponse(BaseModel):
    shot_count: int

    mean_x_mm: float
    mean_y_mm: float

    std_x_mm: float
    std_y_mm: float

    mean_radius_mm: float
    extreme_spread_mm: float
    r50_mm: float

    displacement_mm: float
    azimuth_deg: float

    covariance: CovarianceResponse


class MetricsSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    series_id: UUID
    revision: int
    calculated_at: datetime
    metrics: ShotMetricsResponse

class SessionMetricsSnapshotResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    session_id: UUID

    revision: int
    calculated_at: datetime

    metrics: ShotMetricsResponse