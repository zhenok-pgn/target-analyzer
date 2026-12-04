from decimal import Decimal
from uuid import uuid4

import numpy as np
import pytest

from sqlalchemy import func, select

from app.api.v1.schemas.calibration import (
    CalibrationCreate,
)
from app.domain.calibration import (
    InvalidGeometryError,
    project_points,
)
from app.services.calibration_service import (
    CalibrationNotFoundError,
    InvalidCalibrationStateError,
    calibration_matrix,
    create_calibration,
    get_calibration,
    get_latest_calibration,
    list_calibrations,
)
from app.services.session_service import (
    SessionNotFoundError,
)
from app.storage.models import (
    Calibration,
    CalibrationPoint,
    ShootingSession,
    TargetProfile,
    TargetProfileVersion,
    User,
)


@pytest.fixture
def calibration_session(db):

    user = User(
        login=f"test_{uuid4().hex}",
        password_hash="test_hash",
        is_active=True,
    )

    db.add(user)
    db.flush()

    profile = TargetProfile(
        owner_id=user.id,
        name="Calibration test",
        target_type="custom",
        is_builtin=False,
    )

    db.add(profile)
    db.flush()

    version = TargetProfileVersion(
        profile_id=profile.id,
        version=1,
        sheet_width_mm=Decimal("200"),
        sheet_height_mm=Decimal("200"),
        aim_x_mm=Decimal("100"),
        aim_y_mm=Decimal("100"),
        scoring_mode="integer",
        account_caliber=False,
        coordinate_system="sheet_xy_down",
    )

    db.add(version)
    db.flush()

    session = ShootingSession(
        user_id=user.id,
        profile_version_id=version.id,
        name="Calibration test session",
        source_type="browser",
        status="created",
        revision=0,
    )

    db.add(session)
    db.flush()

    return user, session


@pytest.fixture
def calibration_data():

    return CalibrationCreate(
        points=[
            {
                "pixel_x": 100,
                "pixel_y": 100,
            },
            {
                "pixel_x": 500,
                "pixel_y": 100,
            },
            {
                "pixel_x": 500,
                "pixel_y": 500,
            },
            {
                "pixel_x": 100,
                "pixel_y": 500,
            },
        ]
    )


def test_create_calibration(
    db,
    calibration_session,
    calibration_data,
):
    user, session = calibration_session

    calibration = create_calibration(
        db=db,
        session_id=session.id,
        user_id=user.id,
        data=calibration_data,
    )

    assert calibration.id is not None
    assert calibration.version == 1

    assert calibration.mm_per_pixel == Decimal(
        "0.5"
    )

    assert len(calibration.points) == 4
    assert session.revision == 0

    calibration_id = calibration.id
    session_id = session.id
    user_id = user.id

    db.expunge_all()

    restored = get_calibration(
        db=db,
        session_id=session_id,
        calibration_id=calibration_id,
        user_id=user_id,
    )

    assert len(restored.points) == 4

    assert sorted(
        point.point_number
        for point in restored.points
    ) == [1, 2, 3, 4]

    matrix = calibration_matrix(
        restored
    )

    projected = project_points(
        matrix,
        np.array(
            [
                [100, 100],
                [500, 500],
            ],
            dtype=np.float64,
        ),
    )

    np.testing.assert_allclose(
        projected,
        [
            [0, 0],
            [200, 200],
        ],
        atol=1e-6,
    )


def test_calibration_versioning(
    db,
    calibration_session,
    calibration_data,
):
    user, session = calibration_session

    first = create_calibration(
        db=db,
        session_id=session.id,
        user_id=user.id,
        data=calibration_data,
    )

    second_data = CalibrationCreate(
        points=[
            {"pixel_x": 100, "pixel_y": 100},
            {"pixel_x": 600, "pixel_y": 100},
            {"pixel_x": 600, "pixel_y": 600},
            {"pixel_x": 100, "pixel_y": 600},
        ]
    )

    second = create_calibration(
        db=db,
        session_id=session.id,
        user_id=user.id,
        data=second_data,
    )

    assert first.version == 1
    assert second.version == 2

    assert first.id != second.id

    assert first.mm_per_pixel == Decimal(
        "0.5"
    )

    assert second.mm_per_pixel == Decimal(
        "0.4"
    )

    latest = get_latest_calibration(
        db=db,
        session_id=session.id,
        user_id=user.id,
    )

    assert latest.id == second.id

    calibrations = list_calibrations(
        db=db,
        session_id=session.id,
        user_id=user.id,
    )

    assert [
        item.version
        for item in calibrations
    ] == [2, 1]

    point_count = db.scalar(
        select(func.count())
        .select_from(CalibrationPoint)
        .where(
            CalibrationPoint.calibration_id.in_(
                [first.id, second.id]
            )
        )
    )

    assert point_count == 8


def test_invalid_geometry_not_saved(
    db,
    calibration_session,
):
    user, session = calibration_session

    data = CalibrationCreate(
        points=[
            {"pixel_x": 100, "pixel_y": 100},
            {"pixel_x": 100, "pixel_y": 100},
            {"pixel_x": 500, "pixel_y": 500},
            {"pixel_x": 100, "pixel_y": 500},
        ]
    )

    with pytest.raises(InvalidGeometryError):
        create_calibration(
            db=db,
            session_id=session.id,
            user_id=user.id,
            data=data,
        )

    count = db.scalar(
        select(func.count())
        .select_from(Calibration)
        .where(
            Calibration.session_id == session.id
        )
    )

    assert count == 0


def test_calibration_access_denied(
    db,
    calibration_session,
    calibration_data,
):
    user, session = calibration_session

    other_user = User(
        login=f"test_{uuid4().hex}",
        password_hash="test_hash",
        is_active=True,
    )

    db.add(other_user)
    db.flush()

    with pytest.raises(SessionNotFoundError):
        create_calibration(
            db=db,
            session_id=session.id,
            user_id=other_user.id,
            data=calibration_data,
        )


def test_latest_calibration_not_found(
    db,
    calibration_session,
):
    user, session = calibration_session

    with pytest.raises(CalibrationNotFoundError):
        get_latest_calibration(
            db=db,
            session_id=session.id,
            user_id=user.id,
        )


def test_completed_session_cannot_be_calibrated(
    db,
    calibration_session,
    calibration_data,
):
    user, session = calibration_session

    session.status = "completed"

    db.flush()

    with pytest.raises(
        InvalidCalibrationStateError
    ):
        create_calibration(
            db=db,
            session_id=session.id,
            user_id=user.id,
            data=calibration_data,
        )