"""section-aware topics, descriptions, and topic regeneration state

Revision ID: 8cb2d1f487a0
Revises: f42a70b9d1c3
Create Date: 2026-12-07
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8cb2d1f487a0"
down_revision: Union[str, Sequence[str], None] = "f42a70b9d1c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("topics_error", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("topics_status", sa.String(), nullable=False, server_default="ready"))
    op.add_column("topics", sa.Column("description", sa.Text(), nullable=False, server_default=""))
    op.add_column("topics", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_index("ix_topics_is_active", "topics", ["is_active"])


def downgrade() -> None:
    op.drop_index("ix_topics_is_active", table_name="topics")
    op.drop_column("topics", "is_active")
    op.drop_column("topics", "description")
    op.drop_column("documents", "topics_status")
    op.drop_column("documents", "topics_error")
