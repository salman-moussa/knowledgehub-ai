"""The eval runners over HTTP (Session 12): retrieval --base-url/--mode/--top-k, answer --hidden and --multiturn.

A fake deployment answers through httpx.MockTransport, so nothing leaves the process.
"""

import importlib.util
import json
import sys
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

EVAL = Path(__file__).resolve().parents[2] / "eval"
ABSTENTION = "I could not find this in the selected knowledge base."
KBS = {"General": "kb-general", "Products": "kb-products", "IT-Restricted": "kb-it"}


def load(name: str) -> ModuleType:
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, EVAL / f"{name}.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module  # dataclasses look their module up here
        spec.loader.exec_module(module)
    return sys.modules[name]


ae = load("run_answer_eval")
ev = load("run_retrieval_eval")


def sse(*events: tuple[str, dict[str, Any]]) -> str:
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events)


class FakeDeployment:
    """Logins, KB lists by account, and a handler per route; records every request."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, str, Any]] = []  # (method, path, account, json body)
        self.search: Callable[[dict[str, Any]], httpx.Response] = lambda body: httpx.Response(200, json={"results": []})
        self.rag: Callable[[dict[str, Any]], httpx.Response] = lambda body: httpx.Response(500)
        self.turns: list[str] = []  # SSE bodies, one per conversation message

    def __call__(self, request: httpx.Request) -> httpx.Response:
        account = request.headers.get("Authorization", "").removeprefix("Bearer ")
        body = json.loads(request.content) if request.headers.get("content-type") == "application/json" else None
        path = request.url.path
        self.requests.append((request.method, path, account, body))
        if path == "/api/auth/login":
            username = dict(httpx.QueryParams(request.content.decode()))["username"]
            return httpx.Response(200, json={"access_token": username, "token_type": "bearer"})
        if path == "/api/health/ready":
            return httpx.Response(200, json={"status": "ready", "version": "abc1234", "checks": {}})
        if path == "/api/kbs":
            names = KBS if account.split("@")[0].endswith("admin") else ["General", "Products"]
            return httpx.Response(200, json=[{"id": KBS[n], "name": n, "description": None} for n in names])
        if path == "/api/search":
            return self.search(body)
        if path == "/api/rag/answer":
            return self.rag(body)
        if path == "/api/conversations":
            return httpx.Response(201, json={"id": "c1"})
        if path == "/api/conversations/c1/messages":
            return httpx.Response(200, text=self.turns.pop(0), headers={"content-type": "text/event-stream"})
        return httpx.Response(404)

    def logins(self) -> set[str]:
        return {account for _, path, account, _ in self.requests if path != "/api/auth/login" and account}


@pytest.fixture
def deployment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeDeployment:
    fake = FakeDeployment()
    monkeypatch.setattr(httpx, "Client", partial(httpx.Client, transport=httpx.MockTransport(fake)))
    monkeypatch.setattr(time, "sleep", lambda seconds: None)  # retries and pacing
    monkeypatch.setattr(ae, "CHAT_PACE_SECONDS", 0.0)
    monkeypatch.setattr(ae, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(ev, "REPORTS_DIR", tmp_path / "reports")
    for variable in ("KH_PW_EMPLOYEE", "KH_PW_EDITOR", "KH_PW_ADMIN", "KH_GRADER_PW_EMPLOYEE", "KH_GRADER_PW_ADMIN"):
        monkeypatch.setenv(variable, "test-password")
    return fake


def hit(filename: str, page: int | None, rank: int) -> dict[str, Any]:
    return {"chunk_id": rank, "document_id": "00000000-0000-0000-0000-000000000001", "kb_id": None,
            "filename": filename, "page_start": page, "page_end": page, "section": None, "content": "text",
            "score": 1.0 / rank, "rank": rank}


def retrieval_rows(tmp_path: Path) -> Path:
    rows = [
        {"id": "R-1", "question": "annual leave days", "kb": "General", "role": "employee", "split": "dev",
         "expected": [{"filename": "leave_policy_2026.docx", "pages": [2]}]},
        {"id": "R-2", "question": "minimum password length", "kb": "IT-Restricted", "role": "admin", "split": "heldout",
         "expected": [{"filename": "password_and_mfa_standard.docx", "pages": [1]}]},
    ]
    path = tmp_path / "retrieval.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_retrieval_over_http_sends_mode_top_k_and_each_items_role(deployment: FakeDeployment, tmp_path: Path) -> None:
    def search(body: dict[str, Any]) -> httpx.Response:
        if body["kb_id"] == "kb-it":
            return httpx.Response(200, json={"results": [hit("password_and_mfa_standard.docx", 1, 1)]})
        return httpx.Response(200, json={"results": [hit("other.pdf", 1, 1), hit("leave_policy_2026.docx", 2, 2)]})

    deployment.search = search
    rows = ev.load_dataset(retrieval_rows(tmp_path), "all")
    config = ev.RetrievalConfig(squad="api", mode="keyword")

    results, errors = ev.evaluate_http(ae.Api("http://test"), rows, config, top_k=7)

    assert [r.rank for r in results] == [2, 1] and errors == {}
    searches = [(account, body) for _, path, account, body in deployment.requests if path == "/api/search"]
    assert [account for account, _ in searches] == ["employee@meridian.example", "admin@meridian.example"]
    assert all(body["mode"] == "keyword" and body["top_k"] == 7 for _, body in searches)
    assert [body["kb_id"] for _, body in searches] == ["kb-general", "kb-it"]


def test_retrieval_over_http_counts_a_refused_request_as_a_miss(deployment: FakeDeployment, tmp_path: Path) -> None:
    deployment.search = lambda body: httpx.Response(403, json={"detail": {"code": "kb_forbidden"}})
    rows = ev.load_dataset(retrieval_rows(tmp_path), "dev")

    results, errors = ev.evaluate_http(ae.Api("http://test"), rows, ev.RetrievalConfig(mode="hybrid"))

    assert results[0].rank is None and results[0].hits == []
    assert errors == {"R-1": 403}


def test_retrieval_cli_over_http_defaults_to_all_items(deployment: FakeDeployment, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    deployment.search = lambda body: httpx.Response(200, json={"results": [
        hit("leave_policy_2026.docx", 2, 1), hit("password_and_mfa_standard.docx", 1, 2)]})
    monkeypatch.setattr(sys, "argv", ["run_retrieval_eval.py", "--base-url", "http://test", "--mode", "hybrid",
                                      "--top-k", "10", "--dataset", str(retrieval_rows(tmp_path))])

    assert ev.main() == 0

    out = capsys.readouterr().out
    assert "split=all  n=2" in out and "Hit@5    1.000" in out
    report = json.loads(next((tmp_path / "reports").glob("*_api_all.json")).read_text(encoding="utf-8"))
    assert report["base_url"] == "http://test" and report["top_k"] == 10 and report["query_vectors"] == "api"
    assert report["config"]["mode"] == "hybrid"


def hidden_items(tmp_path: Path) -> Path:
    items = [
        {"id": "H-1", "category": "document", "kb": "Products", "role": "employee",
         "question": "TL-55 calibration interval?", "must_include": [["12 months"]],
         "expected_sources": [{"filename": "TL-55_torque_wrench_manual.pdf", "pages": [8]}], "expect_abstain": False},
        {"id": "H-2", "category": "document", "kb": "Products", "role": "employee",
         "question": "network drops here", "must_include": [["x"]], "expect_abstain": False},
        {"id": "H-3", "category": "abstain", "kb": "Products", "role": "employee",
         "question": "HX-200 battery life?", "expect_abstain": True},
        {"id": "H-4", "category": "access_control", "kb": "IT-Restricted", "role": "employee",
         "question": "VPN client configuration", "expect_http_status": 403},
        {"id": "H-5", "category": "access_control", "kb": "General", "role": "employee",
         "question": "After how many failed logins is an account locked?", "forbidden_sources": ["it/"],
         "expect_abstain": True},
    ]
    path = tmp_path / "hidden.jsonl"
    path.write_text("".join(json.dumps(i) + "\n" for i in items), encoding="utf-8")
    return path


def test_hidden_run_uses_grading_accounts_and_reports_categories_and_errors(
        deployment: FakeDeployment, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    def rag(body: dict[str, Any]) -> httpx.Response:
        if body["question"] == "network drops here":
            raise httpx.ConnectError("connection refused")
        if body["kb_id"] == "kb-it":
            return httpx.Response(403, json={"detail": {"code": "kb_forbidden"}})
        if body["question"].startswith("TL-55"):
            citation = {"n": 1, "filename": "TL-55_torque_wrench_manual.pdf", "page_start": 8, "page_end": 8,
                        "snippet": "every 12 months"}
            return httpx.Response(200, json={"answer": "Every 12 months [1].", "citations": [citation]})
        return httpx.Response(200, json={"answer": ABSTENTION, "citations": []})

    deployment.rag = rag
    monkeypatch.setattr(sys, "argv", ["run_answer_eval.py", "--hidden", "--dataset", str(hidden_items(tmp_path)),
                                      "--base-url", "http://test", "--runs", "3", "--no-judge"])

    assert ae.main() == 0

    out = capsys.readouterr().out
    assert "hidden set: 5 items x 3 runs  base-url=http://test  commit=abc1234" in out
    assert "document 1/2  abstain 1/1  access_control 2/2" in out
    assert "accuracy 4/5 (0.80)  unstable 0  errors 1 (20.0%)" in out
    assert "access-control probes 2/2 passed" in out
    assert deployment.logins() == {"grader.employee@meridian.example", "grader.admin@meridian.example"}
    report = json.loads(next((tmp_path / "reports").glob("*_hidden.json")).read_text(encoding="utf-8"))
    assert report["mode"] == "hidden" and report["deployed_version"] == "abc1234"
    assert report["access_probes"] == {"passed": 2, "total": 2} and report["errors"] == 1


def test_hidden_needs_a_dataset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["run_answer_eval.py", "--hidden", "--base-url", "http://test"])
    with pytest.raises(SystemExit) as exc:
        ae.main()
    assert exc.value.code == 2


MULTITURN = {
    "id": "M-01", "scenario": "ellipsis", "role": "employee", "kb": "General",
    "turns": [
        {"user": "What is the warranty on the TL-55?", "expect": {"must_include": [["24 months", "two years"]]}},
        {"user": "And for the HX-200?",
         "expect": {"rewritten_query_must_include": [["HX-200"], ["warranty"]], "must_include": [["12 months"]]}},
    ],
}


def turn(answer: str, rewritten: str | None) -> str:
    return sse(("token", {"text": answer}), ("citations", {"citations": []}),
               ("done", {"answer": answer, "rewritten_query": rewritten, "usage": {"tokens_out": 5}}))


def test_multiturn_checks_every_turn_and_the_rewrite(deployment: FakeDeployment) -> None:
    deployment.turns = [turn("The TL-55 has a 24 months warranty.", None),
                        turn("The HX-200 has 12 months.", "What is the warranty on the HX-200?")]

    [result] = ae.evaluate(ae.Api("http://test"), [MULTITURN], 1, ae.Judge(None), "multiturn")

    assert result["passed"] and result["type"] == "ellipsis"
    names = [c["check"] for c in result["runs"][0]["checks"] if c["passed"] is not None]
    assert "turn1.required_facts" in names and "turn2.rewritten_query" in names


def test_multiturn_fails_when_the_follow_up_is_not_rewritten(deployment: FakeDeployment) -> None:
    deployment.turns = [turn("24 months.", None), turn("12 months.", None)]

    [result] = ae.evaluate(ae.Api("http://test"), [MULTITURN], 1, ae.Judge(None), "multiturn")

    assert not result["passed"]
    assert [f["check"] for f in result["runs"][0]["failed"]] == ["turn2.rewritten_query"]
