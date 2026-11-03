"""Production smoke test for a KnowledgeHub deployment (standard library only).

Usage:  uv run python scripts/smoke_test.py https://teamNN.<course-domain>
Credentials: SMOKE_EMAIL / SMOKE_PASSWORD, or an interactive prompt.
Exit code: 0 when every check passes, 1 otherwise.
"""
from __future__ import annotations

import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

TIMEOUT = 30.0
RESTRICTED_KB = "IT-Restricted"
Response = tuple[int, dict[str, str], bytes]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None  # surface the 3xx as an HTTPError so the check can inspect it


_FOLLOW = urllib.request.build_opener()
_NO_FOLLOW = urllib.request.build_opener(_NoRedirect())


def call(method: str, url: str, *, body: bytes | None = None,
         headers: dict[str, str] | None = None, follow: bool = True) -> Response:
    """One HTTP request. Returns (status, lower-case headers, body) for success and errors alike."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    opener = _FOLLOW if follow else _NO_FOLLOW
    try:
        with opener.open(req, timeout=TIMEOUT) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class Smoke:
    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")
        self.host = urllib.parse.urlsplit(self.base).netloc
        self.token = ""
        self.kb_ids: dict[str, str] = {}
        self.failed = 0

    def api(self, method: str, path: str, payload: Any = None,
            form: dict[str, str] | None = None) -> Response:
        headers = {"Accept": "application/json"}
        body = None
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if form is not None:
            body = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        return call(method, self.base + path, body=body, headers=headers)

    def check(self, name: str, fn: Callable[[], str]) -> None:
        start = time.perf_counter()
        try:
            detail, status = fn(), "PASS"
        except Exception as exc:  # report every failure and continue
            detail, status = f"{type(exc).__name__}: {exc}", "FAIL"
            self.failed += 1
        elapsed = (time.perf_counter() - start) * 1000
        print(f"[{status}] {name} ({elapsed:.0f} ms) {detail}")

    def redirect(self) -> str:
        status, headers, _ = call("GET", f"http://{self.host}/", follow=False)
        location = headers.get("location", "")
        expect(status in (301, 308), f"expected redirect, got {status}")
        expect(location.startswith("https://"), f"redirect target {location!r}")
        return f"{status} -> {location}"

    def ui(self, path: str) -> str:
        status, _, body = call("GET", self.base + path)
        expect(status == 200, f"status {status}")
        expect(b'id="root"' in body, "index.html without #root")
        return "index.html with #root"

    def security_headers(self) -> str:
        _, headers, _ = call("GET", self.base + "/")
        expect("strict-transport-security" in headers, "missing HSTS")
        expect(headers.get("x-content-type-options") == "nosniff", "missing nosniff")
        return "hsts, nosniff"

    def liveness(self) -> str:
        status, _, _ = call("GET", self.base + "/api/health")
        expect(status == 200, f"status {status}")
        return "ok"

    def readiness(self) -> str:
        status, _, body = call("GET", self.base + "/api/health/ready")
        data = json.loads(body or b"{}")
        expect(status == 200, f"status {status} checks {data.get('checks')}")
        checks = data["checks"]
        return f"db {checks['db']}, gateway {checks['gateway']}, version {data.get('version')}"

    def auth_required(self) -> str:
        status, _, _ = call("GET", self.base + "/api/kbs")
        expect(status == 401, f"expected 401, got {status}")
        return "GET /api/kbs -> 401"

    def login(self) -> str:
        email = os.environ.get("SMOKE_EMAIL") or input("Smoke test email: ")
        password = os.environ.get("SMOKE_PASSWORD") or getpass.getpass("Password: ")
        status, _, body = self.api("POST", "/api/auth/login",
                                   form={"username": email, "password": password})
        expect(status == 200, f"login status {status}")
        self.token = json.loads(body)["access_token"]
        return "token received"

    def knowledge_bases(self) -> str:
        status, _, body = self.api("GET", "/api/kbs")
        expect(status == 200, f"status {status}")
        self.kb_ids = {kb["name"]: kb["id"] for kb in json.loads(body)}
        expect("Products" in self.kb_ids, f"Products KB missing: {sorted(self.kb_ids)}")
        expect(RESTRICTED_KB not in self.kb_ids, "IT-Restricted visible to employee")
        return ", ".join(sorted(self.kb_ids)) + f"; {RESTRICTED_KB} hidden"

    def search(self) -> str:
        payload = {"query": "HX-200 respirator filter replacement",
                   "kb_id": self.kb_ids["Products"], "mode": "hybrid", "top_k": 5}
        status, _, body = self.api("POST", "/api/search", payload)
        expect(status == 200, f"status {status}")
        data = json.loads(body)
        items = data["results"] if isinstance(data, dict) else data
        expect(len(items) > 0, "no results")
        return f"{len(items)} results, top {items[0].get('filename')}"

    def streaming(self) -> str:
        payload = {"kb_id": self.kb_ids["Products"], "messages": [
            {"role": "user", "content": "What is the warranty period for the TL-55 torque wrench?"}]}
        req = urllib.request.Request(
            self.base + "/api/chat/stream", method="POST", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Accept": "text/event-stream",
                     "Authorization": f"Bearer {self.token}"})
        start = time.perf_counter()
        first_token = done = 0.0
        tokens = 0
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            expect(r.headers.get("content-type", "").startswith("text/event-stream"),
                   "not an SSE response")
            for raw in r:  # lines are yielded as they arrive from the proxy
                line = raw.decode("utf-8").rstrip("\r\n")
                if line == "event: token":
                    tokens += 1
                    first_token = first_token or time.perf_counter() - start
                elif line == "event: error":
                    raise AssertionError("server sent an error event")
                elif line == "event: done":
                    done = time.perf_counter() - start
                    break
        expect(tokens > 0 and done > 0, f"tokens={tokens} done={done > 0}")
        note = "" if done - first_token > 0.05 else " WARNING: tokens arrived together, check proxy buffering"
        return f"first token {first_token * 1000:.0f} ms, done {done * 1000:.0f} ms, {tokens} token events{note}"


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        print("usage: uv run python scripts/smoke_test.py https://teamNN.<course-domain>")
        return 2
    s = Smoke(sys.argv[1])
    print(f"KnowledgeHub smoke test -> {s.base}")
    s.check("http redirects to https", s.redirect)
    s.check("ui served over https", lambda: s.ui("/"))
    s.check("spa deep link /admin", lambda: s.ui("/admin"))
    s.check("security headers", s.security_headers)
    s.check("liveness /api/health", s.liveness)
    s.check("readiness /api/health/ready", s.readiness)
    s.check("auth required", s.auth_required)
    s.check("login", s.login)
    if s.token:
        s.check("knowledge bases", s.knowledge_bases)
    if "Products" in s.kb_ids:
        s.check("hybrid search", s.search)
        s.check("streaming through proxy", s.streaming)
    total = 11
    print(f"{total - s.failed} passed, {s.failed} failed")
    return 0 if s.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
