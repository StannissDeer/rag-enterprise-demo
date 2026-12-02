"""Load bge-m3 and qwen2.5:3b into GPU memory before a rehearsal or the presentation.

    python scripts/warmup.py

The API also warms up on start, but run this ~10 minutes before presenting anyway.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.pipeline import warmup  # noqa: E402

if __name__ == "__main__":
    print(f"Ollama at {config.OLLAMA_URL}: {config.EMBED_MODEL} + {config.LLM_MODEL}")
    first = warmup()
    print(f"1st call : embed {first['embed_ms']:6.0f} ms   LLM {first['llm_ms']:6.0f} ms   (includes loading)")
    second = warmup()
    print(f"2nd call : embed {second['embed_ms']:6.0f} ms   LLM {second['llm_ms']:6.0f} ms   (models in memory)")
    print("Check with 'ollama ps': both models should show 100% GPU and UNTIL 'Forever'.")
