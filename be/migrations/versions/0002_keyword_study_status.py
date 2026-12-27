"""Add the study status of a keyword.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-27 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "keyword",
        sa.Column("study_status", sa.Text(), server_default="new", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_keyword_study_status_known"),
        "keyword",
        "study_status in ('new', 'learning', 'mastered')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_keyword_study_status_known"), "keyword", type_="check")
    op.drop_column("keyword", "study_status")
