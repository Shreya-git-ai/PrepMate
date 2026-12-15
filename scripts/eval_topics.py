"""Evaluate topic quality for one PDF. Live mode calls the configured Groq service."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ingestion.chunker import chunk_pdf
from ingestion import topic_tagger
from RAG.llm import reset_model_cache, resolved_models

FIXTURES = json.loads((ROOT / "tests/eval/topic_fixtures.json").read_text(encoding="utf-8"))
JUNK = re.compile(r"(?:\b[a-z]+_[a-z0-9_]+\b|\b\d+\b|\.pdf\b|https?://|\b(?:alice|bob|john|jane|mary|smith|jones)\s+[A-Z][a-z]+\b)", re.I)


def _fixture_for(chunks):
    joined = " ".join(c["text"].lower() for c in chunks)
    return max(FIXTURES, key=lambda fixture: sum(k.lower() in joined for group in fixture["keywords"] for k in group))


def _contains(text, keyword):
    return re.search(r"(?<!\w)" + re.escape(keyword) + r"(?!\w)", text, re.IGNORECASE) is not None


def _mock_taxonomy(chunks, max_topics, rejected=None):
    fixture = _fixture_for(chunks)
    topics = []
    for i, name in enumerate(fixture["concepts"][:max_topics]):
        matching = next((c for c in chunks if name.casefold() in c.get("heading", "").casefold()), None)
        matching = matching or next((c for c in chunks if any(_contains(c["text"], key) for key in fixture["keywords"][i])), None)
        topics.append({"name": name, "description": matching["text"][:220] if matching else name})
    return topics


def _mock_assign(chunks, taxonomy, top_k):
    assigned = []
    for chunk in chunks:
        text = chunk.lower()
        scores = [sum(word in text for word in topic["name"].lower().split()) for topic in taxonomy]
        chosen = max(range(len(scores)), key=lambda i: scores[i])
        assigned.append([chosen])
    return assigned


def _mock_evidence_filter(topics, chunks):
    kept = []
    for topic in topics:
        fixture = _fixture_for(chunks)
        try:
            index = fixture["concepts"].index(topic["name"])
            keywords = fixture["keywords"][index]
        except ValueError:
            keywords = [topic["name"]]
        support = [i for i, chunk in enumerate(chunks)
                   if any(_contains(chunk.get("text", ""), key) for key in keywords)]
        if support:
            item = dict(topic)
            item["confidence_score"] = 1.0
            item["supporting_chunk_ids"] = []
            item["supporting_pages"] = sorted({int(chunks[i].get("page", 0)) for i in support})
            kept.append(item)
    return kept, []


def run(path, live=False):
    if Path(path).suffix.lower() == ".pdf":
        chunks = chunk_pdf(path)
    else:
        blocks = [part.strip() for part in Path(path).read_text(encoding="utf-8").split("\n\n") if part.strip()]
        chunks = []
        for page, block in enumerate(blocks, 1):
            lines = block.splitlines()
            chunks.append({"heading": lines[0], "text": "\n".join(lines[1:]) or lines[0], "page": page, "source": Path(path).name})
    if not chunks:
        raise ValueError("PDF contains no extractable text")
    if not live:
        topic_tagger._request_taxonomy = _mock_taxonomy
        topic_tagger._assign_topics = _mock_assign
        topic_tagger._evidence_filter = _mock_evidence_filter
    tagged = topic_tagger.tag_chunks_batch(chunks)
    counts = {}
    pages = {}
    for chunk, row in zip(chunks, tagged):
        for name in row["topics"]:
            counts[name] = counts.get(name, 0) + 1
            pages.setdefault(name, set()).add(int(chunk.get("page", 0)))
    names = list(counts)
    fixture = _fixture_for(chunks)
    expected = fixture["concepts"]
    def aligns(name, concept):
        return name.casefold() == concept.casefold() or any(
            _contains(name, word) for word in re.findall(r"[A-Za-z]{4,}", concept)
        )
    matched = {concept for concept in expected if any(aligns(name, concept) for name in names)}
    unsupported = sum(not any(aligns(name, concept) for concept in expected) for name in names)
    normalized_names = [" ".join(re.findall(r"[a-z0-9]+", name.lower())) for name in names]
    duplicate_rate = (len(normalized_names) - len(set(normalized_names))) / max(1, len(normalized_names))
    precision = len(names) - unsupported
    precision = precision / max(1, len(names))
    recall = len(matched) / max(1, len(expected))
    f1 = 2 * precision * recall / max(0.0001, precision + recall)
    junk_rate = sum(bool(JUNK.search(name)) for name in names) / max(1, len(names))
    covered = sum(row["topics_source"] != "fallback" for row in tagged)
    page_values = [int(c.get("page", 0)) for c in chunks]
    low, high = min(page_values), max(page_values)
    first_end, last_start = low + (high - low) / 3, low + 2 * (high - low) / 3
    first_covered = any(int(chunk.get("page", 0)) <= first_end and row["topics_source"] != "fallback" for chunk, row in zip(chunks, tagged))
    last_covered = any(int(chunk.get("page", 0)) >= last_start and row["topics_source"] != "fallback" for chunk, row in zip(chunks, tagged))
    print(f"Mode: {'live' if live else 'fixture-oracle smoke test'}")
    print(f"Chunks: {len(chunks)}")
    if live:
        selected = {purpose: resolved_models(purpose)[0] for purpose in ("taxonomy", "quiz", "ask", "revision")}
    else:
        selected = {purpose: os.getenv(topic_tagger_model_env, "").strip() or "openai/gpt-oss-120b"
                    for purpose, topic_tagger_model_env in (("taxonomy", "GROQ_TAXONOMY_MODEL"),
                        ("quiz", "GROQ_QUIZ_MODEL"), ("ask", "GROQ_QNA_MODEL"), ("revision", "GROQ_REVISION_MODEL"))}
    if live:
        print("Resolved models: " + ", ".join(f"{purpose}={selected[purpose]}" for purpose in selected))
    for name in names:
        description = next((row["topic_descriptions"].get(name, "") for row in tagged if name in row["topics"]), "")
        print(f"- {name}: {description} ({counts[name]} chunks)")
    print(f"Junk rate: {junk_rate:.1%}")
    print(f"Unsupported topic rate: {unsupported / max(1, len(names)):.1%}")
    print(f"Duplicate topic rate: {duplicate_rate:.1%}")
    print(f"Expected concept precision / recall / F1: {precision:.1%} / {recall:.1%} / {f1:.1%}")
    print(f"Coverage: {covered / len(chunks):.1%}")
    print(f"Page coverage (first and last thirds): {int(first_covered) + int(last_covered)}/2 ({(int(first_covered) + int(last_covered)) / 2:.1%})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--live", action="store_true", help="use the configured Groq key and real model")
    args = parser.parse_args()
    reset_model_cache()
    run(args.pdf, args.live)


if __name__ == "__main__":
    main()
