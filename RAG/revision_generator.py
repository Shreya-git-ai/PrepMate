import json
import re

from RAG.config import groq_client, model_name
from RAG.prompts import REVISION_SYSTEM_PROMPT
from RAG.retriever import search
from api.exceptions import NoStudyMaterialError, RevisionGenerationError, translate_ai_error


def generate_revision_notes(topic: str, user_id: int, n_results: int = 10):
    results = search(topic, user_id=user_id, topic=topic, n_results=n_results)
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    if not documents:
        raise NoStudyMaterialError(topic)

    sources = set()
    excerpts = []
    for document, metadata in zip(documents, metadatas):
        source = metadata.get("source", "Unknown document")
        page = int(metadata.get("page", 0))
        sources.add((source, page))
        excerpts.append(f"[Source: {source}; page: {page}]\n{document}")

    try:
        response = groq_client().chat.completions.create(
            model=model_name("GROQ_REVISION_MODEL", "openai/gpt-oss-20b"),
            messages=[
                {"role": "system", "content": REVISION_SYSTEM_PROMPT},
                {"role": "user", "content": f"Topic: {topic}\n\n" + "\n\n---\n\n".join(excerpts)},
            ],
            temperature=0.2,
        )
    except Exception as exc:
        raise translate_ai_error(exc, context="revision generation") from exc
    raw = response.choices[0].message.content or ""
    cleaned = re.sub(r"^```json|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise RevisionGenerationError("Revision response was not valid JSON") from exc

    if not isinstance(parsed, list):
        raise RevisionGenerationError("Revision response did not contain a list")
    notes = []
    for item in parsed:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            continue
        try:
            citation = (str(item["source"]), int(item["page"]))
        except (KeyError, TypeError, ValueError):
            continue
        if citation in sources:
            notes.append({"text": item["text"], "source": citation[0], "page": citation[1]})
    if not 3 <= len(notes) <= 6:
        raise RevisionGenerationError("Revision response did not include 3 to 6 valid cited bullets")
    return notes
