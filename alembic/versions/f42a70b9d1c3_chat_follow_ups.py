"""Persist grounded Q&A follow-up suggestions."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f42a70b9d1c3"
down_revision: Union[str, Sequence[str], None] = "c91f0a2d7b4e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_messages",
        sa.Column("follow_ups", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("chat_messages", "follow_ups")
