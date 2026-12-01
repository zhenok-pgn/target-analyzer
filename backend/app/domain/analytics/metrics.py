from collections.abc import Iterable

import numpy as np

from app.domain.analytics.models import ShotMetrics, ShotPoint


def _extreme_spread(
    xs: np.ndarray,
    ys: np.ndarray,
) -> float:
    """
    Максимальное попарное расстояние
    между попаданиями.
    """

    count = len(xs)

    if count < 2:
        return 0.0

    max_distance = 0.0

    for i in range(count - 1):
        dx = xs[i + 1:] - xs[i]
        dy = ys[i + 1:] - ys[i]

        distances = np.hypot(dx, dy)

        max_distance = max(
            max_distance,
            float(distances.max()),
        )

    return max_distance


def compute_metrics(
    points: Iterable[ShotPoint],
) -> ShotMetrics:
    """
    Рассчитывает статистические характеристики
    группы попаданий.

    Координаты передаются в миллиметрах
    относительно точки прицеливания.
    """

    points = list(points)
    count = len(points)

    if count == 0:
        raise ValueError(
            "At least one point required for metrics"
        )

    # Формирование массивов координат.
    xs = np.array(
        [point.x_mm for point in points],
        dtype=np.float64,
    )

    ys = np.array(
        [point.y_mm for point in points],
        dtype=np.float64,
    )

    # Проверка корректности координат.
    if not (
        np.isfinite(xs).all()
        and np.isfinite(ys).all()
    ):
        raise ValueError(
            "Shot coordinates must be finite"
        )

    # Средняя точка попадания.
    mean_x = float(xs.mean())
    mean_y = float(ys.mean())

    # Выборочные стандартные отклонения.
    std_x = (
        float(xs.std(ddof=1))
        if count > 1
        else 0.0
    )

    std_y = (
        float(ys.std(ddof=1))
        if count > 1
        else 0.0
    )

    # Смещение СТП от точки прицеливания.
    displacement = float(
        np.hypot(mean_x, mean_y)
    )

    # Азимут смещения в градусах.
    azimuth = float(
        np.degrees(
            np.arctan2(mean_y, mean_x)
        )
    )

    # Расстояния от точки прицеливания.
    radii = np.hypot(xs, ys)

    # Средний радиус.
    mean_radius = float(radii.mean())

    # Медианный радиус R50.
    r50 = float(np.median(radii))

    # Максимальное расстояние между попаданиями.
    extreme_spread = _extreme_spread(xs, ys)

    # Ковариационная матрица.
    cov = (
        np.cov(xs, ys)
        if count > 1
        else np.zeros((2, 2))
    )

    covariance = (
        float(cov[0, 0]),
        float(cov[1, 1]),
        float(cov[0, 1]),
    )

    return ShotMetrics(
        shot_count=count,
        mean_x_mm=mean_x,
        mean_y_mm=mean_y,
        std_x_mm=std_x,
        std_y_mm=std_y,
        mean_radius_mm=mean_radius,
        extreme_spread_mm=extreme_spread,
        r50_mm=r50,
        displacement_mm=displacement,
        azimuth_deg=azimuth,
        covariance=covariance,
    )