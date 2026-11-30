"""Role-aware dense retrieval from Qdrant.

    from app.embeddings import embed_one
    from app.retrieval import retrieve
    chunks = retrieve(embed_one(question), role="Employee")

The RBAC filter is applied INSIDE the vector search (Qdrant pre-filters on the
indexed allowed_roles field), not after it. Chunks the role may not see are
never returned, so they can never reach the LLM.

retrieve() returns the top-k chunks with their cosine scores and does not cut
on MIN_RETRIEVAL_SCORE: the pipeline decides what is "relevant enough".
"""
from qdrant_client import QdrantClient, models

from app import config
from app.models import ROLES, Chunk

_client: QdrantClient | None = None


def _get_client() -> QdrantClient:
    global _client
    if _client is None:
        _client = QdrantClient(url=config.QDRANT_URL, timeout=30)
    return _client


def role_filter(role: str) -> models.Filter:
    """Qdrant filter: only chunks whose allowed_roles contains `role`."""
    return models.Filter(must=[models.FieldCondition(key="allowed_roles", match=models.MatchAny(any=[role]))])


def retrieve(query_vector: list[float], role: str, k: int = config.TOP_K) -> list[Chunk]:
    """Top-k chunks visible to `role`, best first, each with its cosine similarity in `score`."""
    if role not in ROLES:
        # An unknown role would silently match nothing; fail loudly instead.
        raise ValueError(f"Unknown role {role!r}; valid roles are {ROLES}")
    if len(query_vector) != config.EMBED_DIM:
        raise ValueError(f"query_vector has {len(query_vector)} dims, expected {config.EMBED_DIM}")

    hits = _get_client().query_points(
        collection_name=config.COLLECTION,
        query=query_vector,
        query_filter=role_filter(role),
        limit=k,
        with_payload=True,
    ).points

    return [
        Chunk(
            text=h.payload.get("text", ""),
            source=h.payload.get("source", ""),
            section=h.payload.get("section", ""),
            department=h.payload.get("department", "General"),
            allowed_roles=h.payload.get("allowed_roles", []),
            chunk_id=h.payload.get("chunk_id", str(h.id)),
            score=h.score,
        )
        for h in hits
    ]
