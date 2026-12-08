"""Add pgvector chunks and abuse counters."""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "9a2d1e4f6c80"
down_revision = "8cb2d1f487a0"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table("document_chunks",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False), sa.Column("heading", sa.Text()),
        sa.Column("topic", sa.Text()), sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False))
    op.create_index("ix_document_chunks_user_document", "document_chunks", ["user_id", "document_id"])
    op.create_table("abuse_counters",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("scope", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False), sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("scope", "key", "window_start", name="uq_abuse_counter_window"))
    op.create_index("ix_abuse_counters_scope", "abuse_counters", ["scope"])
    op.create_index("ix_abuse_counters_window_start", "abuse_counters", ["window_start"])


def downgrade():
    op.drop_table("abuse_counters")
    op.drop_index("ix_document_chunks_user_document", table_name="document_chunks")
    op.drop_table("document_chunks")
