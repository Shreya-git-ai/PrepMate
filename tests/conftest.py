import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SECRET_KEY"] = "pytest-secret-for-tests-only"
os.environ["GROQ_API_KEY"] = "pytest-key"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "30"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api import models
import api.app as api_app
from api.app import app
from api.database import Base, get_db
from api.routers import ingestion


@pytest.fixture
def app_db(monkeypatch):
    monkeypatch.setattr(api_app, "get_groq_status", lambda: "missing")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(ingestion, "SessionLocal", test_sessions)
    with TestClient(app) as client:
        yield client, test_sessions
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def user_headers(app_db):
    client, _ = app_db
    email = "learner@example.com"
    assert client.post("/auth/signup", json={"email": email, "password": "password123"}).status_code == 201
    token_response = client.post("/auth/login", data={"username": email, "password": "password123"})
    assert token_response.status_code == 200
    return {"Authorization": f"Bearer {token_response.json()['access_token']}"}
