from typing import Annotated

from fastapi import (
    Depends,
    HTTPException,
    status,
)
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from sqlalchemy.orm import Session

from app.security import (
    InvalidTokenError,
    decode_access_token,
)
from app.services.auth_service import get_user_by_id
from app.storage.database import get_db
from app.storage.models.user import User


bearer_scheme = HTTPBearer(
    auto_error=False,
)


DatabaseSession = Annotated[
    Session,
    Depends(get_db),
]


def unauthorized_exception() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={
            "code": "unauthorized",
            "message": "Authentication required",
        },
        headers={
            "WWW-Authenticate": "Bearer",
        },
    )


def get_current_user(
    db: DatabaseSession,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> User:
    """Возвращает авторизованного пользователя."""

    if credentials is None:
        raise unauthorized_exception()

    try:
        user_id = decode_access_token(
            credentials.credentials
        )

    except InvalidTokenError as exc:
        raise unauthorized_exception() from exc

    user = get_user_by_id(
        db=db,
        user_id=user_id,
    )

    if user is None or not user.is_active:
        raise unauthorized_exception()

    return user


CurrentUser = Annotated[
    User,
    Depends(get_current_user),
]