from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api import auth_core as auth, models, schemas
from api.database import get_db
from RAG.quiz_generator import generate_quiz
from api.rate_limits import enforce
import os

router = APIRouter(prefix="/quiz", tags=["quiz"])


def _run_result(db: Session, run: models.QuizRun) -> schemas.QuizRunResult:
    attempts = db.query(models.QuizAttempt).filter(models.QuizAttempt.run_id == run.id).all()
    total = len(run.quiz.questions)
    correct = sum(1 for attempt in attempts if attempt.is_correct)
    finished_at = run.finished_at
    if finished_at and run.started_at:
        duration = max(0, int((finished_at - run.started_at).total_seconds()))
    else:
        duration = 0
    return schemas.QuizRunResult(
        id=run.id,
        quiz_id=run.quiz_id,
        topic=run.quiz.topic,
        correct=correct,
        total=total,
        accuracy=round(correct / total, 3) if total else 0.0,
        duration_seconds=duration,
        finished_at=finished_at,
    )


@router.get("", response_model=list[schemas.QuizHistoryOut], summary="List saved quizzes", description="Returns the authenticated user's saved quiz sets and question counts. Select an ID to retake the same saved questions.")
def list_quizzes(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """List this user's saved quiz sets; opening one reuses its stored questions."""
    quizzes = (
        db.query(models.Quiz)
        .filter(models.Quiz.owner_id == current_user.id)
        .order_by(models.Quiz.created_at.desc())
        .all()
    )
    return [
        schemas.QuizHistoryOut(
            id=quiz.id,
            topic=quiz.topic,
            created_at=quiz.created_at,
            question_count=len(quiz.questions),
        )
        for quiz in quizzes
    ]


@router.post(
    "/generate",
    response_model=schemas.QuizOut,
    status_code=status.HTTP_201_CREATED,
    summary="Generate and save a quiz",
    description="Generates questions from the current user's chunks tagged with the requested topic and saves them for retakes.",
)
def create_quiz(
    req: schemas.QuizGenerateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    enforce(db, "quiz_user", str(current_user.id), int(os.getenv("QUIZ_PER_HOUR_USER", "5")), 3600)
    enforce(db, "groq_daily", "global", int(os.getenv("GROQ_DAILY_CAP", "500")), 86400,
            "The demo is at capacity. Please try tomorrow.")
    if req.document_id is not None:
        document = db.query(models.Document).filter(
            models.Document.id == req.document_id,
            models.Document.owner_id == current_user.id,
        ).first()
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")
    generated = generate_quiz(
        req.topic,
        user_id=current_user.id,
        num_questions=req.num_questions,
        document_id=req.document_id,
    )
    if not generated:
        raise HTTPException(status_code=422, detail="No valid questions could be generated")

    quiz = models.Quiz(owner_id=current_user.id, document_id=req.document_id, topic=req.topic)
    db.add(quiz)
    db.flush()
    for item in generated:
        db.add(models.Question(
            quiz_id=quiz.id,
            question_text=item["question"],
            options=item["options"],
            correct_answer=item["correct_answer"],
            explanation=item.get("explanation"),
            source_citation=item.get("source"),
        ))
    db.commit()
    db.refresh(quiz)
    return quiz


@router.post("/{quiz_id}/runs", response_model=schemas.QuizRunOut, status_code=201, summary="Start a quiz run", description="Creates an owned run record used to validate answers and calculate a persistent result.")
def start_quiz_run(
    quiz_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    quiz = db.query(models.Quiz).filter(
        models.Quiz.id == quiz_id,
        models.Quiz.owner_id == current_user.id,
    ).first()
    if quiz is None:
        raise HTTPException(status_code=404, detail="Quiz not found")
    run = models.QuizRun(quiz_id=quiz.id, user_id=current_user.id)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@router.post("/runs/{run_id}/finish", response_model=schemas.QuizRunResult, summary="Finish a quiz run", description="Closes an owned run and returns its score, accuracy, and duration.")
def finish_quiz_run(
    run_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    run = db.query(models.QuizRun).filter(
        models.QuizRun.id == run_id,
        models.QuizRun.user_id == current_user.id,
    ).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Quiz run not found")
    if run.finished_at is None:
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
    return _run_result(db, run)


@router.get("/runs/{run_id}", response_model=schemas.QuizRunResult, summary="Get a quiz run result")
def get_quiz_run(
    run_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    run = db.query(models.QuizRun).filter(
        models.QuizRun.id == run_id,
        models.QuizRun.user_id == current_user.id,
    ).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Quiz run not found")
    return _run_result(db, run)


@router.get("/{quiz_id}", response_model=schemas.QuizOut, summary="Get a saved quiz")
def get_quiz(
    quiz_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    quiz = db.query(models.Quiz).filter(
        models.Quiz.id == quiz_id,
        models.Quiz.owner_id == current_user.id,
    ).first()
    if quiz is None:
        raise HTTPException(status_code=404, detail="Quiz not found")
    return quiz


@router.post("/attempt", response_model=schemas.AttemptResult, summary="Submit an answer", description="Accepts an answer only when its question belongs to the current user's active quiz run.")
def submit_attempt(
    submission: schemas.AttemptSubmit,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    run = db.query(models.QuizRun).filter(
        models.QuizRun.id == submission.run_id,
        models.QuizRun.user_id == current_user.id,
        models.QuizRun.finished_at.is_(None),
    ).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Active quiz run not found")
    question = (
        db.query(models.Question)
        .join(models.Quiz, models.Quiz.id == models.Question.quiz_id)
        .filter(
            models.Question.id == submission.question_id,
            models.Quiz.owner_id == current_user.id,
            models.Quiz.id == run.quiz_id,
        )
        .first()
    )
    if question is None:
        raise HTTPException(status_code=404, detail="Question not found")
    if db.query(models.QuizAttempt.id).filter(
        models.QuizAttempt.run_id == run.id,
        models.QuizAttempt.question_id == question.id,
    ).first():
        raise HTTPException(status_code=409, detail="This question was already answered in this run")

    is_correct = submission.selected_option == question.correct_answer
    db.add(models.QuizAttempt(
        user_id=current_user.id,
        question_id=question.id,
        run_id=run.id,
        topic=question.quiz.topic,
        is_correct=is_correct,
    ))
    db.query(models.RevisionNote).filter(
        models.RevisionNote.user_id == current_user.id
    ).delete(synchronize_session=False)
    db.commit()
    return {
        "question_id": question.id,
        "is_correct": is_correct,
        "correct_answer": question.correct_answer,
        "explanation": question.explanation,
    }
