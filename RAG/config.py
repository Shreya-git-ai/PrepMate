import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def model_name(env_name: str, default: str) -> str:
    if env_name == "GROQ_TAXONOMY_MODEL":
        default = os.getenv("GROQ_QUIZ_MODEL", "llama-3.3-70b-versatile")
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

    return Groq(api_key=api_key)


def check_configured_models():
    """Log model IDs configured for this app that are absent from Groq's model list."""
    logger = __import__("logging").getLogger(__name__)
    try:
        available = {item.id for item in groq_client().models.list().data}
    except Exception as exc:
        logger.warning("Could not verify configured Groq models (%s)", type(exc).__name__)
        return
    logger.info("Available Groq model IDs: %s", ", ".join(sorted(available)))
    configured = {
        "GROQ_QNA_MODEL": model_name("GROQ_QNA_MODEL", "llama-3.3-70b-versatile"),
        "GROQ_QUIZ_MODEL": model_name("GROQ_QUIZ_MODEL", "llama-3.3-70b-versatile"),
        "GROQ_REVISION_MODEL": model_name("GROQ_REVISION_MODEL", "llama-3.3-70b-versatile"),
        "GROQ_TAXONOMY_MODEL": model_name("GROQ_TAXONOMY_MODEL", "llama-3.3-70b-versatile"),
    }
    missing = [f"{name}={value}" for name, value in configured.items() if value not in available]
    if missing:
        logger.warning("Configured Groq model IDs were not found: %s", ", ".join(missing))
