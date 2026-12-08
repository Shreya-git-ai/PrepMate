from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.database import get_db
from api import models, schemas
from api import auth_core as auth
from RAG.generator import generate_answer
from api.rate_limits import enforce
import os

router = APIRouter(prefix="/qna", tags=["qna"])


@router.post(
    "/ask",
    response_model=schemas.AnswerResponse,
    summary="Ask a question about your uploads",
    description="Uses the last four saved chat turns and user-scoped chunks. For libraries with more than eight scoped chunks, it applies the configured cosine similarity cutoff. Example: {\"question\":\"What is a closure?\",\"answer\":\"...\",\"citations\":[{\"source\":\"notes.pdf\",\"page\":2,\"snippet\":\"...\"}]}.",
)
def ask_question(
    req: schemas.QuestionRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    enforce(db, "ask_user", str(current_user.id), int(os.getenv("ASK_PER_MIN_USER", "10")), 60)
    enforce(db, "groq_daily", "global", int(os.getenv("GROQ_DAILY_CAP", "500")), 86400,
            "The demo is at capacity. Please try tomorrow.")
    if req.document_id is not None:
        document = db.query(models.Document).filter(
            models.Document.id == req.document_id,
            models.Document.owner_id == current_user.id,
        ).first()
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")
    prior = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.user_id == current_user.id)
        .order_by(models.ChatMessage.created_at.desc(), models.ChatMessage.id.desc())
        .limit(8)
        .all()
    )
    prior.reverse()
    generated = generate_answer(
        req.question,
        user_id=current_user.id,
        n_results=req.n_results,
        document_id=req.document_id,
        history=[{"role": item.role, "content": item.content} for item in prior],
    )
    db.add(models.ChatMessage(
        user_id=current_user.id, role="user", content=req.question, citations=[], follow_ups=[]
    ))
    db.add(models.ChatMessage(
        user_id=current_user.id,
        role="assistant",
        content=generated["answer"],
        citations=generated["citations"],
        follow_ups=generated["follow_ups"],
    ))
    db.commit()
    return {"question": req.question, **generated}


@router.get(
    "/history",
    response_model=list[schemas.ChatMessageOut],
    summary="Get recent Q&A history",
    description="Returns the latest conversation messages in chronological order, with structured citations and grounded follow-up suggestions.",
)
def get_history(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    messages = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.user_id == current_user.id)
        .order_by(models.ChatMessage.created_at.desc(), models.ChatMessage.id.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(messages))
