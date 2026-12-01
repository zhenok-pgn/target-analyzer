from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.services.analytics_service import (
    MetricsNotAvailableError,
    SeriesNotFoundError,
    calculate_series_metrics,
    get_series_metrics,
)
from app.storage.models.metrics_snapshot import MetricsSnapshot
from app.storage.models.series import Series
from app.storage.models.shot import Shot


@pytest.fixture
def mock_db():
    return MagicMock(spec=Session)


@pytest.fixture
def series():
    return Series(
        id=uuid4(),
        session_id=uuid4(),
        number=1,
        revision=3,
        status="active",
    )


@pytest.fixture
def shots(series):
    coordinates = [
        (0, 0),
        (10, 0),
        (0, 10),
    ]

    return [
        Shot(
            id=uuid4(),
            series_id=series.id,
            shot_number=index,
            x_mm=Decimal(x),
            y_mm=Decimal(y),
            source_type="manual",
            status="active",
        )
        for index, (x, y) in enumerate(
            coordinates,
            start=1,
        )
    ]


def test_calculate_series_metrics(
    mock_db,
    series,
    shots,
):
    mock_db.execute.return_value.scalar_one_or_none.return_value = (
        series
    )

    mock_db.scalars.return_value.all.return_value = shots

    snapshot = calculate_series_metrics(
        db=mock_db,
        series_id=series.id,
    )

    assert isinstance(snapshot, MetricsSnapshot)

    assert snapshot.series_id == series.id
    assert snapshot.session_id is None
    assert snapshot.revision == series.revision

    metrics = snapshot.metrics

    assert metrics["shot_count"] == 3

    assert metrics["mean_x_mm"] == pytest.approx(10 / 3)
    assert metrics["mean_y_mm"] == pytest.approx(10 / 3)

    assert metrics["mean_radius_mm"] == pytest.approx(20 / 3)
    assert metrics["r50_mm"] == pytest.approx(10)

    assert metrics["extreme_spread_mm"] == pytest.approx(
        200 ** 0.5
    )

    assert metrics["displacement_mm"] == pytest.approx(
        (200 / 9) ** 0.5
    )

    assert metrics["azimuth_deg"] == pytest.approx(45)

    assert metrics["std_x_mm"] == pytest.approx(
        (100 / 3) ** 0.5
    )

    assert metrics["std_y_mm"] == pytest.approx(
        (100 / 3) ** 0.5
    )

    covariance = metrics["covariance"]

    assert covariance["variance_x"] == pytest.approx(
        100 / 3
    )

    assert covariance["variance_y"] == pytest.approx(
        100 / 3
    )

    assert covariance["covariance_xy"] == pytest.approx(
        -50 / 3
    )

    mock_db.add.assert_called_once_with(snapshot)
    mock_db.flush.assert_called_once()
    mock_db.commit.assert_not_called()


def test_calculate_metrics_series_not_found(mock_db):
    mock_db.execute.return_value.scalar_one_or_none.return_value = (
        None
    )

    with pytest.raises(SeriesNotFoundError):
        calculate_series_metrics(
            db=mock_db,
            series_id=uuid4(),
        )

    mock_db.add.assert_not_called()


def test_calculate_metrics_without_shots(
    mock_db,
    series,
):
    mock_db.execute.return_value.scalar_one_or_none.return_value = (
        series
    )

    mock_db.scalars.return_value.all.return_value = []

    with pytest.raises(MetricsNotAvailableError):
        calculate_series_metrics(
            db=mock_db,
            series_id=series.id,
        )

    mock_db.add.assert_not_called()


def test_get_series_metrics(mock_db, series):
    snapshot = MetricsSnapshot(
        id=uuid4(),
        series_id=series.id,
        revision=series.revision,
        metrics={"shot_count": 3},
    )

    mock_db.execute.return_value.first.return_value = (
        series.id,
        snapshot,
    )

    result = get_series_metrics(
        db=mock_db,
        series_id=series.id,
    )

    assert result is snapshot

    mock_db.add.assert_not_called()
    mock_db.commit.assert_not_called()


def test_get_metrics_series_not_found(mock_db):
    mock_db.execute.return_value.first.return_value = None

    with pytest.raises(SeriesNotFoundError):
        get_series_metrics(
            db=mock_db,
            series_id=uuid4(),
        )


def test_get_metrics_not_available(mock_db, series):
    mock_db.execute.return_value.first.return_value = (
        series.id,
        None,
    )

    with pytest.raises(MetricsNotAvailableError):
        get_series_metrics(
            db=mock_db,
            series_id=series.id,
        )