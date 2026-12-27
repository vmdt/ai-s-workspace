import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, NoReturn

import pytest
from alembic import command
from alembic.config import Config
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.db.models import (
    Category,
    EnrichmentRun,
    Keyword,
    KeywordTag,
    Source,
    Summary,
    Tag,
    User,
    UserSession,
)
from app.db.session import Session
from tests.integration.enrichment_support import add_result, add_run, row, snapshot
from tests.integration.label_support import table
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


def add_labels(db: Session, user: User) -> tuple[Category, Tag, Keyword]:
    category = Category(user_id=user.id, name="Science", normalized_name="science")
    tag = Tag(user_id=user.id, name="Exam", normalized_name="exam")
    keyword = Keyword(user_id=user.id, text="photosynthesis")
    db.add_all([category, tag, keyword])
    db.commit()
    return category, tag, keyword


def test_a_keyword_cannot_use_another_users_category(db: Session) -> None:
    a = add_user(db, "a@example.test")
    b = add_user(db, "b@example.test")
    category, _, _ = add_labels(db, b)
    db.add(Keyword(user_id=a.id, text="osmosis", category_id=category.id, category_origin="user"))

    with pytest.raises(IntegrityError) as raised:
        db.commit()

    assert isinstance(raised.value.orig, ForeignKeyViolation)


@pytest.mark.parametrize("link_owner", ["keyword's", "tag's"])
def test_a_link_cannot_join_two_users(db: Session, link_owner: str) -> None:
    a = add_user(db, "a@example.test")
    b = add_user(db, "b@example.test")
    _, _, keyword = add_labels(db, a)
    _, tag, _ = add_labels(db, b)
    owner = a if link_owner == "keyword's" else b
    db.add(KeywordTag(user_id=owner.id, keyword_id=keyword.id, tag_id=tag.id, origin="user"))

    with pytest.raises(IntegrityError) as raised:
        db.commit()

    assert isinstance(raised.value.orig, ForeignKeyViolation)


def test_a_category_without_an_origin_is_refused(db: Session) -> None:
    user = add_user(db, "a@example.test")
    category, _, _ = add_labels(db, user)
    db.add(Keyword(user_id=user.id, text="osmosis", category_id=category.id))

    with pytest.raises(IntegrityError) as raised:
        db.commit()

    assert isinstance(raised.value.orig, CheckViolation)
    assert raised.value.orig.diag.constraint_name == "ck_keyword_category_has_origin"


def test_existing_keywords_have_no_category(settings: Settings, db: Session) -> None:
    config = Config(ALEMBIC_INI)
    config.attributes["database_url"] = settings.database_url

    # As above, no transaction of this session may be open while Alembic runs.
    try:
        command.downgrade(config, "0002")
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

        rows = db.execute(text("select category_id, category_origin from keyword")).all()
        db.commit()
        assert [tuple(row) for row in rows] == [(None, None)]
    finally:
        db.rollback()
        command.upgrade(config, "head")


def test_deleting_a_user_deletes_only_their_categories_and_tags(db: Session) -> None:
    leaving = add_user(db, "leaving@example.test")
    staying = add_user(db, "staying@example.test")
    for user in (leaving, staying):
        category, tag, keyword = add_labels(db, user)
        keyword.category_id = category.id
        keyword.category_origin = "user"
        db.add(KeywordTag(user_id=user.id, keyword_id=keyword.id, tag_id=tag.id, origin="user"))
        db.commit()
    staying_id = staying.id

    db.execute(delete(User).where(User.id == leaving.id))
    db.commit()

    assert db.scalars(select(Category.user_id)).all() == [staying_id]
    assert db.scalars(select(Tag.user_id)).all() == [staying_id]
    assert db.scalars(select(KeywordTag.user_id)).all() == [staying_id]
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


def add_enrichment(db: Session, email: str) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    """A user with a keyword that has a summary. Returns the IDs of all four."""
    user_id = add_user(db, email).id
    keyword = Keyword(id=uuid.uuid4(), user_id=user_id, text="photosynthesis")
    keyword_id = keyword.id
    db.add(keyword)
    db.commit()
    run_id, summary_id = add_result(db, user_id, keyword_id)
    return user_id, keyword_id, run_id, summary_id


def refusal(db: Session, write: Any) -> tuple[type[BaseException], str | None]:
    """Run a write that the database must refuse. Returns the error and the constraint."""
    with pytest.raises(IntegrityError) as raised:
        write()
        db.commit()
    db.rollback()
    error = raised.value.orig
    assert isinstance(error, ForeignKeyViolation | UniqueViolation | CheckViolation)
    return type(error), error.diag.constraint_name


def test_enrichment_rows_cannot_join_two_users(db: Session) -> None:
    a_id, a_keyword, a_run, _ = add_enrichment(db, "a@example.test")
    b_id, b_keyword, _, b_summary = add_enrichment(db, "b@example.test")
    # A run without a summary yet, so that only the foreign key can refuse the one below.
    a_free_run = add_run(db, a_id, a_keyword, state="succeeded")
    b_free_run = add_run(db, b_id, b_keyword, state="succeeded")
    before = snapshot(db)

    def summary(keyword_id: uuid.UUID, run_id: uuid.UUID) -> Summary:
        return Summary(
            user_id=a_id, keyword_id=keyword_id, run_id=run_id, definition="D.", model="m"
        )

    source = Source(
        user_id=a_id, summary_id=b_summary, position=2, title="T", url="https://example.test"
    )
    writes = {
        "fk_enrichment_run_user_id_keyword_id_keyword": lambda: db.add(
            EnrichmentRun(user_id=a_id, keyword_id=b_keyword)
        ),
        "fk_summary_user_id_keyword_id_keyword": lambda: db.add(summary(b_keyword, a_free_run)),
        "fk_summary_user_id_run_id_enrichment_run": lambda: db.add(summary(a_keyword, b_free_run)),
        "fk_source_user_id_summary_id_summary": lambda: db.add(source),
        "fk_keyword_user_id_current_summary_id_summary": lambda: db.execute(
            update(Keyword).where(Keyword.id == a_keyword).values(current_summary_id=b_summary)
        ),
    }
    for constraint, write in writes.items():
        assert refusal(db, write) == (ForeignKeyViolation, constraint)

    assert snapshot(db) == before
    assert row(db, EnrichmentRun, a_run)["user_id"] == a_id


@pytest.mark.parametrize("second", ["queued", "processing"])
def test_a_keyword_cannot_have_two_unfinished_runs(db: Session, second: str) -> None:
    user_id, keyword_id, _, _ = add_enrichment(db, "a@example.test")
    # The finished run of the summary does not count.
    add_run(db, user_id, keyword_id)
    step = "searching" if second == "processing" else None
    run = EnrichmentRun(user_id=user_id, keyword_id=keyword_id, state=second, step=step)

    assert refusal(db, lambda: db.add(run)) == (UniqueViolation, "ix_enrichment_run_keyword_id")


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"state": "failed"}, "error_only_when_failed"),
        ({"state": "succeeded", "error_code": "NO_SOURCES"}, "error_only_when_failed"),
        ({"state": "queued", "error_code": "NO_SOURCES"}, "error_only_when_failed"),
        ({"state": "failed", "error_code": "OTHER"}, "error_code_known"),
        ({"state": "waiting"}, "state_known"),
        ({"state": "processing"}, "step_only_when_processing"),
        ({"state": "queued", "step": "searching"}, "step_only_when_processing"),
        ({"state": "processing", "step": "reading"}, "step_known"),
    ],
    ids=[
        "failed without a code",
        "a code when succeeded",
        "a code when queued",
        "unknown code",
        "unknown state",
        "processing without a step",
        "a step when queued",
        "unknown step",
    ],
)
def test_an_inconsistent_run_is_refused(
    db: Session, values: dict[str, str], constraint: str
) -> None:
    user_id, keyword_id, _, _ = add_enrichment(db, "a@example.test")
    run = EnrichmentRun(user_id=user_id, keyword_id=keyword_id, **values)

    assert refusal(db, lambda: db.add(run)) == (CheckViolation, f"ck_enrichment_run_{constraint}")


@pytest.mark.parametrize("url", ["javascript:alert(1)", " https://example.test", "ftp://a.test"])
def test_a_source_must_be_a_web_address(db: Session, url: str) -> None:
    user_id, _, _, summary_id = add_enrichment(db, "a@example.test")
    source = Source(user_id=user_id, summary_id=summary_id, position=2, title="T", url=url)

    assert refusal(db, lambda: db.add(source)) == (CheckViolation, "ck_source_url_is_web_address")


def test_existing_keywords_have_no_run_and_no_summary(settings: Settings, db: Session) -> None:
    config = Config(ALEMBIC_INI)
    config.attributes["database_url"] = settings.database_url

    # As above, no transaction of this session may be open while Alembic runs.
    try:
        command.downgrade(config, "0003")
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

        rows = db.execute(text("select text, current_summary_id from keyword")).all()
        db.commit()
        assert [tuple(found) for found in rows] == [("photosynthesis", None)]
        assert [table(db, model) for model in (EnrichmentRun, Summary, Source)] == [[], [], []]
    finally:
        db.rollback()
        command.upgrade(config, "head")


def test_deleting_a_user_deletes_only_their_enrichment(db: Session) -> None:
    leaving_id = add_enrichment(db, "leaving@example.test")[0]
    staying_id, _, _, summary_id = add_enrichment(db, "staying@example.test")

    db.execute(delete(User).where(User.id == leaving_id))
    db.commit()

    for model in (Keyword, EnrichmentRun, Summary, Source):
        assert [found["user_id"] for found in table(db, model)] == [staying_id]
    assert [found["current_summary_id"] for found in table(db, Keyword)] == [summary_id]


def test_deleting_a_summary_only_empties_the_current_summary(db: Session) -> None:
    _, keyword_id, run_id, summary_id = add_enrichment(db, "a@example.test")
    keyword = row(db, Keyword, keyword_id)
    run = row(db, EnrichmentRun, run_id)
    assert keyword["current_summary_id"] == summary_id

    db.execute(delete(Summary).where(Summary.id == summary_id))
    db.commit()

    assert row(db, Keyword, keyword_id) == {**keyword, "current_summary_id": None}
    assert row(db, EnrichmentRun, run_id) == run
    assert (table(db, Summary), table(db, Source)) == ([], [])
