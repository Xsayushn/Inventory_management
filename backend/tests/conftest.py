"""Pytest fixtures configuring a clean PostgreSQL database per test session."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import app
from app.seed import seed_database


def _ensure_clean_test_db() -> str:
    """Connect to PostgreSQL inventory_test_db and reset schema cleanly."""
    settings = get_settings()
    test_url = os.environ.get("TEST_DATABASE_URL", settings.test_database_url)
    sync_dsn = test_url.replace("postgresql+psycopg://", "postgresql://")

    # Verify PostgreSQL is reachable
    with psycopg.connect(sync_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
    return test_url


@pytest.fixture(scope="session")
def test_engine() -> Generator[object, None, None]:
    """Create SQLAlchemy engine against live PostgreSQL test database."""
    test_url = _ensure_clean_test_db()
    engine = create_engine(test_url, pool_pre_ping=True, future=True)

    # Isolate ephemeral test QR signing key in backend/.keys/test_qr_ec.pem
    key_path = Path(__file__).resolve().parents[1] / ".keys" / "test_qr_ec.pem"
    os.environ["QR_SIGNING_PRIVATE_KEY_PATH"] = str(key_path)
    get_settings.cache_clear()

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(test_engine: object) -> Generator[Session, None, None]:
    """Provide a freshly seeded PostgreSQL database state for each test."""
    from sqlalchemy.engine import Engine

    assert isinstance(test_engine, Engine)
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )
    session = TestingSessionLocal()
    seed_database(session)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(test_engine: object, db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to the test PostgreSQL session factory."""
    from sqlalchemy.engine import Engine

    assert isinstance(test_engine, Engine)
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    """Authenticate test user and return Bearer headers."""
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
