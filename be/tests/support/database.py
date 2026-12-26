from collections.abc import Set
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, inspect, make_url, text

from app.db.session import make_engine

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
ALLOWED_DATABASES = frozenset({"ai_study_test", "ai_study_e2e"})


def check_database(url: str, allowed: Set[str]) -> URL:
    """Return the address for psycopg, or raise if it names a database that is not allowed."""
    target = make_url(url).set(drivername="postgresql+psycopg")
    # A `dbname` query parameter would override the name checked here.
    if target.database not in allowed or "dbname" in target.query:
        raise ValueError(f"Only these databases can be prepared: {sorted(allowed)}")
    return target


def prepare_database(url: str) -> None:
    """Create the database if it is missing, then migrate it to the latest version.

    Tables left by the old TypeScript backend are dropped, so only test databases are accepted.
    """
    target = check_database(url, ALLOWED_DATABASES)

    server = make_engine(target.set(database="postgres").render_as_string(hide_password=False))
    try:
        with server.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            exists = connection.scalar(
                text("select 1 from pg_database where datname = :name"), {"name": target.database}
            )
            if not exists:
                connection.execute(text(f'create database "{target.database}"'))
    finally:
        server.dispose()

    address = target.render_as_string(hide_password=False)
    engine = make_engine(address)
    try:
        with engine.begin() as connection:
            tables = inspect(connection).get_table_names(schema="public")
            if tables and "alembic_version" not in tables:
                connection.execute(text("drop schema public cascade"))
                connection.execute(text("create schema public"))
    finally:
        engine.dispose()

    config = Config(ALEMBIC_INI)
    config.attributes["database_url"] = address
    command.upgrade(config, "head")
