from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=150,
    ),
]

Dimension = Annotated[
    Decimal,
    Field(gt=0, max_digits=10, decimal_places=3),
]

Coordinate = Annotated[
    Decimal,
    Field(max_digits=10, decimal_places=3),
]


class CircleGeometry(BaseModel):
    center_x_mm: Coordinate
    center_y_mm: Coordinate
    radius_mm: Dimension


class TargetZoneCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    geometry_type: Literal["circle"] = "circle"
    geometry: CircleGeometry

    score_value: Decimal = Field(
        ge=0,
        max_digits=8,
        decimal_places=3,
    )

    priority: int = Field(
        default=0,
        ge=0,
        le=2147483647,
    )


class ProfileVersionCreate(BaseModel):
    sheet_width_mm: Dimension
    sheet_height_mm: Dimension

    aim_x_mm: Coordinate
    aim_y_mm: Coordinate

    scoring_mode: Literal[
        "integer", "decimal"
    ] = "integer"

    account_caliber: bool = False

    zones: list[TargetZoneCreate] = Field(
        default_factory=list,
        max_length=100,
    )

    @model_validator(mode="after")
    def validate_profile(self):
        if not (
            0 <= self.aim_x_mm <= self.sheet_width_mm
            and
            0 <= self.aim_y_mm <= self.sheet_height_mm
        ):
            raise ValueError(
                "Aim point must be inside the target sheet"
            )

        if self.scoring_mode == "integer":
            for zone in self.zones:
                if zone.score_value % 1 != 0:
                    raise ValueError(
                        "Integer scoring requires integer scores"
                    )

        return self


class ProfileCreate(BaseModel):
    name: Name

    target_type: str = Field(
        default="custom",
        min_length=1,
        max_length=30,
    )

    version: ProfileVersionCreate


class TargetZoneResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    geometry_type: str
    geometry: dict
    score_value: Decimal
    priority: int


class ProfileVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    profile_id: UUID
    version: int

    sheet_width_mm: Decimal
    sheet_height_mm: Decimal

    aim_x_mm: Decimal
    aim_y_mm: Decimal

    scoring_mode: str
    account_caliber: bool
    coordinate_system: str

    zones: list[TargetZoneResponse]


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID | None
    name: str
    target_type: str
    is_builtin: bool

    versions: list[ProfileVersionResponse]