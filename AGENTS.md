# AGENTS.md — rules for AI coding agents in knowledgehub-ai

KnowledgeHub AI is the enterprise knowledge assistant for the fictional Meridian Supply Co.
Backend: Python 3.14, FastAPI, Pydantic v2, uv (`backend/`). Frontend: React, TypeScript, Vite, npm (`frontend/`).
All data in this repository is synthetic.

## Always
- Explain your plan and list the files you will change before editing. Wait for approval.
- Keep changes small and inside the files named in the task.
- Read settings only through app/config.py (get_settings()). Never read os.environ in feature code.
- Use gateway aliases from settings (settings.chat_model). Never hard-code vendor model ids.
- Run the tests after every change and show the output:
    backend:  cd backend && uv run pytest && uv run ruff check . && uv run mypy app
    frontend: cd frontend && npm test && npm run lint && npm run typecheck && npm run build

## Never
- Never put secrets in code, tests, logs, prompts, fixtures or the frontend. LLM_API_KEY is backend-only.
- Never log request headers, API keys, or full prompt or message content at INFO level.
- Never delete or rewrite unrelated code. Never weaken, skip or delete a test to make it pass.
- Never add a dependency without asking first.

## Project conventions
- Tests never call the network. Use the FakeLLM fixtures in backend/tests/conftest.py.
- Error responses use the body `{"detail": {"code": "...", "message": "..."}}` with a safe message.
- Lab work is marked with `TODO(lab-NN)` comments. Do not remove a marker without finishing its task.
