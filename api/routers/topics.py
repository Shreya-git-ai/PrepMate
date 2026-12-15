from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api import auth_core as auth, models, schemas
from api.database import get_db
from api.routers.mastery import topic_mastery

router = APIRouter(prefix="/topics", tags=["topics"])


@router.get(
    "",
    response_model=schemas.TopicsResponse,
    summary="List the current user's indexed topics",
    description="Returns topic/document pairs, topic descriptions, and recent-weighted mastery. Example: {\"topic_count\":1,\"document_count\":1,\"topics\":[{\"name\":\"Graph Traversal\",\"document_filename\":\"notes.pdf\",\"mastery_score\":0.75,\"raw_accuracy\":0.67,\"total_attempts\":3}]}.",
)
def list_topics(
    document_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    if document_id is not None:
        owned_document = db.query(models.Document.id).filter(
            models.Document.id == document_id,
            models.Document.owner_id == current_user.id,
        ).first()
        if owned_document is None:
            raise HTTPException(status_code=404, detail="Document not found")

    query = (
        db.query(models.Topic, models.Document.filename)
        .join(models.Document, models.Document.id == models.Topic.document_id)
        .filter(models.Topic.user_id == current_user.id)
        .filter(models.Topic.is_active.is_(True))
        .filter(models.Document.status == "processed")
    )
    if document_id is not None:
        query = query.filter(models.Topic.document_id == document_id)

    rows = query.order_by(models.Topic.name, models.Topic.document_id).all()
    response_topics = []
    for topic, filename in rows:
        mastery = topic_mastery(db, current_user.id, topic.name)
        response_topics.append(
            schemas.TopicOut(
                id=topic.id,
                name=topic.name,
                description=topic.description or "Key ideas covered in this study material.",
                document_id=topic.document_id,
                document_filename=filename,
                mastery_score=mastery.mastery_score,
                mastery_state=mastery.mastery_state,
                raw_accuracy=mastery.raw_accuracy,
                total_attempts=mastery.total_attempts,
                parent_topic_id=topic.parent_topic_id,
                learning_objectives=topic.learning_objectives or [],
                difficulty=topic.difficulty,
                confidence_score=topic.confidence_score or 0.0,
                source_document_ids=topic.source_document_ids or [topic.document_id],
                supporting_chunk_ids=topic.supporting_chunk_ids or [],
                supporting_pages=topic.supporting_pages or [],
                subtopics=[child.name for child in topic.subtopics if child.is_active],
            )
        )
    active_document_ids = {item.document_id for item in response_topics}
    recovery_rows = db.query(models.Document).filter(
        models.Document.owner_id == current_user.id,
        models.Document.status == "processed",
    ).all()
    needs_regeneration = [
        schemas.TopicRecoveryOut(
            document_id=document.id,
            document_filename=document.filename,
            regenerating=document.topics_status == "processing",
        )
        for document in recovery_rows
        if document.topics_error or document.topics_source == "fallback" or document.id not in active_document_ids
    ]
    return schemas.TopicsResponse(
        topic_count=len(response_topics),
        document_count=len({item.document_id for item in response_topics}),
        topics=response_topics,
        needs_regeneration=needs_regeneration,
    )
