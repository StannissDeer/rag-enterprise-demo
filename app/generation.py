"""Answer generation with the local Ollama LLM (qwen2.5:3b).

    from app.generation import generate
    text = generate("How many remote days?", chunks)

Only the chunks passed in are shown to the model, so RBAC is already enforced
before this point (see app/retrieval.py).
"""
import requests

from app import config
from app.models import Chunk

NOT_FOUND = "I could not find this information in the documents you have access to."

SYSTEM_PROMPT = (
    "You are the internal knowledge assistant of Quillmere Systems. "
    "Answer ONLY with information from the CONTEXT. "
    f"If the answer is not in the CONTEXT, reply exactly: '{NOT_FOUND}' "
    "Do not invent numbers, names or dates. "
    "Answer in at most 4 sentences and cite sources as [1], [2]."
)

TIMEOUT_SECONDS = 120


class OllamaError(RuntimeError):
    """Raised when Ollama cannot be reached or returns an error."""


def build_context(chunks: list[Chunk]) -> str:
    blocks = []
    for i, c in enumerate(chunks, start=1):
        label = f"{c.source} - {c.section}" if c.section else c.source
        blocks.append(f"[{i}] ({label})\n{c.text}")
    return "\n\n".join(blocks)


def build_messages(question: str, chunks: list[Chunk]) -> list[dict]:
    user = f"CONTEXT:\n{build_context(chunks)}\n\nQUESTION: {question}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def chat(messages: list[dict], max_tokens: int | None = None) -> str:
    """One non-streaming chat call to Ollama. Returns the model's text."""
    options = {"num_ctx": config.NUM_CTX, "temperature": 0.1}
    if max_tokens:
        options["num_predict"] = max_tokens
    payload = {
        "model": config.LLM_MODEL,
        "messages": messages,
        "stream": False,
        "keep_alive": -1,
        # num_ctx MUST be explicit: Ollama silently truncates prompts that are too long.
        "options": options,
    }
    url = f"{config.OLLAMA_URL}/api/chat"
    try:
        r = requests.post(url, json=payload, timeout=TIMEOUT_SECONDS)
    except requests.ConnectionError as e:
        raise OllamaError(f"Cannot reach Ollama at {config.OLLAMA_URL}. Is Ollama running?") from e
    except requests.Timeout as e:
        raise OllamaError(f"Ollama did not answer within {TIMEOUT_SECONDS}s.") from e
    if r.status_code != 200:
        hint = f" Pull the model first: ollama pull {config.LLM_MODEL}" if r.status_code == 404 else ""
        raise OllamaError(f"Ollama /api/chat returned HTTP {r.status_code}: {r.text[:200]}.{hint}")
    return r.json()["message"]["content"].strip()


def generate(question: str, chunks: list[Chunk]) -> str:
    """Answer `question` using only `chunks` as context."""
    return chat(build_messages(question, chunks))


def is_not_found(answer: str) -> bool:
    """True when the model answered with the NOT_FOUND sentence (possibly slightly reworded)."""
    a = answer.lower()
    return "could not find this information" in a or a.strip(" '\".") == NOT_FOUND.lower().rstrip(".")
