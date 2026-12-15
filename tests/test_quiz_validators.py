import json
from types import SimpleNamespace

from RAG import quiz_generator


def _item(question="Which operation multiplies before addition?", options=None, answer="Multiplication"):
    return {"question": question, "options": options or ["Multiplication", "Addition", "Subtraction", "Division"],
            "correct_answer": answer, "explanation": "Multiplication has higher precedence.", "evidence_id": "E1"}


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


def test_quiz_validation_metrics_count_duplicates_and_reasons():
    metrics = {"rejected_question_count": 0, "duplicate_question_count": 0,
               "preliminary_valid_question_count": 0, "validation_failure_reasons": {}}
    valid = quiz_generator._validate_questions(
        [_item("Which operation multiplies before addition?"),
         _item("Which operation multiplies before addition!!!"),
         _item("What does the document explain?")], metrics=metrics)
    assert len(valid) == 1
    assert metrics["rejected_question_count"] == 2
    assert metrics["duplicate_question_count"] == 1
    assert metrics["validation_failure_reasons"]["duplicate_question"] == 1


def test_production_quiz_judge_rejects_incomplete_boolean_verdict(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setattr(quiz_generator, "chat", lambda *args, **kwargs: SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"verdicts":[true]}'))]))
    metrics = {"correctness_evaluated_count": 0, "correctness_passed_count": 0,
               "unsupported_question_count": 0, "rejected_question_count": 0,
               "validation_failure_reasons": {}}
    assert quiz_generator._judge_questions([_item()], "[E1] evidence", metrics=metrics) == []
    assert metrics["validation_failure_reasons"]["judge_schema_missing_dimensions"] == 1


def test_generation_shuffles_correct_answer_position_with_mocked_groq(monkeypatch):
    monkeypatch.setattr(quiz_generator, "search", lambda *a, **k: {"documents": [["Arithmetic operators multiply before addition in these expressions, which changes the calculated result for these problems and numeric examples." , "Parentheses can explicitly change the order of evaluation for arithmetic expressions and make the intended result clearer to the reader."]],
        "metadatas": [[{"source": "fixture.pdf", "page": 4}, {"source": "fixture.pdf", "page": 5}]]})
    monkeypatch.setenv("QUIZ_JUDGE", "0")
    response_data = [_item()]
    monkeypatch.setattr(quiz_generator, "chat", lambda *args, **kwargs: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(response_data)))]))
    monkeypatch.setattr(quiz_generator.random, "shuffle", lambda values: values.reverse())
    result = quiz_generator.generate_quiz("operators", user_id=1, num_questions=1)
    assert result[0]["options"] == list(reversed(response_data[0]["options"]))
    assert result[0]["options"].index(result[0]["correct_answer"]) == 3
