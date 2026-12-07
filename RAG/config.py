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

    return Groq(api_key=api_key)
