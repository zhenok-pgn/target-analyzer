from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


PixelCoordinate = Annotated[
    Decimal,
    Field(
        ge=0,
        max_digits=12,
        decimal_places=3,
        allow_inf_nan=False,
    ),
]


class CalibrationPointCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    pixel_x: PixelCoordinate
    pixel_y: PixelCoordinate


class CalibrationCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    points: list[CalibrationPointCreate] = Field(
        min_length=4,
        max_length=4,
    )


class CalibrationPointResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    point_number: int

    pixel_x: Decimal
    pixel_y: Decimal


class CalibrationResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    session_id: UUID
    version: int

    h11: Decimal
    h12: Decimal
    h13: Decimal

    h21: Decimal
    h22: Decimal
    h23: Decimal

    h31: Decimal
    h32: Decimal
    h33: Decimal

    mm_per_pixel: Decimal
    calibration_error: Decimal

    created_at: datetime

    points: list[CalibrationPointResponse]

    @field_validator("points")
    @classmethod
    def sort_points(
        cls,
        points: list[CalibrationPointResponse],
    ) -> list[CalibrationPointResponse]:

        return sorted(
            points,
            key=lambda point: point.point_number,
        )