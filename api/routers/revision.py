from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api import auth_core as auth, models, schemas
from api.database import get_db
from api.routers.mastery import get_all_mastery
from RAG.revision_generator import generate_revision_notes

router = APIRouter(prefix="/revision", tags=["revision"])


@router.get(
    "",
    response_model=list[schemas.RevisionTopicOut],
    summary="Generate revision notes for weak topics",
    description="Returns 3 to 6 cited revision bullets per weak topic, based only on the current user's tagged document chunks.",
)
def get_revision(
    threshold: float = 0.6,
    min_attempts: int = 2,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    mastery = get_all_mastery(db=db, current_user=current_user)
    weak = [item for item in mastery if item.mastery_score < threshold and item.total_attempts >= min_attempts]
    result = []
    for item in weak:
        cached = db.query(models.RevisionNote).filter(
            models.RevisionNote.user_id == current_user.id,
            models.RevisionNote.topic == item.topic,
        ).first()
        if cached is None:
            cached = models.RevisionNote(
                user_id=current_user.id,
                topic=item.topic,
                notes=generate_revision_notes(item.topic, current_user.id),
            )
            db.add(cached)
            db.commit()
            db.refresh(cached)
        result.append(
            schemas.RevisionTopicOut(
                topic=item.topic,
                accuracy=item.raw_accuracy,
                total_attempts=item.total_attempts,
                notes=cached.notes,
            )
        )
    return result
