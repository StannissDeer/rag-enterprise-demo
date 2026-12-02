"""The online RAG flow: question + role -> Response.

    1) embed the question once (bge-m3)                    -> embed_ms
    2) semantic cache lookup for this role                 -> cache_ms   (HIT: return here)
    3) Qdrant search with the RBAC filter                  -> retrieve_ms
    4) refusal check: nothing relevant enough -> no LLM call
    5) LLM answer from the retrieved chunks (qwen2.5:3b)   -> llm_ms
    6) store the answer in the role's cache (not if refused)

The same query vector is used for the cache and for retrieval.
"""
import logging
import time

from app import cache, config
from app.embeddings import embed_one
from app.generation import NOT_FOUND, chat, generate, is_not_found
from app.models import ROLES, Response, Timings
from app.retrieval import retrieve

log = logging.getLogger("rag.pipeline")


def _ms(t0: float) -> float:
    return (time.perf_counter() - t0) * 1000


def answer(question: str, role: str) -> Response:
    question = " ".join(question.split())
    if not question:
        raise ValueError("The question is empty.")
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}; valid roles are {ROLES}")

    t_total = time.perf_counter()
    timings = Timings()

    # 1) embed
    t = time.perf_counter()
    vector = embed_one(question)
    timings.embed_ms = _ms(t)

    # 2) cache (a Redis problem must not break answering, it only disables the cache)
    t = time.perf_counter()
    try:
        cached = cache.lookup(vector, role)
    except Exception as e:  # noqa: BLE001
        log.warning("cache lookup failed, continuing without cache: %s", e)
        cached = None
    timings.cache_ms = _ms(t)
    if cached is not None:
        timings.total_ms = _ms(t_total)
        cached.cache_hit = True
        cached.timings = timings
        return cached

    # 3) retrieve (RBAC filter inside the vector search)
    t = time.perf_counter()
    chunks = retrieve(vector, role)
    timings.retrieve_ms = _ms(t)

    # 4) refusal: only chunks above MIN_RETRIEVAL_SCORE go to the LLM
    relevant = [c for c in chunks if c.score >= config.MIN_RETRIEVAL_SCORE]
    if not relevant:
        timings.total_ms = _ms(t_total)
        return Response(answer=NOT_FOUND, sources=[], cache_hit=False, refused=True, timings=timings)

    # 5) generate
    t = time.perf_counter()
    text = generate(question, relevant)
    timings.llm_ms = _ms(t)
    refused = is_not_found(text)

    timings.total_ms = _ms(t_total)
    response = Response(
        answer=NOT_FOUND if refused else text,
        sources=[] if refused else relevant,
        cache_hit=False,
        refused=refused,
        timings=timings,
    )

    # 6) cache (refused answers are not cached)
    if not refused:
        try:
            cache.store(question, vector, role, response)
        except Exception as e:  # noqa: BLE001
            log.warning("cache store failed: %s", e)
    return response


def warmup() -> dict[str, float]:
    """Load both models into GPU memory, so the first real question is not slow."""
    out = {}
    t = time.perf_counter()
    embed_one("warm up")
    out["embed_ms"] = _ms(t)
    t = time.perf_counter()
    chat([{"role": "user", "content": "Reply with OK."}], max_tokens=5)
    out["llm_ms"] = _ms(t)
    return out
