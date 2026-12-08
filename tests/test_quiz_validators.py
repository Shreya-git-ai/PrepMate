import json
from types import SimpleNamespace

from RAG import quiz_generator


def _item(question="Which operation multiplies before addition?", options=None, answer="Multiplication"):
    return {"question": question, "options": options or ["Multiplication", "Addition", "Subtraction", "Division"],
            "correct_answer": answer, "explanation": "Multiplication has higher precedence.", "source": "page 4"}


def test_validator_drops_forbidden_phrases_case_insensitively():
    assert quiz_generator._validate_questions([_item("According to the NOTES, what is true?")]) == []
    assert quiz_generator._validate_questions([_item("What does the text say?")]) == []


def test_validator_deduplicates_normalized_and_near_duplicate_questions():
    items = [_item("What operation multiplies before addition?"),
             _item("What operation multiplies before addition!!!"),
             _item("Which operation multiplies before addition?")]
    assert len(quiz_generator._validate_questions(items)) == 1


def test_validator_drops_repeated_options_and_missing_answer():
    assert quiz_generator._validate_questions([_item(options=["x", "x", "y", "z"])]) == []
    assert quiz_generator._validate_questions([_item(answer="Missing")]) == []


def test_generation_shuffles_correct_answer_position_with_mocked_groq(monkeypatch):
    monkeypatch.setattr(quiz_generator, "search", lambda *a, **k: {"documents": [["Arithmetic operators." ]],
        "metadatas": [[{"source": "fixture.pdf", "page": 4}]]})
    response_data = [_item()]
    monkeypatch.setattr(quiz_generator, "groq_client", lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(response_data)))])
    ))))
    monkeypatch.setattr(quiz_generator.random, "shuffle", lambda values: values.reverse())
    result = quiz_generator.generate_quiz("operators", user_id=1, num_questions=1)
    assert result[0]["options"] == list(reversed(response_data[0]["options"]))
    assert result[0]["options"].index(result[0]["correct_answer"]) == 3
