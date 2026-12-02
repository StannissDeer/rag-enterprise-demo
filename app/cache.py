"""Role-based semantic cache in Redis (plain redis:7-alpine, no vector module).

A question that is *similar enough* (cosine >= CACHE_THRESHOLD) to one already
answered FOR THE SAME ROLE is answered from the cache without calling the LLM.

Why per role: if the cache were shared, an HR answer about salaries could be
served to an Employee who asks a similar question, i.e. the cache would bypass
RBAC. So every role has its own entries and its own index.

Storage:
    cache:{role}:{uuid}    JSON {question, embedding (base64 float32), response, created_at}, with TTL
    cache_index:{role}     sorted set: member = entry key, score = created_at (oldest first)

The similarity search is a numpy matrix-vector product over the role's entries
(at most CACHE_MAX_PER_ROLE), which takes a few milliseconds.
"""
import base64
import json
import time
import uuid

import numpy as np
import redis

from app import config
from app.models import ROLES, Response

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(
            config.REDIS_URL, decode_responses=True, socket_connect_timeout=2, socket_timeout=2
        )
    return _client


def ping() -> bool:
    try:
        return bool(get_redis().ping())
    except redis.RedisError:
        return False


def _index_key(role: str) -> str:
    return f"cache_index:{role}"


def _entry_key(role: str) -> str:
    return f"cache:{role}:{uuid.uuid4().hex}"


def _encode(vec) -> str:
    return base64.b64encode(np.asarray(vec, dtype=np.float32).tobytes()).decode("ascii")


def _decode(s: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), dtype=np.float32)


def lookup(query_vector: list[float], role: str) -> Response | None:
    """Most similar cached answer for this role, or None if nothing reaches CACHE_THRESHOLD.

    The returned Response has cache_hit=True; the caller sets fresh timings.
    """
    r = get_redis()
    index = _index_key(role)
    keys = r.zrange(index, 0, -1)
    if not keys:
        return None
    raws = r.mget(keys)

    expired = [k for k, v in zip(keys, raws) if v is None]  # TTL ran out
    if expired:
        r.zrem(index, *expired)
    entries = [json.loads(v) for v in raws if v is not None]
    if not entries:
        return None

    matrix = np.stack([_decode(e["embedding"]) for e in entries])
    sims = matrix @ np.asarray(query_vector, dtype=np.float32)  # vectors are L2-normalised -> cosine
    best = int(np.argmax(sims))
    if float(sims[best]) < config.CACHE_THRESHOLD:
        return None

    resp = Response.model_validate(entries[best]["response"])
    resp.cache_hit = True
    return resp


def store(question: str, query_vector: list[float], role: str, response: Response) -> None:
    """Cache an answer for this role. Refused answers are never cached."""
    if response.refused:
        return
    r = get_redis()
    now = time.time()
    key = _entry_key(role)
    entry = {
        "question": question,
        "embedding": _encode(query_vector),
        "response": response.model_dump(),
        "created_at": now,
    }
    pipe = r.pipeline()
    pipe.set(key, json.dumps(entry), ex=config.CACHE_TTL_SECONDS)
    pipe.zadd(_index_key(role), {key: now})
    pipe.execute()

    # Keep at most CACHE_MAX_PER_ROLE entries: drop the oldest ones.
    index = _index_key(role)
    excess = r.zcard(index) - config.CACHE_MAX_PER_ROLE
    if excess > 0:
        oldest = r.zrange(index, 0, excess - 1)
        if oldest:
            r.delete(*oldest)
            r.zrem(index, *oldest)


def invalidate(roles: list[str]) -> int:
    """Delete every cached answer of the given roles. Returns the number of entries deleted.

    Called after each ingestion, so answers given before a document was added
    (or changed) are not served any more.
    """
    r = get_redis()
    deleted = 0
    for role in roles:
        keys = set(r.zrange(_index_key(role), 0, -1))
        keys.update(r.scan_iter(match=f"cache:{role}:*", count=500))  # also orphans without an index entry
        existing = [k for k in keys if r.exists(k)]
        if existing:
            deleted += r.delete(*existing)
        r.delete(_index_key(role))
    return deleted


def clear_all() -> int:
    return invalidate(list(ROLES))


def count(role: str) -> int:
    return int(get_redis().zcard(_index_key(role)))
