import uuid
from dataclasses import dataclass
from datetime import datetime

from psycopg.errors import UniqueViolation
from sqlalchemy import and_, delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.db.models import Category as CategoryRow
from app.db.models import Keyword as KeywordRow
from app.db.session import Session
from app.services.names import DuplicateName, checked_name, normalized_name
from app.services.values import parse_id


@dataclass(frozen=True)
class Category:
    id: uuid.UUID
    name: str
    keyword_count: int


@dataclass(frozen=True)
class CategoryList:
    items: list[Category]
    uncategorized_count: int


@dataclass(frozen=True)
class CategoryKeyword:
    id: uuid.UUID
    text: str
    created_at: datetime


@dataclass(frozen=True)
class CategoryDetail:
    id: uuid.UUID
    name: str
    keywords: list[CategoryKeyword]


def list_categories(db: Session, user_id: uuid.UUID) -> CategoryList:
    """Return the user's categories by name, and how many keywords have none."""
    uncategorized = (
        select(func.count().label("keyword_count"))
        .select_from(KeywordRow)
        .where(KeywordRow.user_id == user_id, KeywordRow.category_id.is_(None))
        .subquery()
    )
    counts = (
        select(KeywordRow.category_id, func.count().label("keyword_count"))
        .where(KeywordRow.user_id == user_id, KeywordRow.category_id.is_not(None))
        .group_by(KeywordRow.category_id)
        .subquery()
    )
    try:
        # One statement, so the counts add up even while another tab moves a keyword. The count
        # of keywords without a category comes first in the join: it always has exactly one row.
        rows = db.execute(
            select(
                uncategorized.c.keyword_count.label("uncategorized_count"),
                CategoryRow.id,
                CategoryRow.name,
                func.coalesce(counts.c.keyword_count, 0).label("keyword_count"),
            )
            .select_from(uncategorized)
            .outerjoin(CategoryRow, CategoryRow.user_id == user_id)
            .outerjoin(counts, counts.c.category_id == CategoryRow.id)
            .order_by(CategoryRow.normalized_name)
        ).all()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return CategoryList(
        items=[
            Category(id=row.id, name=row.name, keyword_count=row.keyword_count)
            for row in rows
            if row.id is not None
        ],
        uncategorized_count=rows[0].uncategorized_count,
    )


def create_category(db: Session, user_id: uuid.UUID, name: str) -> Category:
    name = checked_name(name)
    try:
        category_id = db.execute(
            insert(CategoryRow)
            .values(user_id=user_id, name=name, normalized_name=normalized_name(name))
            .returning(CategoryRow.id)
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
    return Category(id=category_id, name=name, keyword_count=0)


def get_category(db: Session, user_id: uuid.UUID, category_id: str) -> CategoryDetail | None:
    """Return the category with its keywords, newest first.

    Return None alike for a missing category, a malformed ID and another user's category.
    """
    parsed_id = parse_id(category_id)
    if parsed_id is None:
        return None
    try:
        # A category without keywords gives one row, with an empty keyword.
        rows = db.execute(
            select(
                CategoryRow.id,
                CategoryRow.name,
                KeywordRow.id.label("keyword_id"),
                KeywordRow.text,
                KeywordRow.created_at,
            )
            .outerjoin(
                KeywordRow,
                and_(KeywordRow.user_id == user_id, KeywordRow.category_id == CategoryRow.id),
            )
            .where(CategoryRow.user_id == user_id, CategoryRow.id == parsed_id)
            .order_by(KeywordRow.created_at.desc(), KeywordRow.id.desc())
        ).all()
        db.commit()
    except Exception:
        db.rollback()
        raise
    if not rows:
        return None
    return CategoryDetail(
        id=rows[0].id,
        name=rows[0].name,
        keywords=[
            CategoryKeyword(id=row.keyword_id, text=row.text, created_at=row.created_at)
            for row in rows
            if row.keyword_id is not None
        ],
    )


def rename_category(
    db: Session, user_id: uuid.UUID, category_id: str, name: str
) -> Category | None:
    name = checked_name(name)
    parsed_id = parse_id(category_id)
    if parsed_id is None:
        return None
    keyword_count = (
        select(func.count())
        .select_from(KeywordRow)
        .where(KeywordRow.user_id == user_id, KeywordRow.category_id == parsed_id)
        .scalar_subquery()
    )
    try:
        row = db.execute(
            update(CategoryRow)
            .where(CategoryRow.user_id == user_id, CategoryRow.id == parsed_id)
            .values(name=name, normalized_name=normalized_name(name))
            .returning(CategoryRow.id, keyword_count.label("keyword_count"))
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
    return None if row is None else Category(row.id, name, row.keyword_count)


def delete_category(db: Session, user_id: uuid.UUID, category_id: str) -> bool:
    """Delete the category and leave its keywords without one. False means not found."""
    parsed_id = parse_id(category_id)
    if parsed_id is None:
        return False
    owned = (CategoryRow.user_id == user_id, CategoryRow.id == parsed_id)
    try:
        # Lock the category before any keyword, as set_category does. Assignments that already
        # hold it finish first, and later ones wait and then find no category.
        found = db.execute(
            select(CategoryRow.id).where(*owned).with_for_update()
        ).scalar_one_or_none()
        if found is None:
            db.rollback()
            return False
        # The foreign key would clear only the category, not who chose it.
        db.execute(
            update(KeywordRow)
            .where(KeywordRow.user_id == user_id, KeywordRow.category_id == parsed_id)
            .values(category_id=None, category_origin=None)
        )
        db.execute(delete(CategoryRow).where(*owned))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return True
