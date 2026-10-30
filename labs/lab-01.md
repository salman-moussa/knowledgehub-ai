# Lab 01 — First AI Backend: a Validated, Tested Chat Endpoint

## 1. Lab overview

**Scenario.** Meridian Supply Co. is building KnowledgeHub, an internal assistant for its 400 employees across the Lisbon, Rotterdam and Casablanca warehouses. Every future feature, from document search to live stock checks, will call one backend endpoint: `POST /api/chat`. The internal tools team has four requirements for it. It must refuse bad input. It must never leak the gateway key. It must fail politely when the AI service is slow or unavailable. It must report token usage so the team can track cost.

**Objective.** Implement `POST /api/chat` with strict validation and safe error mapping. Prove it with automated tests that use a fake LLM. Then measure how prompt length, answer length and temperature affect tokens and latency.

**Duration.** 35 minutes in class, plus up to 15 minutes afterwards to finish. Submit before the start of Session 02.

**Pair roles.** The driver types. The navigator reads these instructions, checks every line against the specification, and runs the commands in the checkpoints. Swap roles at the start of each step.

**What "done" looks like.**
- `uv run pytest -q` shows 12 tests passing: 1 health, 4 contract, 6 error-path tests written with the AI agent, and 1 test you write by hand.
- A real request through Swagger UI returns a reply and token usage.
- Bad input returns 422. Gateway failures return 504, 502 or 429 with a safe message.
- No API key, request header or message content appears in any log line.
- Your experiment table is complete, and your Engineering Log entry is written.

## 2. Required software

| Software | Check command | Expected |
|---|---|---|
| Git | `git --version` | A version line |
| uv | `uv --version` | A version line |
| Python (managed by uv) | `cd backend` then `uv run python --version` | Python 3.14 (the version pinned in the repo) |
| curl | macOS/Linux: `curl --version`; Windows: `curl.exe --version` | A version line |
| A browser | Open `http://localhost:8000/docs` once the server runs | Swagger UI |
| AI coding agent | `claude --version` or `codex --version` (or GitHub Copilot agent mode) | A version line, or Copilot available in your editor |

Docker and the database are not needed today. A green `doctor.py` report from the Setup Clinic already confirms everything you need.

> **Warning:** In Windows PowerShell, `curl` is an alias for a different command. Always type `curl.exe`.

## 3. Initial project state

**Branch.** Start from `session-01-starter` and create your lab branch:

```bash
git fetch upstream
git switch -c lab-01-pair07 upstream/session-01-starter   # use your own pair number
```

**What already works.** The FastAPI application starts. `GET /api/health` returns a status. Configuration loads from `.env`. `services/llm.py` can call the gateway. The contract tests exist, but they fail because `/api/chat` does not exist yet.

**Verify in two commands** (from the `backend/` folder):

```bash
uv sync --locked && uv run pytest -q
```

```text
.FFFF                                                          [100%]
4 failed, 1 passed in 0.61s
```

Then start the server in one terminal and call the health endpoint from another:

```bash
uv run uvicorn app.main:app --reload --port 8000
curl -s http://localhost:8000/api/health
```

```powershell
uv run uvicorn app.main:app --reload --port 8000
curl.exe -s http://localhost:8000/api/health
```

```json
{"status":"ok","env":"development","version":"0.1.0"}
```

## 4. Starter code structure

```text
knowledgehub-ai/
├── AGENTS.md                     rules for AI coding agents (read before step 3)
├── .env                          your key lives here only (git-ignored)
├── scripts/
│   ├── doctor.py                 environment self-check
│   └── token_experiment.py       calls /api/chat with fixed prompts, prints a table (step 5)
└── backend/
    ├── app/
    │   ├── main.py               app, CORS, logging middleware        TODO(lab-01): include router
    │   ├── config.py             Settings from .env (llm_api_key is a SecretStr)
    │   ├── logging_setup.py      JSON logs with request id and latency
    │   ├── schemas.py            request/response models               TODO(lab-01)
    │   ├── api/health.py         GET /api/health
    │   ├── api/chat.py           POST /api/chat                       TODO(lab-01)
    │   ├── services/llm.py       LLMService.chat(), error classes, get_llm()
    │   └── prompts/system_prompt.md   placeholder system prompt (homework: v1)
    └── tests/
        ├── conftest.py           FakeLLM, fixtures client and fake_llm
        ├── test_health.py        passes already
        └── test_chat_contract.py defines the lab; fails until you finish step 2
```

Two provided files matter most. Read them before you start.

`app/services/llm.py` (excerpt). Every gateway failure becomes one of four exception classes. Each class has a `code` and a `safe_message`:

```python
class LLMError(Exception):
    code = "llm_error"
    safe_message = "The AI service is unavailable. Please try again later."

class LLMTimeoutError(LLMError):
    code = "llm_timeout"
    safe_message = "The AI service took too long to respond. Please try again."

class LLMAuthError(LLMError):
    code = "llm_auth"
    safe_message = "The AI service rejected the server credentials. Please contact the administrator."

class LLMRateLimitError(LLMError):
    code = "llm_rate_limited"
    safe_message = "Too many requests to the AI service. Please wait a moment and try again."

@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int

@dataclass(frozen=True)
class ChatResult:
    reply: str
    usage: Usage
    model: str
    latency_ms: int

class LLMService:
    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> ChatResult: ...

@lru_cache
def get_llm() -> LLMService:
    """FastAPI dependency. Builds one OpenAI client for settings.llm_base_url (timeout 30 s, 1 retry)."""
```

`tests/conftest.py`. The tests never call the real gateway. `FakeLLM` replaces `LLMService` through a dependency override:

```python
import os

os.environ["LLM_BASE_URL"] = "http://fake-gateway.invalid/v1"   # tests must never reach a real gateway
os.environ["LLM_API_KEY"] = "sk-test-not-real"                  # dummy value, not a secret

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.llm import ChatResult, Usage, get_llm  # noqa: E402


class FakeLLM:
    """Stands in for LLMService. Set .reply or .error before sending a request."""

    def __init__(self) -> None:
        self.reply = "Hello from the fake model."
        self.error: Exception | None = None
        self.calls: list[list[dict[str, str]]] = []
        self.temperatures: list[float] = []

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> ChatResult:
        self.calls.append(list(messages))
        self.temperatures.append(temperature)
        if self.error is not None:
            raise self.error
        return ChatResult(
            reply=self.reply,
            usage=Usage(prompt_tokens=12, completion_tokens=8, total_tokens=20),
            model="course-chat",
            latency_ms=5,
        )


@pytest.fixture
def fake_llm() -> Iterator[FakeLLM]:
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(fake_llm: FakeLLM) -> TestClient:
    return TestClient(app)
```

## 5. Task instructions

### Step 1 · Request and response models (hand-written, about 8 minutes)

**Goal.** Describe exactly what a valid chat request looks like, so FastAPI rejects everything else before your code runs.

**Instructions.** Open `backend/app/schemas.py` and complete the models. Rules:

- `role` is only `"user"` or `"assistant"`. The server adds the system message itself.
- `content` is 1 to 8,000 characters and must not be blank (spaces only).
- `messages` has 1 to 30 items, and the last item must have role `"user"`.
- `temperature` is optional, between 0.0 and 1.0.
- Unknown fields are rejected (the client cannot choose a model, for example).

```python
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_MESSAGES = 30
MAX_CHARS = 8000


class ChatMessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_CHARS)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        # TODO(lab-01): raise ValueError("content must not be blank") if value is only whitespace
        ...


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessageIn] = Field()  # TODO(lab-01): between 1 and MAX_MESSAGES items
    temperature: float | None = Field(default=None)  # TODO(lab-01): between 0.0 and 1.0

    @model_validator(mode="after")
    def last_message_is_user(self) -> "ChatRequest":
        # TODO(lab-01): raise ValueError("the last message must have role 'user'") otherwise
        ...


class UsageOut(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatResponse(BaseModel):
    reply: str
    usage: UsageOut
```

> **Tip:** In Pydantic v2, `Field(min_length=..., max_length=...)` works for both strings and lists. Numeric bounds use `ge` (greater than or equal) and `le` (less than or equal).

**Checkpoint.** This command prints `ok`. It fails with a `ValidationError` if your rules are wrong:

```bash
uv run python -c "from app.schemas import ChatRequest as R; R(messages=[{'role':'user','content':'Hi'}]); print('ok')"
```

### Step 2 · The endpoint and error mapping (hand-written, about 10 minutes)

**Goal.** Accept a valid request, add the system prompt, call the LLM service, and turn every failure into a safe HTTP response.

**Instructions.** Open `backend/app/api/chat.py` and complete it:

```python
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from app.schemas import ChatRequest, ChatResponse, UsageOut
from app.services.llm import (
    LLMAuthError,
    LLMError,
    LLMRateLimitError,
    LLMService,
    LLMTimeoutError,
    get_llm,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
DEFAULT_TEMPERATURE = 0.2

ERROR_STATUS: dict[type[LLMError], int] = {
    # TODO(lab-01): LLMTimeoutError -> 504, LLMAuthError -> 502, LLMRateLimitError -> 429
}


def load_system_prompt() -> str:
    return (PROMPTS_DIR / "system_prompt.md").read_text(encoding="utf-8")


def build_messages(req: ChatRequest) -> list[dict[str, str]]:
    # TODO(lab-01): system message first, then every request message as {"role": ..., "content": ...}
    ...


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, llm: LLMService = Depends(get_llm)) -> ChatResponse:
    temperature = req.temperature if req.temperature is not None else DEFAULT_TEMPERATURE
    try:
        result = llm.chat(build_messages(req), temperature=temperature)
    except LLMError as exc:
        # TODO(lab-01): log a warning with the error code only (never the message content)
        # TODO(lab-01): raise HTTPException with status from ERROR_STATUS (default 502)
        #               and detail={"code": exc.code, "message": exc.safe_message}
        ...
    # TODO(lab-01): return ChatResponse with the reply and usage
    ...
```

Then open `backend/app/main.py` and replace the `TODO(lab-01)` line with:

```python
app.include_router(chat.router, prefix="/api")
```

> **Note:** The endpoint is a plain `def`, not `async def`. The OpenAI client in `llm.py` is synchronous, so FastAPI must run the endpoint in a worker thread. An `async def` endpoint that calls a blocking client would block every other request.

**Checkpoint.**

```bash
uv run pytest -q tests/test_chat_contract.py
```

```text
....                                                           [100%]
4 passed in 0.52s
```

Then send one real request in Swagger UI (`http://localhost:8000/docs`, **POST /api/chat**, **Try it out**) with `{"messages":[{"role":"user","content":"In one sentence, what can you help me with?"}]}`. You should get 200 with `reply` and `usage`.

### Step 3 · Error-path tests with the AI agent (about 7 minutes)

**Goal.** Get six error and security tests written quickly, then prove that you understand and trust them.

**Instructions.** Follow section 6. The agent creates only `backend/tests/test_chat_errors.py`. Complete the review checklist before you accept the diff.

**Checkpoint.**

```bash
uv run pytest -q
```

```text
...........                                                    [100%]
11 passed in 0.71s
```

### Step 4 · Your own test (hand-written, about 4 minutes)

**Goal.** Write one test without AI help, and prove that it protects a real rule.

**Instructions.** Add this test to `backend/tests/test_chat_contract.py` and complete it (skeleton in section 8). Then do a *mutation check*. In `schemas.py`, temporarily replace the body of `last_message_is_user` with just `return self`, and run the test. It must fail. Restore the code and run it again. It must pass.

**Checkpoint.** `uv run pytest -q` shows `12 passed`. Your Engineering Log notes that the mutation check failed as expected.

### Step 5 · Token and latency experiment (about 5 minutes)

**Goal.** Measure what drives tokens, latency and variability.

**Instructions.** With the server running, run the provided script from `backend/` (so it uses the backend environment):

```bash
uv run python ../scripts/token_experiment.py --runs 3
```

The script sends six fixed prompts to your `/api/chat`, three times each, with a one-second pause between calls:

| Id | Prompt | Temperature |
|---|---|---|
| P1 | "Hi" | 0.2 |
| P2 | A one-paragraph question about a fallen pallet in the warehouse | 0.2 |
| P3 | The full text of `remote_work_policy.txt` plus "Summarise this in one sentence." | 0.2 |
| P4 | "Explain in detail, in at least ten steps, how to inspect a fall-protection harness." | 0.2 |
| P5 | The slogan prompt from the opening demonstration | 0.0 |
| P6 | The same slogan prompt | 1.0 |

Copy the printed medians into the experiment table on the workbook page (section 9 shows the format). Under the table, write one sentence answering each question:
1. Which column best predicts latency?
2. Why does P1 have dozens of prompt tokens?
3. What changed between P5 and P6?

**Checkpoint.** Six rows are filled, and three answers are written. Bring the table to the review block.

### Step 6 · Commit and log (after class if needed)

```bash
git add backend/app backend/tests
git commit -m "feat: add validated POST /api/chat with safe error mapping and tests"
git push -u origin lab-01-pair07
```

Each student writes their own five lines in `ENGINEERING_LOG.md`: what I built, one decision and why, one AI output I rejected or corrected, one bug and its cause, one open question.

## 6. AI-assisted development instructions

Use the AI agent **only in step 3**. Steps 1, 2 and 4 are hand-written, because you must be able to explain every line of the endpoint in the explain-your-diff checks and in the oral defence.

**How to run it.**
1. Commit your work from steps 1 and 2 first (`git commit -am "wip: endpoint"`), so you can see exactly what the agent changes.
2. Start your agent in a read-only or planning mode if it has one: Claude Code `claude --permission-mode plan` (or Shift+Tab until the mode shows "plan"); Codex CLI `codex` with its default approval behaviour; GitHub Copilot agent mode in your editor.
3. Paste the prompt below. Replace `<pair>` with your pair number.
4. Read the plan. Approve it only if it creates exactly one file, `backend/tests/test_chat_errors.py`.
5. When it finishes, run `git status` and `git diff`, then complete the review checklist.

```text
ENGINEERING OBJECTIVE
Write pytest tests for the error paths and security rules of POST /api/chat, using the
existing FakeLLM through FastAPI dependency overrides. No network calls.

PROJECT CONTEXT
- Repository knowledgehub-ai, my branch lab-01-<pair>. Read AGENTS.md first.
- My hand-written endpoint is in backend/app/api/chat.py and schemas in backend/app/schemas.py.
- backend/tests/conftest.py provides: FakeLLM (attributes reply, error, calls, temperatures),
  fixture fake_llm (installs app.dependency_overrides[get_llm]) and fixture client (TestClient).
- Exceptions are in app.services.llm: LLMTimeoutError, LLMAuthError, LLMRateLimitError, LLMError.
- Error body shape: {"detail": {"code": ..., "message": ...}}.

CONSTRAINTS
- Create only backend/tests/test_chat_errors.py. Do not change application code, conftest.py
  or existing tests. If you believe application code is wrong, report it; do not fix it.
- Use the client and fake_llm fixtures. No real HTTP calls, no sleeps, no new dependencies.
- One behaviour per test, with a descriptive name.

REQUIRED IMPLEMENTATION
Write these tests:
1. test_timeout_maps_to_504: fake_llm.error = LLMTimeoutError(); expect 504 and code "llm_timeout".
2. test_auth_error_maps_to_502_without_leaking_key: fake_llm.error = LLMAuthError(); expect 502,
   code "llm_auth", and assert that neither the response text nor the captured log output
   contains the value of LLM_API_KEY used in conftest ("sk-test-not-real").
3. test_rate_limit_maps_to_429: expect 429 and code "llm_rate_limited".
4. test_system_prompt_is_prepended: after a successful call, fake_llm.calls[0][0]["role"] is
   "system" and the user message follows unchanged.
5. test_client_cannot_send_system_role: a request with role "system" returns 422 and the fake
   LLM is never called.
6. test_unknown_field_is_rejected: a request with an extra field "model": "anything" returns 422.

SECURITY REQUIREMENTS
- Use only the dummy key already set in conftest. Never read or print the real .env.
- Tests must prove that error responses do not contain upstream error text or secrets.

ACCEPTANCE CRITERIA
- uv run pytest -q passes, including the 6 new tests and all existing tests.
- Each new test fails if I break the matching behaviour (explain, for each test, which line of
  application code it protects).

TESTS
Run: cd backend && uv run pytest -q && uv run ruff check tests

FILES EXPECTED TO CHANGE
backend/tests/test_chat_errors.py (new)

PROCESS
First explain your plan and list files you will change. Wait for my approval before editing.
Do not delete or rewrite unrelated code without asking. After implementing, run the tests
and show results.
```

**Review checklist (complete every item before you accept the diff).**

- [ ] `git status` shows only `backend/tests/test_chat_errors.py` as new. No application file or `conftest.py` changed.
- [ ] Every test uses the `client` and `fake_llm` fixtures. Nothing imports `openai` or opens a network connection.
- [ ] Each error test asserts **both** the status code **and** `detail.code`.
- [ ] Test 2 checks the logs (for example with pytest's `caplog` fixture), not only the response body.
- [ ] Test 5 asserts `fake_llm.calls == []`.
- [ ] Every expected status code matches the specification (504, 502, 429, 422), not just what your code happens to return.
- [ ] Mutation check on one test: break the matching line in `chat.py` (for example, map the timeout to 502), run the test, see it fail, then restore the line.
- [ ] You can explain each test in one sentence to the instructor.

> **Warning:** If the agent changes `chat.py` "to make a test pass", reject the change. Read what it wanted to fix. Either your code has a real bug (fix it yourself and note it in your log), or the test is wrong.

## 7. Manual verification steps

Run these with the server running on port 8000. On Windows, put each JSON body in a file and send it with `--data "@file.json"`. This avoids PowerShell quoting problems.

**1. A valid request returns a reply.** Create `body_ok.json`:

```json
{"messages": [{"role": "user", "content": "Name two things you can help a Meridian employee with."}]}
```

```bash
curl -s -X POST http://localhost:8000/api/chat -H "Content-Type: application/json" --data @body_ok.json
```

```powershell
curl.exe -s -X POST http://localhost:8000/api/chat -H "Content-Type: application/json" --data "@body_ok.json"
```

Expected: HTTP 200 with `reply` and `usage`, all three token counts above zero.

**2. A system message is rejected.** Change the role in the body to `"system"` and send it again. Expected: 422 with `"type": "literal_error"`.

**3. Too many messages are rejected.** In Swagger UI, send a request with 31 user messages. Expected: 422 with `List should have at most 30 items after validation, not 31`. The limit is inclusive, so 30 messages are accepted.

**4. A conversation that ends with the assistant is rejected.** Send `[{"role":"user","content":"Hi"},{"role":"assistant","content":"Hello"}]`. Expected: 422 with `Value error, the last message must have role 'user'`.

**5. The logs are clean.** Look at the server terminal. Each request produces one JSON line with `request_id`, `path`, `status` and `latency_ms`. It contains no message text and no key.

**6. Optional: a safe authentication failure.** Stop the server and restart it with a wrong key set only for this process:

```bash
LLM_API_KEY=sk-student-invalid uv run uvicorn app.main:app --port 8000
```

```powershell
$env:LLM_API_KEY = "sk-student-invalid"; uv run uvicorn app.main:app --port 8000
# when finished:
Remove-Item Env:LLM_API_KEY
```

Send the valid request. Expected: 502 with `"code": "llm_auth"` and the safe message. The response does not contain the key.

## 8. Automated test requirements

**Command** (from `backend/`):

```bash
uv run pytest -q
uv run ruff check .
```

**Tests that must pass.**

| File | Test | Written by |
|---|---|---|
| `tests/test_health.py` | `test_health_ok` | Provided |
| `tests/test_chat_contract.py` | `test_chat_returns_reply_and_usage` | Provided |
| | `test_rejects_more_than_30_messages` | Provided |
| | `test_rejects_message_over_8000_chars` | Provided |
| | `test_rejects_empty_message_list` | Provided |
| | `test_last_message_must_be_user` | **You** |
| `tests/test_chat_errors.py` | `test_timeout_maps_to_504` | AI agent, reviewed by you |
| | `test_auth_error_maps_to_502_without_leaking_key` | AI agent, reviewed by you |
| | `test_rate_limit_maps_to_429` | AI agent, reviewed by you |
| | `test_system_prompt_is_prepended` | AI agent, reviewed by you |
| | `test_client_cannot_send_system_role` | AI agent, reviewed by you |
| | `test_unknown_field_is_rejected` | AI agent, reviewed by you |

**Your test (skeleton).** Add it to `tests/test_chat_contract.py`:

```python
def test_last_message_must_be_user(client, fake_llm):
    body = {
        "messages": [
            {"role": "user", "content": "What is the returns policy?"},
            # TODO: add an assistant message as the LAST item
        ]
    }
    response = client.post("/api/chat", json=body)

    # TODO: assert the status code is 422
    # TODO: assert the error text mentions "last message"
    # TODO: assert the fake LLM was never called (fake_llm.calls is empty)
```

## 9. Expected outputs

**Successful chat (HTTP 200).** The wording varies.

```json
{
  "reply": "I can help you find Meridian policies, such as leave and expenses, and answer questions about our safety products.",
  "usage": {"prompt_tokens": 66, "completion_tokens": 27, "total_tokens": 93}
}
```

**Validation error (HTTP 422), 31 messages.**

```json
{
  "detail": [
    {
      "type": "too_long",
      "loc": ["body", "messages"],
      "msg": "List should have at most 30 items after validation, not 31",
      "input": ["(31 items omitted)"],
      "ctx": {"field_type": "List", "max_length": 30, "actual_length": 31}
    }
  ]
}
```

**Gateway timeout (HTTP 504).**

```json
{"detail": {"code": "llm_timeout", "message": "The AI service took too long to respond. Please try again."}}
```

**Full test run.**

```text
$ uv run pytest -q
............                                                   [100%]
12 passed in 0.74s
```

**Experiment table (example numbers only; your values will differ).**

```text
id  description                       temp  prompt_tok  completion_tok  latency_ms  distinct
P1  short greeting                    0.2         58              21         820       1/3
P2  one-paragraph question            0.2         74             160        2900       3/3
P3  long pasted policy, 1 sentence    0.2       1450              38        1500       2/3
P4  detailed 10-step answer           0.2         70             620        9800       3/3
P5  slogan                            0.0         61              14         700       1/3
P6  slogan                            1.0         61              15         720       3/3
```

Read it like this. P3 has about twenty times more prompt tokens than P1, but is only somewhat slower. P4 writes many more tokens and is by far the slowest. Latency follows completion tokens. P1's 58 prompt tokens are mostly the system prompt, which is sent on every request. Long answers vary even at temperature 0.2. Short answers at 0.0 usually repeat.

## 10. Common errors

| Error message | Meaning |
|---|---|
| `pydantic_core._pydantic_core.ValidationError: ... llm_base_url Field required` | `.env` is missing, misnamed (for example `.env.txt`) or not at the repo root |
| `404 Not Found` for `/api/chat` | Router not included in `main.py`, or the prefix appears twice (`/api/api/chat`) |
| `422 Unprocessable Entity` with `extra_forbidden` | The request has a field the model does not allow, such as `model` |
| `422` with `Value error, content must not be blank` | A message contains only spaces |
| `502` with `"code": "llm_auth"` | The gateway rejected your key: a typo, quotes around the value, a revoked key or a used-up budget |
| `504` with `"code": "llm_timeout"` | The gateway did not answer within 30 seconds (plus one retry) |
| `openai.APIConnectionError` in a test traceback | The test reached the real client. The fake was not installed: use the `client` and `fake_llm` fixtures |
| `ModuleNotFoundError: No module named 'app'` | You ran the command from the repo root. Run it from `backend/` |
| `TypeError: 'NoneType' object is not subscriptable` inside your endpoint | `build_messages` or the validator returns `None`: a `...` placeholder is still there |

## 11. Troubleshooting

**Issue 1: the server will not start (Settings validation error).**
1. Run `git status --ignored` at the repo root. `.env` should appear as ignored.
2. If it is missing, copy it: `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`), then paste your key into `LLM_API_KEY`.
3. On Windows, turn on file name extensions in Explorer, and rename `.env.txt` to `.env` if needed.
4. Check that the setting loads without printing the key: `uv run python -c "from app.config import get_settings; print(get_settings().llm_base_url)"`.

**Issue 2: every real request returns 502 `llm_auth`.**
1. Run `uv run python ../scripts/doctor.py` from `backend/` and read the gateway line.
2. Open `.env` in your editor (not on a shared screen). Check that the key line has no quotes and no trailing space: `LLM_API_KEY=sk-student-...`.
3. If doctor still fails, ask the TA for a spare key. Never paste your key into chat or an AI agent.

**Issue 3: the contract tests still fail after step 2.**
1. Run one test with details: `uv run pytest -q tests/test_chat_contract.py -x -vv`.
2. If it says 404, open `http://localhost:8000/docs` and check the path.
3. If it says 500, read the traceback. A placeholder `...` is the usual cause.
4. If the usage values are wrong, check that you copied all three fields from `result.usage`.

**Issue 4: the experiment script fails or hangs.**
1. Is the server running on port 8000? Check with `curl.exe -s http://localhost:8000/api/health` (macOS/Linux: `curl -s http://localhost:8000/api/health`).
2. A run of 429 errors means your key's rate limit was reached. Run with `--runs 2`, or wait one minute.
3. If one prompt keeps timing out (usually P4), keep the other rows and write "timeout" in that row. A timeout is a valid measurement.


## 13. Submission requirements

| Item | Requirement |
|---|---|
| Branch | `lab-01-<pair>` (for example `lab-01-pair07`), pushed to your fork |
| Pull request | Into your fork's `main`, titled `Lab 01 — <pair>`. The description lists who drove which step |
| Files | `backend/app/schemas.py`, `backend/app/api/chat.py`, `backend/app/main.py`, `backend/tests/test_chat_errors.py`, `backend/tests/test_chat_contract.py` (with your test) |
| Screenshots | (1) Swagger UI showing a 200 response from `/api/chat`; (2) the terminal showing `12 passed` |
| Experiment | The completed table and your three answers, pasted into the pull request description |
| Engineering Log | One five-line entry **per student** in `ENGINEERING_LOG.md`, including one AI output you rejected or corrected |
| Deadline | Before the start of Session 02 |

> **Warning:** Before you push, run `git diff --cached --stat` and check that `.env` is not listed. If you ever push a key, tell the instructor immediately so it can be revoked. Deleting the file afterwards is not enough.

## 14. Grading rubric

Total: 20 points (4 criteria × 5 points).

| Criterion | Excellent (5) | Proficient (4) | Developing (2–3) | Beginning (0–1) |
|---|---|---|---|---|
| Endpoint and validation | All limits exact (1–30 messages, 1–8,000 characters, roles, last message is user, extra fields forbidden); clean, typed code | All limits present; one minor gap, such as blank content accepted | Endpoint works but one or more limits missing or wrong | Endpoint missing or does not run |
| Error handling and security | Timeout 504, auth 502, rate limit 429, others 502; safe messages; nothing sensitive logged; system prompt owned by the server | All mappings present; one detail weak, such as one generic message for every error | Some errors become 500, or upstream text is returned | Key, headers or content logged or returned, or no error handling |
| Tests | Contract, agent and own tests pass; review checklist completed; pair can explain what each test protects | All pass; checklist mostly complete | Some tests fail, or own test missing | No meaningful tests |
| Experiment and Engineering Log | Six-row table with medians and a correct reading of latency versus completion tokens; honest log with a real rejected AI output | Table complete; reading partly correct; log complete | Table incomplete or not interpreted; log thin | No experiment and no log |
