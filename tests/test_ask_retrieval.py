from pathlib import Path
from types import SimpleNamespace

import chromadb
import pytest
from chromadb.utils import embedding_functions
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from RAG import generator, retriever
from api import models
from ingestion.chunker import chunk_pdf
from scripts import reindex_chroma

FIXTURE = Path(__file__).parent / "fixtures" / "certificate.pdf"

def test_citation_cleanup_preserves_markdown_and_followups():
    import json
    marker = chr(0x3010) + "Certificate.pdf, p.1" + chr(0x3011)
    content = "## Award\n**Name** is printed on it. " + marker + "\nSee [Certificate.pdf, p.1] (source: Certificate.pdf)."
    answer, follow_ups = generator._parse_answer_payload(json.dumps({
        "answer": content,
        "follow_ups": ["Who receives it?", "What date is shown?"],
    }), [{"topic": "Certificate"}])
    assert "## Award" in answer
    assert "**Name**" in answer
    assert chr(0x3010) not in answer
    assert "[Certificate.pdf, p.1]" not in answer
    assert "(source:" not in answer
    assert follow_ups == ["Who receives it?", "What date is shown?"]

def _embedding():
    return embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")


def test_real_embedding_scoped_search_and_answer_citations(tmp_path, monkeypatch):
    client = chromadb.PersistentClient(path=str(tmp_path / "vectors"))
    collection = client.create_collection("prepmate", metadata={"hnsw:space": "cosine"}, embedding_function=_embedding())
    text = chunk_pdf(FIXTURE)[0]["text"]
    collection.add(ids=["17_p1_c0", "other_p1_c0"], documents=[text, "Quantum mechanics describes wave functions and particles."], metadatas=[
        {"user_id": 5, "document_id": 17, "source": "Certificate.pdf", "page": 1, "topic": "Certificate"},
        {"user_id": 8, "document_id": 18, "source": "Physics.pdf", "page": 1, "topic": "Physics"},
    ])
    monkeypatch.setattr(retriever, "get_collections", lambda: collection)
    result = retriever.search("certificate is awarded to?", user_id=5, n_results=3)
    assert result["ids"] == [["17_p1_c0"]]
    assert result["similarities"][0][0] == pytest.approx(1 - result["distances"][0][0])

    class FakeGroq:
        def __init__(self, **kwargs):
            pass
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    assert "Certificate.pdf, page 1" in kwargs["messages"][-1]["content"]
                    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="The learner receives it after completion."))])
    monkeypatch.setattr(generator, "search", lambda *a, **k: result)
    monkeypatch.setattr(generator, "groq_client", lambda: FakeGroq())
    answer = generator.generate_answer("certificate is awarded to?", user_id=5)
    assert answer["answer"].startswith("The learner")
    assert answer["citations"][0]["source"] == "Certificate.pdf"
    assert answer["citations"][0]["page"] == 1


def test_greeting_skips_retrieval_and_out_of_scope_shows_closest_matches(monkeypatch):
    monkeypatch.setattr(generator, "search", lambda *a, **k: pytest.fail("greeting must skip retrieval"))
    assert generator.generate_answer("Hi!", user_id=1)["citations"] == []

    results = {"ids": [[str(i) for i in range(9)]], "documents": [[f"unrelated passage {i}" for i in range(9)]],
               "metadatas": [[{"source": "Notes.pdf", "page": i + 1} for i in range(9)]],
               "similarities": [[0.2] * 9], "scoped_count": 9}
    monkeypatch.setattr(generator, "search", lambda *a, **k: results)
    answer = generator.generate_answer("Explain mitochondria", user_id=1)
    assert "Notes.pdf" in answer["answer"] and "Closest matches" in answer["answer"]
    assert len(answer["citations"]) == 3

    lexical = {"ids": [["certificate"]], "documents": [["A certificate is given on completion."]],
               "metadatas": [[{"source": "Certificate.pdf", "page": 1}]],
               "similarities": [[0.18]], "keyword_overlaps": [[1.0]], "scoped_count": 9}
    monkeypatch.setattr(generator, "search", lambda *a, **k: lexical)
    class FakeClient:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="The notes mention a certificate."))])
    monkeypatch.setattr(generator, "groq_client", lambda: FakeClient())
    assert generator.generate_answer("certificate", user_id=1)["answer"].startswith("The notes")


def test_short_document_skips_threshold_and_single_page_fixture_is_extracted(monkeypatch):
    assert len(chunk_pdf(FIXTURE)) == 1
    result = {"ids": [["one"]], "documents": [["Certificate is awarded to the learner."]],
              "metadatas": [[{"source": "Certificate.pdf", "page": 1}]], "similarities": [[0.01]], "scoped_count": 1}
    monkeypatch.setattr(generator, "search", lambda *a, **k: result)
    called = []
    class FakeClient:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    called.append(True)
                    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="partial answer"))])
    monkeypatch.setattr(generator, "groq_client", lambda: FakeClient())
    assert generator.generate_answer("who receives the certificate?", user_id=1)["answer"] == "partial answer"
    assert called


def test_reindex_is_idempotent_and_removes_legacy_chunks(app_db, user_headers, tmp_path):
    _, sessions = app_db
    db = sessions()
    user = db.query(models.User).filter_by(email="learner@example.com").one()
    raw = tmp_path / "raw"
    (raw / "1").mkdir(parents=True)
    pdf_path = raw / "1" / "certificate.pdf"
    pdf_path.write_bytes(FIXTURE.read_bytes())
    document = models.Document(owner_id=user.id, filename="Certificate.pdf", storage_path="1/certificate.pdf", status="processed")
    db.add(document)
    db.flush()
    db.add(models.Topic(user_id=user.id, document_id=document.id, name="Certificate"))
    db.commit()

    vector_dir = tmp_path / "vectorstore"
    client = chromadb.PersistentClient(path=str(vector_dir))
    collection = client.create_collection("prepmate", metadata={"hnsw:space": "cosine"}, embedding_function=_embedding())
    collection.add(ids=["legacy"], documents=["Old unowned course material"], metadatas=[{"source": "legacy.pdf", "page": 1}])
    assert reindex_chroma.reindex(apply=True, vector_dir=vector_dir, upload_dir=raw, db=db)["legacy"] == 1
    assert reindex_chroma.reindex(apply=True, vector_dir=vector_dir, upload_dir=raw, db=db)["rebuilt"] == 1
    rebuilt = client.get_collection("prepmate")
    data = rebuilt.get(include=["metadatas"])
    assert data["ids"] == [f"{document.id}_p1_c0"]
    assert data["metadatas"][0]["user_id"] == int(user.id)
    assert data["metadatas"][0]["document_id"] == int(document.id)
    assert data["metadatas"][0]["topic"] == "Certificate"
    assert rebuilt.metadata["hnsw:space"] == "cosine"
    db.close()
