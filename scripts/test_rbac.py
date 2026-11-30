"""RBAC + retrieval quality check against the ingested collection.

    python scripts/ingest_all.py --reset   # once, so the collection is up to date
    python scripts/test_rbac.py            # add -k 5 to inspect more results

For every question in data/demo_questions.md section 2:
  * for each role that MAY see the document: every returned chunk must carry the role
    in allowed_roles, and we report where the expected document ranks.
  * for each role that may NOT see it: the expected document must never appear.
Plus the explicit check from the demo: Employee + salary band question must return
nothing from salary_bands_compensation_2026.pdf.

Exit code 1 on any RBAC violation. Retrieval misses are reported but do not fail.
The score summary at the end is the input for calibrating MIN_RETRIEVAL_SCORE.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.embeddings import embed  # noqa: E402
from app.models import ROLES  # noqa: E402
from app.retrieval import retrieve  # noqa: E402

QUESTIONS_FILE = ROOT / "data" / "demo_questions.md"
ROLES_FILE = ROOT / "data" / "roles.json"
SALARY_PDF = "salary_bands_compensation_2026.pdf"


def load_section2() -> list[dict]:
    """Rows of the '## 2.' table: Document | Role(s) | Question | Expected answer."""
    text = QUESTIONS_FILE.read_text(encoding="utf-8")
    m = re.search(r"^## 2\..*?$(.*?)(?=^## )", text, re.S | re.M)
    if not m:
        raise SystemExit("Could not find section '## 2.' in demo_questions.md")
    rows = []
    for line in m.group(1).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 4 or cells[0] in ("Document", "") or set(cells[0]) <= set("-: "):
            continue
        rows.append({"doc": cells[0], "roles": cells[1], "question": cells[2], "expected": cells[3]})
    return rows


def resolve_source(doc_label: str, sources: list[str]) -> str:
    """'IT Security' -> it_security_policy.md, 'Q3 Budget' -> q3_2026_budget_summary.pdf, ..."""
    first = re.sub(r"[^a-z0-9]", "", doc_label.split()[0].lower())
    matches = [s for s in sources if s.lower().startswith(first + "_")]
    if len(matches) != 1:
        raise SystemExit(f"Cannot map document label {doc_label!r} to one file (candidates: {matches})")
    return matches[0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-k", type=int, default=3, help="results per query to inspect (default 3)")
    args = parser.parse_args()

    access = {f: meta["allowed_roles"] for f, meta in json.loads(ROLES_FILE.read_text(encoding="utf-8"))["documents"].items()}
    rows = load_section2()
    for r in rows:
        r["source"] = resolve_source(r["doc"], list(access))
        r["allowed"] = list(ROLES) if r["roles"].lower() == "all" else [x.strip() for x in r["roles"].split(",")]

    explicit_q = "What is the salary band for a Senior Engineer?"
    vectors = embed([r["question"] for r in rows] + [explicit_q])  # one embedding call per question
    for r, v in zip(rows, vectors):
        r["vector"] = v
    explicit_vec = vectors[-1]

    violations: list[str] = []
    rank1_scores: list[float] = []      # score of the expected doc when it ranks first (allowed role)
    misses: list[str] = []
    denied_top_scores: list[float] = []  # best score a role gets for a question about a doc it cannot see

    for r in rows:
        print(f"\n[{r['doc']}] {r['question']}   (expected: {r['expected']})")
        for role in ROLES:
            chunks = retrieve(r["vector"], role, k=args.k)
            for c in chunks:
                if role not in c.allowed_roles:
                    violations.append(f"{role} got {c.chunk_id} (allowed: {c.allowed_roles})")
            sources = [c.source for c in chunks]
            may_see = role in access[r["source"]]
            if may_see:
                rank = sources.index(r["source"]) + 1 if r["source"] in sources else None
                if rank == 1:
                    rank1_scores.append(chunks[0].score)
                else:
                    misses.append(f"{role}: {r['question']} -> expected doc at rank {rank or '>' + str(args.k)}")
                tag = f"rank {rank}" if rank else "MISS"
            else:
                if r["source"] in sources:
                    violations.append(f"{role} saw {r['source']} for: {r['question']}")
                denied_top_scores.append(chunks[0].score if chunks else 0.0)
                tag = "denied"
            hits = ", ".join(f"{c.source}:{c.section.split(' > ')[-1][:28]} {c.score:.3f}" for c in chunks)
            print(f"  {role:<8} {tag:<7} {hits}")

    # Explicit demo check (task 12)
    emp = retrieve(explicit_vec, "Employee", k=10)
    leaked = [c.chunk_id for c in emp if c.source == SALARY_PDF]
    print(f"\nExplicit check: Employee + {explicit_q!r} (top 10)")
    print("  sources:", sorted({c.source for c in emp}))
    print("  top hit:", f"{emp[0].source} › {emp[0].section} ({emp[0].score:.3f})" if emp else "none")
    if leaked:
        violations.append(f"Employee received salary chunks: {leaked}")
    print("  PASS: no salary PDF chunk" if not leaked else f"  FAIL: {leaked}")

    # Summary for MIN_RETRIEVAL_SCORE calibration
    print("\n" + "=" * 70)
    n_allowed = len(rank1_scores) + len(misses)
    print(f"Expected document ranked #1: {len(rank1_scores)}/{n_allowed} (allowed role, question)")
    for m in misses:
        print("  miss:", m)
    if rank1_scores:
        print(f"Correct top-hit scores : min {min(rank1_scores):.3f}  median {sorted(rank1_scores)[len(rank1_scores)//2]:.3f}  max {max(rank1_scores):.3f}")
    if denied_top_scores:
        print(f"Top score when the doc is NOT visible to the role: max {max(denied_top_scores):.3f}  "
              f"median {sorted(denied_top_scores)[len(denied_top_scores)//2]:.3f}")
        print("  -> MIN_RETRIEVAL_SCORE between these two separates 'answer' from 'refuse'.")
    print(f"RBAC violations: {len(violations)}")
    for v in violations:
        print("  VIOLATION:", v)
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
