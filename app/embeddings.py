"""Text embeddings with bge-m3 served by the local Ollama.

Vectors are L2-normalised, so the dot product of two vectors IS their cosine
similarity. Qdrant (Distance.COSINE) and the semantic cache rely on this.

    from app.embeddings import embed, embed_one
    vecs = embed(["first text", "second text"])   # list of 1024-dim vectors
    q = embed_one("How many days can I work remotely?")

Quick check:  python -m app.embeddings
"""
import numpy as np
import requests

from app import config

BATCH_SIZE = 16
TIMEOUT_SECONDS = 120  # first call loads the model into memory, which can take a while


class EmbeddingError(RuntimeError):
    """Raised when Ollama is unreachable or returns something unusable."""


def _embed_batch(texts: list[str]) -> np.ndarray:
    url = f"{config.OLLAMA_URL}/api/embed"
    payload = {"model": config.EMBED_MODEL, "input": texts, "keep_alive": -1}
    try:
        resp = requests.post(url, json=payload, timeout=TIMEOUT_SECONDS)
    except requests.ConnectionError as e:
        raise EmbeddingError(
            f"Cannot reach Ollama at {config.OLLAMA_URL}. Is Ollama running? "
            "(Start the Ollama app, or run 'ollama serve'.)"
        ) from e
    except requests.Timeout as e:
        raise EmbeddingError(f"Ollama did not answer within {TIMEOUT_SECONDS}s at {url}.") from e

    if resp.status_code != 200:
        detail = resp.text[:300]
        hint = ""
        if resp.status_code == 404 or "not found" in detail.lower():
            hint = f" Pull the model first: ollama pull {config.EMBED_MODEL}"
        raise EmbeddingError(f"Ollama /api/embed returned HTTP {resp.status_code}: {detail}.{hint}")

    vectors = np.asarray(resp.json().get("embeddings", []), dtype=np.float32)
    if vectors.ndim != 2 or vectors.shape[0] != len(texts):
        raise EmbeddingError(f"Expected {len(texts)} embeddings, got shape {vectors.shape}.")
    if vectors.shape[1] != config.EMBED_DIM:
        raise EmbeddingError(
            f"Model {config.EMBED_MODEL} returned {vectors.shape[1]}-dim vectors, "
            f"but the Qdrant collection expects {config.EMBED_DIM}."
        )

    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise EmbeddingError("Ollama returned an all-zero embedding.")
    return vectors / norms


def embed(texts: list[str]) -> list[list[float]]:
    """Embed many texts, BATCH_SIZE per request. Returns L2-normalised vectors in input order."""
    if not texts:
        return []
    out: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        out.extend(_embed_batch(texts[start:start + BATCH_SIZE]).tolist())
    return out


def embed_one(text: str) -> list[float]:
    """Embed a single text (e.g. the user's question)."""
    return embed([text])[0]


if __name__ == "__main__":
    import time

    sentences = [
        "How many days per week can I work remotely?",
        "What is the maximum number of remote work days in a week?",
        "What is the hotel limit in Berlin?",
    ]
    t0 = time.perf_counter()
    v = np.asarray(embed(sentences))
    ms = (time.perf_counter() - t0) * 1000
    print(f"{len(v)} vectors, {v.shape[1]} dims, norms {np.round(np.linalg.norm(v, axis=1), 4).tolist()}, {ms:.0f} ms")
    print(f"similar   : {v[0] @ v[1]:.3f}  ({sentences[0]!r} vs {sentences[1]!r})")
    print(f"unrelated : {v[0] @ v[2]:.3f}  ({sentences[0]!r} vs {sentences[2]!r})")
