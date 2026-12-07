"""add topic, chat, revision, quiz run, and mastery history data

Revision ID: b62d91e0c4af
Revises: a17c2e4f9b31
Create Date: 2026-11-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b62d91e0c4af"
down_revision: Union[str, Sequence[str], None] = "a17c2e4f9b31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.UniqueConstraint("document_id", "name", name="uq_topics_document_name"),
    )
    op.create_index("ix_topics_user_id", "topics", ["user_id"])
    op.create_index("ix_topics_document_id", "topics", ["document_id"])

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citations", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chat_messages_user_id", "chat_messages", ["user_id"])
    op.create_index("ix_chat_messages_created_at", "chat_messages", ["created_at"])

    op.create_table(
        "revision_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("topic", sa.String(), nullable=False),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "topic", name="uq_revision_notes_user_topic"),
    )
    op.create_index("ix_revision_notes_user_id", "revision_notes", ["user_id"])

    op.create_table(
        "quiz_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("quiz_id", sa.Integer(), sa.ForeignKey("quizzes.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_quiz_runs_quiz_id", "quiz_runs", ["quiz_id"])
    op.create_index("ix_quiz_runs_user_id", "quiz_runs", ["user_id"])
    with op.batch_alter_table("quiz_attempts") as batch_op:
        batch_op.add_column(sa.Column("run_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_quiz_attempts_run_id", "quiz_runs", ["run_id"], ["id"])
        batch_op.create_index("ix_quiz_attempts_run_id", ["run_id"])


def downgrade() -> None:
    with op.batch_alter_table("quiz_attempts") as batch_op:
        batch_op.drop_index("ix_quiz_attempts_run_id")
        batch_op.drop_constraint("fk_quiz_attempts_run_id", type_="foreignkey")
        batch_op.drop_column("run_id")
    op.drop_index("ix_quiz_runs_user_id", table_name="quiz_runs")
    op.drop_index("ix_quiz_runs_quiz_id", table_name="quiz_runs")
    op.drop_table("quiz_runs")
    op.drop_index("ix_revision_notes_user_id", table_name="revision_notes")
    op.drop_table("revision_notes")
    op.drop_index("ix_chat_messages_created_at", table_name="chat_messages")
    op.drop_index("ix_chat_messages_user_id", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_topics_document_id", table_name="topics")
    op.drop_index("ix_topics_user_id", table_name="topics")
    op.drop_table("topics")
