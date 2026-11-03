"""Retrieval evaluation runner (Session 06). PROTECTED in the Retrieval Tournament: do not modify.

From backend/ (the database must hold the chunk profile named in the config):
    uv run python ../eval/run_retrieval_eval.py --config ../eval/configs/baseline.json --split dev \
        --query-cache ../data/cache/eval_queries_768.parquet

Each question is answered with hybrid.retrieve(db, question, kb, top_k=10, config). A hit is relevant when its
filename matches an expected source and, if pages are given, its page range covers one of them (labels survive
re-chunking). CSV sources name a row instead (row_key): the first "column: value" line of the chunk must match it.
Prints Hit@1/3/5/10, Recall@5, MRR@10, latency, Hit@5 per tag and the misses; writes a JSON report to eval/reports/.

--query-cache reads question vectors from a parquet file (eval/embed_questions.py), so no gateway call is made and
latency measures SQL and Python only. --only ID [ID ...] prints the ranked hits of those questions instead.

Session 12 (provided): --base-url runs the same questions through the public API of a running deployment instead
(POST /api/search, each question as its item's role; the KH_PW_* passwords as for eval/run_answer_eval.py):
    uv run python ../eval/run_retrieval_eval.py --base-url "https://teamNN.<course-domain>" --mode hybrid --top-k 10
--mode overrides the mode of --config (optional over HTTP), --top-k sets the number of results (default 10), and
over HTTP --split defaults to all (the 60 items of acceptance test AT-21). Latency is then measured by the client
(network, embedding and search); the chunk profile check is skipped because the database is not reachable.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))  # so `app` imports when run from backend/ with uv
sys.path.insert(0, str(REPO_ROOT / "eval"))     # run_answer_eval.Api: logins, KB ids and retries over HTTP

import pyarrow.parquet as pq  # noqa: E402
from pydantic import BaseModel, ConfigDict, ValidationError  # noqa: E402
from run_answer_eval import Api  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.schemas import RetrievalConfig, SearchHit  # noqa: E402
from app.services.retrieval import hybrid, vector  # noqa: E402

DEFAULT_DATASET = REPO_ROOT / "data" / "eval" / "retrieval_eval.jsonl"
REPORTS_DIR = REPO_ROOT / "eval" / "reports"
TOP_K = 10


class ExpectedSource(BaseModel):
    model_config = ConfigDict(extra="ignore")

    filename: str
    pages: list[int] = []       # empty: any page of the file (DOCX, TXT)
    row_key: str | None = None  # CSV: the value in the row's first column


class EvalRow(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    question: str
    kb: str
    role: str = "employee"      # the account that asks over HTTP (admin for IT-Restricted items)
    expected: list[ExpectedSource]
    tags: list[str] = []
    split: str = "dev"


@dataclass(frozen=True)
class QuestionResult:
    row: EvalRow
    hits: list[SearchHit]
    rank: int | None  # rank of the first relevant hit in the top 10, None if none
    latency_ms: float


def load_dataset(path: Path, split: str) -> list[EvalRow]:
    """split: "dev", "heldout" or "all"."""
    rows = [EvalRow.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return rows if split == "all" else [r for r in rows if r.split == split]


def load_query_cache(path: Path) -> dict[str, list[float]]:
    """question text -> vector, from eval/embed_questions.py."""
    return {r["question"]: r["embedding"] for r in pq.read_table(path).to_pylist()}


def is_relevant(hit: SearchHit, expected: list[ExpectedSource]) -> bool:
    for exp in expected:
        if hit.filename != exp.filename:
            continue
        if exp.row_key is not None:
            if hit.content.partition("\n")[0].partition(":")[2].strip() == exp.row_key:
                return True
            continue
        if not exp.pages or hit.page_start is None:
            return True
        end = hit.page_end if hit.page_end is not None else hit.page_start
        if any(hit.page_start <= p <= end for p in exp.pages):
            return True
    return False


def first_relevant_rank(hits: list[SearchHit], expected: list[ExpectedSource]) -> int | None:
    for rank, hit in enumerate(hits, start=1):
        if is_relevant(hit, expected):
            return rank
    return None


def hit_at_k(rank: int | None, k: int) -> float:
    return 1.0 if rank is not None and rank <= k else 0.0


def reciprocal_rank(rank: int | None, k: int = 10) -> float:
    return 1.0 / rank if rank is not None and rank <= k else 0.0


def recall_at_k(hits: list[SearchHit], expected: list[ExpectedSource], k: int) -> float:
    if not expected:
        return 0.0
    top = hits[:k]
    return sum(1 for exp in expected if any(is_relevant(h, [exp]) for h in top)) / len(expected)


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]   # nearest-rank method


@contextmanager
def cached_query_vectors(cache: Mapping[str, list[float]]) -> Iterator[None]:
    """While active, vector.search embeds questions from the cache instead of calling the gateway."""

    def embed(texts: list[str]) -> list[list[float]]:
        missing = [t for t in texts if t not in cache]
        if missing:
            raise SystemExit(f"question not in the query cache: {missing[0]!r}; run eval/embed_questions.py")
        return [cache[t] for t in texts]

    original = vector.search
    vector.search = partial(original, embed=embed)  # type: ignore[assignment]
    try:
        yield
    finally:
        vector.search = original  # type: ignore[assignment]


def loaded_profile(db: Session) -> str:
    profiles = db.execute(text("SELECT DISTINCT metadata->>'chunk_profile' FROM chunks")).scalars().all()
    return ",".join(sorted(p or "none" for p in profiles)) or "empty"


def evaluate(db: Session, rows: list[EvalRow], config: RetrievalConfig, top_k: int = TOP_K,
             query_cache: Mapping[str, list[float]] | None = None) -> list[QuestionResult]:
    kb_ids = {name: kb_id for name, kb_id in db.execute(text("SELECT name, id FROM knowledge_bases"))}
    allowed = list(kb_ids.values())  # an offline evaluation reads every knowledge base (Session 9)
    results = []
    with cached_query_vectors(query_cache) if query_cache is not None else nullcontext():
        if rows:  # one discarded warm-up call, so connection setup is not timed
            hybrid.retrieve(db, rows[0].question, kb_ids[rows[0].kb], top_k, config, allowed_kb_ids=allowed)
        for row in rows:
            start = time.perf_counter()
            hits = hybrid.retrieve(db, row.question, kb_ids[row.kb], top_k, config, allowed_kb_ids=allowed)
            latency_ms = (time.perf_counter() - start) * 1000
            results.append(QuestionResult(row, hits, first_relevant_rank(hits[:top_k], row.expected), latency_ms))
    return results


def evaluate_http(api: Api, rows: list[EvalRow], config: RetrievalConfig,
                  top_k: int = TOP_K) -> tuple[list[QuestionResult], dict[str, int]]:
    """The questions through POST /api/search; returns the results and {item id: HTTP status} of failed requests.

    A failed request counts as a question without hits (a miss)."""
    results, errors = [], {}
    for row in rows:
        body = {"query": row.question, "kb_id": api.kb_id(row.kb, row.role), "mode": config.mode, "top_k": top_k,
                "candidate_k": config.candidate_k, "w_vector": config.w_vector, "w_keyword": config.w_keyword,
                "keyword_match": config.keyword_match}
        api.token(row.role)  # log in before the clock starts
        start = time.perf_counter()
        response = api.request("POST", "/api/search", row.role, json=body)
        latency_ms = (time.perf_counter() - start) * 1000
        hits = []
        if response.status_code == 200:
            hits = [SearchHit.model_validate(item) for item in response.json()["results"]]
        else:
            errors[row.id] = response.status_code
        results.append(QuestionResult(row, hits, first_relevant_rank(hits[:top_k], row.expected), latency_ms))
    return results, errors


def summarise(results: list[QuestionResult]) -> dict[str, float]:
    def mean(values: list[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    latencies = [r.latency_ms for r in results] or [0.0]
    return {
        **{f"hit@{k}": mean([hit_at_k(r.rank, k) for r in results]) for k in (1, 3, 5, 10)},
        "recall@5": mean([recall_at_k(r.hits, r.row.expected, 5) for r in results]),
        "mrr@10": mean([reciprocal_rank(r.rank, 10) for r in results]),
        "p50_ms": statistics.median(latencies),
        "p95_ms": p95(latencies),
    }


def by_tag(results: list[QuestionResult]) -> dict[str, tuple[float, int]]:
    """tag -> (Hit@5, number of questions), tags in order of first appearance."""
    tags: dict[str, list[float]] = {}
    for r in results:
        for tag in r.row.tags:
            tags.setdefault(tag, []).append(hit_at_k(r.rank, 5))
    return {tag: (sum(v) / len(v), len(v)) for tag, v in tags.items()}


def describe(config: RetrievalConfig) -> str:
    parts = [f"mode={config.mode}", f"profile={config.chunk_profile}", f"candidate_k={config.candidate_k}"]
    if config.mode == "hybrid":
        parts += [f"w_vector={config.w_vector}", f"w_keyword={config.w_keyword}"]
    if config.mode != "vector":
        parts.append(f"match={config.keyword_match}")
    return " ".join([*parts, f"rerank={str(config.rerank).lower()}"])


def expected_label(expected: list[ExpectedSource]) -> str:
    def one(e: ExpectedSource) -> str:
        if e.row_key is not None:
            return f"{e.filename} row {e.row_key}"
        return f"{e.filename} p{','.join(map(str, e.pages))}" if e.pages else e.filename

    return "; ".join(one(e) for e in expected)


def print_hits(result: QuestionResult, limit: int) -> None:
    row = result.row
    print(f"{row.id}  {row.question}   expected {expected_label(row.expected)}")
    for rank, hit in enumerate(result.hits[:limit], start=1):
        pages = "-" if hit.page_start is None else (
            f"{hit.page_start}" if hit.page_end in (None, hit.page_start) else f"{hit.page_start}-{hit.page_end}")
        ranks = f"v{hit.vector_rank or '-'} k{hit.keyword_rank or '-'}"
        mark = "   <- first relevant" if rank == result.rank else ""
        print(f"  {rank:<2} {hit.filename:<36} p{pages:<6} {hit.score:.4f}  {ranks:<8}{mark}")
    print(f"first relevant rank: {result.rank if result.rank is not None else 'none in the top 10'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate one retrieval configuration on retrieval_eval.jsonl.")
    parser.add_argument("--config", type=Path, help="eval/configs/<name>.json (required without --base-url)")
    parser.add_argument("--base-url", help="evaluate a running deployment through POST /api/search")
    parser.add_argument("--mode", choices=["vector", "keyword", "hybrid"], help="override the mode of the config")
    parser.add_argument("--top-k", type=int, default=TOP_K, choices=range(1, 51), metavar="1-50",
                        help=f"results per question (default {TOP_K})")
    parser.add_argument("--split", choices=["dev", "heldout", "all"],
                        help="default: dev, or all with --base-url")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--query-cache", type=Path, help="question vectors (data/cache/eval_queries_768.parquet)")
    parser.add_argument("--only", nargs="+", metavar="ID", help="print the hits of these questions only")
    parser.add_argument("--show-hits", type=int, default=0, metavar="N", help="print the top N hits per question")
    parser.add_argument("--brief", action="store_true", help="print one summary line")
    args = parser.parse_args()
    if args.config is None and not args.base_url:
        parser.error("--config is required without --base-url")
    if args.base_url and args.query_cache:
        parser.error("--query-cache works in-process only; the deployment embeds the questions itself")
    args.split = args.split or ("all" if args.base_url else "dev")

    try:
        config = (RetrievalConfig.model_validate_json(args.config.read_text(encoding="utf-8")) if args.config
                  else RetrievalConfig(squad="api", mode="hybrid"))
    except ValidationError as exc:
        print(f"invalid config {args.config}:\n{exc}")
        return 2
    if args.mode:
        config = config.model_copy(update={"mode": args.mode})
    rows = load_dataset(args.dataset, args.split)
    if args.split == "heldout" and not rows:
        print("refusing --split heldout: held-out questions are not available")
        return 2
    if args.only:
        rows = [r for r in rows if r.id in args.only]
    if not rows:
        print(f"no questions for split {args.split} in {args.dataset}")
        return 2
    cache = load_query_cache(args.query_cache) if args.query_cache else None

    errors: dict[str, int] = {}
    if args.base_url:
        results, errors = evaluate_http(Api(args.base_url), rows, config, args.top_k)
    else:
        from app.db import SessionLocal  # here: over HTTP the backend settings are not needed

        with SessionLocal() as db:
            profile = loaded_profile(db)
            if profile != config.chunk_profile:
                print(f"profile mismatch: config {config.chunk_profile}, database {profile}")
                return 2
            results = evaluate(db, rows, config, args.top_k, cache)

    if args.only:
        for result in results:
            print_hits(result, args.show_hits or args.top_k)
        return 0

    metrics = summarise(results)
    misses = [r.row.id for r in results if hit_at_k(r.rank, 5) == 0.0]
    tags = by_tag(results)
    try:
        dataset = args.dataset.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        dataset = str(args.dataset)
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%S")
    report = REPORTS_DIR / f"{stamp}_{config.squad}_{args.split}.json"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({
        "dataset": dataset, "split": args.split, "n": len(results), "config": config.model_dump(),
        "base_url": args.base_url, "top_k": args.top_k,
        "query_vectors": "api" if args.base_url else "cache" if cache is not None else "gateway", "metrics": metrics,
        "by_tag": {t: {"hit@5": v, "n": n} for t, (v, n) in tags.items()}, "misses": misses, "errors": errors,
        "questions": [{
            "id": r.row.id, "tags": r.row.tags, "first_relevant_rank": r.rank, "latency_ms": round(r.latency_ms, 2),
            "recall@5": recall_at_k(r.hits, r.row.expected, 5),
            "hits": [h.model_dump(mode="json", exclude={"content", "document_id", "section"}) for h in r.hits],
        } for r in results],
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    report_label = report.relative_to(REPO_ROOT).as_posix() if report.is_relative_to(REPO_ROOT) else str(report)

    if args.brief:
        print(f"{config.squad}  split={args.split}  n={len(results)}  Hit@5 {metrics['hit@5']:.3f}  "
              f"MRR@10 {metrics['mrr@10']:.3f}  p95 {metrics['p95_ms']:.0f} ms  report: {report_label}")
        return 0
    print(f"Retrieval eval  dataset={dataset}  split={args.split}  n={len(results)}")
    print(f"config: {describe(config)}" + (f"  top_k={args.top_k}" if args.top_k != TOP_K else ""))
    if args.base_url:
        print(f"source: POST {args.base_url.rstrip('/')}/api/search as each item's role")
    for label, key in [("Hit@1", "hit@1"), ("Hit@3", "hit@3"), ("Hit@5", "hit@5"), ("Hit@10", "hit@10"),
                       ("Recall@5", "recall@5"), ("MRR@10", "mrr@10")]:
        print(f"{label:<8} {metrics[key]:.3f}")
    source = ("measured by the client over HTTP" if args.base_url else
              "query vectors from cache" if cache is not None else "query vectors from the gateway")
    print(f"latency_ms  p50 {metrics['p50_ms']:.0f}  p95 {metrics['p95_ms']:.0f}   ({source})")
    print("by tag   " + " | ".join(f"{t} {v:.3f} ({n})" for t, (v, n) in tags.items()))
    print(f"misses (first relevant rank > 5): {' '.join(misses) or 'none'}")
    if errors:
        print("request errors (counted as misses): " + " ".join(f"{i} (HTTP {s})" for i, s in errors.items()))
    if args.show_hits:
        for result in results:
            print_hits(result, args.show_hits)
    print(f"report: {report_label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
