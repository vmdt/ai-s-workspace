import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, cast

from sqlalchemy import Row, insert, select

from app.db.models import Keyword as KeywordRow
from app.db.session import Session

# Stricter than uuid.UUID(), which also accepts braces, a urn: prefix and missing hyphens.
_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")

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


_COLUMNS = (KeywordRow.id, KeywordRow.text, KeywordRow.created_at, KeywordRow.study_status)


def _keyword(row: Row[uuid.UUID, str, datetime, str]) -> Keyword:
    return Keyword(
        id=row.id,
        text=row.text,
        created_at=row.created_at,
        # A check constraint limits the column to these values.
        study_status=cast(StudyStatus, row.study_status),
    )


def list_keywords(db: Session, user_id: uuid.UUID) -> list[Keyword]:
    """Return the user's keywords, newest first."""
    rows = db.execute(
        select(*_COLUMNS)
        .where(KeywordRow.user_id == user_id)
        .order_by(KeywordRow.created_at.desc(), KeywordRow.id.desc())
    ).all()
    db.commit()
    return [_keyword(row) for row in rows]


def get_keyword(db: Session, user_id: uuid.UUID, keyword_id: str) -> Keyword | None:
    """Return None alike for a missing keyword, a malformed ID and another user's keyword."""
    if not _ID.fullmatch(keyword_id):
        return None
    row = db.execute(
        select(*_COLUMNS).where(
            KeywordRow.user_id == user_id, KeywordRow.id == uuid.UUID(keyword_id)
        )
    ).one_or_none()
    db.commit()
    return None if row is None else _keyword(row)


def create_keyword(db: Session, user_id: uuid.UUID, text: str) -> Keyword:
    text = _checked_text(text)
    try:
        row = db.execute(
            insert(KeywordRow).values(user_id=user_id, text=text).returning(*_COLUMNS)
        ).one()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _keyword(row)


def _is_link(text: str) -> bool:
    """Expect trimmed text. An address followed by a note is not a link."""
    return _LINK.fullmatch(text) is not None


def _checked_text(text: str) -> str:
    text = text.strip()
    if not text:
        raise InvalidKeywordText("The text is empty.")
    if len(text) > (MAX_LINK_LENGTH if _is_link(text) else MAX_TEXT_LENGTH):
        raise InvalidKeywordText("The text is too long.")
    # Postgres can store neither a NUL character nor a lone surrogate.
    if "\x00" in text:
        raise InvalidKeywordText("The text contains a NUL character.")
    try:
        text.encode()
    except UnicodeEncodeError:
        # The original error holds the learner's text, so keep it out of the chain.
        raise InvalidKeywordText("The text is not valid Unicode.") from None
    return text
