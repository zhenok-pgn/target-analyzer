from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api.v1.schemas.shot import (
    ShotCreate,
    ShotUpdate,
)
from app.services import shot_service
from app.services.analytics_service import (
    MetricsNotAvailableError,
    get_series_metrics,
    get_session_metrics,
)
from app.services.series_service import (
    SeriesNotFoundError,
    cancel_series,
    create_series,
    finish_series,
    start_series,
)
from app.services.shot_service import (
    create_shot,
    update_shot,
    list_shots,
    list_shot_revisions,
)
from app.storage.models import (
    MetricsSnapshot,
    Series,
    ShootingSession,
    Shot,
    TargetProfile,
    TargetProfileVersion,
    User,
)


@pytest.fixture
def active_series(db):

    user = User(
        login=f"test_{uuid4().hex}",
        password_hash="test_hash",
        is_active=True,
    )

    db.add(user)
    db.flush()

    profile = TargetProfile(
        owner_id=user.id,
        name="Test target",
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
        name="Test session",
        source_type="browser",
        status="processing",
        revision=0,
    )

    db.add(session)
    db.flush()

    series = Series(
        session_id=session.id,
        number=1,
        planned_shots=10,
        status="active",
        revision=0,
    )

    db.add(series)
    db.flush()

    return user, session, series


def test_create_shot(
    db,
    active_series,
):
    user, session, series = active_series

    shot = create_shot(
        db=db,
        series_id=series.id,
        user_id=user.id,
        data=ShotCreate(
            x_mm=Decimal("2"),
            y_mm=Decimal("3"),
        ),
    )

    assert shot.id is not None
    assert shot.series_id == series.id
    assert shot.shot_number == 1
    assert shot.status == "active"
    assert shot.source_type == "manual"

    assert series.revision == 1
    assert session.revision == 1

    revisions = list_shot_revisions(
        db=db,
        series_id=series.id,
        shot_id=shot.id,
        user_id=user.id,
    )

    assert len(revisions) == 1
    assert revisions[0].revision_number == 1
    assert revisions[0].previous_values == {}

    series_snapshot = get_series_metrics(
        db=db,
        series_id=series.id,
    )

    session_snapshot = get_session_metrics(
        db=db,
        session_id=session.id,
    )

    assert series_snapshot.revision == 1
    assert session_snapshot.revision == 1

    assert series_snapshot.metrics["shot_count"] == 1
    assert session_snapshot.metrics["shot_count"] == 1


def test_update_shot_and_noop(
    db,
    active_series,
):
    user, session, series = active_series

    shot = create_shot(
        db=db,
        series_id=series.id,
        user_id=user.id,
        data=ShotCreate(
            x_mm=Decimal("2"),
            y_mm=Decimal("3"),
        ),
    )

    updated = update_shot(
        db=db,
        series_id=series.id,
        shot_id=shot.id,
        user_id=user.id,
        data=ShotUpdate(
            x_mm=Decimal("5"),
        ),
    )

    assert updated.x_mm == Decimal("5")
    assert updated.y_mm == Decimal("3")

    assert series.revision == 2
    assert session.revision == 2

    revisions = list_shot_revisions(
        db=db,
        series_id=series.id,
        shot_id=shot.id,
        user_id=user.id,
    )

    assert len(revisions) == 2

    last_revision = revisions[-1]

    assert last_revision.changed_fields == {
        "x_mm": True,
    }

    assert Decimal(
        last_revision.previous_values["x_mm"]
    ) == Decimal("2")

    assert Decimal(
        last_revision.new_values["x_mm"]
    ) == Decimal("5")

    update_shot(
        db=db,
        series_id=series.id,
        shot_id=shot.id,
        user_id=user.id,
        data=ShotUpdate(
            x_mm=Decimal("5"),
        ),
    )

    assert series.revision == 2
    assert session.revision == 2

    revisions = list_shot_revisions(
        db=db,
        series_id=series.id,
        shot_id=shot.id,
        user_id=user.id,
    )

    assert len(revisions) == 2

    snapshot_count = db.scalar(
        select(func.count())
        .select_from(MetricsSnapshot)
        .where(
            MetricsSnapshot.series_id == series.id
        )
    )

    assert snapshot_count == 2


def test_exclude_and_restore_last_shot(
    db,
    active_series,
):
    user, session, series = active_series

    shot = create_shot(
        db=db,
        series_id=series.id,
        user_id=user.id,
        data=ShotCreate(
            x_mm=Decimal("1"),
            y_mm=Decimal("1"),
        ),
    )

    update_shot(
        db=db,
        series_id=series.id,
        shot_id=shot.id,
        user_id=user.id,
        data=ShotUpdate(
            status="false",
        ),
    )

    assert series.revision == 2
    assert session.revision == 2

    assert list_shots(
        db=db,
        series_id=series.id,
        user_id=user.id,
    ) == []

    all_shots = list_shots(
        db=db,
        series_id=series.id,
        user_id=user.id,
        include_false=True,
    )

    assert len(all_shots) == 1
    assert all_shots[0].status == "false"

    with pytest.raises(MetricsNotAvailableError):
        get_series_metrics(
            db=db,
            series_id=series.id,
        )

    with pytest.raises(MetricsNotAvailableError):
        get_session_metrics(
            db=db,
            session_id=session.id,
        )

    update_shot(
        db=db,
        series_id=series.id,
        shot_id=shot.id,
        user_id=user.id,
        data=ShotUpdate(
            status="active",
        ),
    )

    assert series.revision == 3
    assert session.revision == 3

    snapshot = get_series_metrics(
        db=db,
        series_id=series.id,
    )

    assert snapshot.revision == 3
    assert snapshot.metrics["shot_count"] == 1


def test_cancel_series_updates_session_metrics(
    db,
    active_series,
):
    user, session, first_series = active_series

    create_shot(
        db=db,
        series_id=first_series.id,
        user_id=user.id,
        data=ShotCreate(
            x_mm=Decimal("1"),
            y_mm=Decimal("1"),
        ),
    )

    finish_series(
        db=db,
        series_id=first_series.id,
        user_id=user.id,
    )

    second_series = create_series(
        db=db,
        session_id=session.id,
        user_id=user.id,
    )

    start_series(
        db=db,
        series_id=second_series.id,
        user_id=user.id,
    )

    create_shot(
        db=db,
        series_id=second_series.id,
        user_id=user.id,
        data=ShotCreate(
            x_mm=Decimal("2"),
            y_mm=Decimal("2"),
        ),
    )

    snapshot = get_session_metrics(
        db=db,
        session_id=session.id,
    )

    assert snapshot.metrics["shot_count"] == 2

    previous_revision = session.revision

    cancel_series(
        db=db,
        series_id=second_series.id,
        user_id=user.id,
    )

    assert second_series.status == "cancelled"
    assert session.revision == previous_revision + 1

    snapshot = get_session_metrics(
        db=db,
        session_id=session.id,
    )

    assert snapshot.revision == session.revision
    assert snapshot.metrics["shot_count"] == 1

    cancelled_snapshot = get_series_metrics(
        db=db,
        series_id=second_series.id,
    )

    assert cancelled_snapshot.metrics["shot_count"] == 1


def test_shot_access_denied(
    db,
    active_series,
):
    user, session, series = active_series

    another_user = User(
        login=f"test_{uuid4().hex}",
        password_hash="test_hash",
        is_active=True,
    )

    db.add(another_user)
    db.flush()

    with pytest.raises(SeriesNotFoundError):
        create_shot(
            db=db,
            series_id=series.id,
            user_id=another_user.id,
            data=ShotCreate(
                x_mm=Decimal("1"),
                y_mm=Decimal("1"),
            ),
        )

    assert series.revision == 0
    assert session.revision == 0


def test_rollback_after_metrics_error(
    db,
    active_series,
    monkeypatch,
):
    user, session, series = active_series

    user_id = user.id
    session_id = session.id
    series_id = series.id

    # Фиксируем исходное состояние внутри
    # тестовой транзакционной инфраструктуры.
    db.commit()

    def fail_session_metrics(*args, **kwargs):
        raise RuntimeError(
            "Simulated analytics failure"
        )

    monkeypatch.setattr(
        shot_service,
        "refresh_session_metrics",
        fail_session_metrics,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated analytics failure",
    ):
        create_shot(
            db=db,
            series_id=series_id,
            user_id=user_id,
            data=ShotCreate(
                x_mm=Decimal("1"),
                y_mm=Decimal("1"),
            ),
        )

    # Имитируем откат на уровне API.
    db.rollback()

    restored_series = db.get(
        Series,
        series_id,
    )

    restored_session = db.get(
        ShootingSession,
        session_id,
    )

    assert restored_series.revision == 0
    assert restored_session.revision == 0

    shot_count = db.scalar(
        select(func.count())
        .select_from(Shot)
        .where(
            Shot.series_id == series_id
        )
    )

    assert shot_count == 0

    snapshot_count = db.scalar(
        select(func.count())
        .select_from(MetricsSnapshot)
        .where(
            MetricsSnapshot.series_id == series_id
        )
    )

    assert snapshot_count == 0