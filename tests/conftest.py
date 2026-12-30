"""Shared pytest fixtures for API and service tests."""

import os

# Configure the application before importing any ``src`` module so that
# ``get_settings()`` caches test-friendly values.
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault(
    "JWT_SECRET_KEY", "test-secret-key-with-at-least-thirty-two-characters"
)
os.environ.setdefault("PASSWORD_HASH_ITERATIONS", "1000")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from src.database import Base, get_db  # noqa: E402
from src.main import create_app  # noqa: E402
from tests.helpers import make_user  # noqa: E402


@pytest.fixture()
def db_engine():
    """Create an isolated in-memory SQLite database for one test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def session_factory(db_engine):
    """Return a session factory bound to the test database."""
    return sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def db_session(session_factory):
    """Yield a database session for arranging test data."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_engine, session_factory):
    """Return a TestClient whose requests use the in-memory database."""
    application = create_app(init_db=False)

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    application.dependency_overrides[get_db] = override_get_db
    with TestClient(application) as test_client:
        yield test_client
    application.dependency_overrides.clear()


@pytest.fixture()
def admin(client, session_factory):
    """An administrator account with an Authorization header."""
    return make_user(client, session_factory, "admin@example.com", role="admin")


@pytest.fixture()
def technician(client, session_factory):
    """A technician account with an Authorization header."""
    return make_user(
        client, session_factory, "technician@example.com", role="technician"
    )


@pytest.fixture()
def other_technician(client, session_factory):
    """A second technician account used for access-control tests."""
    return make_user(client, session_factory, "tech2@example.com", role="technician")


@pytest.fixture()
def member(client, session_factory):
    """A member (student/faculty/staff) account."""
    return make_user(client, session_factory, "member@example.com", role="member")


@pytest.fixture()
def other_member(client, session_factory):
    """A second member account used for access-control tests."""
    return make_user(client, session_factory, "other@example.com", role="member")
