from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.analytics import ShotPoint, compute_metrics
from app.storage.models.series import Series
from app.storage.models.shot import Shot
from app.storage.models.metrics_snapshot import MetricsSnapshot


class SeriesNotFoundError(LookupError):
    """Серия не найдена."""


class MetricsNotAvailableError(LookupError):
    """Актуальные метрики серии отсутствуют."""


def calculate_series_metrics(
    db: Session,
    series_id: UUID,
) -> MetricsSnapshot:
    """
    Рассчитывает метрики серии и сохраняет
    снимок результатов в базе данных.
    """

    # Получение и блокировка серии
    series = db.execute(
        select(Series)
        .where(Series.id == series_id)
        .with_for_update()
    ).scalar_one_or_none()

    if series is None:
        raise SeriesNotFoundError(
            f"Series {series_id} not found"
        )

    # Получение только действительных попаданий
    shots = db.scalars(
        select(Shot)
        .where(
            Shot.series_id == series_id,
            Shot.status == "active",
        )
        .order_by(Shot.shot_number)
    ).all()

    if not shots:
        raise MetricsNotAvailableError(
            f"Series {series_id} has no active shots"
        )

    # Преобразование ORM-моделей в доменные объекты
    points = [
        ShotPoint(
            x_mm=float(shot.x_mm),
            y_mm=float(shot.y_mm),
        )
        for shot in shots
    ]

    # Расчёт статистических характеристик
    metrics = compute_metrics(points)

    variance_x, variance_y, covariance_xy = (
        metrics.covariance
    )

    # Формирование данных для хранения в JSONB
    metrics_data = {
        "shot_count": metrics.shot_count,
        "mean_x_mm": metrics.mean_x_mm,
        "mean_y_mm": metrics.mean_y_mm,
        "std_x_mm": metrics.std_x_mm,
        "std_y_mm": metrics.std_y_mm,
        "mean_radius_mm": metrics.mean_radius_mm,
        "extreme_spread_mm": metrics.extreme_spread_mm,
        "r50_mm": metrics.r50_mm,
        "displacement_mm": metrics.displacement_mm,
        "azimuth_deg": metrics.azimuth_deg,
        "covariance": {
            "variance_x": variance_x,
            "variance_y": variance_y,
            "covariance_xy": covariance_xy,
        },
    }

    # Создание снимка метрик текущей ревизии
    snapshot = MetricsSnapshot(
        series_id=series.id,
        session_id=None,
        revision=series.revision,
        metrics=metrics_data,
    )

    db.add(snapshot)
    db.flush()

    return snapshot


def get_series_metrics(
    db: Session,
    series_id: UUID,
) -> MetricsSnapshot:
    """
    Возвращает последний актуальный снимок
    метрик серии без повторного расчёта.
    """

    statement = (
        select(Series.id, MetricsSnapshot)
        .outerjoin(
            MetricsSnapshot,
            (MetricsSnapshot.series_id == Series.id)
            & (MetricsSnapshot.revision == Series.revision),
        )
        .where(Series.id == series_id)
        .order_by(
            MetricsSnapshot.calculated_at.desc(),
            MetricsSnapshot.id.desc(),
        )
        .limit(1)
    )

    result = db.execute(statement).first()

    if result is None:
        raise SeriesNotFoundError(
            f"Series {series_id} not found"
        )

    _, snapshot = result

    if snapshot is None:
        raise MetricsNotAvailableError(
            f"Metrics for series {series_id} "
            "are not available"
        )

    return snapshot