from RAG import retriever
from vectorstore.store import search_chunks


class FakeCollection:
    def __init__(self):
        self.filters = []

    def count(self):
        return 3

    def get(self, where, include):
        self.filters.append(where)
        return {"ids": ["a", "b", "other-user"], "metadatas": [[
            {"user_id": 9, "topic": "Algebra,Geometry"},
            {"user_id": 9, "topic": "Geometry"},
            {"user_id": 2, "topic": "Algebra"},
        ]]}

    def query(self, query_texts, n_results, where):
        self.filters.append(where)
        return {
            "ids": [["a", "b", "other-user"]],
            "documents": [["chunk A", "chunk B", "private"]],
            "metadatas": [[
                {"user_id": 9, "topic": "Algebra,Geometry"},
                {"user_id": 9, "topic": "Geometry"},
                {"user_id": 2, "topic": "Algebra"},
            ]],
            "distances": [[0.1, 0.2, 0.3]],
            "uris": None,
            "data": None,
        }


def test_topic_fallback_never_returns_untagged_or_other_user_chunks(monkeypatch):
    collection = FakeCollection()
    monkeypatch.setattr(retriever, "get_collections", lambda: collection)
    result = retriever.search("algebra", user_id=9, topic="Algebra", n_results=3)

    assert result["ids"] == [["a"]]
    assert result["documents"] == [["chunk A"]]
    where = collection.filters[-1]
    assert where == {"user_id": 9} or {"user_id": 9} in where.get("$and", [])


def test_hybrid_retrieval_uses_exact_terms_to_resolve_semantic_tie(monkeypatch):
    class HybridCollection:
        def get(self, where, include):
            return {"ids": ["semantic", "exact"], "metadatas": [
                {"user_id": 9, "document_id": 1, "source": "a.pdf", "page": 1, "topic": "Science"},
                {"user_id": 9, "document_id": 1, "source": "a.pdf", "page": 2, "topic": "Science"},
            ]}

        def query(self, query_texts, n_results, where):
            return {
                "ids": [["semantic", "exact"]],
                "documents": [["A scientific discussion of related systems.", "Photosynthesis converts light into chemical energy in plants."]],
                "metadatas": [[
                    {"user_id": 9, "document_id": 1, "source": "a.pdf", "page": 1, "topic": "Science"},
                    {"user_id": 9, "document_id": 1, "source": "a.pdf", "page": 2, "topic": "Science"},
                ]],
                "distances": [[0.1, 0.2]],
            }

    monkeypatch.setenv("VECTOR_BACKEND", "chroma")
    records, count = search_chunks("photosynthesis", 9, 2, collection_override=HybridCollection())
    assert count == 2
    assert records[0][1] == "exact"
