"""What the enrichment tests share."""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update

from app.db.models import Base, EnrichmentRun, Keyword, Source, Summary
from app.db.session import Session
from app.services.enrichment import (
    NewSource,
    claimed_text,
    fail_run,
    return_run,
    save_result,
    start_writing,
)
from tests.conftest import Account
from tests.integration.label_support import CREATED_AT, add_keyword, table

SOURCES = [NewSource("A page", "https://example.test/page")]

# The start of today in Vietnam, computed by the database, whose clock the services use.
VIETNAM_MIDNIGHT = (
    "date_trunc('day', now() at time zone 'Asia/Ho_Chi_Minh') at time zone 'Asia/Ho_Chi_Minh'"
)


def add_run(db: Session, user_id: uuid.UUID, keyword_id: uuid.UUID, **values: Any) -> uuid.UUID:
    run_id = uuid.uuid4()
    db.add(EnrichmentRun(id=run_id, user_id=user_id, keyword_id=keyword_id, **values))
    db.commit()
    return run_id


def queue(
    db: Session, owner: Account, text: str = "osmosis", created_at: datetime = CREATED_AT
) -> tuple[uuid.UUID, uuid.UUID]:
    """Save a keyword with a queued run. Returns the keyword's ID and the run's."""
    keyword_id = add_keyword(db, owner, text, created_at)
    return keyword_id, add_run(db, owner.id, keyword_id, created_at=created_at)


def add_result(
    db: Session, user_id: uuid.UUID, keyword_id: uuid.UUID, definition: str = "A definition."
) -> tuple[uuid.UUID, uuid.UUID]:
    """Give the keyword a succeeded run with a current summary. Returns the run's and its IDs."""
    finished_at = CREATED_AT + timedelta(minutes=1)
    run_id = add_run(
        db,
        user_id,
        keyword_id,
        state="succeeded",
        claims=1,
        created_at=CREATED_AT,
        finished_at=finished_at,
    )
    summary_id = uuid.uuid4()
    db.add(
        Summary(
            id=summary_id,
            user_id=user_id,
            keyword_id=keyword_id,
            run_id=run_id,
            definition=definition,
            model="a-model",
        )
    )
    db.commit()
    db.add(
        Source(
            user_id=user_id,
            summary_id=summary_id,
            position=1,
            title=f"Source of {definition}",
            url="https://example.test/page",
        )
    )
    db.execute(
        update(Keyword).where(Keyword.id == keyword_id).values(current_summary_id=summary_id)
    )
    db.commit()
    return run_id, summary_id


def row(db: Session, model: type[Base], row_id: uuid.UUID) -> dict[str, Any]:
    columns = model.__table__.c
    found = db.execute(select(model.__table__).where(columns.id == row_id)).mappings().one()
    db.commit()
    return dict(found)


def snapshot(db: Session) -> list[list[dict[str, Any]]]:
    """Every row that a write of the worker could change."""
    return [table(db, model) for model in (Keyword, EnrichmentRun, Summary, Source)]


def expire_claim(db: Session, run_id: uuid.UUID) -> None:
    db.execute(
        text(
            "update enrichment_run set claimed_until = now() - interval '1 second' where id = :id"
        ),
        {"id": run_id},
    )
    db.commit()


def assert_claim_is_refused(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID
) -> None:
    """Every function that needs a claim refuses this one, and no row changes."""
    before = snapshot(db)

    assert claimed_text(db, user_id, run_id, token) is None
    assert start_writing(db, user_id, run_id, token) is False
    assert save_result(db, user_id, run_id, token, "Refused.", "a-model", SOURCES) is False
    assert fail_run(db, user_id, run_id, token, "NO_SOURCES") is False
    assert return_run(db, user_id, run_id, token, count_claim=True) is False
    assert return_run(db, user_id, run_id, token, count_claim=False) is False

    assert snapshot(db) == before
