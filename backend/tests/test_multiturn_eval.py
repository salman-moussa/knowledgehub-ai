"""Checks of the provided follow-up evaluation runner, eval/run_multiturn_eval.py (Session 07). No database."""

import importlib.util
import sys
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[2] / "eval" / "run_multiturn_eval.py"
_spec = importlib.util.spec_from_file_location("run_multiturn_eval", RUNNER)
assert _spec is not None and _spec.loader is not None
ev = importlib.util.module_from_spec(_spec)
sys.modules["run_multiturn_eval"] = ev  # dataclasses look their module up here
_spec.loader.exec_module(ev)


def test_dataset_and_lab_formats_give_the_same_check() -> None:
    data_turn = {"user": "And for the HX-200?", "expect": {
        "rewritten_query_must_include": [["HX-200"], ["warranty", "guarantee"]],
        "must_include": [["12 months"]],  # an answer check: ignored here
        "expected_sources": [{"filename": "warranty_and_returns_policy.pdf"}]}}
    lab_turn = {"user": "And for the HX-200?", "expect_rewrite_contains": ["HX-200", "warranty"],
                "expect_source": "warranty_and_returns_policy.pdf"}

    data_check, lab_check = ev.turn_check(data_turn), ev.turn_check(lab_turn)

    assert data_check.required == [["HX-200"], ["warranty", "guarantee"]]
    assert lab_check.required == [["HX-200"], ["warranty"]]
    assert data_check.sources == lab_check.sources == ["warranty_and_returns_policy.pdf"]
    assert ev.turn_check({"user": "Hi", "expect": {"must_include": [["5%"]]}}).checks_rewrite is False


def test_rewrite_verdict() -> None:
    check = ev.Check(required=[["HX-200"], ["warranty", "guarantee"]], forbidden=["TL-55"], unchanged=False, sources=[])
    assert ev.rewrite_verdict(check, "And for the HX-200?", "What is the WARRANTY on the hx-200?") == (True, [])
    assert ev.rewrite_verdict(check, "And for the HX-200?", "HX-200 and TL-55 warranty") == (False, ["TL-55"])
    assert ev.rewrite_verdict(check, "And for the HX-200?", "And for the HX-200?") == (False, [])

    standalone = ev.Check(required=[], forbidden=[], unchanged=True, sources=[])
    question = "What is the restocking fee for customer returns?"
    assert ev.rewrite_verdict(standalone, question, question) == (True, [])
    assert ev.rewrite_verdict(standalone, question, "Restocking fee for returns") == (False, [])
