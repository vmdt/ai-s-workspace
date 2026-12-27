import uuid
from dataclasses import dataclass

from psycopg.errors import UniqueViolation
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.db.models import KeywordTag
from app.db.models import Tag as TagRow
from app.db.session import Session
from app.services.names import DuplicateName, checked_name, normalized_name
from app.services.values import parse_id


@dataclass(frozen=True)
class Tag:
    id: uuid.UUID
    name: str
    keyword_count: int


def list_tags(db: Session, user_id: uuid.UUID) -> list[Tag]:
    """Return the user's tags by name."""
    counts = (
        select(KeywordTag.tag_id, func.count().label("keyword_count"))
        .where(KeywordTag.user_id == user_id)
        .group_by(KeywordTag.tag_id)
        .subquery()
    )
    try:
        rows = db.execute(
            select(
                TagRow.id,
                TagRow.name,
                func.coalesce(counts.c.keyword_count, 0).label("keyword_count"),
            )
            .outerjoin(counts, counts.c.tag_id == TagRow.id)
            .where(TagRow.user_id == user_id)
            .order_by(TagRow.normalized_name)
        ).all()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return [Tag(id=row.id, name=row.name, keyword_count=row.keyword_count) for row in rows]


def create_tag(db: Session, user_id: uuid.UUID, name: str) -> Tag:
    name = checked_name(name)
    try:
        tag_id = db.execute(
            insert(TagRow)
            .values(user_id=user_id, name=name, normalized_name=normalized_name(name))
            .returning(TagRow.id)
        ).scalar_one()
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if isinstance(error.orig, UniqueViolation):
            raise DuplicateName from None
        raise
    except Exception:
        db.rollback()
        raise
    return Tag(id=tag_id, name=name, keyword_count=0)


def rename_tag(db: Session, user_id: uuid.UUID, tag_id: str, name: str) -> Tag | None:
    """Return None alike for a missing tag, a malformed ID and another user's tag."""
    name = checked_name(name)
    parsed_id = parse_id(tag_id)
    if parsed_id is None:
        return None
    keyword_count = (
        select(func.count())
        .select_from(KeywordTag)
        .where(KeywordTag.user_id == user_id, KeywordTag.tag_id == parsed_id)
        .scalar_subquery()
    )
    try:
        row = db.execute(
            update(TagRow)
            .where(TagRow.user_id == user_id, TagRow.id == parsed_id)
            .values(name=name, normalized_name=normalized_name(name))
            .returning(TagRow.id, keyword_count.label("keyword_count"))
        ).one_or_none()
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if isinstance(error.orig, UniqueViolation):
            raise DuplicateName from None
        raise
    except Exception:
        db.rollback()
        raise
    return None if row is None else Tag(row.id, name, row.keyword_count)


def delete_tag(db: Session, user_id: uuid.UUID, tag_id: str) -> bool:
    """Delete the tag and take it off its keywords. False means not found."""
    parsed_id = parse_id(tag_id)
    if parsed_id is None:
        return False
    try:
        # This locks the tag first. The foreign key then removes it from the keywords.
        deleted = db.execute(
            delete(TagRow)
            .where(TagRow.user_id == user_id, TagRow.id == parsed_id)
            .returning(TagRow.id)
        ).scalar_one_or_none()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return deleted is not None
