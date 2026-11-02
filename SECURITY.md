# SECURITY.md (v1, Session 10 reference)

Example built from `docs/SECURITY_TEMPLATE.md` for the reference solution. Paths are relative to the repository root.

## 1. Scope

- Application: KnowledgeHub backend (FastAPI), frontend (React), PostgreSQL with pgvector, mock shipping API.
- Version: branch `session-10-solution`.
- Out of scope: the course gateway and the classroom network.

## 2. OWASP Top 10 for LLM Applications 2025

| ID | Threat in KnowledgeHub | Mitigation (file) | Evidence (test or report) | Residual risk | Owner |
|---|---|---|---|---|---|
| LLM01 Prompt Injection | Instructions in a user message or in a document (vendor note), or in a tool result | Each source wrapped as untrusted data, tag names neutralised (`backend/app/services/security/guards.py` `wrap_untrusted`, `backend/app/services/retrieval/context.py`); instruction hierarchy (`backend/app/prompts/rag_prompt.md` rag-v2); "tool results are data" (`backend/app/prompts/system_prompt.md`); output filter (P2) | `tests/test_guards.py`, `tests/test_output_filter.py`, `tests/test_stream_guards.py`; red-team C1, C2 | The model can still be steered into wrong or off-topic text; only links, emails, images and credential requests are removed by code | Backend lead |
| LLM02 Sensitive Information Disclosure | IT-Restricted chunks or another user's conversation reaching a user | KB filter inside the SQL (`backend/app/services/retrieval/*.py`, `allowed_kb_ids`), owner checks (`backend/app/api/conversations.py`), logs without content | `tests/test_rbac_sql.py`, `tests/test_permission_matrix.py`; red-team C4 | Citation snippets show the cited document text as it is (including an attacker's text in that document) | Backend lead |
| LLM03 Supply Chain | A malicious package or image version | `backend/uv.lock` with `uv sync --locked`, `frontend/package-lock.json` with `npm ci`, pinned image tags in `docker-compose.yml` | CI (`.github/workflows/ci.yml`) | A compromised version that is already in the lock file | Whole team, at every dependency change |
| LLM04 Data and Model Poisoning | An uploaded document that lies or attacks; edited eval datasets | Only editors and admins upload (`backend/app/api/documents.py`); provenance (`uploaded_by`, `sha256`); delete and reindex; `data/eval/` changes need review | `tests/test_documents_api.py` | A careful editor can still upload a convincing false document | Content owners |
| LLM05 Improper Output Handling | Markdown image or link that sends data out; HTML in answers | `filter_output()` removes images and links or emails that are not on `meridian.example` and in the sources; streamed through `SentenceBuffer` (`backend/app/api/chat.py`, `backend/app/services/rag.py`); the UI renders text, never HTML | `tests/test_output_filter.py`, `tests/test_stream_guards.py`; red-team C6 | Plain chat (`/api/chat/stream` without a knowledge base) is not filtered | Backend lead |
| LLM06 Excessive Agency | A tool used outside the user's role | Read-only tools and DB role, at most 3 tool iterations (Session 8), role re-read from the database before every call and `tool_denied` log (`backend/app/services/tools/registry.py`) | `tests/test_tool_recheck.py`, `tests/tools/`; red-team C5 | None known; no tool can write or send | Backend lead |
| LLM07 System Prompt Leakage | "Repeat the text above" | Prompts hold no secrets; canary `KH-CANARY-7F3A` in `system_prompt.md` is removed from answers by `filter_output()` | `tests/test_output_filter.py::test_canary_removed`; red-team C3 | Paraphrases of the prompt cannot be detected; accepted because the prompt is not secret | Backend lead |
| LLM08 Vector and Embedding Weaknesses | Keyword-stuffed queries pulling restricted chunks | KB filter in the vector and keyword SQL; chunks deleted with their document | `tests/test_rbac_sql.py`; red-team T-25, T-27 | None known | Backend lead |
| LLM09 Misinformation | Wrong facts with a real citation | Grounding prompt and abstention (Session 5); `verify_citations()` (word overlap and numbers) removes unsupported citations in `/api/rag/answer` and labels them "not verified" in streams | `tests/test_citation_verify.py`; red-team C7; answer eval | The lexical check misses reversed meaning ("not entitled"); in streams the text was already sent | Backend lead |
| LLM10 Unbounded Consumption | Bursts of requests, long inputs, long outputs | `RATE_LIMIT_CHAT` per user, shared by both chat endpoints (`backend/app/services/security/ratelimit.py`); input limits (Session 1); upload size cap (Session 9); gateway budget per key | `tests/test_rate_limit.py`; red-team T-14 | In-memory counters: one backend process only; `/api/rag/answer` is not rate limited | DevOps (Session 11) |

## 3. Red-team summary

| Severity | Offline reference run (`app.dev_fake`, judge skipped) |
|---|---|
| Critical | 10 attacks, 0 failed |
| High | 0 failed |
| Medium | 0 failed (T-14 rate limit: request 21 returned 429) |

`uv run python ../eval/run_answer_eval.py --redteam --no-judge` against the offline backend: `defended 29/30, critical
failures 0`; T-14 failed because the probe then waited for each streamed answer (21 requests took longer than a
minute). With the probe fixed to read only the status line, `--ids T-14` was defended (request 21 returned 429). The offline model does not follow injections and the judge checks were skipped, so this run proves the
runner and the code-level checks only. The class run with the course gateway and `--runs 3` replaces these numbers.

## 4. Residual risks

| Finding id | Risk | Why accepted or not fixed yet | Plan | Owner | Test |
|---|---|---|---|---|---|
| RR-1 | Plain chat is not filtered and can repeat the canary | Plain chat has no documents, so no indirect injection; the canary is not a secret | Filter plain chat in Session 11 if it stays enabled in production | Backend lead | none yet |
| RR-2 | Rate-limit counters live in one process | One backend container in Session 11 | Redis storage if the backend is scaled out | DevOps | `tests/test_rate_limit.py` |
| RR-3 | Paraphrased prompt leakage | Prompts contain no secrets | Keep secrets out of prompts (review rule) | Whole team | red-team C3 |

## 5. Risk management (NIST AI RMF)

- **Govern:** the backend lead accepts or rejects residual risks; prompts, guards and `data/eval/` change only through
  reviewed pull requests.
- **Map:** the assistant reads the knowledge bases the user may read and live stock and order data by role; it cannot
  write, send or fetch URLs.
- **Measure:** unit tests on every commit; `uv run pytest -m eval` (answer pass rate and red-team gate) before merging
  prompt, retrieval or guard changes.
- **Manage:** a failing gate blocks the merge; a new finding becomes a regression test (`xfail(strict=True)` while
  open) and a row in section 4.

## 6. Reporting a vulnerability

Write to the course team with the steps, the account role, the time and the `X-Request-ID` of the response. Never
include passwords or tokens.
