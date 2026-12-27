"""Add enrichment runs, summaries and their sources.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-27 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "enrichment_run",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("keyword_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.Text(), server_default="queued", nullable=False),
        sa.Column("step", sa.Text(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("claims", sa.Integer(), server_default="0", nullable=False),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("claimed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "state in ('queued', 'processing', 'succeeded', 'failed')",
            name=op.f("ck_enrichment_run_state_known"),
        ),
        sa.CheckConstraint(
            "step in ('searching', 'writing')", name=op.f("ck_enrichment_run_step_known")
        ),
        sa.CheckConstraint(
            "(state = 'processing') = (step is not null)",
            name=op.f("ck_enrichment_run_step_only_when_processing"),
        ),
        sa.CheckConstraint(
            "error_code in ('SEARCH_UNAVAILABLE', 'AI_UNAVAILABLE', 'NO_SOURCES', 'AI_REFUSED',"
            " 'REQUEST_REJECTED', 'INTERRUPTED')",
            name=op.f("ck_enrichment_run_error_code_known"),
        ),
        sa.CheckConstraint(
            "(state = 'failed') = (error_code is not null)",
            name=op.f("ck_enrichment_run_error_only_when_failed"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["user.id"],
            name=op.f("fk_enrichment_run_user_id_user"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "keyword_id"],
            ["keyword.user_id", "keyword.id"],
            name=op.f("fk_enrichment_run_user_id_keyword_id_keyword"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_enrichment_run")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_enrichment_run_user_id_id")),
    )
    op.create_index(
        op.f("ix_enrichment_run_keyword_id"),
        "enrichment_run",
        ["keyword_id"],
        unique=True,
        postgresql_where=sa.text("state in ('queued', 'processing')"),
    )
    op.create_index(
        op.f("ix_enrichment_run_user_id_keyword_id_created_at"),
        "enrichment_run",
        ["user_id", "keyword_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_enrichment_run_created_at_id"),
        "enrichment_run",
        ["created_at", "id"],
        unique=False,
        postgresql_where=sa.text("state in ('queued', 'processing')"),
    )
    op.create_index(
        op.f("ix_enrichment_run_started_at"), "enrichment_run", ["started_at"], unique=False
    )

    op.create_table(
        "summary",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("keyword_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("definition ~ '\\S'", name=op.f("ck_summary_definition_not_blank")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_summary_user_id_user"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "keyword_id"],
            ["keyword.user_id", "keyword.id"],
            name=op.f("fk_summary_user_id_keyword_id_keyword"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "run_id"],
            ["enrichment_run.user_id", "enrichment_run.id"],
            name=op.f("fk_summary_user_id_run_id_enrichment_run"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_summary")),
        sa.UniqueConstraint("run_id", name=op.f("uq_summary_run_id")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_summary_user_id_id")),
    )
    op.create_index(
        op.f("ix_summary_user_id_keyword_id"), "summary", ["user_id", "keyword_id"], unique=False
    )

    op.create_table(
        "source",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("summary_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.CheckConstraint("url ~ '^https?://'", name=op.f("ck_source_url_is_web_address")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_source_user_id_user"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "summary_id"],
            ["summary.user_id", "summary.id"],
            name=op.f("fk_source_user_id_summary_id_summary"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source")),
        sa.UniqueConstraint("summary_id", "position", name=op.f("uq_source_summary_id_position")),
    )

    op.add_column("keyword", sa.Column("current_summary_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_keyword_user_id_current_summary_id_summary"),
        "keyword",
        "summary",
        ["user_id", "current_summary_id"],
        ["user_id", "id"],
        # Without the column list, Postgres would also empty user_id.
        ondelete="SET NULL (current_summary_id)",
    )
    op.create_index(
        op.f("ix_keyword_user_id_current_summary_id"),
        "keyword",
        ["user_id", "current_summary_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_keyword_user_id_current_summary_id"), table_name="keyword")
    op.drop_constraint(
        op.f("fk_keyword_user_id_current_summary_id_summary"), "keyword", type_="foreignkey"
    )
    op.drop_column("keyword", "current_summary_id")
    op.drop_table("source")
    op.drop_table("summary")
    op.drop_table("enrichment_run")
