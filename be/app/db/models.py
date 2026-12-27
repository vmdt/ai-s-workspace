import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012
        str: Text,
        datetime: DateTime(timezone=True),
    }


class User(Base):
    __tablename__ = "user"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    name: Mapped[str]
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UserSession(Base):
    __tablename__ = "session"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    renewed_at: Mapped[datetime]
    expires_at: Mapped[datetime]


class RateLimit(Base):
    __tablename__ = "rate_limit"

    key: Mapped[str] = mapped_column(primary_key=True)
    window_start: Mapped[datetime]
    count: Mapped[int]


class Category(Base):
    __tablename__ = "category"
    __table_args__ = (
        CheckConstraint(r"name ~ '\S'", name="name_not_blank"),
        UniqueConstraint("user_id", "normalized_name"),
        # Keywords reference (user_id, id), so a row cannot point at another user's category.
        UniqueConstraint("user_id", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    name: Mapped[str]
    normalized_name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Tag(Base):
    __tablename__ = "tag"
    __table_args__ = (
        CheckConstraint(r"name ~ '\S'", name="name_not_blank"),
        UniqueConstraint("user_id", "normalized_name"),
        # keyword_tag references (user_id, id), so a row cannot point at another user's tag.
        UniqueConstraint("user_id", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    name: Mapped[str]
    normalized_name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Keyword(Base):
    __tablename__ = "keyword"
    __table_args__ = (
        CheckConstraint(r"text ~ '\S'", name="text_not_blank"),
        CheckConstraint(
            "study_status in ('new', 'learning', 'mastered')", name="study_status_known"
        ),
        CheckConstraint("category_origin in ('ai', 'user')", name="category_origin_known"),
        CheckConstraint(
            "category_id is null or category_origin is not null", name="category_has_origin"
        ),
        ForeignKeyConstraint(
            ["user_id", "category_id"],
            ["category.user_id", "category.id"],
            # Without the column list, Postgres would also empty user_id.
            ondelete="SET NULL (category_id)",
        ),
        ForeignKeyConstraint(
            ["user_id", "current_summary_id"],
            ["summary.user_id", "summary.id"],
            name="fk_keyword_user_id_current_summary_id_summary",
            ondelete="SET NULL (current_summary_id)",
            # keyword and summary refer to each other. Without this, SQLAlchemy cannot order them.
            use_alter=True,
        ),
        # Later tables reference (user_id, id), so a row cannot point at another user's keyword.
        UniqueConstraint("user_id", "id"),
        Index(None, "user_id", "created_at"),
        Index(None, "user_id", "category_id"),
        Index(None, "user_id", "current_summary_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    text: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    study_status: Mapped[str] = mapped_column(server_default="new")
    category_id: Mapped[uuid.UUID | None]
    # Who chose the category. Set without a category, it means the learner chose to have none.
    category_origin: Mapped[str | None]
    current_summary_id: Mapped[uuid.UUID | None]


class KeywordTag(Base):
    __tablename__ = "keyword_tag"
    __table_args__ = (
        CheckConstraint("origin in ('ai', 'user')", name="origin_known"),
        ForeignKeyConstraint(
            ["user_id", "keyword_id"], ["keyword.user_id", "keyword.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["user_id", "tag_id"], ["tag.user_id", "tag.id"], ondelete="CASCADE"),
        Index(None, "user_id", "tag_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    keyword_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    tag_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    origin: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class EnrichmentRun(Base):
    __tablename__ = "enrichment_run"
    __table_args__ = (
        CheckConstraint(
            "state in ('queued', 'processing', 'succeeded', 'failed')", name="state_known"
        ),
        CheckConstraint("step in ('searching', 'writing')", name="step_known"),
        CheckConstraint(
            "(state = 'processing') = (step is not null)", name="step_only_when_processing"
        ),
        CheckConstraint(
            "error_code in ('SEARCH_UNAVAILABLE', 'AI_UNAVAILABLE', 'NO_SOURCES', 'AI_REFUSED',"
            " 'REQUEST_REJECTED', 'INTERRUPTED')",
            name="error_code_known",
        ),
        CheckConstraint(
            "(state = 'failed') = (error_code is not null)", name="error_only_when_failed"
        ),
        ForeignKeyConstraint(
            ["user_id", "keyword_id"], ["keyword.user_id", "keyword.id"], ondelete="CASCADE"
        ),
        # summary references (user_id, id), so a row cannot point at another user's run.
        UniqueConstraint("user_id", "id"),
        # A keyword has at most one unfinished run.
        Index(
            None,
            "keyword_id",
            unique=True,
            postgresql_where=text("state in ('queued', 'processing')"),
        ),
        Index(None, "user_id", "keyword_id", "created_at"),
        # The queue, in the order runs are claimed.
        Index(
            None,
            "created_at",
            "id",
            postgresql_where=text("state in ('queued', 'processing')"),
        ),
        # The daily limit counts by this.
        Index(None, "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    keyword_id: Mapped[uuid.UUID]
    state: Mapped[str] = mapped_column(server_default="queued")
    step: Mapped[str | None]
    error_code: Mapped[str | None]
    claims: Mapped[int] = mapped_column(server_default="0")
    # Changes with every claim, so a worker that lost its claim cannot write.
    claim_token: Mapped[uuid.UUID | None]
    claimed_until: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Set at the first claim only.
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class Summary(Base):
    __tablename__ = "summary"
    __table_args__ = (
        CheckConstraint(r"definition ~ '\S'", name="definition_not_blank"),
        ForeignKeyConstraint(
            ["user_id", "keyword_id"], ["keyword.user_id", "keyword.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["user_id", "run_id"],
            ["enrichment_run.user_id", "enrichment_run.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("run_id"),
        # source and keyword reference (user_id, id), so a row cannot point at another user's
        # summary.
        UniqueConstraint("user_id", "id"),
        Index(None, "user_id", "keyword_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    keyword_id: Mapped[uuid.UUID]
    run_id: Mapped[uuid.UUID]
    definition: Mapped[str]
    model: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Source(Base):
    __tablename__ = "source"
    __table_args__ = (
        CheckConstraint("url ~ '^https?://'", name="url_is_web_address"),
        ForeignKeyConstraint(
            ["user_id", "summary_id"], ["summary.user_id", "summary.id"], ondelete="CASCADE"
        ),
        UniqueConstraint("summary_id", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    summary_id: Mapped[uuid.UUID]
    position: Mapped[int]
    title: Mapped[str]
    url: Mapped[str]
