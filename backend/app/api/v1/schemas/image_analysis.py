from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


class ImageAnalysisRequest(BaseModel):
    """Параметры анализа фотографии мишени по эталону."""

    model_config = ConfigDict(
        extra="forbid",
    )

    reference_id: UUID
    current_id: UUID

    # Масштаб эталона, мм на пиксель. Если не задан,
    # определяется по рамке листа и размерам профиля.
    mm_per_pixel: float | None = Field(
        default=None,
        gt=0,
        le=100,
        allow_inf_nan=False,
    )

    # Если не задан, берётся калибр сессии (или 9 мм).
    bullet_diameter_mm: float | None = Field(
        default=None,
        gt=0,
        le=50,
        allow_inf_nan=False,
    )

    min_hole_diameter_mm: float = Field(
        default=2.0,
        gt=0,
        le=100,
        allow_inf_nan=False,
    )

    max_hole_diameter_mm: float = Field(
        default=30.0,
        gt=0,
        le=200,
        allow_inf_nan=False,
    )

    min_circularity: float = Field(
        default=0.6,
        ge=0,
        le=1,
        allow_inf_nan=False,
    )

    min_intensity_drop: float = Field(
        default=8.0,
        ge=0,
        le=255,
        allow_inf_nan=False,
    )

    @model_validator(mode="after")
    def validate_diameters(self):
        if self.max_hole_diameter_mm <= self.min_hole_diameter_mm:
            raise ValueError(
                "Maximum hole diameter must be greater "
                "than the minimum"
            )

        return self


class DetectedShotResponse(BaseModel):
    number: int

    # Миллиметры относительно точки прицеливания, ось Y вниз.
    x_mm: float
    y_mm: float

    # Пиксели возвращаемых изображений.
    x_px: float
    y_px: float

    radius_mm: float
    confidence: float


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


class ImageAnalysisResponse(BaseModel):
    reference_id: UUID
    current_id: UUID

    # Размер возвращаемых изображений (рабочее разрешение).
    width: int
    height: int

    mm_per_pixel: float
    scale_source: str

    alignment_method: str
    alignment_inliers: int

    shots: list[DetectedShotResponse]
    metrics: ShotMetricsResponse | None

    notes: list[str]

    overlay_base64: str
    mask_base64: str
    aligned_base64: str
