from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
)

from app.config import settings


password_hasher = PasswordHasher()


class InvalidTokenError(ValueError):
    """Некорректный или просроченный токен."""


def hash_password(password: str) -> str:
    """Создаёт хеш пароля с использованием Argon2id."""

    return password_hasher.hash(password)


def verify_password(
    password: str,
    password_hash: str,
) -> bool:
    """Проверяет соответствие пароля сохранённому хешу."""

    try:
        return password_hasher.verify(
            password_hash,
            password,
        )

    except (VerificationError, InvalidHashError):
        return False


def get_jwt_secret() -> str:
    """Возвращает настроенный секретный ключ."""

    if len(settings.jwt_secret_key.encode("utf-8")) < 32:
        raise RuntimeError(
            "JWT_SECRET_KEY must contain at least 32 bytes"
        )

    return settings.jwt_secret_key


def create_access_token(user_id: UUID) -> str:
    """Создаёт JWT access-токен пользователя."""

    now = datetime.now(timezone.utc)

    expires_at = now + timedelta(
        minutes=settings.jwt_access_token_expire_minutes,
    )

    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": expires_at,
        "type": "access",
    }

    return jwt.encode(
        payload,
        get_jwt_secret(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> UUID:
    """Проверяет JWT и возвращает идентификатор пользователя."""

    try:
        payload = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[settings.jwt_algorithm],
            options={
                "require": [
                    "sub",
                    "iat",
                    "exp",
                    "type",
                ],
            },
        )

        if payload["type"] != "access":
            raise InvalidTokenError(
                "Invalid token type"
            )

        return UUID(payload["sub"])

    except (
        jwt.InvalidTokenError,
        ValueError,
        TypeError,
        KeyError,
    ) as exc:
        raise InvalidTokenError(
            "Invalid or expired access token"
        ) from exc