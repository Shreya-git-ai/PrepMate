import json
from types import SimpleNamespace
from sqlalchemy.exc import OperationalError

from api import models
from api.routers import ingestion
from RAG import generator, quiz_generator


def test_auth_requires_login_and_signup_works(app_db):
    client, _ = app_db
    assert client.get("/topics").status_code == 401
    response = client.post("/auth/signup", json={"email": "new@example.com", "password": "password123"})
    assert response.status_code == 201


def test_database_login_failure_returns_actionable_safe_detail(app_db):
    client, _ = app_db

    def failed_database():
        raise OperationalError("connect", {}, Exception("password authentication failed for user postgres"))
        yield

    from api.database import get_db

    client.app.dependency_overrides[get_db] = failed_database
    response = client.post("/auth/signup", json={"email": "db-error@example.com", "password": "password123"})

    assert response.status_code == 503
    assert "credentials" in response.json()["detail"]
    assert "password authentication failed" not in response.json()["detail"]


def test_upload_is_queued_and_user_scoped(app_db, user_headers, monkeypatch, tmp_path):
    client, sessions = app_db
    monkeypatch.setattr(ingestion, "UPLOAD_DIR", tmp_path / "raw")
    monkeypatch.setattr(ingestion, "process_single_file", lambda *args, **kwargs: 1)
    response = client.post(
        "/documents/upload",
        headers=user_headers,
        files={"file": ("../notes.PDF", b"%PDF-1.7 test document", "application/pdf")},
    )
    assert response.status_code == 202, response.text
    assert response.json()["filename"] == "../notes.PDF"
    assert response.json()["status"] == "pending"
    files = list((tmp_path / "raw").rglob("*.pdf"))
    assert len(files) == 1
    assert files[0].parent.name == "1"
    assert files[0].name != "notes.PDF"
    db = sessions()
    stored_document = db.query(models.Document).filter_by(id=response.json()["id"]).one()
    assert stored_document.storage_path == str(files[0].relative_to(tmp_path / "raw"))
    db.close()


def test_new_upload_preserves_existing_revision_notes(app_db, user_headers, monkeypatch, tmp_path):
    client, sessions = app_db
    monkeypatch.setattr(ingestion, "UPLOAD_DIR", tmp_path / "raw")
    monkeypatch.setattr(ingestion, "process_single_file", lambda *args, **kwargs: {
        "chunk_count": 1, "topics_source": "llm", "topics_error": None,
    })
    db = sessions()
    user = db.query(models.User).filter_by(email="learner@example.com").one()
    db.add(models.RevisionNote(user_id=user.id, topic="Existing Topic", notes=[{"text": "Keep this note."}]))
    db.commit()
    db.close()
    response = client.post("/documents/upload", headers=user_headers,
                           files={"file": ("notes.pdf", b"%PDF-1.7 sample", "application/pdf")})
    assert response.status_code == 202
    db = sessions()
    saved = db.query(models.RevisionNote).filter_by(topic="Existing Topic").one()
    assert saved.notes == [{"text": "Keep this note."}]
    db.close()


def test_qna_persists_structured_citations(app_db, user_headers, monkeypatch):
    client, _ = app_db
    monkeypatch.setattr(generator, "search", lambda *args, **kwargs: {
        "documents": [["A closure retains its lexical environment."]],
        "metadatas": [[{"source": "notes.pdf", "page": 4}]],
        "distances": [[0.1]],
    })
    monkeypatch.setattr(generator, "chat", lambda *args, **kwargs: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="A closure retains its lexical environment."))]))
    response = client.post("/qna/ask", headers=user_headers, json={"question": "What is a closure?"})
    assert response.status_code == 200
    assert response.json()["citations"][0]["source"] == "notes.pdf"
    assert len(response.json()["follow_ups"]) >= 2
    history = client.get("/qna/history", headers=user_headers)
    assert [item["role"] for item in history.json()] == ["user", "assistant"]
    assert history.json()[1]["follow_ups"] == response.json()["follow_ups"]


def test_quiz_attempts_mastery_history_and_ownership(app_db, user_headers, monkeypatch):
    client, sessions = app_db
    db = sessions()
    user = db.query(models.User).filter_by(email="learner@example.com").one()
    db.add(models.RevisionNote(user_id=user.id, topic="Existing Topic", notes=[{"text": "Keep this note."}]))
    db.commit()
    db.close()

    monkeypatch.setattr(quiz_generator, "search", lambda *args, **kwargs: {
        "documents": [["A closure retains an enclosing scope and its lexical environment for later use by a function.", "A nested function can access variables from the enclosing function after it has returned and the outer call is complete."]],
        "metadatas": [[{"source": "notes.pdf", "page": 5}, {"source": "notes.pdf", "page": 6}]],
        "distances": [[0.1]],
    })
    output = [{
        "question": "What does a closure retain?",
        "options": ["An enclosing scope", "Only global state", "No state", "A database"],
        "correct_answer": "An enclosing scope",
        "explanation": "It retains its lexical environment.",
        "evidence_id": "E1",
    }]
    monkeypatch.setenv("QUIZ_JUDGE", "0")
    monkeypatch.setattr(quiz_generator, "chat", lambda *args, **kwargs: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(output)))]))
    created = client.post("/quiz/generate", headers=user_headers, json={"topic": "Closures"})
    assert created.status_code == 201, created.text
    quiz = created.json()
    run = client.post(f"/quiz/{quiz['id']}/runs", headers=user_headers).json()
    question_id = quiz["questions"][0]["id"]

    # A second account cannot submit another user's question, even when it knows the ID.
    signup = client.post("/auth/signup", json={"email": "other@example.com", "password": "password123"})
    assert signup.status_code == 201
    token = client.post("/auth/login", data={"username": "other@example.com", "password": "password123"}).json()["access_token"]
    foreign = client.post("/quiz/attempt", headers={"Authorization": f"Bearer {token}"}, json={
        "question_id": question_id,
        "selected_option": "An enclosing scope",
        "run_id": run["id"],
    })
    assert foreign.status_code == 404

    submitted = client.post("/quiz/attempt", headers=user_headers, json={
        "question_id": question_id,
        "selected_option": "An enclosing scope",
        "run_id": run["id"],
    })
    assert submitted.status_code == 200 and submitted.json()["is_correct"] is True
    result = client.post(f"/quiz/runs/{run['id']}/finish", headers=user_headers)
    assert result.json()["correct"] == 1
    assert result.json()["total"] == 1
    mastery = client.get("/mastery/all", headers=user_headers)
    assert mastery.json()[0]["raw_accuracy"] == 1
    assert mastery.json()[0]["mastery_state"] == "learning"
    assert mastery.json()[0]["mastery_score"] < 0.8
    history = client.get("/mastery/history?topic=Closures", headers=user_headers)
    assert history.json()[0]["total"] == 1
    db = sessions()
    saved_note = db.query(models.RevisionNote).filter_by(topic="Existing Topic").one()
    assert saved_note.notes == [{"text": "Keep this note."}]
    db.close()
    weak = client.get("/mastery/weak?threshold=1&min_attempts=1", headers=user_headers)
    assert weak.json() == []


def test_topics_are_owner_scoped_and_include_descriptions(app_db, user_headers):
    client, sessions = app_db
    db = sessions()
    user = db.query(models.User).filter_by(email="learner@example.com").one()
    document = models.Document(owner_id=user.id, filename="notes.pdf", status="processed", topics_source="fallback")
    db.add(document)
    db.flush()
    db.add(models.Topic(user_id=user.id, document_id=document.id, name="Closures", description="How nested functions retain their surrounding variables."))
    db.commit()
    db.close()
    response = client.get("/topics", headers=user_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["topic_count"] == 1
    assert body["document_count"] == 1
    assert body["topics"][0]["description"].startswith("How nested functions")
    assert "chunk_count" not in body["topics"][0]
    assert body["needs_regeneration"] == [{
        "document_id": document.id,
        "document_filename": "notes.pdf",
        "regenerating": False,
    }]
    assert "topics_source" not in body["topics"][0]


def test_regenerate_topics_archives_old_names_and_reprocesses_owned_pdf(
    app_db, user_headers, monkeypatch, tmp_path
):
    client, sessions = app_db
    monkeypatch.setattr(ingestion, "UPLOAD_DIR", tmp_path / "raw")
    pdf = tmp_path / "raw" / "1" / "python.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF-1.7 fixture")
    db = sessions()
    user = db.query(models.User).filter_by(email="learner@example.com").one()
    document = models.Document(
        owner_id=user.id, filename="python.pdf", status="processed", storage_path="1/python.pdf",
        topics_error="old internal reason",
    )
    db.add(document)
    db.flush()
    old_topic = models.Topic(user_id=user.id, document_id=document.id, name="first_number")
    db.add(old_topic)
    db.commit()
    document_id = document.id
    db.close()

    from ingestion import embed_and_store

    calls = []
    monkeypatch.setattr(embed_and_store, "process_single_file", lambda *args, **kwargs: calls.append((args, kwargs)) or {
        "topics_source": "llm", "topics_error": None,
    })
    response = client.post(f"/documents/{document_id}/regenerate-topics", headers=user_headers)
    assert response.status_code == 202
    assert calls and calls[0][1]["document_id"] == document_id
    db = sessions()
    old_topic = db.query(models.Topic).filter_by(id=old_topic.id).one()
    regenerated = db.query(models.Document).filter_by(id=document_id).one()
    assert old_topic.is_active is False
    assert regenerated.topics_status == "ready"
    assert regenerated.topics_error is None
    db.close()
