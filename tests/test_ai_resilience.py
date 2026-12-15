from types import SimpleNamespace

import pytest

from api import models
from api.exceptions import AIServiceError, AI_ERROR_MESSAGES, translate_ai_error
from api.routers import ingestion
from ingestion import topic_tagger
from RAG import generator


class InvalidKeyError(Exception):
    status_code = 401


class RateLimitError(Exception):
    status_code = 429


class ModelNotFoundError(Exception):
    status_code = 404


class APITimeoutError(Exception):
    pass


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (InvalidKeyError("Invalid API Key gsk_test_secret {'error': 'unauthorized'}"), AI_ERROR_MESSAGES["configuration"]),
        (RateLimitError("too many requests"), AI_ERROR_MESSAGES["rate_limit"]),
        (APITimeoutError("request timed out"), AI_ERROR_MESSAGES["connection"]),
        (ModelNotFoundError("configured model not found"), AI_ERROR_MESSAGES["model"]),
    ],
)
def test_groq_failures_are_translated_and_redacted(monkeypatch, caplog, error, expected):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_secret")
    monkeypatch.setattr(generator, "search", lambda *args, **kwargs: {
        "documents": [["A useful note"]],
        "metadatas": [[{"source": "notes.pdf", "page": 1}]],
        "distances": [[0.1]],
    })

    def fail(**kwargs):
        raise error

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fail)))
    monkeypatch.setattr(generator, "chat", lambda *args, **kwargs: client.chat.completions.create(**kwargs))
    with pytest.raises(AIServiceError) as caught:
        generator.generate_answer("question", user_id=1)
    assert caught.value.message == expected
    assert "gsk_test_secret" not in caplog.text


def test_failed_document_stores_only_safe_ai_error(app_db, monkeypatch):
    _, sessions = app_db
    db = sessions()
    user = models.User(email="stored-error@example.com", hashed_password="hash")
    db.add(user)
    db.flush()
    document = models.Document(owner_id=user.id, filename="notes.pdf", status="pending")
    db.add(document)
    db.commit()
    document_id, user_id = document.id, user.id
    db.close()

    def fail(*args, **kwargs):
        raise AIServiceError(AI_ERROR_MESSAGES["configuration"])

    monkeypatch.setattr(ingestion, "process_single_file", fail)
    ingestion._process_document(document_id, user_id, "unused.pdf", "notes.pdf")
    db = sessions()
    stored = db.query(models.Document).filter_by(id=document_id).one()
    assert stored.status == "failed"
    assert stored.error_message == AI_ERROR_MESSAGES["configuration"]
    assert "error" not in stored.error_message.lower()
    assert "gsk_" not in stored.error_message
    db.close()


def test_taxonomy_failure_uses_deterministic_fallback(monkeypatch):
    monkeypatch.setattr(topic_tagger, "build_topic_taxonomy", lambda chunks: (_ for _ in ()).throw(
        AIServiceError(AI_ERROR_MESSAGES["configuration"])
    ))
    tagged = topic_tagger.tag_chunks_batch(["Binary Trees\nA binary tree has nodes and edges."])
    assert tagged[0]["text"] == "Binary Trees\nA binary tree has nodes and edges."
    assert tagged[0]["topics_source"] == "fallback"
    assert tagged[0]["topics"]


def test_retry_clears_vectors_reprocesses_saved_pdf_and_is_owner_scoped(
    app_db, user_headers, monkeypatch, tmp_path
):
    client, sessions = app_db
    monkeypatch.setattr(ingestion, "UPLOAD_DIR", tmp_path / "raw")
    stored_pdf = tmp_path / "raw" / "1" / "retry.pdf"
    stored_pdf.parent.mkdir(parents=True)
    stored_pdf.write_bytes(b"%PDF-1.7 retry fixture")

    db = sessions()
    owner = db.query(models.User).filter_by(email="learner@example.com").one()
    document = models.Document(
        owner_id=owner.id,
        filename="retry.pdf",
        status="failed",
        error_message=AI_ERROR_MESSAGES["configuration"],
        storage_path="1/retry.pdf",
    )
    db.add(document)
    db.flush()
    old_topic = models.Topic(user_id=owner.id, document_id=document.id, name="first_number")
    db.add(old_topic)
    db.commit()
    document_id, old_topic_id = document.id, old_topic.id
    db.close()

    deleted = []
    events = []

    def clear_vectors(user_id, doc_id):
        deleted.append((user_id, doc_id))
        events.append("delete")

    def process_saved_pdf(*args, **kwargs):
        events.append("process")
        return {"topics_source": "fallback"}

    monkeypatch.setattr(ingestion, "delete_document_chunks", clear_vectors)
    monkeypatch.setattr(ingestion, "process_single_file", process_saved_pdf)
    response = client.post(f"/documents/{document_id}/retry", headers=user_headers)
    assert response.status_code == 202
    assert deleted == [(owner.id, document_id)]
    assert events == ["delete", "process"]
    db = sessions()
    retried = db.query(models.Document).filter_by(id=document_id).one()
    assert retried.status == "processed"
    assert retried.topics_source == "fallback"
    assert retried.error_message is None
    archived_topic = db.query(models.Topic).filter_by(id=old_topic_id).one()
    assert archived_topic.is_active is False
    db.close()

    client.post("/auth/signup", json={"email": "other-retry@example.com", "password": "password123"})
    other_token = client.post("/auth/login", data={
        "username": "other-retry@example.com", "password": "password123"
    }).json()["access_token"]
    foreign = client.post(
        f"/documents/{document_id}/retry", headers={"Authorization": f"Bearer {other_token}"}
    )
    assert foreign.status_code == 404


def test_health_key_status_is_cached_and_hides_provider_errors(monkeypatch, caplog):
    import sys
    import api.app as app_module

    monkeypatch.setenv("GROQ_API_KEY", "a-valid-looking-test-key")
    monkeypatch.setattr(app_module, "_groq_status_checked_at", 0.0)
    calls = []

    class FakeGroq:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] <= 3.0

            class Models:
                def list(self):
                    calls.append("list")
                    return []

            self.models = Models()

    monkeypatch.setitem(sys.modules, "groq", SimpleNamespace(Groq=FakeGroq))
    assert app_module.get_groq_status() == "configured"
    assert app_module.get_groq_status() == "configured"
    assert calls == ["list"]

    monkeypatch.setenv("GROQ_API_KEY", "dummy")
    monkeypatch.setattr(app_module, "_groq_status_checked_at", 0.0)
    assert app_module.get_groq_status() == "missing"

    class Unauthorized(Exception):
        status_code = 401

    class InvalidGroq:
        def __init__(self, **kwargs):
            self.models = SimpleNamespace(list=lambda: (_ for _ in ()).throw(
                Unauthorized("invalid key gsk_health_secret {'provider': 'private body'}")
            ))

    monkeypatch.setenv("GROQ_API_KEY", "gsk_health_secret")
    monkeypatch.setattr(app_module, "_groq_status_checked_at", 0.0)
    monkeypatch.setitem(sys.modules, "groq", SimpleNamespace(Groq=InvalidGroq))
    assert app_module.get_groq_status() == "invalid"
    assert "gsk_health_secret" not in caplog.text
    assert "private body" not in caplog.text
