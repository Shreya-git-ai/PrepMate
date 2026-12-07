from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api import auth_core as auth, models, schemas
from api.database import get_db
from api.routers.mastery import topic_mastery
from RAG.retriever import get_topic_chunk_counts

router = APIRouter(prefix="/topics", tags=["topics"])


@router.get(
    "",
    response_model=schemas.TopicsResponse,
    summary="List the current user's indexed topics",
    description="Returns topic/document pairs, tagged chunk counts, and recent-weighted mastery. Example: {\"topic_count\":1,\"document_count\":1,\"topics\":[{\"name\":\"Graph Traversal\",\"document_filename\":\"notes.pdf\",\"chunk_count\":3,\"mastery_score\":0.75,\"raw_accuracy\":0.67,\"total_attempts\":3}]}.",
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
        db.query(models.Topic, models.Document.filename, models.Document.topics_source)
        .join(models.Document, models.Document.id == models.Topic.document_id)
        .filter(models.Topic.user_id == current_user.id)
    )
    if document_id is not None:
        query = query.filter(models.Topic.document_id == document_id)

    rows = query.order_by(models.Topic.name, models.Topic.document_id).all()
    counts = get_topic_chunk_counts(current_user.id, document_id)
    response_topics = []
    for topic, filename, topics_source in rows:
        mastery = topic_mastery(db, current_user.id, topic.name)
        response_topics.append(
            schemas.TopicOut(
                id=topic.id,
                name=topic.name,
                document_id=topic.document_id,
                document_filename=filename,
                topics_source=topics_source,
                chunk_count=counts.get(topic.name, 0),
                mastery_score=mastery.mastery_score,
                raw_accuracy=mastery.raw_accuracy,
                total_attempts=mastery.total_attempts,
            )
        )
    return schemas.TopicsResponse(
        topic_count=len(response_topics),
        document_count=len({item.document_id for item in response_topics}),
        topics=response_topics,
    )
