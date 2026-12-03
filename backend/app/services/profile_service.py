from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.schemas.profile import (
    ProfileCreate,
    ProfileVersionCreate,
)
from app.storage.models import (
    TargetProfile,
    TargetProfileVersion,
    TargetZone,
)


class ProfileNotFoundError(LookupError):
    """Профиль или версия профиля не найдены."""


class ProfileAlreadyExistsError(ValueError):
    """Профиль с таким названием уже существует."""


def profile_access_condition(user_id: UUID):
    return or_(
        TargetProfile.owner_id == user_id,
        TargetProfile.is_builtin.is_(True),
    )


def list_profiles(
    db: Session,
    user_id: UUID,
) -> list[TargetProfile]:

    statement = (
        select(TargetProfile)
        .where(profile_access_condition(user_id))
        .order_by(TargetProfile.name)
    )

    return list(db.scalars(statement).all())


def get_profile(
    db: Session,
    profile_id: UUID,
    user_id: UUID,
) -> TargetProfile:

    statement = select(TargetProfile).where(
        TargetProfile.id == profile_id,
        profile_access_condition(user_id),
    )

    profile = db.scalars(statement).one_or_none()

    if profile is None:
        raise ProfileNotFoundError(
            "Target profile not found"
        )

    return profile


def get_profile_version(
    db: Session,
    profile_version_id: UUID,
    user_id: UUID,
) -> TargetProfileVersion:

    statement = (
        select(TargetProfileVersion)
        .join(TargetProfile)
        .where(
            TargetProfileVersion.id == profile_version_id,
            profile_access_condition(user_id),
        )
    )

    version = db.scalars(statement).one_or_none()

    if version is None:
        raise ProfileNotFoundError(
            "Target profile version not found"
        )

    return version


def _create_version(
    db: Session,
    profile: TargetProfile,
    version_number: int,
    data: ProfileVersionCreate,
) -> TargetProfileVersion:

    version = TargetProfileVersion(
        profile_id=profile.id,
        version=version_number,
        sheet_width_mm=data.sheet_width_mm,
        sheet_height_mm=data.sheet_height_mm,
        aim_x_mm=data.aim_x_mm,
        aim_y_mm=data.aim_y_mm,
        scoring_mode=data.scoring_mode,
        account_caliber=data.account_caliber,
        coordinate_system="sheet_xy_down",
    )

    db.add(version)
    db.flush()

    for zone_data in data.zones:
        zone = TargetZone(
            profile_version_id=version.id,
            name=zone_data.name,
            geometry_type=zone_data.geometry_type,
            geometry={
                "center_x_mm": float(
                    zone_data.geometry.center_x_mm
                ),
                "center_y_mm": float(
                    zone_data.geometry.center_y_mm
                ),
                "radius_mm": float(
                    zone_data.geometry.radius_mm
                ),
            },
            score_value=zone_data.score_value,
            priority=zone_data.priority,
        )

        db.add(zone)

    db.flush()

    return version


def create_profile(
    db: Session,
    user_id: UUID,
    data: ProfileCreate,
) -> TargetProfile:

    profile = TargetProfile(
        owner_id=user_id,
        name=data.name,
        target_type=data.target_type,
        is_builtin=False,
    )

    try:
        with db.begin_nested():
            db.add(profile)
            db.flush()

            _create_version(
                db=db,
                profile=profile,
                version_number=1,
                data=data.version,
            )

    except IntegrityError as exc:
        constraint_name = getattr(
            getattr(exc.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint_name == "uq_target_profiles_owner_name":
            raise ProfileAlreadyExistsError(
                "Target profile already exists"
            ) from exc

        raise

    return profile


def create_profile_version(
    db: Session,
    profile_id: UUID,
    user_id: UUID,
    data: ProfileVersionCreate,
) -> TargetProfileVersion:

    statement = (
        select(TargetProfile)
        .where(
            TargetProfile.id == profile_id,
            TargetProfile.owner_id == user_id,
            TargetProfile.is_builtin.is_(False),
        )
        .with_for_update()
    )

    profile = db.scalars(statement).one_or_none()

    if profile is None:
        raise ProfileNotFoundError(
            "Editable target profile not found"
        )

    last_version = db.scalar(
        select(func.max(TargetProfileVersion.version))
        .where(
            TargetProfileVersion.profile_id == profile.id
        )
    )

    return _create_version(
        db=db,
        profile=profile,
        version_number=(last_version or 0) + 1,
        data=data,
    )