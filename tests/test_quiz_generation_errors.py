import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("GROQ_API_KEY", "test-key")

from api.exceptions import NoStudyMaterialError, QuizGenerationError
from RAG import quiz_generator


def test_empty_retrieval_raises_not_found(monkeypatch):
    monkeypatch.setattr(
        quiz_generator,
        "search",
        lambda *args, **kwargs: {"documents": [[]], "metadatas": [[]]},
    )

    with pytest.raises(NoStudyMaterialError) as exc:
        quiz_generator.generate_quiz("Algebra", user_id=4)
    assert exc.value.status_code == 404
    assert "Algebra" in exc.value.message


@pytest.mark.parametrize("raw", ["not JSON", "[]"])
def test_invalid_quiz_output_raises_unprocessable(monkeypatch, raw):
    monkeypatch.setattr(
        quiz_generator,
        "search",
            lambda *args, **kwargs: {"documents": [["This context contains enough meaningful words for testing quiz generation correctly and reliably with several added details to exceed the meaningful content threshold.", "Additional context describes a second concept using a complete sentence with useful information plus further facts for this quiz generation test."]], "metadatas": [[{"source": "notes.pdf", "page": 1}, {"source": "notes.pdf", "page": 2}]]},
    )
    monkeypatch.setattr(
        quiz_generator, "chat", lambda *args, **kwargs: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])
    )
    monkeypatch.setenv("QUIZ_JUDGE", "0")

    with pytest.raises(QuizGenerationError) as exc:
        quiz_generator.generate_quiz("Algebra", user_id=4)
    assert exc.value.status_code == 422
    assert "quiz" in exc.value.message.lower()
