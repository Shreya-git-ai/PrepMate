import json
from types import SimpleNamespace

import numpy as np

from RAG import llm, quiz_generator
from ingestion import topic_tagger
from ingestion import embed_and_store
from api import models
from RAG.retriever import clean_model_context


def test_resolver_falls_through_404_and_retries_unsupported_parameters(monkeypatch):
    llm.reset_model_cache()
    class ProviderError(Exception):
        def __init__(self, status, text):
            self.status_code = status
            super().__init__(text)

    calls = []
    def create(**kwargs):
        calls.append(kwargs)
        if kwargs["model"] == "broken":
            raise ProviderError(404, "missing model")
        if "reasoning_effort" in kwargs:
            raise ProviderError(400, "unsupported parameter reasoning_effort")
        return object()
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: SimpleNamespace(data=[SimpleNamespace(id="broken"), SimpleNamespace(id="openai/gpt-oss-120b")])),
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm, "groq_client", lambda: client)
    monkeypatch.setenv("GROQ_TAXONOMY_MODEL", "broken")
    assert llm.chat("taxonomy", [], json_object=True) is not None
    assert calls[0]["model"] == "broken"
    assert calls[1]["model"] == "openai/gpt-oss-120b"
    assert calls[-1]["model"] == "openai/gpt-oss-120b" and "reasoning_effort" not in calls[-1]
    llm.reset_model_cache()


def test_legitimate_topic_names_survive_and_unrelated_evidence_drops(monkeypatch):
    names = ["Control Flow", "Type Conversion", "Operator Precedence"]
    topics = topic_tagger.validate_topics(names)
    assert [topic["name"] for topic in topics] == names
    junk = topic_tagger.validate_topics(["first_number", "Marks Friends", "Alice Smith", "lecture.pdf"])
    assert len(junk) == 2  # proper-name filtering comes from chunk evidence, not capitalization
    monkeypatch.setattr("embeddings.embed_texts", lambda values: np.array([[1, 0, 0], [0, 1, 0], [0.99, 0.01, 0], [0.99, 0.01, 0], [0, 0, 1], [0, 0, 1], [0, 0, 1], [0, 0, 1]]))
    kept, rejected = topic_tagger._evidence_filter(
        [{"name": "Supported Concept", "description": "supported"}, {"name": "Unsupported Concept", "description": "unrelated"}],
        [{"text": str(i)} for i in range(6)],
    )
    assert [item["name"] for item in kept] == ["Supported Concept"]
    assert rejected[0]["name"] == "Unsupported Concept"


def test_document_sample_reaches_end_of_forty_page_document():
    chunks = [{"heading": f"Topic {i}", "text": f"page-content-{i}"} for i in range(40)]
    sample = topic_tagger._topic_documents(chunks)
    assert "page-content-0" in sample and "page-content-39" in sample
    assert len(sample) <= 12000


def test_fallback_uses_section_headings_and_not_frequent_word_pairs():
    chunks = [{"heading": "Control Flow", "text": "Conditions choose whether a branch runs. The code follows a path."},
              {"heading": "Type Conversion", "text": "Conversion changes values between numeric types. Invalid strings raise errors."}]
    topics, assignments = topic_tagger._fallback_taxonomy(chunks)
    assert [topic["name"] for topic in topics] == ["Control Flow", "Type Conversion"]
    assert all(topic["description"].endswith(".") for topic in topics)
    assert all(assignments)
    assert not any("conditions code" in topic["name"].lower() for topic in topics)


def test_quiz_context_strips_sources_and_meta_questions_are_dropped(monkeypatch):
    assert clean_model_context("Concept details. [Source: notes.pdf, page 2] notes.pdf", {"source": "notes.pdf"}) == "Concept details."
    meta = {"question": "What does the material explain?", "options": ["One", "Two", "Three", "Four"], "correct_answer": "One"}
    person = {"question": "What did Alice Smith discover?", "options": ["One", "Two", "Three", "Four"], "correct_answer": "One"}
    assert quiz_generator._validate_questions([meta, person]) == []


def test_quiz_prompt_has_no_source_tags_and_metadata_supplies_citation(monkeypatch):
    chunks = ["Arithmetic multiplication occurs before addition in an expression, affecting the final numeric result and its evaluation.",
              "Parentheses change evaluation order and make arithmetic expressions easier to read and reason about clearly."]
    metadata = [{"source": "algebra.pdf", "page": 2}, {"source": "algebra.pdf", "page": 3}]
    monkeypatch.setattr(quiz_generator, "search", lambda *args, **kwargs: {"documents": [chunks], "metadatas": [metadata]})
    monkeypatch.setenv("QUIZ_JUDGE", "0")
    seen = []
    item = {"question": "Which operation is evaluated first?", "options": ["Multiplication", "Addition", "Subtraction", "Division"],
            "correct_answer": "Multiplication", "explanation": "Multiplication has higher precedence.", "evidence_id": "E1"}
    def fake_chat(purpose, messages, **options):
        seen.append(messages[-1]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps([item])))])
    monkeypatch.setattr(quiz_generator, "chat", fake_chat)
    result = quiz_generator.generate_quiz("Operators", 1, num_questions=1)
    assert "[Source:" not in seen[0] and "algebra.pdf" not in seen[0]
    assert "[E1]" in seen[0] and "[E2]" in seen[0]
    assert result[0]["source"] == "algebra.pdf, page 2"


def test_quiz_prompt_supports_easy_medium_and_hard(monkeypatch):
    prompts = []
    monkeypatch.setattr(quiz_generator, "chat", lambda purpose, messages, **options: (
        prompts.append(messages[-1]["content"]) or
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"questions": []}'))])
    ))
    for level, skill in (("easy", "recognition"), ("medium", "application"), ("hard", "multi-step")):
        quiz_generator._call_quiz("Cell Structure", "[E1] cells form tissues", 1, level)
        assert level in prompts[-1] and skill in prompts[-1]


def test_ingestion_persists_topic_tree_and_preserves_topic_ids(app_db, user_headers, monkeypatch):
    _, sessions = app_db
    db = sessions()
    user = db.query(models.User).filter_by(email="learner@example.com").one()
    document = models.Document(owner_id=user.id, filename="biology.pdf", status="processed")
    db.add(document)
    db.flush()
    parent = models.Topic(user_id=user.id, document_id=document.id, name="Cell Structure", description="Old description")
    child = models.Topic(user_id=user.id, document_id=document.id, name="Membrane Transport", description="Old child")
    db.add_all([parent, child])
    db.commit()
    parent_id, child_id, document_id, user_id = parent.id, child.id, document.id, user.id
    db.close()

    monkeypatch.setattr(embed_and_store, "SessionLocal", sessions)
    monkeypatch.setattr(embed_and_store, "embed_texts", lambda texts: np.zeros((len(texts), 8)))
    monkeypatch.setattr(embed_and_store, "delete_document_chunks", lambda *args: None)
    monkeypatch.setattr(embed_and_store, "upsert_chunks", lambda *args: None)
    details = [
        {"name": "Cell Structure", "description": "Parts of a cell.", "learning_objectives": ["Identify organelles"],
         "difficulty": "easy", "confidence_score": 0.8, "supporting_chunk_ids": [], "supporting_pages": [], "parent_topic": None},
        {"name": "Membrane Transport", "description": "Movement through membranes.", "learning_objectives": ["Compare diffusion and osmosis"],
         "difficulty": "medium", "confidence_score": 0.9, "supporting_chunk_ids": [], "supporting_pages": [], "parent_topic": "Cell Structure"},
    ]
    monkeypatch.setattr(embed_and_store, "tag_chunks_batch", lambda chunks: [
        {"topics": ["Cell Structure", "Membrane Transport"], "topic_descriptions": {}, "topic_details": details,
         "topics_source": "llm"} for _ in chunks
    ])
    result = embed_and_store.process_chunks([
        {"text": "Cells contain membrane and organelles.", "page": 2, "source": "biology.pdf", "heading": "Cells"}
    ], user_id, document_id)
    db = sessions()
    saved = {row.name: row for row in db.query(models.Topic).filter_by(document_id=document_id).all()}
    assert result["chunk_count"] == 1
    assert saved["Cell Structure"].id == parent_id
    assert saved["Membrane Transport"].id == child_id
    assert saved["Membrane Transport"].parent_topic_id == parent_id
    assert saved["Membrane Transport"].learning_objectives == ["Compare diffusion and osmosis"]
    assert saved["Membrane Transport"].supporting_chunk_ids == [f"{document_id}_p2_c0"]
    assert saved["Membrane Transport"].supporting_pages == [2]
    db.close()
