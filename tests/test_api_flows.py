import json
from types import SimpleNamespace
from sqlalchemy.exc import OperationalError

from api import models
from api.routers import ingestion, topics as topics_router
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
    assert response.status_code == 202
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


def test_qna_persists_structured_citations(app_db, user_headers, monkeypatch):
    client, _ = app_db
    monkeypatch.setattr(generator, "search", lambda *args, **kwargs: {
        "documents": [["A closure retains its lexical environment."]],
        "metadatas": [[{"source": "notes.pdf", "page": 4}]],
        "distances": [[0.1]],
    })
    monkeypatch.setattr(generator, "groq_client", lambda: SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="A closure retains its lexical environment."))]
        ))
    )))
    response = client.post("/qna/ask", headers=user_headers, json={"question": "What is a closure?"})
    assert response.status_code == 200
    assert response.json()["citations"][0]["source"] == "notes.pdf"
    assert len(response.json()["follow_ups"]) >= 2
    history = client.get("/qna/history", headers=user_headers)
    assert [item["role"] for item in history.json()] == ["user", "assistant"]
    assert history.json()[1]["follow_ups"] == response.json()["follow_ups"]


def test_quiz_attempts_mastery_history_and_ownership(app_db, user_headers, monkeypatch):
    client, sessions = app_db
    monkeypatch.setattr(quiz_generator, "search", lambda *args, **kwargs: {
        "documents": [["A closure retains an enclosing scope."]],
        "metadatas": [[{"source": "notes.pdf", "page": 5}]],
        "distances": [[0.1]],
    })
    output = [{
        "question": "What does a closure retain?",
        "options": ["An enclosing scope", "Only global state", "No state", "A database"],
        "correct_answer": "An enclosing scope",
        "explanation": "It retains its lexical environment.",
        "source": "notes.pdf, page 5",
    }]
    monkeypatch.setattr(quiz_generator, "groq_client", lambda: SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(output)))]
        ))
    )))
    created = client.post("/quiz/generate", headers=user_headers, json={"topic": "Closures"})
    assert created.status_code == 201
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
    history = client.get("/mastery/history?topic=Closures", headers=user_headers)
    assert history.json()[0]["total"] == 1
    weak = client.get("/mastery/weak?threshold=1&min_attempts=1", headers=user_headers)
    assert weak.json() == []


def test_topics_are_owner_scoped_and_use_chunk_counts(app_db, user_headers, monkeypatch):
    client, sessions = app_db
    db = sessions()
    user = db.query(models.User).filter_by(email="learner@example.com").one()
    document = models.Document(owner_id=user.id, filename="notes.pdf", status="processed", topics_source="fallback")
    db.add(document)
    db.flush()
    db.add(models.Topic(user_id=user.id, document_id=document.id, name="Closures"))
    db.commit()
    db.close()
    monkeypatch.setattr(topics_router, "get_topic_chunk_counts", lambda user_id, document_id=None: {"Closures": 3})
    response = client.get("/topics", headers=user_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["topic_count"] == 1
    assert body["document_count"] == 1
    assert body["topics"][0]["chunk_count"] == 3
    assert body["topics"][0]["topics_source"] == "fallback"
