import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

from sqlalchemy import Row, and_, insert, select, true

from app.db.models import Category, EnrichmentRun, KeywordTag, Source, Tag
from app.db.models import Keyword as KeywordRow
from app.db.models import Summary as SummaryRow
from app.db.session import Session
from app.services.enrichment import Enrichment, enrichment_of, latest_run
from app.services.values import is_storable, parse_id

# The scheme ignores case in ASCII only: plain IGNORECASE also takes U+017F (long s) for "s".
_LINK = re.compile(r"(?ai:https?://)\S+")

MAX_TEXT_LENGTH = 300
MAX_LINK_LENGTH = 2048

StudyStatus = Literal["new", "learning", "mastered"]


class InvalidKeywordText(ValueError):
    pass


@dataclass(frozen=True)
class Keyword:
    id: uuid.UUID
    text: str
    created_at: datetime
    study_status: StudyStatus
    # The latest run, or None when the keyword never had one.
    enrichment: Enrichment | None


@dataclass(frozen=True)
class Label:
    id: uuid.UUID
    name: str


@dataclass(frozen=True)
class SummarySource:
    title: str
    url: str


@dataclass(frozen=True)
class Summary:
    definition: str
    sources: list[SummarySource]


@dataclass(frozen=True)
class KeywordDetail(Keyword):
    category: Label | None
    tags: list[Label]
    summary: Summary | None


_COLUMNS = (KeywordRow.id, KeywordRow.text, KeywordRow.created_at, KeywordRow.study_status)


def _keyword(
    row: Row[uuid.UUID, str, datetime, str, *tuple[Any, ...]], enrichment: Enrichment | None
) -> Keyword:
    return Keyword(
        id=row.id,
        text=row.text,
        created_at=row.created_at,
        # A check constraint limits the column to these values.
        study_status=cast(StudyStatus, row.study_status),
        enrichment=enrichment,
    )


def list_keywords(db: Session, user_id: uuid.UUID) -> list[Keyword]:
    """Return the user's keywords, newest first."""
    run = latest_run(user_id)
    try:
        rows = db.execute(
            select(*_COLUMNS, run.c.state, run.c.step, run.c.error_code)
            .select_from(KeywordRow)
            .outerjoin(run, true())
            .where(KeywordRow.user_id == user_id)
            .order_by(KeywordRow.created_at.desc(), KeywordRow.id.desc())
        ).all()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return [_keyword(row, enrichment_of(row.state, row.step, row.error_code)) for row in rows]


def get_keyword(db: Session, user_id: uuid.UUID, keyword_id: str) -> KeywordDetail | None:
    """Return the keyword with its category, its tags by name, and its current summary.

    Return None alike for a missing keyword, a malformed ID and another user's keyword.
    """
    parsed_id = parse_id(keyword_id)
    if parsed_id is None:
        return None
    run = latest_run(user_id)
    try:
        # One row per tag. A keyword without tags gives one row, with an empty tag.
        rows = db.execute(
            select(
                *_COLUMNS,
                KeywordRow.current_summary_id,
                run.c.state,
                run.c.step,
                run.c.error_code,
                Category.id.label("category_id"),
                Category.name.label("category_name"),
                Tag.id.label("tag_id"),
                Tag.name.label("tag_name"),
            )
            .select_from(KeywordRow)
            .outerjoin(run, true())
            .outerjoin(
                Category,
                and_(Category.user_id == user_id, Category.id == KeywordRow.category_id),
            )
            .outerjoin(
                KeywordTag,
                and_(KeywordTag.user_id == user_id, KeywordTag.keyword_id == KeywordRow.id),
            )
            .outerjoin(Tag, and_(Tag.user_id == user_id, Tag.id == KeywordTag.tag_id))
            .where(KeywordRow.user_id == user_id, KeywordRow.id == parsed_id)
            .order_by(Tag.normalized_name)
        ).all()
        summary = (
            _read_summary(db, user_id, rows[0].current_summary_id)
            if rows and rows[0].current_summary_id is not None
            else None
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    if not rows:
        return None
    first = rows[0]
    keyword = _keyword(first, enrichment_of(first.state, first.step, first.error_code))
    return KeywordDetail(
        id=keyword.id,
        text=keyword.text,
        created_at=keyword.created_at,
        study_status=keyword.study_status,
        enrichment=keyword.enrichment,
        category=(
            None
            if first.category_id is None
            else Label(id=first.category_id, name=first.category_name)
        ),
        tags=[Label(id=row.tag_id, name=row.tag_name) for row in rows if row.tag_id is not None],
        summary=summary,
    )


def _read_summary(db: Session, user_id: uuid.UUID, summary_id: uuid.UUID) -> Summary | None:
    """Read inside the caller's transaction. A summary without a source is never shown."""
    rows = db.execute(
        select(SummaryRow.definition, Source.title, Source.url)
        .join(Source, and_(Source.user_id == user_id, Source.summary_id == SummaryRow.id))
        .where(SummaryRow.user_id == user_id, SummaryRow.id == summary_id)
        .order_by(Source.position)
    ).all()
    if not rows:
        return None
    return Summary(
        definition=rows[0].definition,
        sources=[SummarySource(title=row.title, url=row.url) for row in rows],
    )


def create_keyword(db: Session, user_id: uuid.UUID, text: str, *, enrich: bool) -> Keyword:
    """Save the keyword and, with `enrich`, queue its run in the same transaction.

    A link never gets a run: its address can hold private details.
    """
    text = _checked_text(text)
    enrichment = None
    try:
        row = db.execute(
            insert(KeywordRow).values(user_id=user_id, text=text).returning(*_COLUMNS)
        ).one()
        if enrich and not _is_link(text):
            db.execute(insert(EnrichmentRun).values(user_id=user_id, keyword_id=row.id))
            enrichment = Enrichment(state="queued", step=None, error_code=None)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _keyword(row, enrichment)


def _is_link(text: str) -> bool:
    """Expect trimmed text. An address followed by a note is not a link."""
    return _LINK.fullmatch(text) is not None


def _checked_text(text: str) -> str:
    text = text.strip()
    if not text:
        raise InvalidKeywordText("The text is empty.")
    if len(text) > (MAX_LINK_LENGTH if _is_link(text) else MAX_TEXT_LENGTH):
        raise InvalidKeywordText("The text is too long.")
    if not is_storable(text):
        raise InvalidKeywordText("The text contains characters that cannot be stored.")
    return text
