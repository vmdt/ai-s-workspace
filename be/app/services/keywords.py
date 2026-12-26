import re
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from app.db.models import Keyword as KeywordRow
from app.db.session import Session

# Stricter than uuid.UUID(), which also accepts braces, a urn: prefix and missing hyphens.
_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


@dataclass(frozen=True)
class Keyword:
    id: uuid.UUID
    text: str
    created_at: datetime


def list_keywords(db: Session, user_id: uuid.UUID) -> list[Keyword]:
    """Return the user's keywords, newest first."""
    rows = db.execute(
        select(KeywordRow.id, KeywordRow.text, KeywordRow.created_at)
        .where(KeywordRow.user_id == user_id)
        .order_by(KeywordRow.created_at.desc(), KeywordRow.id.desc())
    ).all()
    db.commit()
    return [Keyword(id=row.id, text=row.text, created_at=row.created_at) for row in rows]


def get_keyword(db: Session, user_id: uuid.UUID, keyword_id: str) -> Keyword | None:
    """Return None alike for a missing keyword, a malformed ID and another user's keyword."""
    if not _ID.fullmatch(keyword_id):
        return None
    row = db.execute(
        select(KeywordRow.id, KeywordRow.text, KeywordRow.created_at).where(
            KeywordRow.user_id == user_id, KeywordRow.id == uuid.UUID(keyword_id)
        )
    ).one_or_none()
    db.commit()
    return None if row is None else Keyword(id=row.id, text=row.text, created_at=row.created_at)
