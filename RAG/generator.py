import json
import logging
import os
import re

from RAG.config import ask_max_tokens, ask_min_similarity
from RAG.llm import chat
from RAG.prompts import ANSWER_SYSTEM_PROMPT
from RAG.retriever import search, clean_model_context
from api.exceptions import translate_ai_error


OUT_OF_SCOPE_ANSWER = "I couldn't find an answer in your notes."
SMALL_TALK = {
    "hi", "hello", "hey", "thanks", "thank you", "what can you do", "help",
}
logger = logging.getLogger(__name__)

INLINE_CITATION_PATTERNS = (
    re.compile(r"\u3010[^\u3011]*\u3011"),
    re.compile(r"\[[^\]\n]{1,120},\s*p(?:age)?\.?\s*\d+\]", re.IGNORECASE),
    re.compile(r"\(\s*source\s*:\s*[^)]*\)", re.IGNORECASE),
)


def strip_inline_citations(answer):
    """Remove provider-written source markers while preserving Markdown."""
    cleaned = answer or ""
    for pattern in INLINE_CITATION_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"[ \t]+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _fallback_follow_ups(metadatas):
    topics = []
    for metadata in metadatas:
        topics.extend(part.strip() for part in metadata.get("topic", "").split(",") if part.strip())
    topic = next(iter(dict.fromkeys(topics)), None)
    if topic:
        return [f"What do my notes say about {topic}?", f"Can you explain a key point about {topic}?"]
    return ["What is the main idea in these notes?", "Which detail from the notes should I explain further?"]


def _parse_answer_payload(content, metadatas):
    raw = (content or "").strip()
    candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    try:
        payload = json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        payload = None
    if isinstance(payload, dict):
        answer = payload.get("answer", "")
        follow_ups = payload.get("follow_ups", [])
        if not isinstance(answer, str):
            answer = ""
        if not isinstance(follow_ups, list):
            follow_ups = []
        follow_ups = [strip_inline_citations(item).strip() for item in follow_ups if isinstance(item, str) and item.strip()]
        follow_ups = list(dict.fromkeys(item for item in follow_ups if item))[:3]
    else:
        answer = raw
        follow_ups = []
    return strip_inline_citations(answer), follow_ups if len(follow_ups) >= 2 else _fallback_follow_ups(metadatas)


def _parse_evidence_ids(content):
    try:
        payload = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip(), flags=re.I))
        if not isinstance(payload, dict) or not isinstance(payload.get("evidence_ids"), list):
            return None
        return [value for value in payload["evidence_ids"] if isinstance(value, str)]
    except (json.JSONDecodeError, TypeError):
        return None


def _debug(question, filters, results, decision):
    if os.getenv("ASK_DEBUG") != "1":
        return
    logger.info("ASK_DEBUG query=%r filters=%s retrieved=%s similarities=%s decision=%s",
                question, filters, results.get("ids", [[]])[0],
                [round(v, 4) for v in results.get("similarities", [[]])[0]], decision)


def _is_small_talk(question):
    normalized = re.sub(r"[^a-z0-9 ]", "", question.lower()).strip()
    return normalized in SMALL_TALK


def _closest_matches(documents, metadatas):
    citations = []
    for document, metadata in list(zip(documents, metadatas))[:3]:
        citations.append({"source": metadata.get("source", "Unknown document"),
                          "page": int(metadata.get("page", 0)),
                          "snippet": document[:280].strip()})
    return citations


def _assemble_context(documents, metadatas, token_limit=None):
    """Deduplicate retrieved passages and enforce an approximate token budget."""
    token_limit = token_limit or int(os.getenv("ASK_CONTEXT_MAX_TOKENS", "5000"))
    selected, used = [], set()
    # Prefer section diversity among similarly ranked results, then fill any
    # remaining capacity from the original rank order.
    remaining = list(zip(documents, metadatas))
    section_counts = {}
    ordered = []
    while remaining:
        candidate_index = next((i for i, (_, meta) in enumerate(remaining)
                                if section_counts.get((meta.get("document_id"), meta.get("section_path") or meta.get("heading")), 0) < 2), 0)
        document, metadata = remaining.pop(candidate_index)
        section = (metadata.get("document_id"), metadata.get("section_path") or metadata.get("heading"))
        section_counts[section] = section_counts.get(section, 0) + 1
        normalized = " ".join(document.lower().split())
        if not normalized or normalized in used:
            continue
        used.add(normalized)
        cost = max(1, len(document) // 4)
        if cost > token_limit:
            document = document[:token_limit * 4]
            cost = token_limit
        if sum(item[2] for item in selected) + cost > token_limit:
            continue
        selected.append((document, metadata, cost))
    return [(document, metadata) for document, metadata, _ in selected]


def generate_answer(question, user_id, n_results=5, document_id=None, history=None):
    filters = {"user_id": int(user_id), "document_id": document_id}
    if _is_small_talk(question):
        result = {"answer": "Hi! Ask me a question about the notes in your uploaded PDFs, and I’ll look for an answer there.", "citations": [], "follow_ups": []}
        _debug(question, filters, {"ids": [[]], "similarities": [[]]}, "small-talk")
        return result
    results = search(question, user_id=user_id, n_results=n_results, document_id=document_id)
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    similarities = results.get("similarities", [[]])[0]
    threshold = ask_min_similarity()
    # search returns only scoped chunks; at most five chunks means there is
    # too little material for a meaningful out-of-scope cutoff.
    if not documents:
        _debug(question, filters, results, "refused")
        return {"answer": "I couldn't find any processed notes to search.", "citations": [], "follow_ups": []}
    scoped_count = results.get("scoped_count", len(documents))
    keyword_overlaps = results.get("keyword_overlaps", [[]])[0]
    has_lexical_match = bool(keyword_overlaps and max(keyword_overlaps) >= 0.25)
    # With section-sized chunks, up to eight chunks is still a small library;
    # let the grounded prompt judge those rather than applying an early cutoff.
    if (scoped_count > 8 and similarities and max(similarities) < threshold
            and not has_lexical_match):
        citations = _closest_matches(documents, metadatas)
        searched = ", ".join(results.get("searched_sources") or
                              dict.fromkeys(c["source"] for c in citations)) or "your uploaded documents"
        lines = [f"I couldn't find an answer in the notes I searched ({searched}). Closest matches:"]
        lines.extend(f"• {c['source']}, page {c['page']}: {c['snippet']}" for c in citations)
        _debug(question, filters, results, "refused")
        return {"answer": strip_inline_citations("\n".join(lines)), "citations": citations, "follow_ups": []}

    assembled = _assemble_context(documents, metadatas)
    documents, metadatas = [item[0] for item in assembled], [item[1] for item in assembled]
    citations = []
    context_parts = []
    for document, metadata in zip(documents, metadatas):
        source = metadata.get("source", "Unknown document")
        page = int(metadata.get("page", 0))
        snippet = document[:280].strip()
        citations.append({"source": source, "page": page, "snippet": snippet})
        section = metadata.get("section_path") or metadata.get("heading")
        section_label = f"Section: {section}\n" if section else ""
        context_parts.append(f"[E{len(context_parts) + 1}]\n{section_label}" + clean_model_context(document, metadata))

    messages = [{"role": "system", "content": ANSWER_SYSTEM_PROMPT}]
    for turn in (history or [])[-8:]:
        if turn.get("role") in {"user", "assistant"} and turn.get("content"):
            messages.append({"role": turn["role"], "content": turn["content"]})
    messages.append({
        "role": "user",
        "content": "Study context (use only these excerpts; return the evidence_ids that support your answer):\n\n" + "\n\n---\n\n".join(context_parts) + f"\n\nQuestion: {question}",
    })
    try:
        response = chat("ask",
            messages,
            max_tokens=ask_max_tokens(),
            temperature=0.2,
            json_object=True,
        )
    except Exception as exc:
        raise translate_ai_error(exc, context="question answering") from exc
    raw_answer = response.choices[0].message.content
    answer, follow_ups = _parse_answer_payload(raw_answer, metadatas)
    cited_ids = _parse_evidence_ids(raw_answer)
    # The model may cite only evidence labels supplied in this exact prompt.
    if cited_ids is not None:
        citations = [citation for index, citation in enumerate(citations, 1)
                     if f"E{index}" in cited_ids]
    if not citations:
        citations = []
    _debug(question, filters, results, "answered")
    return {"answer": answer, "citations": citations, "follow_ups": follow_ups}
