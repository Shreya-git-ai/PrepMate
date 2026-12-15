from collections import defaultdict
from datetime import timezone
from math import exp

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api import auth_core as auth, models, schemas
from api.database import get_db

router = APIRouter(prefix="/mastery", tags=["mastery"])


def topic_mastery(db: Session, user_id: int, topic: str) -> schemas.TopicMastery:
    attempts = (
        db.query(models.QuizAttempt)
        .filter(models.QuizAttempt.user_id == user_id, models.QuizAttempt.topic == topic)
        .order_by(models.QuizAttempt.timestamp.desc(), models.QuizAttempt.id.desc())
        .all()
    )
    total = len(attempts)
    correct = sum(1 for attempt in attempts if attempt.is_correct)
    weights = [exp(-index / 8) for index in range(min(total, 100))]
    recent = attempts[: len(weights)]
    weight_total = sum(weights)
    weighted = sum(weight for attempt, weight in zip(recent, weights) if attempt.is_correct)
    # Four neutral pseudo-attempts keep a single lucky answer from appearing as
    # mastery while allowing sustained recent performance to move the score.
    mastery_score = (2.0 + weighted) / (4.0 + weight_total)
    if total == 0:
        mastery_state = "not_started"
    elif total < 3 or mastery_score < 0.6:
        mastery_state = "learning"
    elif mastery_score < 0.8:
        mastery_state = "improving"
    elif total < 8 or mastery_score < 0.9:
        mastery_state = "strong"
    else:
        mastery_state = "mastered"
    return schemas.TopicMastery(
        topic=topic,
        total_attempts=total,
        correct=correct,
        mastery_score=round(mastery_score, 3) if total else 0.0,
        raw_accuracy=round(correct / total, 3) if total else 0.0,
        mastery_state=mastery_state,
    )


@router.get("/topic/{topic}", response_model=schemas.TopicMastery, summary="Get mastery for a topic")
def get_topic_mastery(
    topic: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Return recent-weighted mastery and all-time raw accuracy for one topic."""
    return topic_mastery(db, current_user.id, topic)


@router.get("/all", response_model=list[schemas.TopicMastery], summary="List topic mastery")
def get_all_mastery(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """List mastery for this user's indexed topics, including unattempted topics."""
    names = {
        row[0]
        for row in db.query(models.Topic.name).filter(models.Topic.user_id == current_user.id).distinct()
    }
    names.update(
        row[0]
        for row in db.query(models.QuizAttempt.topic)
        .filter(models.QuizAttempt.user_id == current_user.id)
        .distinct()
    )
    results = [topic_mastery(db, current_user.id, name) for name in names]
    return sorted(results, key=lambda item: item.mastery_score)


@router.get("/weak", response_model=list[str], summary="List weak topics")
def get_weak_topics(
    threshold: float = Query(0.6, ge=0, le=1),
    min_attempts: int = Query(2, ge=1),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Return topic names below the mastery threshold after enough attempts."""
    return [
        item.topic
        for item in get_all_mastery(db=db, current_user=current_user)
        if item.raw_accuracy < threshold and item.total_attempts >= min_attempts
    ]


@router.get("/history", response_model=list[schemas.MasteryHistoryPoint], summary="Get daily mastery history")
def get_mastery_history(
    topic: str | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Aggregate this user's attempts by day, optionally for one topic."""
    query = db.query(models.QuizAttempt).filter(models.QuizAttempt.user_id == current_user.id)
    if topic:
        query = query.filter(models.QuizAttempt.topic == topic)
    attempts = query.order_by(models.QuizAttempt.timestamp.asc()).all()
    by_day = defaultdict(lambda: [0, 0])
    for attempt in attempts:
        timestamp = attempt.timestamp
        if timestamp.tzinfo is not None:
            timestamp = timestamp.astimezone(timezone.utc)
        key = timestamp.date().isoformat()
        by_day[key][1] += 1
        by_day[key][0] += int(attempt.is_correct)
    return [
        schemas.MasteryHistoryPoint(
            date=day,
            correct=correct,
            total=total,
            accuracy=round(correct / total, 3) if total else 0.0,
        )
        for day, (correct, total) in sorted(by_day.items())
    ]
