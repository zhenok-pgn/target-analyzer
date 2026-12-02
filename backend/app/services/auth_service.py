from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.security import (
    hash_password,
    verify_password,
)
from app.storage.models.user import User


class UserAlreadyExistsError(ValueError):
    """Пользователь с таким логином уже существует."""


class InvalidCredentialsError(ValueError):
    """Некорректные данные для авторизации."""


def get_user_by_id(
    db: Session,
    user_id: UUID,
) -> User | None:
    """Получает пользователя по идентификатору."""

    return db.get(User, user_id)


def get_user_by_login(
    db: Session,
    login: str,
) -> User | None:
    """Получает пользователя по логину."""

    statement = select(User).where(
        func.lower(User.login)
        == func.lower(login.strip())
    )

    return db.execute(
        statement
    ).scalar_one_or_none()


def register_user(
    db: Session,
    login: str,
    password: str,
) -> User:
    """Регистрирует нового пользователя."""

    login = login.strip()

    existing_user = get_user_by_login(
        db=db,
        login=login,
    )

    if existing_user is not None:
        raise UserAlreadyExistsError(
            "User with this login already exists"
        )

    user = User(
        login=login,
        password_hash=hash_password(password),
        is_active=True,
    )

    try:
        with db.begin_nested():
            db.add(user)
            db.flush()

    except IntegrityError as exc:
        constraint_name = getattr(
            getattr(exc.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint_name == "uq_users_login_lower":
            raise UserAlreadyExistsError(
                "User with this login already exists"
            ) from exc

        raise

    return user


def authenticate_user(
    db: Session,
    login: str,
    password: str,
) -> User:
    """Проверяет учётные данные пользователя."""

    user = get_user_by_login(
        db=db,
        login=login,
    )

    if user is None:
        raise InvalidCredentialsError(
            "Invalid login or password"
        )

    if not verify_password(
        password=password,
        password_hash=user.password_hash,
    ):
        raise InvalidCredentialsError(
            "Invalid login or password"
        )

    if not user.is_active:
        raise InvalidCredentialsError(
            "Invalid login or password"
        )

    return user