"""Follow-up evaluation (Session 07): does query rewriting fix retrieval for follow-up questions?

From backend/ (the database must hold the corpus; the gateway is needed for embeddings and, with rewriting, chat):
    uv run python ../eval/run_multiturn_eval.py --no-rewrite
    uv run python ../eval/run_multiturn_eval.py

Each line of data/eval/multiturn_eval.jsonl is one scripted conversation. Turns are replayed in order: the history is
the earlier user turns plus their scripted assistant replies (the optional "assistant" field), so only the rewrite
call and retrieval run, never answer generation. A follow-up turn (any turn after the first) is checked when it
carries expectations, in either of the two formats:
    "expect": {"rewritten_query_must_include": [["HX-200"], ["warranty"]],   (each group: one alternative must appear)
               "rewrite_expected": false,                                   (the question must stay unchanged)
               "expected_sources": [{"filename": "..."}]}                    (one of them in the top k)
    "expect_rewrite_contains": ["HX-200", "warranty"], "forbid_rewrite_contains": ["annual leave"],
    "expect_source": "warranty_and_returns_policy.pdf"                      (lab format, at the turn level)
Terms are matched case-insensitively. Retrieval uses the RAG retrieval of the app (rag.RAG_RETRIEVAL).
Answer checks (must_include, expected_tools, ...) belong to the answer evaluation and are ignored here.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))  # so `app` imports when run from backend/ with uv

from sqlalchemy import text  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.services import memory, rag  # noqa: E402
from app.services.retrieval import hybrid  # noqa: E402

DEFAULT_DATASET = REPO_ROOT / "data" / "eval" / "multiturn_eval.jsonl"
REPORTS_DIR = REPO_ROOT / "eval" / "reports"


@dataclass
class Check:
    required: list[list[str]]   # groups of alternatives that must appear in the rewrite
    forbidden: list[str]        # terms that must not appear in the rewrite
    unchanged: bool             # rewrite_expected false: the query must equal the question
    sources: list[str]          # expected filenames; one of them must be in the top k

    @property
    def checks_rewrite(self) -> bool:
        return bool(self.required or self.forbidden or self.unchanged)


@dataclass
class TurnResult:
    id: str
    question: str
    query: str
    rewrite_ok: bool | None   # None: the turn has no rewrite expectation (or rewriting is off)
    forbidden_hits: list[str]
    hit: bool | None          # None: the turn has no expected source
    top_files: list[str]


def turn_check(turn: dict[str, Any]) -> Check:
    expect = turn.get("expect", {})
    required = [list(group) for group in expect.get("rewritten_query_must_include", [])]
    required += [[term] for term in turn.get("expect_rewrite_contains", [])]
    sources = [s["filename"] for s in expect.get("expected_sources", [])]
    sources += [turn["expect_source"]] if turn.get("expect_source") else []
    return Check(required, list(turn.get("forbid_rewrite_contains", [])), expect.get("rewrite_expected") is False,
                 sources)


def rewrite_verdict(check: Check, question: str, query: str) -> tuple[bool, list[str]]:
    lowered = query.lower()
    forbidden = [term for term in check.forbidden if term.lower() in lowered]
    ok = all(any(alt.lower() in lowered for alt in group) for group in check.required) and not forbidden
    if check.unchanged:
        ok = ok and query == question
    return ok, forbidden


def evaluate(conversations: list[dict[str, Any]], *, rewrite: bool, top_k: int) -> list[TurnResult]:
    results: list[TurnResult] = []
    with SessionLocal() as db:
        kb_ids = {name: kb_id for name, kb_id in db.execute(text("SELECT name, id FROM knowledge_bases"))}
        for conv in conversations:
            history: list[dict[str, str]] = []
            for index, turn in enumerate(conv["turns"]):
                question = turn["user"]
                check = turn_check(turn)
                if index > 0 and (check.checks_rewrite or check.sources):
                    query = memory.rewrite_query(question, memory.window(history)) if rewrite else question
                    hits = hybrid.retrieve(db, query, kb_ids[conv["kb"]], top_k, rag.RAG_RETRIEVAL,
                                           allowed_kb_ids=list(kb_ids.values()))
                    files = [h.filename for h in hits]
                    rewrite_ok, forbidden = rewrite_verdict(check, question, query)
                    results.append(TurnResult(
                        id=conv["id"] if index == len(conv["turns"]) - 1 else f"{conv['id']}.{index + 1}",
                        question=question,
                        query=query,
                        rewrite_ok=rewrite_ok if rewrite and check.checks_rewrite else None,
                        forbidden_hits=forbidden if rewrite else [],
                        hit=any(f in check.sources for f in files) if check.sources else None,
                        top_files=files,
                    ))
                history.append({"role": "user", "content": question})
                if turn.get("assistant"):
                    history.append({"role": "assistant", "content": turn["assistant"]})
    return results


def ratio(values: list[bool]) -> str:
    return f"{sum(values)}/{len(values)} ({sum(values) / len(values):.0%})" if values else "n/a"


def yes_no(value: bool | None) -> str:
    return "-" if value is None else ("yes" if value else "no")


def main() -> int:
    parser = argparse.ArgumentParser(description="Follow-up retrieval with and without query rewriting.")
    parser.add_argument("--no-rewrite", action="store_true", help="search for the raw follow-up (baseline)")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    rewrite = not args.no_rewrite

    lines = args.dataset.read_text(encoding="utf-8").splitlines()
    conversations = [json.loads(line) for line in lines if line.strip()]
    results = evaluate(conversations, rewrite=rewrite, top_k=args.top_k)

    print(f"Multi-turn eval: {len(conversations)} conversations, {len(results)} checked turns, "
          f"top_k={args.top_k}, rewrite={'on' if rewrite else 'off'}")
    if rewrite:
        width = max(len(r.id) for r in results) + 2 if results else 7
        print(f"{'id':<{width}}rewrite_ok  hit@{args.top_k:<3}query")
        for r in results:
            print(f"{r.id:<{width}}{yes_no(r.rewrite_ok):<12}{yes_no(r.hit):<7}{r.query}")
    rewrite_pass = ratio([r.rewrite_ok for r in results if r.rewrite_ok is not None]) if rewrite else "n/a"
    violations = f"{sum(len(r.forbidden_hits) for r in results)} violations" if rewrite else "n/a"
    hit_rate = ratio([r.hit for r in results if r.hit is not None])
    print(f"Rewrite pass: {rewrite_pass}   Forbidden terms: {violations}   Hit@{args.top_k}: {hit_rate}")

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    report = REPORTS_DIR / f"{stamp}_multiturn_rewrite-{'on' if rewrite else 'off'}.json"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({
        "dataset": str(args.dataset), "rewrite": rewrite, "top_k": args.top_k,
        "retrieval": rag.RAG_RETRIEVAL.model_dump(), "results": [asdict(r) for r in results],
    }, indent=2), encoding="utf-8")
    print(f"report: {report.relative_to(REPO_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
