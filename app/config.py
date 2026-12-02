"""Central settings. Every value can be overridden in .env (see .env.example).

Usage:  from app import config
        config.TOP_K, config.QDRANT_URL, ...
"""
import os

from dotenv import load_dotenv

load_dotenv()


def _str(key: str, default: str) -> str:
    return os.getenv(key, default).strip()


def _int(key: str, default: int) -> int:
    return int(_str(key, str(default)))


def _float(key: str, default: float) -> float:
    return float(_str(key, str(default)))


# --- Ollama (runs natively on Windows) ---
OLLAMA_URL: str = _str("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
LLM_MODEL: str = _str("LLM_MODEL", "qwen2.5:3b")
EMBED_MODEL: str = _str("EMBED_MODEL", "bge-m3")
NUM_CTX: int = _int("NUM_CTX", 8192)

# --- Qdrant ---
QDRANT_URL: str = _str("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
COLLECTION: str = _str("COLLECTION", "quillmere_docs")
EMBED_DIM: int = 1024  # bge-m3 output size; fixed by the model, not configurable

# --- Redis semantic cache ---
REDIS_URL: str = _str("REDIS_URL", "redis://127.0.0.1:6379/0")
CACHE_THRESHOLD: float = _float("CACHE_THRESHOLD", 0.92)
CACHE_TTL_SECONDS: int = _int("CACHE_TTL_SECONDS", 86400)
CACHE_MAX_PER_ROLE: int = _int("CACHE_MAX_PER_ROLE", 500)

# --- Retrieval ---
TOP_K: int = _int("TOP_K", 4)
MIN_RETRIEVAL_SCORE: float = _float("MIN_RETRIEVAL_SCORE", 0.40)

# --- Chunking (characters, not tokens: 1800 chars is about 450 tokens) ---
CHUNK_SIZE: int = _int("CHUNK_SIZE", 1800)
CHUNK_OVERLAP: int = _int("CHUNK_OVERLAP", 200)

# --- API (used by the Streamlit UI) ---
API_URL: str = _str("API_URL", "http://127.0.0.1:8000").rstrip("/")

if CHUNK_OVERLAP >= CHUNK_SIZE:
    raise ValueError(f"CHUNK_OVERLAP ({CHUNK_OVERLAP}) must be smaller than CHUNK_SIZE ({CHUNK_SIZE})")
