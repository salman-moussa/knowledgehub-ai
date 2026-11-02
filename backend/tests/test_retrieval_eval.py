"""Metrics of the provided eval runner, eval/run_retrieval_eval.py (Session 06). No database."""

import importlib.util
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parents[2] / "eval" / "run_retrieval_eval.py"
_spec = importlib.util.spec_from_file_location("run_retrieval_eval", RUNNER)
assert _spec is not None and _spec.loader is not None
ev = importlib.util.module_from_spec(_spec)
sys.modules["run_retrieval_eval"] = ev  # dataclasses look their module up here
_spec.loader.exec_module(ev)


def test_hit_and_mrr_match_the_worked_example() -> None:
    ranks = [2, 7, None]  # chapter s06, check for understanding 1
    assert sum(ev.hit_at_k(r, 5) for r in ranks) / 3 == pytest.approx(1 / 3)
    assert round(sum(ev.reciprocal_rank(r, 10) for r in ranks) / 3, 3) == 0.214
    assert ev.reciprocal_rank(11, 10) == 0.0


def test_relevance_uses_file_page_range_and_csv_row(make_hit) -> None:
    pdf = [ev.ExpectedSource(filename="manual.pdf", pages=[8])]
    assert ev.is_relevant(make_hit(1, "manual.pdf", 7, page_end=9), pdf)
    assert not ev.is_relevant(make_hit(2, "manual.pdf", 9), pdf)
    assert not ev.is_relevant(make_hit(3, "other.pdf", 8), pdf)
    assert ev.is_relevant(make_hit(4, "policy.docx", None), [ev.ExpectedSource(filename="policy.docx")])
    row = [ev.ExpectedSource(filename="catalog.csv", row_key="GD-1")]
    assert ev.is_relevant(make_hit(5, "catalog.csv", None, content="sku: GD-1\nname: Detector"), row)
    assert not ev.is_relevant(make_hit(6, "catalog.csv", None, content="sku: GD-1-CAL\nname: Gas"), row)


def test_recall_rank_and_p95(make_hit) -> None:
    expected = [ev.ExpectedSource(filename="a.pdf", pages=[1]), ev.ExpectedSource(filename="b.pdf", pages=[2])]
    hits = [make_hit(1, "x.pdf"), make_hit(2, "a.pdf", 1), make_hit(3, "b.pdf", 5)]
    assert ev.first_relevant_rank(hits, expected) == 2
    assert ev.recall_at_k(hits, expected, 5) == 0.5
    assert ev.p95([float(v) for v in range(1, 21)]) == 19.0  # nearest rank: ceil(0.95 * 20) = 19
