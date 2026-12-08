"""Small, lazy embedding facade shared by indexing and retrieval."""
import os
import threading

import numpy as np

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
_lock = threading.Lock()
_model = None


def _get_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                backend = os.getenv("EMBEDDING_BACKEND", "fastembed").lower()
                if backend == "fastembed":
                    os.environ.setdefault("OMP_NUM_THREADS", "1")
                    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
                    from fastembed import TextEmbedding
                    _model = TextEmbedding(model_name=MODEL_NAME, threads=1, parallel=1)
                elif backend == "sentence_transformers":
                    from sentence_transformers import SentenceTransformer
                    _model = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
                else:
                    raise ValueError("EMBEDDING_BACKEND must be fastembed or sentence_transformers")
    return _model


def _normalize(vectors):
    values = np.asarray(vectors, dtype=np.float32)
    if values.ndim == 1:
        values = values.reshape(1, -1)
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    return values / np.maximum(norms, 1e-12)


def embed_texts(texts):
    """Encode text in small batches and return normalized 384D numpy vectors."""
    if not texts:
        return np.empty((0, 384), dtype=np.float32)
    model = _get_model()
    backend = os.getenv("EMBEDDING_BACKEND", "fastembed").lower()
    output = []
    batch_size = max(1, int(os.getenv("EMBEDDING_BATCH_SIZE", "8")))
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        if backend == "fastembed":
            output.extend(model.embed(batch))
        else:
            output.extend(model.encode(batch, convert_to_numpy=True, show_progress_bar=False))
    return _normalize(output)


def embed_query(text):
    return embed_texts([text])[0]


def release_model():
    """Drop model references after ingestion; the next call reloads lazily."""
    global _model
    with _lock:
        _model = None
    import gc
    gc.collect()
