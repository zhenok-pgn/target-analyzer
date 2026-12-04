import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.storage.models import Base

from dotenv import load_dotenv

load_dotenv()

@pytest.fixture(scope="session")
def test_engine():
    database_url = os.getenv("TEST_DATABASE_URL")

    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    engine = create_engine(database_url)

    if engine.url.get_backend_name() != "postgresql":
        engine.dispose()
        pytest.fail("Tests require PostgreSQL")

    if engine.url.database != "target_analyzer_test":
        engine.dispose()
        pytest.fail("A dedicated test database is required")

    Base.metadata.create_all(bind=engine)

    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db(test_engine):
    connection = test_engine.connect()
    transaction = connection.begin()

    session = Session(
        bind=connection,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield session
    finally:
        session.close()

        if transaction.is_active:
            transaction.rollback()

        connection.close()