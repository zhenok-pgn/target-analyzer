from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ShotPoint:
    """Координаты попадания относительно точки прицеливания."""

    x_mm: float
    y_mm: float


@dataclass(frozen=True, slots=True)
class ShotMetrics:
    """Статистические характеристики группы попаданий."""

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

    # Дисперсия по X, дисперсия по Y, ковариация XY.
    covariance: tuple[float, float, float]