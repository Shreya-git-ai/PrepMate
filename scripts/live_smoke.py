"""Live end-to-end smoke run. Creates one random account, then removes only that account and its rows."""

import argparse
import os
import secrets
import sys
import time
import uuid
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", required=True, help="Exact HTTPS Render API base URL")
    parser.add_argument("--expected-target", required=True, help="Exact DATABASE_TARGET_ID confirmation")
    parser.add_argument("--timeout", type=int, default=300, help="Document processing deadline in seconds")
    args = parser.parse_args()
    if os.getenv("ENV", "").lower() != "production" or args.expected_target != os.getenv("DATABASE_TARGET_ID", ""):
        print("FAIL: production environment and matching --expected-target are required; no requests sent")
        return 2
    from api.deployment_config import validate_production_environment
    try:
        validate_production_environment()
    except ValueError as exc:
        print(f"FAIL: {exc}; no requests sent")
        return 2
    base = args.api.rstrip("/")
    if not base.startswith("https://"):
        print("FAIL: --api must use HTTPS; no requests sent")
        return 2

    smoke_email = f"prepmate-smoke-{uuid.uuid4().hex}@example.com"
    smoke_password = secrets.token_urlsafe(30)
    registered_user_id = None
    signup_confirmed = False
    outcome = 1
    try:
        with httpx.Client(base_url=base, timeout=45.0, follow_redirects=False) as client:
            health = client.get("/health"); health.raise_for_status()
            ready = client.get("/ready"); ready.raise_for_status()
            created = client.post("/auth/signup", json={"email": smoke_email, "password": smoke_password})
            signup_confirmed = created.status_code == 201
            created.raise_for_status()
            registered_user_id = int(created.json()["id"])
            token_resp = client.post("/auth/login", data={"username": smoke_email, "password": smoke_password})
            token_resp.raise_for_status()
            client.headers["Authorization"] = "Bearer " + token_resp.json()["access_token"]

            fixture = ROOT / "tests" / "fixtures" / "python_one_shot.pdf"
            with fixture.open("rb") as pdf:
                uploaded = client.post("/documents/upload", files={"file": ("prepmate-smoke.pdf", pdf, "application/pdf")})
            uploaded.raise_for_status()
            doc_id = int(uploaded.json()["id"])
            deadline = time.monotonic() + args.timeout
            while True:
                doc_resp = client.get(f"/documents/{doc_id}"); doc_resp.raise_for_status()
                status = doc_resp.json()["status"]
                if status == "processed":
                    break
                if status == "failed":
                    raise RuntimeError("uploaded test PDF processing failed")
                if time.monotonic() >= deadline:
                    raise RuntimeError("timed out waiting for test PDF processing")
                time.sleep(3)

            topics_resp = client.get("/topics", params={"document_id": doc_id}); topics_resp.raise_for_status()
            topics = topics_resp.json().get("topics", [])
            if not topics:
                raise RuntimeError("processed smoke document yielded no topics")
            topic = topics[0]["name"]
            answer = client.post("/qna/ask", json={"question": f"Summarize the key idea in {topic}.", "document_id": doc_id})
            answer.raise_for_status()
            if not answer.json().get("answer"):
                raise RuntimeError("Q&A returned an empty answer")

            quiz_resp = client.post("/quiz/generate", json={"topic": topic, "document_id": doc_id, "num_questions": 3, "difficulty": "easy"})
            quiz_resp.raise_for_status()
            quiz = quiz_resp.json()
            if not quiz.get("questions"):
                raise RuntimeError("quiz generation returned no questions")
            run_resp = client.post(f"/quiz/{quiz['id']}/runs"); run_resp.raise_for_status()
            run_id = run_resp.json()["id"]
            for question in quiz["questions"]:
                result = client.post("/quiz/attempt", json={
                    "run_id": run_id, "question_id": question["id"],
                    "selected_option": question["options"][0],
                })
                result.raise_for_status()
            finish = client.post(f"/quiz/runs/{run_id}/finish"); finish.raise_for_status()
            mastery = client.get("/mastery/all"); mastery.raise_for_status()
            topic_mastery = next((item for item in mastery.json() if item["topic"] == topic), None)
            if topic_mastery is None or topic_mastery["total_attempts"] < len(quiz["questions"]):
                raise RuntimeError("mastery did not reflect the smoke quiz submissions")
        outcome = 0
        print("PASS: health/readiness, signup/login, PDF processing, topics, Q&A, quiz, submissions, and mastery")
    except Exception as exc:
        print(f"FAIL: smoke workflow stopped ({type(exc).__name__}); response details withheld")
    finally:
        if signup_confirmed and registered_user_id is not None:
            try:
                from sqlalchemy import text
                from api.database import SessionLocal
                from api.models import User
                db = SessionLocal()
                try:
                    query = db.query(User).filter(User.email == smoke_email)
                    if registered_user_id is not None:
                        query = query.filter(User.id == registered_user_id)
                    user = query.one_or_none()
                    if user is None:
                        raise RuntimeError("smoke account was not found in cleanup database; API/database targets may differ")
                    # This unique account was created by this invocation. Remove its vector rows first;
                    # ORM ownership cascades remove only its documents, topics, chats, quizzes and attempts.
                    db.execute(text("DELETE FROM document_chunks WHERE user_id = :uid"), {"uid": user.id})
                    db.delete(user)
                    db.commit()
                    print("PASS: smoke-created account and owned application rows cleaned up")
                finally:
                    db.close()
            except Exception as exc:
                outcome = 1
                print(f"FAIL: scoped cleanup failed ({type(exc).__name__}); account ID {registered_user_id} is retained for manual cleanup")
        elif registered_user_id is not None:
            print("NOTICE: signup outcome was ambiguous; no database cleanup was attempted")
    return outcome


if __name__ == "__main__":
    raise SystemExit(main())
