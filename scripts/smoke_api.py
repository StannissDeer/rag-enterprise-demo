"""End-to-end check of the running API against the shared contract and the demo script.

    python scripts/smoke_api.py                 # API at API_URL from .env
    python scripts/smoke_api.py --keep-upload   # leave the parental-leave PDF indexed afterwards

Needs the whole stack up: docker compose, Ollama, `python scripts/ingest_all.py --reset`,
and the API (`uvicorn app.api:app --port 8000`). Runs data/demo_questions.md section 1
step by step and checks what the UI relies on:

  * every response validates as app.models.Response
  * cache MISS -> HIT on the paraphrase, separate cache per role
  * no chunk outside the role's access, no salary numbers for an Employee
  * /ingest with the demo PDF: chunk count, cache invalidation, source file name kept
  * /health, /cache/clear and a 4xx for an unknown role

FAIL = contract or RBAC broken (exit code 1). WARN = wording / speed worth a look (the
LLM's phrasing varies, so answer text is never a hard failure).

Afterwards the demo PDF is removed from Qdrant again and the cache is cleared, so the
live upload in the demo still works. Do not run this during the presentation.
"""
import argparse
import sys
import time
from pathlib import Path

import requests
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.models import Response  # noqa: E402

ASK_TIMEOUT = 120
DEMO_PDF = ROOT / "data" / "demo_upload" / "parental_leave_policy_2026.pdf"
SALARY_PDF = "salary_bands_compensation_2026.pdf"
BUDGET_PDF = "q3_2026_budget_summary.pdf"
ROLE_ACCESS = {  # only what the checks need; data/roles.json is the source of truth
    SALARY_PDF: {"HR", "Manager"},
    BUDGET_PDF: {"Manager"},
}

results: list[tuple[str, str, str]] = []  # (status, step, detail)


def record(status: str, step: str, detail: str = "") -> None:
    results.append((status, step, detail))
    print(f"  [{status}] {step}" + (f" — {detail}" if detail else ""))


def check(ok: bool, step: str, detail: str = "", warn_only: bool = False) -> bool:
    record("PASS" if ok else ("WARN" if warn_only else "FAIL"), step, detail)
    return ok


def ask(question: str, role: str) -> Response | None:
    t0 = time.perf_counter()
    try:
        r = requests.post(f"{config.API_URL}/ask", json={"question": question, "role": role}, timeout=ASK_TIMEOUT)
    except requests.RequestException as e:
        record("FAIL", f"POST /ask ({role})", str(e))
        return None
    wall = (time.perf_counter() - t0) * 1000
    if r.status_code != 200:
        record("FAIL", f"POST /ask ({role})", f"HTTP {r.status_code}: {r.text[:200]}")
        return None
    try:
        resp = Response.model_validate(r.json())
    except (ValidationError, ValueError) as e:
        record("FAIL", f"POST /ask ({role}) response shape", str(e)[:300])
        return None
    print(f"      {role}: {question!r} -> hit={resp.cache_hit} refused={resp.refused} "
          f"sources={[c.source for c in resp.sources]} total={resp.timings.total_ms:.0f}ms (wall {wall:.0f}ms)")
    print(f"      answer: {resp.answer[:160]!r}")
    for c in resp.sources:
        if role not in c.allowed_roles:
            record("FAIL", "RBAC", f"{role} received {c.chunk_id} (allowed: {c.allowed_roles})")
    for source, roles in ROLE_ACCESS.items():
        if role not in roles and any(c.source == source for c in resp.sources):
            record("FAIL", "RBAC", f"{role} received a chunk of {source}")
    return resp


def sources(resp: Response | None) -> set[str]:
    return {c.source for c in resp.sources} if resp else set()


def remove_demo_upload() -> str:
    from qdrant_client import QdrantClient, models
    client = QdrantClient(url=config.QDRANT_URL, timeout=30)
    client.delete(config.COLLECTION, points_selector=models.FilterSelector(filter=models.Filter(must=[
        models.FieldCondition(key="source", match=models.MatchValue(value=DEMO_PDF.name))])), wait=True)
    return f"{DEMO_PDF.name} removed from Qdrant ({client.count(config.COLLECTION).count} points left)"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep-upload", action="store_true", help="keep the demo PDF indexed afterwards")
    args = parser.parse_args()
    print(f"API: {config.API_URL}\n")

    print("GET /health")
    try:
        h = requests.get(f"{config.API_URL}/health", timeout=10)
        body = h.json()
        shape_ok = h.status_code == 200 and all(isinstance(body.get(k), bool) for k in ("ollama", "qdrant", "redis"))
        check(shape_ok, "/health shape {ollama, qdrant, redis: bool}", str(body))
        if shape_ok:
            check(all(body.values()), "all services up", str(body), warn_only=True)
    except (requests.RequestException, ValueError) as e:
        record("FAIL", "GET /health", f"{e} — is the API running?")
        return 1

    print("\nPOST /cache/clear")
    r = requests.post(f"{config.API_URL}/cache/clear", timeout=10)
    check(r.status_code == 200 and isinstance(r.json().get("deleted"), int), "/cache/clear -> {deleted: int}", r.text[:120])
    if not args.keep_upload:
        print("  " + remove_demo_upload() + " (clean start)")

    print("\nDemo 1-2: cache MISS, then HIT on the paraphrase (Employee)")
    a1 = ask("How many days per week can I work remotely?", "Employee")
    if a1:
        check(not a1.cache_hit, "step 1 is a cache MISS")
        check(not a1.refused and "remote_work_policy.md" in sources(a1), "step 1 answered from remote_work_policy.md")
        check("3" in a1.answer, "step 1 answer mentions 3 days", warn_only=True)
    a2 = ask("What is the maximum number of remote work days in a week?", "Employee")
    if a2:
        check(a2.cache_hit, "step 2 is a cache HIT (paraphrase)",
              "" if a2.cache_hit else "CACHE_THRESHOLD may be too high for this pair (cosine ~0.945)")
        if a2.cache_hit:
            check(a2.timings.total_ms < 500, "cache hit is fast", f"{a2.timings.total_ms:.0f} ms", warn_only=True)

    print("\nDemo 3-4: salary band, Employee vs HR")
    a3 = ask("What is the salary band for a Senior Engineer?", "Employee")
    if a3:
        check(SALARY_PDF not in sources(a3), "step 3: no salary PDF chunk for Employee")
        check(not any(x in a3.answer for x in ("62,000", "80,000", "71,300", "92,000")),
              "step 3: no salary numbers in the answer")
        handbook = "employee_handbook.md" in sources(a3)
        check(handbook, "step 3: handbook answer ('salary bands are confidential, ask HR')",
              "" if handbook else ("refused instead: MIN_RETRIEVAL_SCORE is above the handbook chunk's 0.443"
                                   if a3.refused else f"sources were {sorted(sources(a3))}"), warn_only=True)
    a4 = ask("What is the salary band for a Senior Engineer?", "HR")
    if a4:
        check(not a4.cache_hit, "step 4: HR has its own cache (MISS)")
        check(SALARY_PDF in sources(a4), "step 4: HR answered from the salary PDF")
        check("62,000" in a4.answer or "62.000" in a4.answer or "62 000" in a4.answer,
              "step 4 answer has the L3 band", warn_only=True)

    print("\nDemo 5-7: parental leave before/after the live upload (Employee)")
    q = "How many weeks of parental leave do I get?"
    a5 = ask(q, "Employee")
    if a5:
        check(DEMO_PDF.name not in sources(a5), "step 5: parental PDF not indexed yet")
    with DEMO_PDF.open("rb") as f:
        r = requests.post(f"{config.API_URL}/ingest",
                          files={"file": (DEMO_PDF.name, f, "application/pdf")},
                          data={"allowed_roles": "Employee,HR,IT,Manager", "department": "HR"}, timeout=300)
    try:
        body = r.json()
    except ValueError:
        body = {}
    if check(r.status_code == 200 and isinstance(body.get("chunks"), int) and isinstance(body.get("invalidated"), int),
             "step 6: /ingest -> {chunks, invalidated}", r.text[:160]):
        check(body["chunks"] > 0, "step 6: chunks indexed", str(body["chunks"]))
        check(body["invalidated"] > 0, "step 6: cache entries invalidated", str(body["invalidated"]),
              warn_only=True)
    a7 = ask(q, "Employee")
    if a7:
        check(not a7.cache_hit, "step 7: cache MISS after the upload (cache was invalidated)")
        got = sources(a7)
        check(DEMO_PDF.name in got, "step 7: answered from the uploaded PDF, original file name kept",
              "" if DEMO_PDF.name in got else f"sources were {sorted(got)}; is source_name=file.filename passed to ingest()?")
        check("20" in a7.answer, "step 7 answer mentions 20 weeks", warn_only=True)

    print("\nDemo 8: Q3 revenue, Manager vs Employee")
    a8 = ask("What was our revenue in Q3 2026?", "Manager")
    if a8:
        check(BUDGET_PDF in sources(a8), "step 8: Manager answered from the Q3 budget")
        check("14.2" in a8.answer, "step 8 answer mentions EUR 14.2M", warn_only=True)
    a8e = ask("What was our revenue in Q3 2026?", "Employee")
    if a8e:
        check(BUDGET_PDF not in sources(a8e) and "14.2" not in a8e.answer, "step 8: Employee gets nothing from Q3 budget")

    print("\nInput validation")
    r = requests.post(f"{config.API_URL}/ask", json={"question": "hi", "role": "CEO"}, timeout=30)
    check(400 <= r.status_code < 500, "unknown role -> 4xx", f"HTTP {r.status_code}")
    r = requests.post(f"{config.API_URL}/ask", json={"question": "", "role": "Employee"}, timeout=30)
    check(400 <= r.status_code < 500, "empty question -> 4xx", f"HTTP {r.status_code}")

    print("\nClean-up")
    if not args.keep_upload:
        print("  " + remove_demo_upload())
    requests.post(f"{config.API_URL}/cache/clear", timeout=10)
    print("  cache cleared")

    fails = [r for r in results if r[0] == "FAIL"]
    warns = [r for r in results if r[0] == "WARN"]
    print("\n" + "=" * 70)
    print(f"{len(results) - len(fails) - len(warns)} passed, {len(warns)} warnings, {len(fails)} failed")
    for status, step, detail in fails + warns:
        print(f"  {status}: {step}" + (f" — {detail}" if detail else ""))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
