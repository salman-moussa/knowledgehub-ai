"""Print the best similarity score for five in-scope and five out-of-scope probe questions (Lab 05, step 4).

From backend/:  uv run python scripts/score_probe.py --kb General
Choose RAG_MIN_SCORE in the gap between the lowest in-scope and the highest out-of-scope score.
Scores depend on the embedding model: run it again whenever course-embed is remapped.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `app` imports when run as a script

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import KnowledgeBase  # noqa: E402
from app.services.retrieval import vector  # noqa: E402

PROBES: list[tuple[str, bool]] = [
    ("How many unused annual leave days can I carry over?", True),
    ("What is the return window for damaged goods?", True),
    ("How many remote days per week are allowed?", True),
    ("What is the meal allowance on business trips?", True),
    ("How long is the TL-55 warranty?", True),
    ("What is Meridian's policy on pets in the office?", False),
    ("What is the parental leave policy for the Sao Paulo office?", False),
    ("What is the CEO's salary?", False),
    ("What will the weather be in Lisbon tomorrow?", False),
    ("Who won the football match last night?", False),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kb", default="General", help="knowledge base name (default: General)")
    args = parser.parse_args()

    with SessionLocal() as db:
        kb_id = db.execute(select(KnowledgeBase.id).where(KnowledgeBase.name == args.kb)).scalar_one_or_none()
        if kb_id is None:
            print(f"knowledge base not found: {args.kb}", file=sys.stderr)
            return 1
        print(f"{'question':<62}{'in_scope':<10}{'best_score':<12}best_file")
        best: dict[bool, list[float]] = {True: [], False: []}
        for question, in_scope in PROBES:
            hits = vector.search(db, question, kb_id, top_k=1, allowed_kb_ids=[kb_id])
            score, filename = (hits[0].score, hits[0].filename) if hits else (0.0, "-")
            best[in_scope].append(score)
            print(f"{question:<62}{'yes' if in_scope else 'no':<10}{score:<12.3f}{filename}")
    print(f"lowest in-scope: {min(best[True]):.3f}   highest out-of-scope: {max(best[False]):.3f}")
    print(f"current RAG_MIN_SCORE: {get_settings().rag_min_score}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
