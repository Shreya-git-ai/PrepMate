"""add document processing state details

Revision ID: a17c2e4f9b31
Revises: d43ae89c57d4
Create Date: 2026-11-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a17c2e4f9b31"
down_revision: Union[str, Sequence[str], None] = "d43ae89c57d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("error_message", sa.Text(), nullable=True))
    op.execute("UPDATE documents SET status = 'pending' WHERE status IS NULL")


def downgrade() -> None:
    op.drop_column("documents", "error_message")
