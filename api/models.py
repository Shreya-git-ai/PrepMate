"""
SQLAlchemy models.

Mapping to existing pipeline:
- Document  -> ek uploaded PDF (ingestion/embed_and_store.py isko process
               karke ChromaDB mein daalta hai; filename yahan se hi source
               ki tarah pass hoga)
- Quiz      -> ek "generate quiz for topic X" session (RAG/quiz_generator.py)
- Question  -> Quiz ke andar ek individual MCQ (abhi tak yeh kahi save
               nahi hota tha, sirf generate ho ke response mein chala jata
               tha — ab persist hoga)
- QuizAttempt -> user ne ek question attempt kiya (Tracking/mastery_tracker.py
               ka sqlite table isi se replace hoga)
"""

from datetime import datetime, timezone

from sqlalchemy import (  # pyright: ignore[reportMissingImports]
    Column, Integer, String, Boolean, DateTime, ForeignKey, Text, JSON, Float,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship  # pyright: ignore[reportMissingImports]

from api.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow)

    documents = relationship(
        "Document", back_populates="owner", cascade="all, delete-orphan"
    )
    quizzes = relationship(
        "Quiz", back_populates="owner", cascade="all, delete-orphan"
    )
    topics = relationship("Topic", back_populates="user", cascade="all, delete-orphan")
    chat_messages = relationship("ChatMessage", back_populates="user", cascade="all, delete-orphan")
    revision_notes = relationship("RevisionNote", back_populates="user", cascade="all, delete-orphan")
    attempts = relationship(
        "QuizAttempt", back_populates="user", cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    # chunker.py isi filename ko "source" ki tarah ChromaDB metadata mein
    # daalta hai -> yeh column hi Chroma se relational DB ko link karta hai
    filename = Column(String, nullable=False)
    storage_path = Column(String, nullable=True)

    status = Column(String, default="pending")  # pending | processing | processed | failed
    error_message = Column(Text, nullable=True)
    topics_source = Column(String, nullable=True)
    topics_error = Column(Text, nullable=True)
    topics_status = Column(String, nullable=False, default="ready")
    uploaded_at = Column(DateTime, default=utcnow)

    owner = relationship("User", back_populates="documents")
    quizzes = relationship("Quiz", back_populates="document")
    topics = relationship("Topic", back_populates="document", cascade="all, delete-orphan")


class Quiz(Base):
    __tablename__ = "quizzes"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=True)

    topic = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow)

    owner = relationship("User", back_populates="quizzes")
    document = relationship("Document", back_populates="quizzes")
    questions = relationship(
        "Question", back_populates="quiz", cascade="all, delete-orphan"
    )
    runs = relationship("QuizRun", back_populates="quiz", cascade="all, delete-orphan")


class Topic(Base):
    __tablename__ = "topics"
    __table_args__ = (UniqueConstraint("document_id", "name", name="uq_topics_document_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=False, default="")
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    parent_topic_id = Column(Integer, ForeignKey("topics.id", ondelete="SET NULL"), nullable=True, index=True)
    learning_objectives = Column(JSON, nullable=False, default=list)
    difficulty = Column(String, nullable=True)
    confidence_score = Column(Float, nullable=False, default=0.0)
    source_document_ids = Column(JSON, nullable=False, default=list)
    supporting_chunk_ids = Column(JSON, nullable=False, default=list)
    supporting_pages = Column(JSON, nullable=False, default=list)

    user = relationship("User", back_populates="topics")
    document = relationship("Document", back_populates="topics")
    parent = relationship("Topic", remote_side=[id], back_populates="subtopics")
    subtopics = relationship("Topic", back_populates="parent", cascade="save-update")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    citations = Column(JSON, nullable=True)
    follow_ups = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime, default=utcnow, nullable=False, index=True)

    user = relationship("User", back_populates="chat_messages")


class RevisionNote(Base):
    __tablename__ = "revision_notes"
    __table_args__ = (UniqueConstraint("user_id", "topic", name="uq_revision_notes_user_topic"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    topic = Column(String, nullable=False)
    notes = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    user = relationship("User", back_populates="revision_notes")


class QuizRun(Base):
    __tablename__ = "quiz_runs"

    id = Column(Integer, primary_key=True, index=True)
    quiz_id = Column(Integer, ForeignKey("quizzes.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    started_at = Column(DateTime, default=utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)

    quiz = relationship("Quiz", back_populates="runs")
    attempts = relationship("QuizAttempt", back_populates="run")


class Question(Base):
    __tablename__ = "questions"

    id = Column(Integer, primary_key=True, index=True)
    quiz_id = Column(Integer, ForeignKey("quizzes.id"), nullable=False)

    question_text = Column(Text, nullable=False)
    options = Column(JSON, nullable=False)       # list[str], 4 options
    correct_answer = Column(String, nullable=False)
    explanation = Column(Text, nullable=True)
    source_citation = Column(String, nullable=True)  # quiz_generator.py ka "source"

    quiz = relationship("Quiz", back_populates="questions")
    attempts = relationship(
        "QuizAttempt", back_populates="question", cascade="all, delete-orphan"
    )


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False)
    run_id = Column(Integer, ForeignKey("quiz_runs.id"), nullable=True, index=True)

    # denormalized rakha hai — mastery_tracker.py ki get_topic_mastery()
    # jaisi queries topic pe group-by karti hain, JOIN se bachne ke liye
    topic = Column(String, nullable=False, index=True)

    is_correct = Column(Boolean, nullable=False)
    timestamp = Column(DateTime, default=utcnow)

    user = relationship("User", back_populates="attempts")
    question = relationship("Question", back_populates="attempts")
    run = relationship("QuizRun", back_populates="attempts")


class AbuseCounter(Base):
    __tablename__ = "abuse_counters"
    __table_args__ = (UniqueConstraint("scope", "key", "window_start", name="uq_abuse_counter_window"),)
    id = Column(Integer, primary_key=True)
    scope = Column(String, nullable=False, index=True)
    key = Column(String, nullable=False)
    window_start = Column(DateTime, nullable=False, index=True)
    count = Column(Integer, nullable=False, default=0)
