from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.db.models import Base
from app.db.session import Session, make_engine
from app.main import create_app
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
