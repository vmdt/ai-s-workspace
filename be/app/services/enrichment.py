import uuid
from dataclasses import dataclass
from typing import Any, Literal, cast

from sqlalchemy import FromClause, func, insert, or_, select, true, update

from app.db.models import EnrichmentRun, Keyword, Source, Summary
from app.db.session import Session
from app.services.values import is_storable

RunState = Literal["queued", "processing", "succeeded", "failed"]
RunStep = Literal["searching", "writing"]
RunError = Literal[
    "SEARCH_UNAVAILABLE",
    "AI_UNAVAILABLE",
    "NO_SOURCES",
    "AI_REFUSED",
    "REQUEST_REJECTED",
    "INTERRUPTED",
]

MAX_FINISHED_ITEMS = 50

_RELEASED: dict[str, Any] = {"step": None, "claim_token": None, "claimed_until": None}
_FINISHED: dict[str, Any] = {**_RELEASED, "finished_at": func.now()}


class InvalidResult(ValueError):
    """The message is fixed, because the values can hold page text."""

    def __init__(self) -> None:
        super().__init__("The result cannot be saved.")


@dataclass(frozen=True)
class Enrichment:
    state: RunState
    step: RunStep | None
    error_code: RunError | None


@dataclass(frozen=True)
class Progress:
    keyword_id: uuid.UUID
    keyword_text: str
    enrichment: Enrichment


@dataclass(frozen=True)
class NewSource:
    title: str
    url: str


def latest_run(user_id: uuid.UUID) -> FromClause:
    """Build the latest run of each keyword, to join to a query on `Keyword`."""
    return (
        select(
            EnrichmentRun.id,
            EnrichmentRun.state,
            EnrichmentRun.step,
            EnrichmentRun.error_code,
            EnrichmentRun.created_at,
            EnrichmentRun.finished_at,
        )
        .where(EnrichmentRun.user_id == user_id, EnrichmentRun.keyword_id == Keyword.id)
        .order_by(EnrichmentRun.created_at.desc(), EnrichmentRun.id.desc())
        .limit(1)
        .correlate(Keyword)
        .lateral("latest_run")
    )


def enrichment_of(state: str | None, step: str | None, error_code: str | None) -> Enrichment | None:
    """Turn the columns of `latest_run` into a value. A keyword without a run has no state."""
    if state is None:
        return None
    # Check constraints limit the columns to these values.
    return Enrichment(
        state=cast(RunState, state),
        step=cast(RunStep | None, step),
        error_code=cast(RunError | None, error_code),
    )


def list_progress(db: Session, user_id: uuid.UUID) -> list[Progress]:
    """Return unfinished runs in queue order, then the 50 that finished last, newest first.

    A keyword with several runs shows only its latest one.
    """
    run = latest_run(user_id)
    unfinished = run.c.state.in_(["queued", "processing"])
    runs = (
        select(
            Keyword.id.label("keyword_id"),
            Keyword.text.label("keyword_text"),
            *run.c,
            unfinished.label("unfinished"),
            func.row_number()
            .over(partition_by=unfinished, order_by=[run.c.finished_at.desc(), run.c.id])
            .label("place"),
        )
        .select_from(Keyword)
        .join(run, true())
        .where(Keyword.user_id == user_id)
        .subquery()
    )
    try:
        # One statement, so a run that finishes meanwhile is neither missing nor listed twice.
        rows = db.execute(
            select(
                runs.c.keyword_id,
                runs.c.keyword_text,
                runs.c.state,
                runs.c.step,
                runs.c.error_code,
            )
            .where(or_(runs.c.unfinished, runs.c.place <= MAX_FINISHED_ITEMS))
            # Unfinished runs have no finished_at, so created_at orders them.
            .order_by(
                runs.c.unfinished.desc(), runs.c.finished_at.desc(), runs.c.created_at, runs.c.id
            )
        ).all()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return [
        Progress(keyword_id=row.keyword_id, keyword_text=row.keyword_text, enrichment=enrichment)
        for row in rows
        if (enrichment := enrichment_of(row.state, row.step, row.error_code)) is not None
    ]


def claimed_text(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID
) -> str | None:
    """Return the text of the run's keyword, or None when the claim is no longer held."""
    try:
        text = db.execute(
            select(Keyword.text)
            .join(EnrichmentRun, EnrichmentRun.keyword_id == Keyword.id)
            .where(
                Keyword.user_id == user_id,
                EnrichmentRun.user_id == user_id,
                EnrichmentRun.id == run_id,
                EnrichmentRun.claim_token == token,
                EnrichmentRun.state == "processing",
            )
        ).scalar_one_or_none()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return text


def start_writing(db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID) -> bool:
    """Move the run to its writing step. False means the claim is no longer held."""
    return _change_run(db, user_id, run_id, token, {"step": "writing"})


def save_result(
    db: Session,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    token: uuid.UUID,
    definition: str,
    model: str,
    sources: list[NewSource],
) -> bool:
    """Save the summary with its sources, make it current and finish the run, all or nothing.

    False means the claim is no longer held, and nothing was saved.
    """
    # Checked before any SQL: a Postgres error would repeat the values.
    if not (
        sources
        and _is_text(definition)
        and all(_is_text(source.title) and _is_web_address(source.url) for source in sources)
    ):
        raise InvalidResult
    try:
        # The run comes first: its lock keeps out another claim until everything is saved.
        keyword_id = _update_claimed(
            db, user_id, run_id, token, {"state": "succeeded", **_FINISHED}
        )
        if keyword_id is None:
            db.rollback()
            return False
        summary_id = db.execute(
            insert(Summary)
            .values(
                user_id=user_id,
                keyword_id=keyword_id,
                run_id=run_id,
                definition=definition,
                model=model,
            )
            .returning(Summary.id)
        ).scalar_one()
        db.execute(
            insert(Source).values(
                [
                    {
                        "user_id": user_id,
                        "summary_id": summary_id,
                        "position": position,
                        "title": source.title,
                        "url": source.url,
                    }
                    for position, source in enumerate(sources, start=1)
                ]
            )
        )
        db.execute(
            update(Keyword)
            .where(Keyword.user_id == user_id, Keyword.id == keyword_id)
            .values(current_summary_id=summary_id)
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return True


def fail_run(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID, error: RunError
) -> bool:
    """Finish the run with an error. False means the claim is no longer held."""
    return _change_run(
        db, user_id, run_id, token, {"state": "failed", "error_code": error, **_FINISHED}
    )


def return_run(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID, *, count_claim: bool
) -> bool:
    """Put the run back in its place in the queue. False means the claim is no longer held.

    Without `count_claim`, the claim does not count towards the most a run can have.
    """
    values: dict[str, Any] = {"state": "queued", **_RELEASED}
    if not count_claim:
        values["claims"] = EnrichmentRun.claims - 1
    return _change_run(db, user_id, run_id, token, values)


def _is_text(value: str) -> bool:
    return bool(value.strip()) and is_storable(value)


def _is_web_address(url: str) -> bool:
    """Accept what the check constraint on `source.url` accepts."""
    return url.startswith(("http://", "https://")) and is_storable(url)


def _change_run(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID, values: dict[str, Any]
) -> bool:
    try:
        keyword_id = _update_claimed(db, user_id, run_id, token, values)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return keyword_id is not None


def _update_claimed(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID, values: dict[str, Any]
) -> uuid.UUID | None:
    """Update the run inside the caller's transaction and return its keyword's ID.

    None means the claim is no longer held, and nothing changed.
    """
    return db.execute(
        update(EnrichmentRun)
        .where(
            EnrichmentRun.user_id == user_id,
            EnrichmentRun.id == run_id,
            EnrichmentRun.claim_token == token,
            EnrichmentRun.state == "processing",
        )
        .values(**values)
        .returning(EnrichmentRun.keyword_id)
    ).scalar_one_or_none()
