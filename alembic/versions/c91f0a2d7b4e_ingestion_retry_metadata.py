"""store retry path and topic taxonomy source

Revision ID: c91f0a2d7b4e
Revises: b62d91e0c4af
Create Date: 2026-12-07
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c91f0a2d7b4e"
down_revision: Union[str, Sequence[str], None] = "b62d91e0c4af"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("storage_path", sa.String(), nullable=True))
    op.add_column("documents", sa.Column("topics_source", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "topics_source")
    op.drop_column("documents", "storage_path")
