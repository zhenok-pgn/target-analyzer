from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

from app.api.v1.dependencies import get_current_user
from app.services.series_service import (
    SeriesNotFoundError as SeriesAccessError,
)
from app.storage.models.user import User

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
def client(monkeypatch):
    app = FastAPI()

    app.include_router(
        router,
        prefix="/api/v1",
    )

    test_user = User(
        id=uuid4(),
        login="test_user",
        password_hash="test_hash",
        is_active=True,
    )

    app.dependency_overrides[get_db] = (
        lambda: MagicMock(spec=Session)
    )

    app.dependency_overrides[get_current_user] = (
        lambda: test_user
    )

    monkeypatch.setattr(
        "app.api.v1.routers.analytics.get_series",
        MagicMock(return_value=None),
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

def test_read_metrics_without_authorization(
    client,
):
    client.app.dependency_overrides.pop(
        get_current_user
    )

    response = client.get(
        f"/api/v1/series/{uuid4()}/metrics"
    )

    assert response.status_code == 401

def test_read_metrics_access_denied(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.api.v1.routers.analytics.get_series",
        MagicMock(
            side_effect=SeriesAccessError(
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

def test_read_session_metrics(
    client,
    snapshot,
    monkeypatch,
):
    session_id = uuid4()

    session_snapshot = MetricsSnapshot(
        id=uuid4(),
        series_id=None,
        session_id=session_id,
        revision=3,
        calculated_at=datetime.now(timezone.utc),
        metrics=snapshot.metrics,
    )

    monkeypatch.setattr(
        "app.api.v1.routers.analytics.get_session",
        MagicMock(return_value=None),
    )

    monkeypatch.setattr(
        "app.api.v1.routers.analytics.get_session_metrics",
        MagicMock(return_value=session_snapshot),
    )

    response = client.get(
        f"/api/v1/sessions/{session_id}/metrics"
    )

    assert response.status_code == 200

    result = response.json()

    assert result["session_id"] == str(session_id)
    assert result["revision"] == 3
    assert result["metrics"] == snapshot.metrics