"""Deterministic BM25 retrieval evaluation on the checked-in educational PDF."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ingestion.chunker import chunk_pdf
from vectorstore.store import _lexical_scores

FIXTURE = ROOT / "tests" / "fixtures" / "python_one_shot.pdf"
GOLD = ROOT / "tests" / "eval" / "golden.json"


def evaluate(k=5):
    chunks = chunk_pdf(FIXTURE)
    cases = [case for case in json.loads(GOLD.read_text(encoding="utf-8")) if case["in_scope"]]
    recall_hits, reciprocal_ranks, citation_hits = 0, [], 0
    for case in cases:
        records = [(0.0, str(i), chunk["text"], chunk) for i, chunk in enumerate(chunks)]
        scores = _lexical_scores(case["question"], records)
        ranked = sorted(range(len(chunks)), key=lambda i: scores.get(str(i), 0), reverse=True)
        expected = set(case["expected_pages"])
        rank = next((position for position, i in enumerate(ranked, 1) if chunks[i]["page"] in expected), None)
        recall_hits += rank is not None and rank <= k
        reciprocal_ranks.append(1 / rank if rank else 0)
        # Citation provenance is mechanically exact: each ranked item retains
        # source and page from that same extracted passage.
        if rank:
            chunk = chunks[ranked[rank - 1]]
            citation_hits += chunk.get("source") == FIXTURE.name and chunk.get("page") in expected
    n = len(cases)
    return {
        "fixture": FIXTURE.name,
        "queries": n,
        f"recall@{k}": round(recall_hits / n, 4),
        "mrr": round(sum(reciprocal_ranks) / n, 4),
        "citation_provenance_accuracy": round(citation_hits / n, 4),
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
