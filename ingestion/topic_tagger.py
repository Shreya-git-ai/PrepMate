import json
import re
from functools import lru_cache

from sentence_transformers import util

from RAG.config import groq_client, model_name
from RAG.prompts import TOPIC_SYSTEM_PROMPT
from api.exceptions import translate_ai_error


@lru_cache(maxsize=1)
def _get_embed_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer("all-MiniLM-L6-V2")


def build_topic_taxonomy(chunks, max_topics=15):
    sample = chunks[:20]
    effective_max = min(max_topics, max(3, len(sample) * 2))
    try:
        response = groq_client().chat.completions.create(
            model=model_name("GROQ_TAXONOMY_MODEL", "qwen/qwen3.6-27b"),
            messages=[
                {"role": "system", "content": TOPIC_SYSTEM_PROMPT.format(max_topics=effective_max)},
                {"role": "user", "content": "Document excerpts:\n\n" + "\n\n---\n\n".join(sample)},
            ],
            temperature=0.2,
        )
    except Exception as exc:
        raise translate_ai_error(exc, context="topic taxonomy") from exc
    raw = response.choices[0].message.content or ""
    topics = _parse_json_array(raw)
    if not topics or not all(isinstance(topic, str) and topic.strip() for topic in topics):
        raise ValueError("Taxonomy build returned no valid topics")
    return topics


def tag_chunks_batch(chunks, similarity_threshold=0.35, top_k=2):
    if not chunks:
        return []
    try:
        taxonomy = build_topic_taxonomy(chunks)
    except Exception:
        return [
            {"text": chunk, "topics": [_fallback_topic(chunk)], "topics_source": "fallback"}
            for chunk in chunks
        ]
    model = _get_embed_model()
    topic_embeddings = model.encode(taxonomy, convert_to_tensor=True)
    chunk_embeddings = model.encode(chunks, convert_to_tensor=True, show_progress_bar=True)
    similarities = util.cos_sim(chunk_embeddings, topic_embeddings)

    tagged = []
    for index, chunk in enumerate(chunks):
        row = similarities[index]
        top_indices = row.argsort(descending=True)[:top_k]
        topics = [taxonomy[j] for j in top_indices if row[j] >= similarity_threshold]
        tagged.append({"text": chunk, "topics": topics or ["Uncategorized"], "topics_source": "llm"})
    return tagged


def _fallback_topic(chunk):
    """Use the first useful line as a stable, human-readable section label."""
    for line in chunk.splitlines():
        candidate = re.sub(r"^#+\s*|^[\d. )-]+", "", line).strip(" #\t:-")
        if 4 <= len(candidate) <= 72 and len(candidate.split()) <= 10:
            return candidate
    sentence = re.split(r"[.!?\n]", chunk.strip(), maxsplit=1)[0].strip()
    if sentence:
        return sentence[:60].rstrip(" ,;:")
    return "Study material"


def topics_to_metadata_string(topics):
    return ",".join(topics)


def _parse_json_array(raw):
    cleaned = re.sub(r"^```json|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        pass
    matches = re.findall(r"\[[^\[\]]*\]", cleaned, re.DOTALL)
    for match in reversed(matches):
        try:
            parsed = json.loads(match)
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            continue
    raise ValueError(f"Could not parse topic list from LLM output: {raw[:200]}")
