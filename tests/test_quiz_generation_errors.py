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
        lambda *args, **kwargs: {"documents": [["context"]], "metadatas": [[{"source": "notes.pdf", "page": 1}]]},
    )
    monkeypatch.setattr(
        quiz_generator,
        "format_with_citations",
        lambda results: "study context",
    )
    monkeypatch.setattr(quiz_generator, "groq_client", lambda: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=raw))]
        )))
    ))

    with pytest.raises(QuizGenerationError) as exc:
        quiz_generator.generate_quiz("Algebra", user_id=4)
    assert exc.value.status_code == 422
    assert "quiz" in exc.value.message.lower()
