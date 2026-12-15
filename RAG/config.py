import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def model_name(env_name: str, default: str) -> str:
    return os.getenv(env_name, default)


def ask_min_similarity() -> float:
    """Cosine similarity cutoff for Q&A; cosine Chroma distances map via 1-distance."""
    return float(os.getenv("ASK_MIN_SIMILARITY", "0.30"))


def ask_max_tokens() -> int:
    return int(os.getenv("ASK_MAX_TOKENS", os.getenv("QNA_MAX_TOKENS", "1200")))


@lru_cache(maxsize=1)
def groq_client():
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        from api.exceptions import ModelConfigurationError

        raise ModelConfigurationError("GROQ_API_KEY is not configured")
    from groq import Groq

    timeout = float(os.getenv("GROQ_TIMEOUT_SECONDS", "45"))
    retries = int(os.getenv("GROQ_MAX_RETRIES", "1"))
    if not 1 <= timeout <= 180:
        raise ValueError("GROQ_TIMEOUT_SECONDS must be between 1 and 180")
    if not 0 <= retries <= 5:
        raise ValueError("GROQ_MAX_RETRIES must be between 0 and 5")
    return Groq(api_key=api_key, timeout=timeout, max_retries=retries)


def check_configured_models():
    """Log model IDs configured for this app that are absent from Groq's model list."""
    logger = __import__("logging").getLogger(__name__)
    try:
        from RAG.llm import _available_models, resolved_models
        available = _available_models()
    except Exception as exc:
        logger.warning("Could not verify configured Groq models (%s)", type(exc).__name__)
        return
    logger.info("Available Groq model IDs: %s", ", ".join(sorted(available)))
    purposes = {"taxonomy": "GROQ_TAXONOMY_MODEL", "quiz": "GROQ_QUIZ_MODEL",
                "ask": "GROQ_QNA_MODEL", "revision": "GROQ_REVISION_MODEL"}
    configured = {purposes[purpose]: resolved_models(purpose)[0] for purpose in purposes}
    missing = [f"{name}={value}" for name, value in configured.items() if value not in available]
    if missing:
        logger.warning("Configured Groq model IDs were not found: %s", ", ".join(missing))
