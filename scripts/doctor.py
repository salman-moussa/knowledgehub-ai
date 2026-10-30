"""KnowledgeHub doctor: environment self-check. Standard library only. Never prints secret values.

Run from backend/ (uses the pinned Python):  uv run python ../scripts/doctor.py
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_KEYS = ["LLM_BASE_URL", "LLM_API_KEY", "CHAT_MODEL", "DATABASE_URL"]
ALIASES = ["course-chat", "course-chat-strong", "course-embed"]
CRITICAL = {"git", "uv", "python", ".env", "gateway"}  # failing one of these means RED

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name:<11} {detail}")


def run(*cmd: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20, cwd=ROOT)
    except (OSError, subprocess.TimeoutExpired):
        return None


def read_env() -> dict[str, str]:
    env: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.split(" #")[0].strip()
    env.update({k: v for k, v in os.environ.items() if k in REQUIRED_KEYS})
    return env


def tool_found(name: str) -> None:
    check(name, shutil.which(name) is not None, "found" if shutil.which(name) else "not found on PATH")


def check_python() -> None:
    pinned = (ROOT / "backend" / ".python-version").read_text(encoding="utf-8").strip()
    running = f"{sys.version_info.major}.{sys.version_info.minor}"
    if running == pinned:
        check("python", True, "found, matches .python-version")
    else:
        check("python", False, f"running {running}, repo pins {pinned}: run from backend/ with uv run")


def check_node() -> None:
    proc = run("node", "--version") if shutil.which("node") else None
    if proc is None or proc.returncode != 0:
        check("node", False, "not found on PATH")
        return
    major = int(proc.stdout.strip().lstrip("v").split(".")[0])
    check("node", major >= 22 and major % 2 == 0, "found, LTS line" if major % 2 == 0 else f"v{major} is not LTS")


def check_docker() -> None:
    proc = run("docker", "info", "--format", "{{.ServerVersion}}") if shutil.which("docker") else None
    check("docker", bool(proc and proc.returncode == 0), "daemon running" if proc and proc.returncode == 0
          else "daemon not reachable: start Docker Desktop")


def check_database(env: dict[str, str]) -> None:
    url = env.get("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://")
    if not url:
        check("database", False, "DATABASE_URL not set")
        return
    parsed = urlparse(url)
    host, port, dbname = parsed.hostname or "localhost", parsed.port or 5432, parsed.path.lstrip("/")
    try:
        import psycopg  # available in the backend environment from Session 03
    except ImportError:
        try:
            socket.create_connection((host, port), timeout=3).close()
            check("database", True, f"port {port} open on {host} (psycopg not installed yet; pgvector not checked)")
        except OSError:
            check("database", False, f"nothing listening on {host}:{port}: run docker compose up -d db")
        return
    try:
        with psycopg.connect(url, connect_timeout=3) as conn:
            row = conn.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'").fetchone()
        detail = f"connected to {dbname} on {host}:{port}"
        check("database", row is not None, detail + (" (pgvector extension available)" if row else " but pgvector missing"))
    except psycopg.Error as exc:
        check("database", False, f"cannot connect to {dbname} on {host}:{port} ({type(exc).__name__})")


def check_env_file(env: dict[str, str]) -> None:
    if not (ROOT / ".env").exists():
        check(".env", False, "missing: copy .env.example to .env")
        return
    ignored = run("git", "check-ignore", "-q", ".env")
    missing = [k for k in REQUIRED_KEYS if not env.get(k) or "xxxx" in env[k] or "<" in env[k]]
    if ignored is None or ignored.returncode != 0:
        check(".env", False, "present but NOT git-ignored: fix .gitignore before committing")
    elif missing:
        check(".env", False, f"present, git-ignored, keys not set: {', '.join(missing)}")
    else:
        check(".env", True, "present, git-ignored, required keys set (values not shown)")


def check_gateway(env: dict[str, str]) -> None:
    base, key = env.get("LLM_BASE_URL", ""), env.get("LLM_API_KEY", "")
    if not base or not key:
        check("gateway", False, "LLM_BASE_URL or LLM_API_KEY not set")
        return
    request = urllib.request.Request(base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            ids = [m.get("id") for m in json.load(response).get("data", [])]
    except urllib.error.HTTPError as exc:
        check("gateway", False, f"HTTP {exc.code}: key rejected or revoked" if exc.code in (401, 403)
              else f"HTTP {exc.code}")
        return
    except (urllib.error.URLError, TimeoutError, OSError):
        check("gateway", False, "timeout or no route: check network, proxy or LLM_BASE_URL")
        return
    visible = [alias for alias in ALIASES if alias in ids]
    check("gateway", "course-chat" in visible, f"key accepted; aliases visible: {', '.join(visible) or 'none'}")


def main() -> int:
    print("KnowledgeHub doctor — environment self-check")
    env = read_env()
    tool_found("git")
    tool_found("uv")
    check_python()
    check_node()
    tool_found("npm")
    check_docker()
    check_database(env)
    check_env_file(env)
    check_gateway(env)
    failed = {name for name, ok, _ in results if not ok}
    if not failed:
        print("Overall: GREEN — you are ready for Session 01")
    elif failed & CRITICAL:
        print(f"Overall: RED — fix: {', '.join(sorted(failed))}")
        return 1
    else:
        print(f"Overall: AMBER — ready for Sessions 01 and 02; fix before Session 03: {', '.join(sorted(failed))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
