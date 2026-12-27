"""Add categories, tags and their links to keywords.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-27 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "category",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("name ~ '\\S'", name=op.f("ck_category_name_not_blank")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_category_user_id_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_category")),
        sa.UniqueConstraint(
            "user_id", "normalized_name", name=op.f("uq_category_user_id_normalized_name")
        ),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_category_user_id_id")),
    )
    op.create_table(
        "tag",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("name ~ '\\S'", name=op.f("ck_tag_name_not_blank")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_tag_user_id_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tag")),
        sa.UniqueConstraint(
            "user_id", "normalized_name", name=op.f("uq_tag_user_id_normalized_name")
        ),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_tag_user_id_id")),
    )
    op.create_table(
        "keyword_tag",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("keyword_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.Uuid(), nullable=False),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("origin in ('ai', 'user')", name=op.f("ck_keyword_tag_origin_known")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_keyword_tag_user_id_user"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "keyword_id"],
            ["keyword.user_id", "keyword.id"],
            name=op.f("fk_keyword_tag_user_id_keyword_id_keyword"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "tag_id"],
            ["tag.user_id", "tag.id"],
            name=op.f("fk_keyword_tag_user_id_tag_id_tag"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("keyword_id", "tag_id", name=op.f("pk_keyword_tag")),
    )
    op.create_index(
        op.f("ix_keyword_tag_user_id_tag_id"), "keyword_tag", ["user_id", "tag_id"], unique=False
    )

    op.add_column("keyword", sa.Column("category_id", sa.Uuid(), nullable=True))
    op.add_column("keyword", sa.Column("category_origin", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_keyword_category_origin_known"), "keyword", "category_origin in ('ai', 'user')"
    )
    op.create_check_constraint(
        op.f("ck_keyword_category_has_origin"),
        "keyword",
        "category_id is null or category_origin is not null",
    )
    op.create_foreign_key(
        op.f("fk_keyword_user_id_category_id_category"),
        "keyword",
        "category",
        ["user_id", "category_id"],
        ["user_id", "id"],
        # Without the column list, Postgres would also empty user_id.
        ondelete="SET NULL (category_id)",
    )
    op.create_index(
        op.f("ix_keyword_user_id_category_id"), "keyword", ["user_id", "category_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_keyword_user_id_category_id"), table_name="keyword")
    op.drop_constraint(
        op.f("fk_keyword_user_id_category_id_category"), "keyword", type_="foreignkey"
    )
    op.drop_constraint(op.f("ck_keyword_category_has_origin"), "keyword", type_="check")
    op.drop_constraint(op.f("ck_keyword_category_origin_known"), "keyword", type_="check")
    op.drop_column("keyword", "category_origin")
    op.drop_column("keyword", "category_id")
    op.drop_index(op.f("ix_keyword_tag_user_id_tag_id"), table_name="keyword_tag")
    op.drop_table("keyword_tag")
    op.drop_table("tag")
    op.drop_table("category")
