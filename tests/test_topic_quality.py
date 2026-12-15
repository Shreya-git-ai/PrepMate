import json
from types import SimpleNamespace

import pytest

from ingestion import topic_tagger
from ingestion.chunker import _page_chunks, chunk_pdf
from RAG.config import model_name


FIXTURE = "tests/fixtures/python_one_shot.pdf"
EXPECTED = [
    {"name": "Variables & Input", "description": "Store values and read text entered by a user."},
    {"name": "Strings", "description": "Work with sequences of characters."},
    {"name": "Operators", "description": "Calculate values and assign results."},
    {"name": "Comparison & Logical Operators", "description": "Compare values and combine conditions."},
    {"name": "Conditionals", "description": "Choose branches based on conditions."},
    {"name": "Loops", "description": "Repeat instructions over conditions or sequences."},
    {"name": "Lists", "description": "Store ordered mutable collections."},
    {"name": "Tuples", "description": "Store ordered immutable collections."},
    {"name": "Functions", "description": "Group reusable instructions and return values."},
]


def test_model_name_reads_its_own_environment_setting(monkeypatch):
    monkeypatch.delenv("GROQ_TAXONOMY_MODEL", raising=False)
    monkeypatch.delenv("GROQ_QUIZ_MODEL", raising=False)
    assert model_name("GROQ_TAXONOMY_MODEL", "unused") == "unused"
    monkeypatch.setenv("GROQ_QUIZ_MODEL", "llama-test")
    assert model_name("GROQ_QUIZ_MODEL", "unused") == "llama-test"
    monkeypatch.setenv("GROQ_TAXONOMY_MODEL", "qwen/custom-model")
    assert model_name("GROQ_TAXONOMY_MODEL", "unused") == "qwen/custom-model"


def _fake_groq(content, calls=None):
    def create(**kwargs):
        if calls is not None:
            calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


@pytest.mark.parametrize("wrap_think", [False, True])
def test_taxonomy_parses_clean_and_think_wrapped_json(monkeypatch, wrap_think):
    calls = []
    content = json.dumps({"topics": EXPECTED})
    if wrap_think:
        content = "<think>Reason silently.</think>\n" + content
    client = _fake_groq(content, calls)
    monkeypatch.setattr(topic_tagger, "chat", lambda purpose, messages, **opts: client.chat.completions.create(model="test", messages=messages, **opts, reasoning_effort="none", reasoning_format="hidden"))
    monkeypatch.setattr(topic_tagger, "_evidence_filter", lambda topics, chunks: (topics, []))
    chunks = chunk_pdf(FIXTURE)
    topics = topic_tagger.build_topic_taxonomy(chunks)
    assert [topic["name"] for topic in topics] == [topic["name"] for topic in EXPECTED]
    assert all(topic["description"] for topic in topics)
    assert calls[0]["reasoning_effort"] == "none"
    assert calls[0]["reasoning_format"] == "hidden"
    assert "Python_in_One_Shot.pdf" not in calls[0]["messages"][-1]["content"]


def test_topic_assignments_accept_only_taxonomy_names(monkeypatch):
    taxonomy = topic_tagger.validate_topics(EXPECTED)
    assigned = json.dumps({"assignments": [{"chunk": 0, "topics": ["Loops", "Not a Topic"]}]})
    calls = []
    monkeypatch.setattr(topic_tagger, "build_topic_taxonomy", lambda chunks: taxonomy)
    client = _fake_groq(assigned, calls)
    monkeypatch.setattr(topic_tagger, "chat", lambda purpose, messages, **opts: client.chat.completions.create(model="test", messages=messages, **opts))
    tagged = topic_tagger.tag_chunks_batch([{"text": "for item in items: print(item)", "heading": "Loops"}])
    assert tagged[0]["topics"] == ["Loops"]
    assert tagged[0]["topics_source"] == "llm"
    assert len(calls) == 1


def test_failed_assignment_uses_embedding_similarity_fallback(monkeypatch):
    taxonomy = topic_tagger.validate_topics(EXPECTED)
    monkeypatch.setattr(topic_tagger, "build_topic_taxonomy", lambda chunks: taxonomy)
    monkeypatch.setattr(topic_tagger, "_assign_topics", lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError("timed out")))
    monkeypatch.setattr(topic_tagger, "_similarity_assignments", lambda texts, topics, threshold: [[0] for _ in texts])
    tagged = topic_tagger.tag_chunks_batch(["A variable stores a value."])
    assert tagged[0]["topics"] == ["Variables & Input"]
    assert tagged[0]["topics_source"] == "fallback"
    assert tagged[0]["topics_error"]


def test_identifier_and_author_like_topic_names_are_rejected():
    accepted = topic_tagger.validate_topics([
        "first_number", "isGreater", "range", "Introduction", "Alice Smith",
        "An extremely long list with too many words", "Comparison Operators",
    ])
    assert [topic["name"] for topic in accepted] == ["Alice Smith", "Comparison Operators"]


def test_failed_taxonomy_uses_tfidf_kmeans_topics_not_code_lines(monkeypatch, caplog):
    class RateLimit(Exception):
        status_code = 429

    calls = []

    def fail(**kwargs):
        calls.append(kwargs)
        raise RateLimit("busy")

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fail)))
    monkeypatch.setattr(topic_tagger, "chat", lambda purpose, messages, **opts: client.chat.completions.create(**opts))
    chunks = chunk_pdf(FIXTURE)
    chunks += [{"text": "first_number = 1\nprint(first_number)", "heading": ""}]
    tagged = topic_tagger.tag_chunks_batch(chunks)
    names = {name for item in tagged for name in item["topics"]}
    assert len(calls) == 1
    assert names
    assert not names.intersection({"first_number", "is_greater", "range"})
    assert all(item["topics_source"] == "fallback" for item in tagged)
    assert "fallback" in caplog.text.lower()


def test_python_one_shot_fixture_is_split_by_page_and_keeps_code_blocks():
    chunks = chunk_pdf(FIXTURE)
    assert len(chunks) == 10
    assert {chunk["heading"] for chunk in chunks} >= {"Variables and Input", "Conditionals", "Functions"}
    assert all(chunk["source"] == "python_one_shot.pdf" and chunk["page"] > 0 for chunk in chunks)
    assert all(len(chunk["text"]) <= 1000 for chunk in chunks)

    page_chunks = _page_chunks(
        "Loops\n\nThis section repeats instructions over a sequence.\n\n"
        "for item in items:\n    print(item)\n    count += 1\n    total = total + count"
    )
    code_piece = next(chunk["text"] for chunk in page_chunks if "for item in items" in chunk["text"])
    assert "print(item)" in code_piece and "total = total + count" in code_piece

    fenced = _page_chunks("Loops\n\n```python\nfor item in items:\n    print(item)\n```\n\nMore notes.")
    fenced_code = next(chunk["text"] for chunk in fenced if "```python" in chunk["text"])
    assert "for item in items:" in fenced_code and "print(item)" in fenced_code and "```" in fenced_code
