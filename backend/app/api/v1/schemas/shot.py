from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


Coordinate = Annotated[
    Decimal,
    Field(
        max_digits=12,
        decimal_places=4,
        allow_inf_nan=False,
    ),
]

ShotStatus = Literal["active", "false"]

ShotSourceType = Literal["manual", "automatic"]


class ShotCreate(BaseModel):
    """Данные ручного попадания."""

    model_config = ConfigDict(
        extra="forbid",
    )

    x_mm: Coordinate
    y_mm: Coordinate

    calibration_id: UUID | None = None

    shot_time_ms: int | None = Field(
        default=None,
        ge=0,
        le=9223372036854775807,
    )

    hole_diameter_mm: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=3,
        allow_inf_nan=False,
    )

    is_double_hit: bool = False


class ShotUpdate(BaseModel):
    """Допустимые изменения попадания."""

    model_config = ConfigDict(
        extra="forbid",
    )

    x_mm: Coordinate | None = None
    y_mm: Coordinate | None = None

    status: ShotStatus | None = None

    is_double_hit: bool | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        if not self.model_fields_set:
            raise ValueError(
                "At least one field is required"
            )

        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(
                    f"Field {field} cannot be null"
                )

        return self


class ShotResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    series_id: UUID

    calibration_id: UUID | None
    model_version_id: UUID | None
    media_asset_id: UUID | None

    shot_number: int

    x_mm: Decimal
    y_mm: Decimal

    shot_time_ms: int | None

    confidence: Decimal | None
    hole_diameter_mm: Decimal | None

    source_type: ShotSourceType
    status: ShotStatus

    is_double_hit: bool

    created_at: datetime
    updated_at: datetime


class ShotRevisionResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    shot_id: UUID
    user_id: UUID

    revision_number: int

    changed_fields: dict[str, bool]
    previous_values: dict
    new_values: dict

    created_at: datetime