import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

import psycopg
import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.db.models import Base
from app.db.session import Session, make_engine
from app.main import create_app
from app.services.accounts import authenticate, create_account
from app.services.sessions import create_session
from tests.support.database import prepare_database

DATABASE_URL = "postgres://app:app@localhost:5433/ai_study_test"
APP_URL = "http://app.test"


@pytest.fixture(scope="session")
def settings() -> Settings:
    prepare_database(DATABASE_URL)
    return Settings(database_url=DATABASE_URL, app_url=APP_URL, _env_file=None)


@pytest.fixture(scope="session")
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def db(settings: Settings) -> Iterator[Session]:
    """A session on empty tables. It commits for real, so the app sees the same rows."""
    engine = make_engine(settings.database_url)
    tables = ", ".join(f'"{name}"' for name in Base.metadata.tables)
    with engine.begin() as connection:
        connection.execute(text(f"truncate {tables}"))
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(
        app, base_url=APP_URL, headers={"Origin": APP_URL}, raise_server_exceptions=False
    ) as test_client:
        yield test_client


@dataclass(frozen=True)
class Account:
    id: uuid.UUID
    email: str
    password: str


def make_account(
    db: Session, email: str = "learner@example.test", name: str = "Learner"
) -> Account:
    created = create_account(db, email, name)
    return Account(created.user_id, email, created.password)


def make_session(db: Session, account: Account) -> str:
    """Sign in without HTTP, so that no attempt is counted. Returns the token."""
    verified = authenticate(db, account.email, account.password)
    assert verified is not None
    token = create_session(db, verified)
    assert token is not None
    return token


@pytest.fixture
def no_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail the test if anything tries to connect to a database."""

    def connect(*args: object, **kwargs: object) -> None:
        # Not an Exception, so a command cannot catch it and report it as its own failure.
        pytest.fail("a database connection was attempted")

    monkeypatch.setattr(psycopg, "connect", connect)


@pytest.fixture
def verifications(monkeypatch: pytest.MonkeyPatch) -> list[str | bytes]:
    """The hashes the password hasher was asked to verify against, one per call."""
    calls: list[str | bytes] = []
    verify = PasswordHasher.verify

    def spy(self: PasswordHasher, hash: str | bytes, password: str | bytes) -> Literal[True]:
        calls.append(hash)
        return verify(self, hash, password)

    monkeypatch.setattr(PasswordHasher, "verify", spy)
    return calls
