from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from app.domain.sources import InvalidFrameError
from app.services.media_service import (
    MediaNotFoundError,
    get_media_asset,
    get_media_file,
    list_media_assets,
    save_image,
)
from app.services.session_service import (
    SessionNotFoundError,
)
from app.storage.models import (
    ShootingSession,
    TargetProfile,
    TargetProfileVersion,
    User,
)


@pytest.fixture
def media_session(db):

    user = User(
        login=f"test_{uuid4().hex}",
        password_hash="test_hash",
        is_active=True,
    )

    db.add(user)
    db.flush()

    profile = TargetProfile(
        owner_id=user.id,
        name="Media test",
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
        name="Media test session",
        source_type="browser",
        status="created",
        revision=0,
    )

    db.add(session)
    db.flush()

    return user, session


@pytest.fixture
def image_bytes():

    buffer = BytesIO()

    Image.new(
        "RGB",
        (320, 240),
        color="white",
    ).save(
        buffer,
        format="PNG",
    )

    return buffer.getvalue()


def test_save_image(
    db,
    tmp_path,
    media_session,
    image_bytes,
):
    user, session = media_session

    asset, frame = save_image(
        db=db,
        session_id=session.id,
        user_id=user.id,
        data=image_bytes,
        original_filename="test.png",
        root=tmp_path,
    )

    assert asset.id is not None
    assert asset.session_id == session.id
    assert asset.asset_type == "image"
    assert asset.mime_type == "image/png"
    assert asset.size_bytes == len(image_bytes)

    assert asset.sha256 == sha256(
        image_bytes
    ).hexdigest()

    assert frame.width == 320
    assert frame.height == 240

    path = tmp_path / asset.storage_path

    assert path.is_file()
    assert path.read_bytes() == image_bytes

    asset_id = asset.id
    session_id = session.id
    user_id = user.id

    db.expunge_all()

    restored = get_media_asset(
        db=db,
        session_id=session_id,
        asset_id=asset_id,
        user_id=user_id,
    )

    assert restored.sha256 == sha256(
        image_bytes
    ).hexdigest()


def test_list_media(
    db,
    tmp_path,
    media_session,
    image_bytes,
):
    user, session = media_session

    for index in range(2):

        save_image(
            db=db,
            session_id=session.id,
            user_id=user.id,
            data=image_bytes,
            original_filename=f"image_{index}.png",
            root=tmp_path,
        )

    assets = list_media_assets(
        db=db,
        session_id=session.id,
        user_id=user.id,
    )

    assert len(assets) == 2

    assert assets[0].id != assets[1].id


def test_invalid_image_not_saved(
    db,
    tmp_path,
    media_session,
):
    user, session = media_session

    with pytest.raises(InvalidFrameError):

        save_image(
            db=db,
            session_id=session.id,
            user_id=user.id,
            data=b"invalid image",
            original_filename="image.png",
            root=tmp_path,
        )

    assert list_media_assets(
        db=db,
        session_id=session.id,
        user_id=user.id,
    ) == []

    assert not list(
        tmp_path.rglob("*.png")
    )


def test_media_access_denied(
    db,
    tmp_path,
    media_session,
    image_bytes,
):
    user, session = media_session

    asset, _ = save_image(
        db=db,
        session_id=session.id,
        user_id=user.id,
        data=image_bytes,
        original_filename="test.png",
        root=tmp_path,
    )

    other_user = User(
        login=f"test_{uuid4().hex}",
        password_hash="test_hash",
        is_active=True,
    )

    db.add(other_user)
    db.flush()

    with pytest.raises(SessionNotFoundError):

        get_media_file(
            db=db,
            session_id=session.id,
            asset_id=asset.id,
            user_id=other_user.id,
            root=tmp_path,
        )


def test_missing_media_file(
    db,
    tmp_path,
    media_session,
    image_bytes,
):
    user, session = media_session

    asset, _ = save_image(
        db=db,
        session_id=session.id,
        user_id=user.id,
        data=image_bytes,
        original_filename="test.png",
        root=tmp_path,
    )

    path = tmp_path / asset.storage_path

    path.unlink()

    with pytest.raises(MediaNotFoundError):

        get_media_file(
            db=db,
            session_id=session.id,
            asset_id=asset.id,
            user_id=user.id,
            root=tmp_path,
        )