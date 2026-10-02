import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

# Force test-safe env BEFORE importing app settings
os.environ["APP_ENV"] = "test"
# Use in-memory SQLite for tests to avoid index conflicts and ensure clean state
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.api.deps import get_db
from app.db.base import Base
from app.db.session import engine, SessionLocal as TestingSessionLocal
from app.main import app


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="function", autouse=True)
def setup_test_db():
    """Ensure clean state for each test by dropping and creating all tables."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    app.dependency_overrides[get_db] = override_get_db

    yield

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """Provide a database session for tests."""
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="function")
def client() -> Generator[TestClient, None, None]:
    """Provide a test client for tests."""
    with TestClient(app) as c:
        yield c
