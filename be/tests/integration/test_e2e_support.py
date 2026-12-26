import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.cli import open_session
from app.db.models import User
from app.db.session import Session
from app.services.accounts import authenticate
from app.services.keywords import list_keywords
from app.services.sessions import renew_session
from tests.conftest import DATABASE_URL, Account, make_session
from tests.support.database import check_database
from tests.support.e2e import main

E2E_URL = "postgres://app:app@localhost:5433/ai_study_e2e"
DAY = 24 * 60 * 60
COMMANDS = [
    ["prepare"],
    ["create-user"],
    ["age-session", "--email", "an@example.test", "--days", "2"],
    ["break-keywords"],
    ["restore-keywords"],
]


@pytest.fixture
def e2e_db(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Session]:
    """A session on the prepared, empty browser-test database."""
    monkeypatch.setenv("DATABASE_URL", E2E_URL)
    assert main(["prepare"]) == 0
    assert json.loads(capsys.readouterr().out) == {}
    address = check_database(E2E_URL, {"ai_study_e2e"}).render_as_string(hide_password=False)
    with open_session(address) as db:
        yield db
    # The session is closed first: an open transaction would block the rename.
    assert main(["restore-keywords"]) == 0


def output(capsys: pytest.CaptureFixture[str], *argv: str) -> Any:
    """Run a command that has to succeed and return the object it prints."""
    status = main(argv)
    out, err = capsys.readouterr()
    assert (status, err) == (0, "")
    return json.loads(out)


def user_id(db: Session, email: str) -> uuid.UUID:
    found = db.scalars(select(User.id).where(User.email == email)).one()
    db.commit()
    return found


@pytest.mark.parametrize(
    "url", [DATABASE_URL, f"{E2E_URL}?dbname=ai_study_test"], ids=["test-database", "dbname"]
)
@pytest.mark.parametrize("argv", COMMANDS, ids=[argv[0] for argv in COMMANDS])
def test_every_command_refuses_another_database(
    monkeypatch: pytest.MonkeyPatch,
    no_connections: None,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    url: str,
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)

    status = main(argv)

    assert status == 1
    expected = "Only these databases can be prepared: ['ai_study_e2e']\n"
    assert capsys.readouterr() == ("", expected)


@pytest.mark.parametrize("argv", COMMANDS, ids=[argv[0] for argv in COMMANDS])
def test_every_command_needs_a_database_address(
    monkeypatch: pytest.MonkeyPatch,
    no_connections: None,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    status = main(argv)

    assert status == 1
    assert capsys.readouterr() == ("", "DATABASE_URL is not set.\n")


def test_create_user_makes_an_account_with_the_keywords_in_order(
    e2e_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    texts = ["<b>đậm</b>", "-dash", "x" * 300]

    created = output(
        capsys, "create-user", "--keyword", texts[0], "--keyword=-dash", "--keyword", texts[2]
    )

    assert set(created) == {"email", "password", "keywords"}
    assert [keyword["text"] for keyword in created["keywords"]] == texts
    assert authenticate(e2e_db, created["email"], created["password"]) is not None
    found = list_keywords(e2e_db, user_id(e2e_db, created["email"]))
    assert [{"id": str(keyword.id), "text": keyword.text} for keyword in found] == (
        created["keywords"]
    )


def test_age_session_makes_a_session_due_for_renewal(
    e2e_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    created = output(capsys, "create-user")
    email = created["email"]
    account = Account(user_id(e2e_db, email), email, created["password"])
    token = make_session(e2e_db, account)

    def age_and_time_left() -> tuple[float, float]:
        row = e2e_db.execute(
            text(
                "select extract(epoch from now() - renewed_at),"
                " extract(epoch from expires_at - now()) from session"
            )
        ).one()
        e2e_db.commit()
        return float(row[0]), float(row[1])

    assert output(capsys, "age-session", "--email", email, "--days", "2") == {"sessions": 1}
    assert age_and_time_left() == pytest.approx((2 * DAY, 5 * DAY), abs=60)

    assert renew_session(e2e_db, token)
    assert age_and_time_left() == pytest.approx((0, 7 * DAY), abs=60)


def test_age_session_refuses_an_account_without_sessions(
    e2e_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    email = output(capsys, "create-user")["email"]

    status = main(["age-session", "--email", email, "--days", "2"])

    assert status == 1
    assert capsys.readouterr() == ("", "This account has no sessions.\n")


def test_keywords_can_be_broken_and_restored(
    e2e_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    created = output(capsys, "create-user", "--keyword", "một")
    owner = user_id(e2e_db, created["email"])

    assert output(capsys, "break-keywords") == {}
    with pytest.raises(ProgrammingError):
        list_keywords(e2e_db, owner)
    e2e_db.rollback()

    assert output(capsys, "restore-keywords") == {}
    assert output(capsys, "restore-keywords") == {}
    assert [keyword.text for keyword in list_keywords(e2e_db, owner)] == ["một"]


def test_prepare_repairs_a_broken_table(
    e2e_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    assert output(capsys, "break-keywords") == {}

    assert output(capsys, "prepare") == {}

    assert list_keywords(e2e_db, uuid.uuid4()) == []
