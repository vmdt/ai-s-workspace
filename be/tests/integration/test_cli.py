import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.cli import CommandError
from app.cli.__main__ import main
from app.cli.openapi import write_schema
from app.cli.seed import SAMPLES
from app.core import config
from app.core.config import Settings
from app.db.models import EnrichmentRun, Keyword, User
from app.db.session import Session
from app.main import create_app
from app.services.accounts import authenticate
from app.services.keywords import list_keywords
from app.services.sessions import find_user
from tests.conftest import APP_URL, DATABASE_URL, make_account, make_session

BE_DIR = Path(__file__).resolve().parents[2]
EMAIL = "an@school.test"
PASSWORD_IN_URL = "very-distinct-db-password"
CREATED = r"Created an@school\.test\. Password \(shown once\): ([A-Za-z0-9]{20})\n"


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Keeps a developer's be/.env and database out of these tests.
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("APP_URL", APP_URL)


def users(db: Session) -> int:
    return db.scalars(select(func.count()).select_from(User)).one()


def test_user_create_prints_a_password_that_signs_in(
    db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(["user-create", "--email", EMAIL, "--name", "An"])

    out, err = capsys.readouterr()
    assert (status, err) == (0, "")
    printed = re.fullmatch(CREATED, out)
    assert printed is not None
    assert authenticate(db, EMAIL, printed[1]) is not None


@pytest.mark.parametrize(
    ("email", "message"),
    [
        (EMAIL, "An account with this email already exists."),
        ("not-an-email", "The email is not valid."),
    ],
    ids=["duplicate", "malformed"],
)
def test_user_create_refuses_a_bad_email(
    db: Session, capsys: pytest.CaptureFixture[str], email: str, message: str
) -> None:
    make_account(db, EMAIL)

    status = main(["user-create", "--email", email, "--name", "An"])

    assert status == 1
    assert capsys.readouterr() == ("", f"{message}\n")
    assert users(db) == 1


def test_user_reset_password_replaces_the_password_and_ends_sessions(
    db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    account = make_account(db, EMAIL)
    token = make_session(db, account)
    assert find_user(db, token) is not None

    status = main(["user-reset-password", "--email", EMAIL])

    out, err = capsys.readouterr()
    assert (status, err) == (0, "")
    printed = re.fullmatch(
        r"Reset an@school\.test and ended its sessions\. New password \(shown once\): (\S+)\n", out
    )
    assert printed is not None
    assert find_user(db, token) is None
    assert authenticate(db, EMAIL, account.password) is None
    assert authenticate(db, EMAIL, printed[1]) is not None


def test_user_reset_password_names_an_unknown_email(
    db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(["user-reset-password", "--email", EMAIL])

    assert status == 1
    assert capsys.readouterr() == ("", "No account has this email.\n")


@pytest.mark.parametrize(
    "argv",
    [
        ["user-create", "--email", EMAIL],
        ["user-create", "--email", "", "--name", "An"],
        ["user-reset-password", "--email", EMAIL, "--force"],
        ["user-create", "--em", EMAIL, "--name", "An"],
        ["seed", "now"],
        [],
        ["user-delete"],
    ],
    ids=[
        "missing-option",
        "empty-value",
        "unknown-option",
        "abbreviated-option",
        "stray-argument",
        "no-command",
        "unknown-command",
    ],
)
def test_an_argument_mistake_prints_the_usage_line(
    no_connections: None, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        main(argv)

    assert raised.value.code == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert re.fullmatch(r"Usage: [^\n]+\n", err)


def test_an_unreachable_database_is_one_line_without_the_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    url = f"postgres://app:{PASSWORD_IN_URL}@localhost:1/ai_study_test"
    monkeypatch.setenv("DATABASE_URL", url)

    status = main(["user-create", "--email", EMAIL, "--name", "An"])

    out, err = capsys.readouterr()
    assert (status, out) == (1, "")
    assert re.fullmatch(r"Database error: [^\n]+\n", err)
    assert PASSWORD_IN_URL not in err
    assert "://" not in err


def test_missing_configuration_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL")

    status = main(["user-create", "--email", EMAIL, "--name", "An"])

    assert status == 1
    expected = "Missing or invalid environment variables: DATABASE_URL\n"
    assert capsys.readouterr() == ("", expected)


@pytest.mark.parametrize(
    ("address", "named"),
    [
        ("db.example.com:5433/ai_study_test", "db.example.com"),
        ("localhost:5433/ai_study_test?host=db.example.com", "db.example.com"),
        ("localhost:5433/ai_study_test?hostaddr=192.0.2.1", "192.0.2.1"),
        ("localhost:5433/ai_study_test?service=production", "production"),
    ],
    ids=["host", "host-parameter", "hostaddr-parameter", "service-parameter"],
)
def test_seed_refuses_a_database_that_is_not_local(
    monkeypatch: pytest.MonkeyPatch,
    no_connections: None,
    capsys: pytest.CaptureFixture[str],
    address: str,
    named: str,
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"postgres://app:app@{address}")

    status = main(["seed"])

    assert status == 1
    expected = f'Sample data is only for a local database, not "{named}".\n'
    assert capsys.readouterr() == ("", expected)


def test_seed_can_run_again_and_keeps_other_accounts(
    db: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ENRICHMENT_ENABLED", "true")
    other = make_account(db, "other@school.test")
    db.add(Keyword(user_id=other.id, text="của riêng"))
    db.commit()

    assert main(["seed"]) == 0
    capsys.readouterr()
    assert main(["seed"]) == 0
    out, err = capsys.readouterr()

    assert err == ""
    passwords = dict(line.split("  ") for line in out.splitlines())
    ids = {email: user_id for email, user_id in db.execute(select(User.email, User.id))}
    samples = [email for email, _, _ in SAMPLES]
    assert len(samples) == 2
    assert list(passwords) == samples
    assert sorted(ids) == sorted([*samples, other.email])
    for email, _, texts in SAMPLES:
        assert len(texts) == 4
        assert [keyword.text for keyword in list_keywords(db, ids[email])] == list(texts)
        assert authenticate(db, email, passwords[email]) is not None
    assert [keyword.text for keyword in list_keywords(db, other.id)] == ["của riêng"]
    assert db.scalars(select(func.count()).select_from(Keyword)).one() == 9
    assert db.scalars(select(func.count()).select_from(EnrichmentRun)).one() == 0


def test_export_openapi_checks_the_committed_file_without_configuration(
    monkeypatch: pytest.MonkeyPatch, no_connections: None, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL")
    monkeypatch.delenv("APP_URL")

    status = main(["export-openapi", "--check"])

    assert (status, capsys.readouterr().err) == (0, "")


def test_the_schema_check_fails_for_a_missing_or_stale_file(
    settings: Settings, tmp_path: Path
) -> None:
    path = tmp_path / "openapi.json"
    with pytest.raises(CommandError):
        write_schema(create_app(settings), path, check=True)
    assert not path.exists()

    write_schema(create_app(settings), path)
    write_schema(create_app(settings), path, check=True)
    written = path.read_bytes()

    changed = create_app(settings)

    @changed.get("/api/extra")
    def extra() -> dict[str, uuid.UUID]:
        return {}

    with pytest.raises(CommandError):
        write_schema(changed, path, check=True)
    assert path.read_bytes() == written


def test_the_module_runs_as_a_command(db: Session) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "app.cli", "user-create", "--email", EMAIL, "--name", "An"],
        cwd=BE_DIR,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert (result.returncode, result.stderr) == (0, "")
    assert re.fullmatch(CREATED, result.stdout)
    assert users(db) == 1
