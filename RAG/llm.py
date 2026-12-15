"""Purpose-aware Groq model selection and compatibility retries."""

import logging
import os
from functools import lru_cache

from RAG.config import groq_client

logger = logging.getLogger(__name__)
PREFERENCE = ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile",
              "qwen/qwen3-32b", "llama-3.1-8b-instant")
ENV = {"taxonomy": "GROQ_TAXONOMY_MODEL", "quiz": "GROQ_QUIZ_MODEL",
       "ask": "GROQ_QNA_MODEL", "revision": "GROQ_REVISION_MODEL"}


@lru_cache(maxsize=1)
def _available_models():
    return {item.id for item in groq_client().models.list().data}


@lru_cache(maxsize=4)
def resolved_models(purpose):
    configured = os.getenv(ENV[purpose], "").strip()
    try:
        available = _available_models()
    except Exception as exc:
        logger.warning("Could not resolve %s models against models.list() (%s); using preferences", purpose, type(exc).__name__)
        available = set(PREFERENCE)
    choices = ([configured] if configured else []) + [model for model in PREFERENCE if model != configured]
    candidates = [model for model in choices if model in available]
    chosen = candidates[0] if candidates else None
    if chosen is None:
        chosen = configured or PREFERENCE[0]
    logger.info("Resolved %s model: %s", purpose, chosen)
    return [chosen] + [model for model in candidates if model != chosen]


def reset_model_cache():
    _available_models.cache_clear()
    resolved_models.cache_clear()


def _reasoning(model):
    if model.startswith("qwen/qwen3"):
        return {"reasoning_effort": "none", "reasoning_format": "hidden"}
    if model.startswith("openai/gpt-oss"):
        return {"reasoning_effort": "low"}
    return {}


def _unsupported_parameter(exc):
    message = str(exc).lower()
    return getattr(exc, "status_code", None) == 400 and any(word in message for word in
        ("unsupported", "reasoning_effort", "reasoning_format", "response_format", "unknown parameter"))


def _not_found(exc):
    return getattr(exc, "status_code", None) == 404


def chat(purpose, messages, **opts):
    """Call purpose model with JSON preference and compatibility/model fallbacks."""
    client = groq_client()
    prefer_json = opts.pop("json_object", False)
    last = None
    for model in resolved_models(purpose):
        base = {"model": model, "messages": messages, **opts}
        attempts = []
        if prefer_json:
            response_format = {"response_format": {"type": "json_object"}}
            attempts.append({**response_format, **_reasoning(model)})
            attempts.append(response_format)
        attempts.append(_reasoning(model))
        attempts.append({})
        seen = set()
        for extra in attempts:
            marker = repr(sorted(extra.items()))
            if marker in seen:
                continue
            seen.add(marker)
            try:
                response = client.chat.completions.create(**base, **extra)
                logger.info("Final %s model: %s", purpose, model)
                return response
            except Exception as exc:
                last = exc
                if _not_found(exc):
                    logger.warning("%s model %s returned 404; trying next candidate", purpose, model)
                    break
                if _unsupported_parameter(exc) and extra:
                    logger.warning("%s model %s rejected optional parameters; retrying without them (%s)", purpose, model, type(exc).__name__)
                    continue
                if _unsupported_parameter(exc) and not extra:
                    logger.warning("%s model %s rejected request parameters after compatibility retries; trying next candidate (%s)", purpose, model, type(exc).__name__)
                    break
                raise
    if last:
        raise last
    raise RuntimeError("No Groq models available")
