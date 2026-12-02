from dataclasses import replace
from uuid import uuid4

import pytest

from app import security


@pytest.fixture
def jwt_settings(monkeypatch):
    test_settings = replace(
        security.settings,
        jwt_secret_key="test_secret_key_" * 4,
    )

    monkeypatch.setattr(
        security,
        "settings",
        test_settings,
    )


def test_password_hashing():
    password = "TestPassword123"

    password_hash = security.hash_password(
        password
    )

    assert password_hash != password

    assert security.verify_password(
        password,
        password_hash,
    )


def test_invalid_password():
    password_hash = security.hash_password(
        "CorrectPassword123"
    )

    assert not security.verify_password(
        "WrongPassword",
        password_hash,
    )


def test_access_token(jwt_settings):
    user_id = uuid4()

    token = security.create_access_token(
        user_id
    )

    result = security.decode_access_token(
        token
    )

    assert result == user_id


def test_invalid_token(jwt_settings):
    with pytest.raises(
        security.InvalidTokenError
    ):
        security.decode_access_token(
            "invalid-token"
        )


def test_expired_token(
    jwt_settings,
    monkeypatch,
):
    expired_settings = replace(
        security.settings,
        jwt_access_token_expire_minutes=-1,
    )

    monkeypatch.setattr(
        security,
        "settings",
        expired_settings,
    )

    token = security.create_access_token(
        uuid4()
    )

    with pytest.raises(
        security.InvalidTokenError
    ):
        security.decode_access_token(token)