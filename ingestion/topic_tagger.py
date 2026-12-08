"""Build a human-readable taxonomy and assign each chunk to its best topics."""

import json
import logging
import re
from collections import Counter

import numpy as np

from RAG.config import groq_client, model_name
from RAG.prompts import TOPIC_SYSTEM_PROMPT
from api.exceptions import AIServiceError, translate_ai_error

logger = logging.getLogger(__name__)
MIN_TOPICS = 3
MAX_TOPICS = 10
FALLBACK_MIN_SIMILARITY = 0.18
CODE_WORDS = {
    "print", "range", "len", "int", "float", "str",
    "true", "false", "none", "return", "def", "if", "else", "elif", "for",
    "while", "and", "or", "not", "in", "is", "break", "continue", "pass",
}
TOPIC_NOUNS = {
    "and", "arguments", "assignment", "basics", "behavior", "blocks", "casting", "classes", "comparison",
    "conditions", "conditionals", "collections", "concatenation", "control", "data",
    "definitions", "expressions", "formatting", "functions", "handling", "input",
    "iteration", "items", "keys", "logic", "loops", "methods", "mutation", "operators",
    "output", "parameters", "processing", "references", "returns", "scope", "sequences",
    "slicing", "statements", "strings", "structures", "trees", "tuples", "types", "values", "variables",
    "comprehensions", "exceptions", "modules", "recursion",
}


def _topic_documents(chunks):
    parts = []
    for index, chunk in enumerate(chunks):
        heading = chunk.get("heading", "") if isinstance(chunk, dict) else ""
        text = chunk.get("text", "") if isinstance(chunk, dict) else str(chunk)
        parts.append(f"Chunk {index + 1}; heading: {heading or 'None'}\n{text[:300]}")
    return "\n\n".join(parts)[:12000]


def _request_taxonomy(chunks, max_topics):
    response = groq_client().chat.completions.create(
        model=model_name("GROQ_TAXONOMY_MODEL", "qwen/qwen3.6-27b"),
        messages=[
            {"role": "system", "content": TOPIC_SYSTEM_PROMPT.format(max_topics=max_topics)},
            {"role": "user", "content": "Document headings and chunk excerpts:\n\n" + _topic_documents(chunks)},
        ],
        temperature=0.1,
        reasoning_effort="none",
        reasoning_format="hidden",
    )
    raw = response.choices[0].message.content or ""
    return _parse_topics(raw)


def build_topic_taxonomy(chunks, max_topics=MAX_TOPICS):
    """Return validated {name, description} entries, retrying malformed output once."""
    if not chunks:
        return []
    effective_max = max_topics
    last_error = None
    for attempt in range(2):
        try:
            candidates = _request_taxonomy(chunks, effective_max)
            topics = validate_topics(candidates)
            if len(topics) >= MIN_TOPICS:
                return topics[:effective_max]
            last_error = ValueError("Fewer than three valid concept topics were returned")
        except Exception as exc:
            last_error = exc
            if attempt == 0 and (_is_transient(exc) or isinstance(exc, ValueError)):
                logger.warning("Topic taxonomy response failed; retrying once (%s)", type(exc).__name__)
                continue
    if last_error:
        raise translate_ai_error(last_error, context="topic taxonomy") from last_error
    raise ValueError("Topic taxonomy could not be built")


def _is_transient(error):
    status = getattr(error, "status_code", None)
    return status in {408, 429, 500, 502, 503, 504} or "timeout" in str(error).lower()


def tag_chunks_batch(chunks, similarity_threshold=FALLBACK_MIN_SIMILARITY, top_k=2):
    """Tag chunks with LLM topic assignments, falling back to semantic clustering."""
    if not chunks:
        return []
    texts = [chunk.get("text", "") if isinstance(chunk, dict) else str(chunk) for chunk in chunks]
    try:
        taxonomy = build_topic_taxonomy(chunks)
    except Exception as exc:
        return _cluster_fallback(texts, exc)
    try:
        assignments = _assign_topics(texts, taxonomy, top_k)
        source = "llm"
        error_message = None
    except Exception as exc:
        safe_error = _log_safe_exception(exc)
        try:
            assignments = _similarity_assignments(texts, taxonomy, similarity_threshold)
            source = "fallback"
            error_message = _short_error(safe_error)
        except Exception as fallback_exc:
            return _cluster_fallback(texts, fallback_exc)
    descriptions = {topic["name"]: topic["description"] for topic in taxonomy}
    return [
        {"text": texts[i], "topics": [taxonomy[j]["name"] for j in indices],
         "topics_source": source, "topic_descriptions": descriptions, "topics_error": error_message}
        for i, indices in enumerate(assignments)
    ]


def _cluster_fallback(texts, error):
    safe_error = _log_safe_exception(error)
    try:
        fallback_topics, assignments = _fallback_taxonomy(texts)
    except Exception:
        logger.exception("KMeans topic fallback failed; using a single readable study topic")
        fallback_topics = [{"name": "Study Concepts", "description": "Main concepts covered in this study material."}]
        assignments = [[0] for _ in texts]
    return [
        {"text": texts[i], "topics": [fallback_topics[j]["name"] for j in indices],
         "topics_source": "fallback", "topic_descriptions": {t["name"]: t["description"] for t in fallback_topics},
         "topics_error": _short_error(safe_error)}
        for i, indices in enumerate(assignments)
    ]


def _assign_topics(chunks, taxonomy, top_k):
    name_map = {topic["name"].casefold(): i for i, topic in enumerate(taxonomy)}
    results = []
    for start in range(0, len(chunks), 25):
        batch = chunks[start:start + 25]
        prompt = {
            "topics": taxonomy,
            "chunks": [{"id": i, "text": text[:700]} for i, text in enumerate(batch)],
        }
        response = groq_client().chat.completions.create(
            model=model_name("GROQ_TAXONOMY_MODEL", "qwen/qwen3.6-27b"),
            messages=[
                {"role": "system", "content": "Assign each chunk to the 1 or 2 best matching supplied topics. Return JSON only as {\"assignments\":[{\"chunk\":0,\"topics\":[\"Exact Topic Name\"]}]}. Use only names from the taxonomy."},
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
            temperature=0.1,
            reasoning_effort="none",
            reasoning_format="hidden",
        )
        payload = _parse_json_object(response.choices[0].message.content or "")
        assigned = {int(item["chunk"]): item.get("topics", []) for item in payload.get("assignments", [])
                    if isinstance(item, dict) and str(item.get("chunk", "")).isdigit()}
        mapped = {}
        for i, text in enumerate(batch):
            names = assigned.get(i, [])
            indices = list(dict.fromkeys(name_map[name.casefold()] for name in names
                                         if isinstance(name, str) and name.casefold() in name_map))[:top_k]
            if not indices:
                raise ValueError("Topic assignment omitted a valid taxonomy name")
            mapped[i] = indices
        results.extend(mapped[i] for i in range(len(batch)))
    return results


def _similarity_assignments(texts, taxonomy, threshold=FALLBACK_MIN_SIMILARITY):
    from embeddings import embed_texts
    descriptions = [f"{topic['name']}: {topic['description']}" for topic in taxonomy]
    topic_vectors = embed_texts(descriptions)
    chunk_vectors = embed_texts(texts)
    all_scores = chunk_vectors @ topic_vectors.T
    assignments = []
    for scores in all_scores:
        selected = [int(i) for i, score in enumerate(scores) if float(score) >= threshold]
        if not selected:
            selected = [int(scores.argmax())]
        assignments.append(sorted(selected, key=lambda i: float(scores[i]), reverse=True)[:2])
    return assignments


def validate_topics(candidates):
    """Reject identifiers, generic/code labels and duplicate or overlong names."""
    valid, seen = [], set()
    for candidate in candidates:
        if isinstance(candidate, str):
            name, description = candidate.strip(), "Key ideas and examples covered in the notes."
        elif isinstance(candidate, dict):
            name = str(candidate.get("name", "")).strip()
            description = re.sub(r"\s+", " ", str(candidate.get("description", ""))).strip()
        else:
            continue
        name = re.sub(r"[\s.:;]+$", "", name)
        words = name.split()
        key = name.casefold()
        if (not name or key in seen or len(words) > 5 or "(" in name or "=" in name
                or re.search(r"[_\d]", name) or re.search(r"[a-z][A-Z]", name)
                or name.lower() in {"introduction", "overview", "uncategorized", "study material"}
                or (len(words) == 1 and words[0].islower())
                or all(word.casefold() in CODE_WORDS for word in words)):
            continue
        # Two unrelated title-cased words are usually a person's name, unless the
        # second word is a recognizable concept noun (e.g. String Methods).
        if (len(words) == 2 and all(re.fullmatch(r"[A-Z][a-z]+", word) for word in words)
                and words[-1].casefold() not in TOPIC_NOUNS):
            continue
        name = " ".join(word[0].upper() + word[1:] if word else word for word in words)
        valid.append({
            "name": name,
            "description": (description or f"Key ideas about {name.lower()} in the notes.")[:240],
        })
        seen.add(key)
    return valid


def _parse_topics(raw):
    cleaned = _strip_thinking(raw)
    payload = _json_payload(cleaned)
    if isinstance(payload, dict):
        payload = payload.get("topics", [])
    if not isinstance(payload, list):
        raise ValueError("Topic taxonomy response must be a JSON array")
    return payload


def _parse_json_array(raw):
    """Backward-compatible helper for older tests and reindex scripts."""
    return _parse_topics(raw)


def _parse_json_object(raw):
    payload = _json_payload(_strip_thinking(raw))
    if not isinstance(payload, dict):
        raise ValueError("Topic assignment response must be a JSON object")
    return payload


def _strip_thinking(raw):
    return re.sub(r"<think>.*?</think>", "", raw, flags=re.S | re.I).strip()


def _json_payload(raw):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = min((i for i in (cleaned.find("{"), cleaned.find("[")) if i >= 0), default=-1)
        if start >= 0:
            end = max(cleaned.rfind("}"), cleaned.rfind("]")) + 1
            try:
                return json.loads(cleaned[start:end])
            except json.JSONDecodeError:
                pass
    raise ValueError("Could not parse JSON from topic model response")


def _fallback_taxonomy(chunks):
    from embeddings import embed_texts

    count = len(chunks)
    if count == 0:
        return [], []
    k = 1 if count == 1 else min(count, max(3, min(8, count // 3)))
    try:
        vectors = embed_texts(chunks).astype(np.float32, copy=False)
    except Exception:
        # Dev/test environments without the ONNX model still get a bounded NumPy path.
        token_rows = [_topic_tokens(text) for text in chunks]
        vocabulary = list(dict.fromkeys(token for row in token_rows for token in row))
        lookup = {token: index for index, token in enumerate(vocabulary)}
        vectors = np.zeros((count, max(1, len(vocabulary))), dtype=np.float32)
        for row_index, row in enumerate(token_rows):
            for token, frequency in Counter(row).items():
                vectors[row_index, lookup[token]] = frequency
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors /= np.maximum(norms, 1e-12)
    # Deterministic, bounded k-means over the same normalized MiniLM vectors.
    centers = vectors[np.linspace(0, count - 1, k, dtype=int)].copy()
    labels = np.zeros(count, dtype=int)
    for _ in range(8):
        labels = np.argmax(vectors @ centers.T, axis=1)
        for cluster in range(k):
            members = vectors[labels == cluster]
            if len(members):
                center = members.mean(axis=0)
                centers[cluster] = center / max(float(np.linalg.norm(center)), 1e-12)
    stop = {"the", "and", "for", "are", "this", "that", "with", "from", "into", "will", "you", "your", "has", "have", "was", "were", "can", "not", "but", "they", "them", "then", "when", "what", "how", "which", "also", "each", "use", "using", "used"}
    topics, assignments = [], [[] for _ in chunks]
    seen_names = set()
    for label in sorted(set(int(value) for value in labels)):
        rows = np.flatnonzero(labels == label)
        counts = Counter(token for row in rows for token in _topic_tokens(chunks[int(row)])
                         if token not in stop and len(token) > 2 and not token.isdigit())
        top = [term for term, _ in counts.most_common(2)]
        name = " ".join(word.title() for word in top) or f"Study Concepts {label + 1}"
        if name.casefold() in seen_names:
            name = f"{name} {label + 1}"
        seen_names.add(name.casefold())
        topic = {"name": name, "description": f"Key ideas about {name.lower()} found in these notes."}
        topics.append(topic)
        index = len(topics) - 1
        for row in rows:
            assignments[int(row)].append(index)
    return topics, assignments


def _prose_only(text):
    prose = []
    for line in text.splitlines():
        stripped = line.strip()
        words = stripped.split()
        if (not stripped or stripped.startswith(("```", "~~~", "#"))
                or re.search(r"[{};]|=>|==|!=|\+=|\w\s*=(?!=)", stripped)
                or re.search(r"\b(?:print|input)\s*\(|^return\s+|^(?:break|continue|pass)\b|\bdef\s+\w+|\bfor\s+\w+\s+in\b|\b(?:if|while)\s+.+:", stripped)
                or (len(words) <= 6 and all(word[:1].isupper() for word in words))):
            continue
        prose.append(stripped)
    return " ".join(prose)


def _topic_tokens(text):
    tokens = re.findall(r"[A-Za-z][A-Za-z-]{2,}", text)
    return [token.lower() for token in tokens
            if token.lower() not in CODE_WORDS and not re.search(r"[a-z][A-Z]", token)]


def _short_error(error):
    message = getattr(error, "message", None) or str(error)
    message = re.sub(r"gsk_[A-Za-z0-9_-]+", "[redacted]", message)
    return re.sub(r"\s+", " ", message)[:240]


def _log_safe_exception(error):
    if isinstance(error, (AIServiceError, ValueError)):
        safe = error
    else:
        safe = translate_ai_error(error, context="topic tagging")
    try:
        raise safe from None
    except AIServiceError:
        logger.exception("Topic tagging failed; deterministic fallback is being used")
    return safe


def topics_to_metadata_string(topics):
    return ",".join(topics)
