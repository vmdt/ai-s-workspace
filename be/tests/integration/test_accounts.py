from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import QueuePool, func, select

from app.db.models import User, UserSession
from app.db.session import Session, make_engine, make_session_factory, ping
from app.services.accounts import (
    AccountError,
    CreatedAccount,
    authenticate,
    create_account,
    reset_password,
)
from app.services.rate_limit import allow_attempt
from app.services.sessions import create_session, delete_session, find_user, renew_session
from tests.conftest import DATABASE_URL, Account, make_account, make_session

INVALID_EMAIL = "The email is not valid."


def users(db: Session) -> list[tuple[str, str, str]]:
    rows = db.execute(select(User.email, User.name, User.password_hash).order_by(User.email)).all()
    db.commit()
    return [(row.email, row.name, row.password_hash) for row in rows]


def test_a_new_account_authenticates_with_its_password(db: Session) -> None:
    account = make_account(db)

    verified = authenticate(db, account.email, account.password)

    assert verified is not None
    assert verified.user.id == account.id
    assert verified.user.email == account.email
    assert verified.user.name == "Learner"


def test_two_accounts_get_different_passwords(db: Session) -> None:
    first = make_account(db, "first@example.test")
    second = make_account(db, "second@example.test")

    assert first.password != second.password


def test_the_email_and_name_are_tidied(db: Session) -> None:
    create_account(db, "  Learner@Example.TEST \n", "  An Learner  ")

    [(email, name, _)] = users(db)
    assert (email, name) == ("learner@example.test", "An Learner")


@pytest.mark.parametrize("email", ["learner@example.test", " LEARNER@Example.Test "])
def test_a_used_email_is_refused(db: Session, email: str) -> None:
    make_account(db)
    before = users(db)

    with pytest.raises(AccountError) as refused:
        create_account(db, email, "Someone else")

    assert refused.value.code == "EMAIL_TAKEN"
    assert str(refused.value) == "An account with this email already exists."
    assert users(db) == before


def test_simultaneous_creations_with_one_email_give_one_account(db: Session) -> None:
    attempts = 6
    start = Barrier(attempts, timeout=10)

    def create(_: int) -> str:
        with Session(db.get_bind()) as session:
            start.wait()
            try:
                create_account(session, "learner@example.test", "Learner")
            except AccountError as error:
                return error.code
            return "CREATED"

    with ThreadPoolExecutor(attempts) as pool:
        outcomes = sorted(pool.map(create, range(attempts)))

    assert outcomes == ["CREATED"] + ["EMAIL_TAKEN"] * (attempts - 1)
    assert len(users(db)) == 1


@pytest.mark.parametrize(
    "email",
    ["abc", "a@b", "", "a b@example.test", "a" * 249 + "@ab.vn", "a@exam\nple.test"],
    ids=["no-at", "no-dot", "empty", "space", "too-long", "line-break"],
)
def test_an_invalid_email_is_refused(db: Session, email: str) -> None:
    with pytest.raises(AccountError) as refused:
        create_account(db, email, "Learner")

    assert refused.value.code == "INVALID_EMAIL"
    assert str(refused.value) == INVALID_EMAIL
    assert users(db) == []


def test_an_email_of_254_characters_is_accepted(db: Session) -> None:
    create_account(db, "a" * 248 + "@ab.vn", "Learner")

    assert len(users(db)) == 1


@pytest.mark.parametrize("name", ["", "  \t\n "], ids=["empty", "blank"])
def test_an_empty_name_is_refused(db: Session, name: str) -> None:
    with pytest.raises(AccountError) as refused:
        create_account(db, "learner@example.test", name)

    assert refused.value.code == "INVALID_NAME"
    assert str(refused.value) == "The name is empty."
    assert users(db) == []


def test_a_reset_replaces_the_password_and_signs_out_only_that_user(db: Session) -> None:
    mine = make_account(db, "mine@example.test")
    other = make_account(db, "other@example.test")
    my_tokens = [make_session(db, mine), make_session(db, mine)]
    other_token = make_session(db, other)

    password = reset_password(db, " MINE@example.test ")

    assert password != mine.password
    assert authenticate(db, mine.email, mine.password) is None
    assert authenticate(db, mine.email, password) is not None
    assert authenticate(db, other.email, other.password) is not None
    assert [find_user(db, token) for token in my_tokens] == [None, None]
    survivor = find_user(db, other_token)
    assert survivor is not None
    assert survivor.id == other.id
    assert db.execute(select(func.count()).select_from(UserSession)).scalar_one() == 1


def test_a_reset_for_an_unknown_email_is_refused(db: Session) -> None:
    account = make_account(db)
    token = make_session(db, account)
    before = users(db)

    with pytest.raises(AccountError) as refused:
        reset_password(db, "nobody@example.test")

    assert refused.value.code == "NOT_FOUND"
    assert str(refused.value) == "No account has this email."
    assert users(db) == before
    assert find_user(db, token) is not None


def test_a_repr_shows_no_password_or_hash(db: Session) -> None:
    account = make_account(db)
    created = CreatedAccount(account.id, account.password)
    verified = authenticate(db, account.email, account.password)
    assert verified is not None

    assert account.password not in repr(created)
    assert account.password not in repr(verified)
    assert verified.password_hash not in repr(verified)
    assert "$argon2" not in repr(verified)


def refused(call: Callable[[], object]) -> None:
    with pytest.raises(AccountError):
        call()


def create_session_after_reset(db: Session, account: Account) -> None:
    verified = authenticate(db, account.email, account.password)
    assert verified is not None
    reset_password(db, account.email)
    assert create_session(db, verified) is None


SERVICE_CALLS: dict[str, Callable[[Session, Account], object]] = {
    "ping": lambda db, account: ping(db),
    "create_account": lambda db, account: create_account(db, "new@example.test", "New"),
    "create_account, taken": lambda db, account: refused(
        lambda: create_account(db, account.email, "New")
    ),
    "reset_password": lambda db, account: reset_password(db, account.email),
    "reset_password, unknown": lambda db, account: refused(
        lambda: reset_password(db, "nobody@example.test")
    ),
    "authenticate": lambda db, account: authenticate(db, account.email, account.password),
    "authenticate, unknown": lambda db, account: authenticate(db, "nobody@example.test", "x"),
    "create_session": make_session,
    "create_session, refused": create_session_after_reset,
    "find_user": lambda db, account: find_user(db, make_session(db, account)),
    "find_user, unknown": lambda db, account: find_user(db, "unknown"),
    "renew_session": lambda db, account: renew_session(db, make_session(db, account)),
    "renew_session, unknown": lambda db, account: renew_session(db, "unknown"),
    "delete_session": lambda db, account: delete_session(db, make_session(db, account)),
    "allow_attempt": lambda db, account: allow_attempt(db, "key"),
}


@pytest.mark.parametrize("call", SERVICE_CALLS.values(), ids=SERVICE_CALLS.keys())
def test_a_service_ends_its_transaction(
    db: Session, call: Callable[[Session, Account], object]
) -> None:
    account = make_account(db)
    assert not db.in_transaction()

    call(db, account)

    assert not db.in_transaction()


def test_reading_a_returned_object_starts_no_transaction(db: Session) -> None:
    make_account(db)
    engine = make_engine(DATABASE_URL.replace("postgres://", "postgresql+psycopg://"))
    try:
        with make_session_factory(engine)() as session:
            user = session.scalars(select(User)).one()
            session.commit()

            assert user.name == "Learner"
            assert not session.in_transaction()
    finally:
        engine.dispose()


def test_ping_ends_its_transaction_when_the_database_is_down() -> None:
    engine = make_engine("postgresql+psycopg://app:app@localhost:1/ai_study_test")
    with make_session_factory(engine)() as session:
        assert ping(session) is False
        assert not session.in_transaction()
    engine.dispose()


def test_waiting_for_a_connection_ends_before_the_frontend_gives_up() -> None:
    pool = make_engine("postgresql+psycopg://app:app@localhost:1/ai_study_test").pool

    assert isinstance(pool, QueuePool)
    assert pool.timeout() == 5
