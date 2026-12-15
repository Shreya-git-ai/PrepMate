import json
from types import SimpleNamespace

import pytest

from RAG import revision_generator
from api.exceptions import RevisionGenerationError


def test_revision_bullets_use_only_their_valid_evidence_pages(monkeypatch):
    documents = [[
        "A stack follows last in, first out order for stored elements.",
        "A queue follows first in, first out order for stored elements.",
    ]]
    metadatas = [[
        {"source": "structures.pdf", "page": 3},
        {"source": "structures.pdf", "page": 8},
    ]]
    monkeypatch.setattr(revision_generator, "search", lambda *args, **kwargs: {
        "documents": documents, "metadatas": metadatas,
    })
    notes = [
        {"text": "A queue removes the element that has waited longest.", "evidence_id": "E2"},
        {"text": "Queue order is first in, first out.", "evidence_id": "E2"},
        {"text": "The queue preserves arrival order.", "evidence_id": "E2"},
    ]
    seen = []

    def fake_chat(_purpose, messages, **_kwargs):
        seen.append(messages[-1]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"notes": notes})))])

    monkeypatch.setattr(revision_generator, "chat", fake_chat)
    result = revision_generator.generate_revision_notes("Queues", 1)
    assert "[E1]" in seen[0] and "[E2]" in seen[0]
    assert all(note["source"] == "structures.pdf" and note["page"] == 8 for note in result)


def test_revision_discards_unrecognized_evidence_ids(monkeypatch):
    monkeypatch.setattr(revision_generator, "search", lambda *args, **kwargs: {
        "documents": [["A queue follows first in, first out order." * 3]],
        "metadatas": [[{"source": "queues.pdf", "page": 1}]],
    })
    monkeypatch.setattr(revision_generator, "chat", lambda *args, **kwargs: SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"notes": [
            {"text": f"Revision point {index}.", "evidence_id": "E99"} for index in range(3)
        ]})))],
    ))
    with pytest.raises(RevisionGenerationError):
        revision_generator.generate_revision_notes("Queues", 1)
