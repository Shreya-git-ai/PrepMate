import os

from RAG.config import groq_client, model_name
from RAG.prompts import ANSWER_SYSTEM_PROMPT
from RAG.retriever import search
from api.exceptions import translate_ai_error


OUT_OF_SCOPE_ANSWER = "I couldn't find this in your notes."


def generate_answer(question, user_id, n_results=4, document_id=None, history=None):
    results = search(question, user_id=user_id, n_results=n_results, document_id=document_id)
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]
    threshold = float(os.getenv("QNA_DISTANCE_THRESHOLD", "0.75"))
    if not documents or (distances and min(distances) > threshold):
        return {"answer": OUT_OF_SCOPE_ANSWER, "citations": []}

    citations = []
    context_parts = []
    for document, metadata in zip(documents, metadatas):
        source = metadata.get("source", "Unknown document")
        page = int(metadata.get("page", 0))
        snippet = document[:280].strip()
        citations.append({"source": source, "page": page, "snippet": snippet})
        context_parts.append(f"{document}\n[Source: {source}, page {page}]")

    messages = [{"role": "system", "content": ANSWER_SYSTEM_PROMPT}]
    for turn in (history or [])[-8:]:
        if turn.get("role") in {"user", "assistant"} and turn.get("content"):
            messages.append({"role": turn["role"], "content": turn["content"]})
    messages.append({
        "role": "user",
        "content": "Study context:\n\n" + "\n\n---\n\n".join(context_parts) + f"\n\nQuestion: {question}",
    })
    try:
        response = groq_client().chat.completions.create(
            model=model_name("GROQ_QNA_MODEL", "openai/gpt-oss-120b"),
            max_tokens=int(os.getenv("QNA_MAX_TOKENS", "1200")),
            messages=messages,
        )
    except Exception as exc:
        raise translate_ai_error(exc, context="question answering") from exc
    return {"answer": response.choices[0].message.content or "", "citations": citations}
