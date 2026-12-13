from uuid import UUID

from pydantic import BaseModel, Field


class ImageComparisonRequest(BaseModel):
    reference_id: UUID
    current_id: UUID

    threshold: int = Field(
        default=30,
        ge=1,
        le=255,
    )

    min_area: int = Field(
        default=20,
        ge=1,
        le=100000,
    )


class ImageComparisonResponse(BaseModel):
    reference_id: UUID
    current_id: UUID

    width: int
    height: int

    region_count: int
    changed_pixels: int
    changed_percent: float

    mae: float
    rmse: float

    visualization_base64: str
    mask_base64: str