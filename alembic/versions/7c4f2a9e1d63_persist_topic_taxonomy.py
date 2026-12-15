"""persist topic taxonomy and structural chunk metadata

Revision ID: 7c4f2a9e1d63
Revises: 8cb2d1f487a0, 9a2d1e4f6c80
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7c4f2a9e1d63"
down_revision: Union[str, Sequence[str], None] = ("8cb2d1f487a0", "9a2d1e4f6c80")
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("topics", sa.Column("parent_topic_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_topics_parent_topic_id_topics", "topics", "topics",
        ["parent_topic_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_topics_parent_topic_id", "topics", ["parent_topic_id"])
    op.add_column("topics", sa.Column("learning_objectives", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("topics", sa.Column("difficulty", sa.String(), nullable=True))
    op.add_column("topics", sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0"))
    op.add_column("topics", sa.Column("source_document_ids", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("topics", sa.Column("supporting_chunk_ids", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("topics", sa.Column("supporting_pages", sa.JSON(), nullable=False, server_default="[]"))

    op.add_column("document_chunks", sa.Column("parent_section", sa.String(), nullable=True))
    op.add_column("document_chunks", sa.Column("section_path", sa.Text(), nullable=True))
    op.add_column("document_chunks", sa.Column("content_type", sa.String(), nullable=True))
    op.add_column("document_chunks", sa.Column("chunk_index", sa.Integer(), nullable=True))

    # Existing Topic IDs, names, and attempt rows stay untouched.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("UPDATE topics SET source_document_ids = json_build_array(document_id)")


def downgrade() -> None:
    op.drop_column("document_chunks", "chunk_index")
    op.drop_column("document_chunks", "content_type")
    op.drop_column("document_chunks", "section_path")
    op.drop_column("document_chunks", "parent_section")
    op.drop_column("topics", "supporting_pages")
    op.drop_column("topics", "supporting_chunk_ids")
    op.drop_column("topics", "source_document_ids")
    op.drop_column("topics", "confidence_score")
    op.drop_column("topics", "difficulty")
    op.drop_column("topics", "learning_objectives")
    op.drop_index("ix_topics_parent_topic_id", table_name="topics")
    op.drop_constraint("fk_topics_parent_topic_id_topics", "topics", type_="foreignkey")
    op.drop_column("topics", "parent_topic_id")
