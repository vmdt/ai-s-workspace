"""The learner's own choice of a keyword's category and tags.

Every function returns False alike for a missing item, a malformed ID and another user's item.

Functions that assign lock the category or tag before the keyword, as delete_category and delete_tag
do. The lock waits for a running deletion and then finds nothing, and the shared order rules out a
deadlock.
"""

import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert

from app.db.models import Category, Keyword, KeywordTag, Tag
from app.db.session import Session
from app.services.values import parse_id


def set_category(db: Session, user_id: uuid.UUID, keyword_id: str, category_id: str | None) -> bool:
    """Put the keyword in a category, or in none."""
    parsed_keyword_id = parse_id(keyword_id)
    parsed_category_id = None if category_id is None else parse_id(category_id)
    if parsed_keyword_id is None or (category_id is not None and parsed_category_id is None):
        return False
    try:
        if parsed_category_id is not None:
            category = db.execute(
                select(Category.id)
                .where(Category.user_id == user_id, Category.id == parsed_category_id)
                .with_for_update(read=True, key_share=True)
            ).scalar_one_or_none()
            if category is None:
                db.rollback()
                return False
        # Choosing no category is the learner's choice too.
        updated = db.execute(
            update(Keyword)
            .where(Keyword.user_id == user_id, Keyword.id == parsed_keyword_id)
            .values(category_id=parsed_category_id, category_origin="user")
            .returning(Keyword.id)
        ).scalar_one_or_none()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return updated is not None


def add_tag(db: Session, user_id: uuid.UUID, keyword_id: str, tag_id: str) -> bool:
    """Tag the keyword. A tag it already has stays as it is."""
    parsed_keyword_id = parse_id(keyword_id)
    parsed_tag_id = parse_id(tag_id)
    if parsed_keyword_id is None or parsed_tag_id is None:
        return False
    try:
        tag = db.execute(
            select(Tag.id)
            .where(Tag.user_id == user_id, Tag.id == parsed_tag_id)
            .with_for_update(read=True, key_share=True)
        ).scalar_one_or_none()
        if tag is None:
            db.rollback()
            return False
        keyword = db.execute(
            select(Keyword.id)
            .where(Keyword.user_id == user_id, Keyword.id == parsed_keyword_id)
            .with_for_update(read=True, key_share=True)
        ).scalar_one_or_none()
        if keyword is None:
            db.rollback()
            return False
        db.execute(
            insert(KeywordTag)
            .values(user_id=user_id, keyword_id=keyword, tag_id=tag, origin="user")
            .on_conflict_do_nothing()
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return True


def remove_tag(db: Session, user_id: uuid.UUID, keyword_id: str, tag_id: str) -> bool:
    """Take the tag off the keyword. It is no error when the keyword does not have it."""
    parsed_keyword_id = parse_id(keyword_id)
    parsed_tag_id = parse_id(tag_id)
    if parsed_keyword_id is None or parsed_tag_id is None:
        return False
    try:
        # No lock: when the tag is deleted meanwhile, the link is gone as well.
        both = db.execute(
            select(Tag.id, Keyword.id).where(
                Tag.user_id == user_id,
                Tag.id == parsed_tag_id,
                Keyword.user_id == user_id,
                Keyword.user_id == Tag.user_id,
                Keyword.id == parsed_keyword_id,
            )
        ).one_or_none()
        if both is None:
            db.rollback()
            return False
        db.execute(
            delete(KeywordTag).where(
                KeywordTag.user_id == user_id,
                KeywordTag.keyword_id == parsed_keyword_id,
                KeywordTag.tag_id == parsed_tag_id,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return True
