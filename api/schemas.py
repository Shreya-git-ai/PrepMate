"""
Pydantic schemas — request validation + response shaping.

Naming convention:
  XCreate  -> client se aane wala input
  XOut     -> client ko wapas jaane wala response (DB model se banega)
"""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, ConfigDict, Field


# ---------- User / Auth ----------

class UserCreate(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    user_id: Optional[int] = None


# ---------- Document ----------

class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    status: str
    error_message: Optional[str] = None
    uploaded_at: datetime


# ---------- Q&A ----------

class QuestionRequest(BaseModel):
    question: str
    n_results: int = 5
    document_id: Optional[int] = None


class AnswerCitation(BaseModel):
    source: str
    page: int
    snippet: str


class AnswerResponse(BaseModel):
    question: str
    answer: str
    citations: list[AnswerCitation] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)


class ChatMessageOut(BaseModel):
    id: int
    role: str
    content: str
    citations: list[AnswerCitation] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TopicOut(BaseModel):
    id: int
    name: str
    description: str
    document_id: int
    document_filename: str
    mastery_score: float
    mastery_state: str
    raw_accuracy: float
    total_attempts: int
    parent_topic_id: Optional[int] = None
    learning_objectives: list[str] = Field(default_factory=list)
    difficulty: Optional[str] = None
    confidence_score: float = 0.0
    source_document_ids: list[int] = Field(default_factory=list)
    supporting_chunk_ids: list[str] = Field(default_factory=list)
    supporting_pages: list[int] = Field(default_factory=list)
    subtopics: list[str] = Field(default_factory=list)


class TopicRecoveryOut(BaseModel):
    document_id: int
    document_filename: str
    regenerating: bool = False


class TopicsResponse(BaseModel):
    topic_count: int
    document_count: int
    topics: list[TopicOut]
    needs_regeneration: list[TopicRecoveryOut] = Field(default_factory=list)


class RevisionBullet(BaseModel):
    text: str
    source: str
    page: int


class RevisionTopicOut(BaseModel):
    topic: str
    accuracy: float
    total_attempts: int
    notes: list[RevisionBullet]


class MasteryHistoryPoint(BaseModel):
    date: str
    correct: int
    total: int
    accuracy: float


# ---------- Quiz ----------

class QuizGenerateRequest(BaseModel):
    topic: str
    num_questions: int = 5
    document_id: Optional[int] = None
    difficulty: Literal["easy", "medium", "hard"] = "medium"


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question_text: str
    options: list[str]
    # correct_answer jaanbujh ke yahan nahi hai — quiz lete waqt
    # client ko answer nahi dikhna chahiye, sirf submit ke baad

class QuizOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    topic: str
    created_at: datetime
    questions: list[QuestionOut]


class QuizHistoryOut(BaseModel):
    id: int
    topic: str
    created_at: datetime
    question_count: int


class QuizRunOut(BaseModel):
    id: int
    quiz_id: int
    started_at: datetime


class QuizRunResult(BaseModel):
    id: int
    quiz_id: int
    topic: str
    correct: int
    total: int
    accuracy: float
    duration_seconds: int
    finished_at: Optional[datetime] = None


# ---------- Quiz Attempt ----------

class AttemptSubmit(BaseModel):
    question_id: int
    selected_option: str
    run_id: int


class AttemptResult(BaseModel):
    question_id: int
    is_correct: bool
    correct_answer: str
    explanation: Optional[str] = None


# ---------- Mastery ----------

class TopicMastery(BaseModel):
    topic: str
    total_attempts: int
    correct: int
    mastery_score: float
    mastery_state: str
    raw_accuracy: float
