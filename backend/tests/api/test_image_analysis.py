import sys
from base64 import b64decode
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user
from app.api.v1.routers.image_analysis import router
from app.services.media_service import MediaNotFoundError
from app.storage.database import get_db
from app.storage.models.user import User

sys.path.insert(
    0,
    str(Path(__file__).parents[1] / "domain" / "image_processing"),
)

from test_pipeline import (  # noqa: E402
    HOLES,
    distort,
    make_reference,
    shoot,
)


MODULE = "app.api.v1.routers.image_analysis"


def write_png(path: Path, image: np.ndarray) -> Path:
    assert cv2.imwrite(str(path), image)
    return path


@pytest.fixture
def files(tmp_path):
    reference = make_reference()
    current = distort(shoot(reference, HOLES))

    return {
        "reference": write_png(tmp_path / "reference.png", reference),
        "current": write_png(tmp_path / "current.png", current),
    }


@pytest.fixture
def setup(monkeypatch, files):
    reference_id = uuid4()
    current_id = uuid4()

    paths = {
        reference_id: files["reference"],
        current_id: files["current"],
    }

    profile = SimpleNamespace(
        sheet_width_mm=200,
        sheet_height_mm=140,
        aim_x_mm=100,
        aim_y_mm=70,
    )

    session = SimpleNamespace(
        status="processing",
        profile_version=profile,
        caliber_mm=None,
    )

    def get_media_file(db, session_id, asset_id, user_id, root):
        if asset_id not in paths:
            raise MediaNotFoundError("Media asset not found")

        return SimpleNamespace(asset_type="image"), paths[asset_id]

    monkeypatch.setattr(
        f"{MODULE}.get_session",
        MagicMock(return_value=session),
    )

    monkeypatch.setattr(
        f"{MODULE}.get_media_file",
        get_media_file,
    )

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    user = User(
        id=uuid4(),
        login="test_user",
        password_hash="hash",
        is_active=True,
    )

    app.dependency_overrides[get_db] = (
        lambda: MagicMock(spec=Session)
    )
    app.dependency_overrides[get_current_user] = lambda: user

    with TestClient(app) as client:
        yield SimpleNamespace(
            client=client,
            session=session,
            paths=paths,
            reference_id=reference_id,
            current_id=current_id,
            url=f"/api/v1/sessions/{uuid4()}/image-analysis",
        )

    app.dependency_overrides.clear()


def request(setup, **extra):
    return setup.client.post(
        setup.url,
        json={
            "reference_id": str(setup.reference_id),
            "current_id": str(setup.current_id),
            **extra,
        },
    )


def decode_png(value: str) -> np.ndarray:
    data = np.frombuffer(b64decode(value), np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_UNCHANGED)


def test_analysis_returns_shots_metrics_and_images(setup):
    response = request(setup)

    assert response.status_code == 200

    body = response.json()

    assert len(body["shots"]) == len(HOLES)
    assert body["metrics"]["shot_count"] == len(HOLES)
    assert body["scale_source"] == "sheet"

    for expected_x, expected_y in HOLES:
        assert min(
            np.hypot(
                shot["x_mm"] - expected_x,
                shot["y_mm"] - expected_y,
            )
            for shot in body["shots"]
        ) < 1.5

    overlay = decode_png(body["overlay_base64"])
    mask = decode_png(body["mask_base64"])
    aligned = decode_png(body["aligned_base64"])

    assert overlay.shape == (body["height"], body["width"], 3)
    assert mask.shape == (body["height"], body["width"])
    assert aligned.shape == (body["height"], body["width"])


def test_bullet_diameter_defaults_to_session_caliber(setup):
    setup.session.caliber_mm = 7.62

    body = request(setup).json()

    assert body["shots"][0]["radius_mm"] == pytest.approx(3.81)


def test_explicit_bullet_diameter_wins(setup):
    setup.session.caliber_mm = 7.62

    body = request(setup, bullet_diameter_mm=5.6).json()

    assert body["shots"][0]["radius_mm"] == pytest.approx(2.8)


def test_closed_session_is_rejected(setup):
    setup.session.status = "completed"

    assert request(setup).status_code == 409


def test_unknown_image_returns_404(setup):
    response = setup.client.post(
        setup.url,
        json={
            "reference_id": str(uuid4()),
            "current_id": str(setup.current_id),
        },
    )

    assert response.status_code == 404


def test_alignment_failure_returns_422(setup, tmp_path):
    setup.paths[setup.current_id] = write_png(
        tmp_path / "flat.png",
        np.full((700, 1000, 3), 128, np.uint8),
    )

    response = request(setup)

    assert response.status_code == 422
    assert "совместить" in response.json()["detail"]


@pytest.mark.parametrize(
    "extra",
    [
        {"mm_per_pixel": 0},
        {"min_hole_diameter_mm": 10, "max_hole_diameter_mm": 5},
        {"min_circularity": 1.5},
        {"unknown": 1},
    ],
)
def test_invalid_parameters_are_rejected(setup, extra):
    assert request(setup, **extra).status_code == 422
