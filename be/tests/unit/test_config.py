from pathlib import Path

import pytest

from app.core import config
from app.core.config import ConfigError, load_settings

PASSWORD = "s3cret-password"
VALID = {
    "DATABASE_URL": f"postgres://app:{PASSWORD}@db.test:5432/study",
    "APP_URL": "http://app.test",
}
PREFIX = "Missing or invalid environment variables: "


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Keeps a developer's be/.env out of these tests.
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    for name, value in VALID.items():
        monkeypatch.setenv(name, value)


def error_message() -> str:
    with pytest.raises(ConfigError) as raised:
        load_settings()
    # A chained validation error could show a value in a traceback.
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    return str(raised.value)


def test_valid_values_load() -> None:
    settings = load_settings()

    assert settings.database_url == f"postgresql+psycopg://app:{PASSWORD}@db.test:5432/study"
    assert settings.app_url == "http://app.test"


@pytest.mark.parametrize("value", [None, ""], ids=["missing", "empty"])
@pytest.mark.parametrize("name", list(VALID))
def test_a_missing_or_empty_variable_is_named(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)

    message = error_message()

    assert message == PREFIX + name
    for given in VALID.values():
        assert given not in message
    assert PASSWORD not in message


def test_both_invalid_variables_are_named_without_their_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = f"mysql://app:{PASSWORD}@db.test/study"
    app_url = "ftp://hidden-host.test"
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("APP_URL", app_url)

    message = error_message()

    assert message == PREFIX + "DATABASE_URL, APP_URL"
    for given in (database_url, app_url, PASSWORD, "hidden-host"):
        assert given not in message


@pytest.mark.parametrize(
    "address",
    [
        "mysql://app:pw@db.test/study",
        "sqlite:///study.db",
        "postgresql+asyncpg://app:pw@db.test/study",
        "db.test:5432/study",
    ],
)
def test_a_non_postgres_address_is_refused(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    monkeypatch.setenv("DATABASE_URL", address)

    assert error_message() == PREFIX + "DATABASE_URL"


@pytest.mark.parametrize(
    ("address", "origin"),
    [
        ("http://app.test/", "http://app.test"),
        ("http://APP.Test:80/some/path/?q=1", "http://app.test"),
        ("https://App.Test:443/login", "https://app.test"),
        ("http://app.test:3000/", "http://app.test:3000"),
        ("https://app.test:80", "https://app.test:80"),
    ],
)
def test_app_url_is_reduced_to_its_origin(
    monkeypatch: pytest.MonkeyPatch, address: str, origin: str
) -> None:
    monkeypatch.setenv("APP_URL", address)

    assert load_settings().app_url == origin


def test_repr_hides_the_database_password() -> None:
    assert PASSWORD not in repr(load_settings())
