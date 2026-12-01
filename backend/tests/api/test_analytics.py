from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.v1.routers.analytics import router
from app.services.analytics_service import (
    MetricsNotAvailableError,
    SeriesNotFoundError,
)
from app.storage.database import get_db
from app.storage.models.metrics_snapshot import MetricsSnapshot


@pytest.fixture
def client():
    app = FastAPI()

    app.include_router(
        router,
        prefix="/api/v1",
    )

    app.dependency_overrides[get_db] = (
        lambda: MagicMock(spec=Session)
    )

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def snapshot():
    return MetricsSnapshot(
        id=uuid4(),
        series_id=uuid4(),
        revision=3,
        calculated_at=datetime.now(timezone.utc),
        metrics={
            "shot_count": 1,
            "mean_x_mm": 0.0,
            "mean_y_mm": 0.0,
            "std_x_mm": 0.0,
            "std_y_mm": 0.0,
            "mean_radius_mm": 0.0,
            "extreme_spread_mm": 0.0,
            "r50_mm": 0.0,
            "displacement_mm": 0.0,
            "azimuth_deg": 0.0,
            "covariance": {
                "variance_x": 0.0,
                "variance_y": 0.0,
                "covariance_xy": 0.0,
            },
        },
    )


def test_read_series_metrics(
    client,
    snapshot,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.api.v1.routers.analytics.get_series_metrics",
        MagicMock(return_value=snapshot),
    )

    response = client.get(
        f"/api/v1/series/{snapshot.series_id}/metrics"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["id"] == str(snapshot.id)
    assert data["series_id"] == str(snapshot.series_id)
    assert data["revision"] == 3
    assert data["metrics"] == snapshot.metrics


def test_read_metrics_series_not_found(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.api.v1.routers.analytics.get_series_metrics",
        MagicMock(
            side_effect=SeriesNotFoundError(
                "Series not found"
            )
        ),
    )

    response = client.get(
        f"/api/v1/series/{uuid4()}/metrics"
    )

    assert response.status_code == 404

    assert response.json()["detail"]["code"] == (
        "series_not_found"
    )


def test_read_metrics_not_available(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.api.v1.routers.analytics.get_series_metrics",
        MagicMock(
            side_effect=MetricsNotAvailableError(
                "Metrics not available"
            )
        ),
    )

    response = client.get(
        f"/api/v1/series/{uuid4()}/metrics"
    )

    assert response.status_code == 404

    assert response.json()["detail"]["code"] == (
        "metrics_not_available"
    )


def test_read_metrics_invalid_uuid(client):
    response = client.get(
        "/api/v1/series/invalid-uuid/metrics"
    )

    assert response.status_code == 422