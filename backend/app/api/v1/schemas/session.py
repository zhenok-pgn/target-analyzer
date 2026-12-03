from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)


SourceType = Literal[
    "browser",
    "file",
    "image",
    "scan",
    "rtsp",
]


class SessionCreate(BaseModel):
    profile_version_id: UUID

    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=200,
        ),
    ]

    source_type: SourceType = "browser"

    source_params: dict | None = None

    weapon_description: str | None = Field(
        default=None,
        max_length=255,
    )

    caliber_mm: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=3,
    )

    distance_m: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )

    conditions: dict | None = None
    notes: str | None = None


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    profile_version_id: UUID

    name: str
    source_type: SourceType
    source_params: dict | None

    weapon_description: str | None
    caliber_mm: Decimal | None
    distance_m: Decimal | None

    conditions: dict | None
    notes: str | None

    status: str
    revision: int

    started_at: datetime | None
    finished_at: datetime | None
    archived_at: datetime | None

    created_at: datetime
    updated_at: datetime