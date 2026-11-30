"""Ingest every document listed under "documents" in data/roles.json.

    python scripts/ingest_all.py           # (re-)ingest all documents, idempotent
    python scripts/ingest_all.py --reset   # drop and recreate the Qdrant collection first

data/demo_upload/ is NOT ingested here: it is uploaded live during the demo.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.ingestion import ensure_collection, ingest  # noqa: E402
from app.models import ROLES  # noqa: E402

DOCS_DIR = ROOT / "data" / "docs"
ROLES_FILE = ROOT / "data" / "roles.json"


def invalidate_cache() -> str:
    """Clear the semantic cache for all roles, once app/cache.py (Gökay) exists."""
    try:
        from app import cache
    except ImportError:
        return "skipped (app/cache.py not merged yet)"
    try:
        return f"{cache.invalidate(list(ROLES))} entries removed"
    except Exception as e:  # Redis down must not hide a successful ingestion
        return f"FAILED: {e}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="delete and recreate the Qdrant collection first")
    args = parser.parse_args()

    documents: dict = json.loads(ROLES_FILE.read_text(encoding="utf-8"))["documents"]

    ensure_collection(reset=args.reset)
    print(f"Collection '{config.COLLECTION}' at {config.QDRANT_URL}" + (" (reset)" if args.reset else ""))

    rows, failures, total_chunks = [], 0, 0
    t_all = time.perf_counter()
    for file_name, meta in documents.items():
        path = DOCS_DIR / file_name
        t0 = time.perf_counter()
        try:
            n = ingest(str(path), meta["allowed_roles"], meta.get("department", "General"))
            result = str(n)
            total_chunks += n
        except Exception as e:
            failures += 1
            n, result = 0, f"ERROR: {e}"
        rows.append((file_name, meta.get("department", "General"), ",".join(meta["allowed_roles"]),
                     result, f"{time.perf_counter() - t0:.1f}"))

    headers = ("File", "Department", "Roles", "Chunks", "Seconds")
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    line = "  ".join(h.ljust(w) for h, w in zip(headers, widths))
    print("\n" + line + "\n" + "-" * len(line))
    for r in rows:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)))
    print("-" * len(line))
    print(f"{len(rows) - failures}/{len(rows)} documents, {total_chunks} chunks, "
          f"{time.perf_counter() - t_all:.1f}s total")

    print(f"Semantic cache: {invalidate_cache()}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
