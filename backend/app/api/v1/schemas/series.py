from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SeriesCreate(BaseModel):
    planned_shots: int | None = Field(
        default=None,
        gt=0,
        le=2147483647,
    )


class SeriesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID

    number: int
    planned_shots: int | None

    status: Literal[
        "created",
        "active",
        "completed",
        "cancelled",
    ]

    revision: int

    started_at: datetime | None
    finished_at: datetime | None

    created_at: datetime
    updated_at: datetime