"""Shared data models used by every module (ingestion, retrieval, cache, pipeline, API, UI)."""
from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["Employee", "HR", "IT", "Manager"]
ROLES: list[str] = ["Employee", "HR", "IT", "Manager"]


class Chunk(BaseModel):
    """One piece of a document, as stored in Qdrant and returned by retrieve()."""
    text: str
    source: str                 # file name, e.g. "remote_work_policy.md"
    section: str = ""           # section heading the chunk belongs to
    department: str = "General"
    allowed_roles: list[str] = Field(default_factory=list)
    chunk_id: str = ""
    score: float = 0.0          # cosine similarity from the vector search


class Timings(BaseModel):
    """Latency of each pipeline stage in milliseconds."""
    embed_ms: float = 0.0
    cache_ms: float = 0.0
    retrieve_ms: float = 0.0
    llm_ms: float = 0.0
    total_ms: float = 0.0


class Response(BaseModel):
    """Result of pipeline.answer() and of POST /ask."""
    answer: str
    sources: list[Chunk] = Field(default_factory=list)
    cache_hit: bool = False
    refused: bool = False       # True when no accessible document was found
    timings: Timings = Field(default_factory=Timings)


class AskRequest(BaseModel):
    """Body of POST /ask."""
    question: str = Field(min_length=1)
    role: Role


class IngestResult(BaseModel):
    """Result of POST /ingest."""
    chunks: int
    invalidated: int