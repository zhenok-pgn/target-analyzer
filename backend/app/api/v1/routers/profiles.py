from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.api.v1.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from app.api.v1.schemas.profile import (
    ProfileCreate,
    ProfileResponse,
    ProfileVersionCreate,
    ProfileVersionResponse,
)
from app.services.profile_service import (
    ProfileAlreadyExistsError,
    ProfileNotFoundError,
    create_profile,
    create_profile_version,
    get_profile,
    list_profiles,
)


router = APIRouter(
    prefix="/profiles",
    tags=["Target profiles"],
)


@router.get(
    "",
    response_model=list[ProfileResponse],
)
def read_profiles(
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return list_profiles(
        db=db,
        user_id=current_user.id,
    )


@router.post(
    "",
    response_model=ProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_profile(
    data: ProfileCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        profile = create_profile(
            db=db,
            user_id=current_user.id,
            data=data,
        )

        db.commit()

    except ProfileAlreadyExistsError as exc:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail={
                "code": "profile_already_exists",
                "message": str(exc),
            },
        ) from exc

    return profile


@router.get(
    "/{profile_id}",
    response_model=ProfileResponse,
)
def read_profile(
    profile_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return get_profile(
            db=db,
            profile_id=profile_id,
            user_id=current_user.id,
        )

    except ProfileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.post(
    "/{profile_id}/versions",
    response_model=ProfileVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_profile_version(
    profile_id: UUID,
    data: ProfileVersionCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        version = create_profile_version(
            db=db,
            profile_id=profile_id,
            user_id=current_user.id,
            data=data,
        )

        db.commit()

    except ProfileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    return version