"""FastAPI backend for the RAG demo.

    uvicorn app.api:app --host 127.0.0.1 --port 8000

    POST /ask          {"question": str, "role": str}                 -> Response
    POST /ingest       multipart: file, allowed_roles ("HR,Manager"), department
                                                                       -> {"chunks": int, "invalidated": int}
    GET  /health       -> {"ollama": bool, "qdrant": bool, "redis": bool}
    POST /cache/clear  -> {"deleted": int}

Interactive docs: http://127.0.0.1:8000/docs
"""
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import requests
from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from app import cache, config, pipeline
from app.embeddings import EmbeddingError
from app.generation import OllamaError
from app.ingestion import SUPPORTED_SUFFIXES, get_client, ingest
from app.models import ROLES, AskRequest, IngestResult, Response

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("rag.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Load both models into GPU memory before the first request (the first demo question must be fast).
    try:
        t = pipeline.warmup()
        log.info("Warm-up done: embed %.0f ms, LLM %.0f ms", t["embed_ms"], t["llm_ms"])
    except Exception as e:  # noqa: BLE001 - the API should still start, /health shows what is down
        log.warning("Warm-up failed (is Ollama running?): %s", e)
    yield


app = FastAPI(title="Quillmere RAG API", version="1.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, bool]:
    try:
        ollama = requests.get(f"{config.OLLAMA_URL}/api/tags", timeout=2).status_code == 200
    except requests.RequestException:
        ollama = False
    try:
        get_client().get_collections()
        qdrant = True
    except Exception:  # noqa: BLE001
        qdrant = False
    return {"ollama": ollama, "qdrant": qdrant, "redis": cache.ping()}


@app.post("/ask", response_model=Response)
def ask(req: AskRequest) -> Response:
    try:
        return pipeline.answer(req.question, req.role)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except (OllamaError, EmbeddingError) as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001 - e.g. Qdrant down; show the reason in the UI
        log.exception("ask failed")
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}") from e


@app.post("/ingest", response_model=IngestResult)
def ingest_file(
    file: UploadFile = File(...),
    allowed_roles: str = Form("Employee,HR,IT,Manager"),
    department: str = Form("General"),
) -> IngestResult:
    name = Path(file.filename or "upload").name
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"Unsupported file type {suffix!r}; use {sorted(SUPPORTED_SUFFIXES)}")
    roles = [r.strip() for r in allowed_roles.split(",") if r.strip()]
    if "Manager" not in roles:
        roles.append("Manager")

    # Save under a temporary name; close it before ingest() opens it (Windows locks open files).
    fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(file.file.read())
        # source_name keeps the real file name in Qdrant (shown as the source in the UI).
        chunks = ingest(tmp_path, roles, department, source_name=name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except EmbeddingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass

    # Answers given before this document existed may now be wrong: drop them for every role that can see it.
    try:
        invalidated = cache.invalidate([r for r in ROLES if r in roles])
    except Exception as e:  # noqa: BLE001
        log.warning("cache invalidation failed: %s", e)
        invalidated = 0
    log.info("Ingested %s: %d chunks, roles %s, %d cache entries invalidated", name, chunks, roles, invalidated)
    return IngestResult(chunks=chunks, invalidated=invalidated)


@app.post("/cache/clear")
def cache_clear() -> dict[str, int]:
    try:
        return {"deleted": cache.clear_all()}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"Redis: {e}") from e
