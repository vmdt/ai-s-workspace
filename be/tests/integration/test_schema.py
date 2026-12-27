from datetime import UTC, datetime, timedelta
from typing import NoReturn

import pytest
from alembic import command
from alembic.config import Config
from psycopg.errors import CheckViolation, UniqueViolation
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.db.models import Keyword, User, UserSession
from app.db.session import Session
from tests.support import database
from tests.support.database import ALEMBIC_INI, prepare_database


def add_user(db: Session, email: str) -> User:
    user = User(name="Learner", email=email, password_hash="not-a-real-hash")
    db.add(user)
    db.commit()
    return user


def test_the_migrated_database_matches_the_models(settings: Settings) -> None:
    config = Config(ALEMBIC_INI)
    config.attributes["database_url"] = settings.database_url

    command.check(config)


@pytest.mark.parametrize("blank", ["", " ", "   ", "\t", "\n", " \t\n "], ids=repr)
def test_a_blank_keyword_is_refused(db: Session, blank: str) -> None:
    user = add_user(db, "a@example.test")
    db.add(Keyword(user_id=user.id, text=blank))

    with pytest.raises(IntegrityError) as raised:
        db.commit()

    assert isinstance(raised.value.orig, CheckViolation)
    assert raised.value.orig.diag.constraint_name == "ck_keyword_text_not_blank"


def test_an_unknown_study_status_is_refused(db: Session) -> None:
    user = add_user(db, "a@example.test")
    db.add(Keyword(user_id=user.id, text="photosynthesis", study_status="forgotten"))

    with pytest.raises(IntegrityError) as raised:
        db.commit()

    assert isinstance(raised.value.orig, CheckViolation)
    assert raised.value.orig.diag.constraint_name == "ck_keyword_study_status_known"


def test_existing_keywords_become_new(settings: Settings, db: Session) -> None:
    config = Config(ALEMBIC_INI)
    config.attributes["database_url"] = settings.database_url

    # Every transaction of this session is ended before Alembic runs: an open one would hold a
    # lock that ALTER TABLE waits for.
    try:
        command.downgrade(config, "0001")
        user_id = db.scalar(
            text(
                'insert into "user" (name, email, password_hash)'
                " values ('Learner', 'a@example.test', 'not-a-real-hash') returning id"
            )
        )
        db.execute(
            text("insert into keyword (user_id, text) values (:user_id, 'photosynthesis')"),
            {"user_id": user_id},
        )
        db.commit()

        command.upgrade(config, "head")

        statuses = db.scalars(text("select study_status from keyword")).all()
        db.commit()
        assert statuses == ["new"]
    finally:
        db.rollback()
        command.upgrade(config, "head")


def test_deleting_a_user_deletes_only_their_sessions_and_keywords(db: Session) -> None:
    leaving = add_user(db, "leaving@example.test")
    staying = add_user(db, "staying@example.test")
    now = datetime.now(UTC)
    for user in (leaving, staying):
        db.add(
            UserSession(
                user_id=user.id,
                token_hash=f"token-{user.email}",
                renewed_at=now,
                expires_at=now + timedelta(days=1),
            )
        )
        db.add(Keyword(user_id=user.id, text="photosynthesis"))
    db.commit()
    staying_id = staying.id

    db.execute(delete(User).where(User.id == leaving.id))
    db.commit()

    assert db.scalars(select(User.id)).all() == [staying_id]
    assert db.scalars(select(UserSession.user_id)).all() == [staying_id]
    assert db.scalars(select(Keyword.user_id)).all() == [staying_id]


def test_two_users_cannot_share_an_email(db: Session) -> None:
    add_user(db, "same@example.test")

    with pytest.raises(IntegrityError) as raised:
        add_user(db, "same@example.test")

    assert isinstance(raised.value.orig, UniqueViolation)
    assert raised.value.orig.diag.constraint_name == "uq_user_email"


@pytest.mark.parametrize("target", ["ai_study", "ai_study_test?dbname=ai_study"])
def test_prepare_database_refuses_the_development_database(
    monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    # prepare_database can drop a schema. If its guard breaks, this test must still not reach a
    # server: no engine can be made, and nothing listens on the port.
    def refuse_to_connect(url: str) -> NoReturn:
        raise AssertionError("prepare_database tried to connect")

    monkeypatch.setattr(database, "make_engine", refuse_to_connect)

    with pytest.raises(ValueError, match="Only these databases"):
        prepare_database(f"postgres://app:app@localhost:1/{target}")
