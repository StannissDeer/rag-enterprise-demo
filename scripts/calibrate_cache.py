"""Calibrate CACHE_THRESHOLD with the question pairs in data/demo_questions.md section 3.

    python scripts/calibrate_cache.py

"Same meaning" pairs should be cache HITs, "Similar wording, different meaning"
pairs must be MISSes. The threshold must be above every "different" pair
(a wrong hit serves a wrong answer) and should be below as many "same" pairs
as possible. Put the suggested value into .env and .env.example.
"""
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.embeddings import embed  # noqa: E402

QUESTIONS_FILE = ROOT / "data" / "demo_questions.md"


def load_pairs() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    text = QUESTIONS_FILE.read_text(encoding="utf-8")
    section = text.split("## 3.", 1)[1]
    same_part, diff_part = re.split(r"^### Similar wording", section, maxsplit=1, flags=re.M)

    def pairs(part: str) -> list[tuple[str, str]]:
        out = []
        for line in part.splitlines():
            m = re.match(r"^\s*\d+\.\s+(.+?)\s*\|\s*(.+?)\s*$", line)
            if m:
                out.append((m.group(1), m.group(2)))
        return out

    return pairs(same_part), pairs(diff_part)


def main() -> None:
    same, diff = load_pairs()
    flat = [q for pair in same + diff for q in pair]
    v = np.asarray(embed(flat))
    sims = [float(v[2 * i] @ v[2 * i + 1]) for i in range(len(same) + len(diff))]
    same_s, diff_s = sims[:len(same)], sims[len(same):]

    print(f"Current CACHE_THRESHOLD = {config.CACHE_THRESHOLD}\n")
    print(f"{'cosine':>7}  {'expect':6}  {'now':4}  pair")
    for label, pairs_, scores in (("HIT", same, same_s), ("MISS", diff, diff_s)):
        for (a, b), s in sorted(zip(pairs_, scores), key=lambda x: -x[1]):
            now = "HIT" if s >= config.CACHE_THRESHOLD else "MISS"
            mark = "" if now == label else "  <-- wrong"
            print(f"{s:7.3f}  {label:6}  {now:4}  {a}  |  {b}{mark}")

    max_diff, min_same = max(diff_s), min(same_s)
    print(f"\nSame-meaning pairs   : min {min_same:.3f}  max {max(same_s):.3f}")
    print(f"Different-meaning    : min {min(diff_s):.3f}  max {max_diff:.3f}")
    if min_same > max_diff:
        suggestion = round((min_same + max_diff) / 2, 3)
        print(f"Clean separation. Suggested CACHE_THRESHOLD = {suggestion}  (midpoint)")
    else:
        suggestion = round(max_diff + 0.005, 3)
        hits = sum(s >= suggestion for s in same_s)
        print(f"Overlap: some paraphrases are less similar than some different questions.")
        print(f"Safe CACHE_THRESHOLD = {suggestion}  (no wrong hits; {hits}/{len(same_s)} paraphrases still hit)")
    print("Set it in .env (and .env.example), then restart the API.")


if __name__ == "__main__":
    main()
