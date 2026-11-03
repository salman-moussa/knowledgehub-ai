# KnowledgeHub AI

KnowledgeHub AI is the enterprise knowledge assistant you build during the bootcamp
*AI-Native Engineering: Building Professional Chatbots & RAG Systems*. It answers questions for
the employees of **Meridian Supply Co.**, a fictional distributor of industrial safety equipment.
All documents and data in this repository are synthetic and safe to share.

## Requirements

| Tool | Version |
|---|---|
| Git | any recent |
| uv | 0.9 or later (installs Python 3.14 for you) |
| Node.js | 24 LTS, with npm (from Session 02) |
| Docker Desktop or Docker Engine with Compose v2 | from Session 03 |

Check your machine from `backend/`:

```bash
uv run python ../scripts/doctor.py
```

## Set up

```bash
cp .env.example .env          # PowerShell: Copy-Item .env.example .env
# put your gateway key into LLM_API_KEY in .env (never commit .env)
cd backend
uv sync --locked
uv run pytest -q
uv run uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000/docs` for Swagger UI. `GET /api/health` returns
`{"status":"ok","env":"development","version":"0.1.0"}`.

The frontend (from Session 02), in a second terminal:

```bash
cd frontend
npm ci
npm run dev                   # http://localhost:5173
```

The page calls the backend at `http://localhost:8000`. To change that, set `VITE_API_BASE_URL` in
`frontend/.env.development` (not a secret; never put a key in a `VITE_` variable).
Without gateway access, run the offline backend with a canned streaming model instead:
`cd backend && uv run uvicorn app.dev_fake:app --port 8000`.

The database (needed from Session 03):

```bash
docker compose up -d db
cd backend
uv run alembic upgrade head   # tables and the four knowledge bases
```

From Session 04, load the shared chunks and vectors for the whole corpus (no API calls):
`uv run python scripts/load_embeddings_cache.py --reset` (see `data/README.md`; the cache in the repository is
a synthetic stand-in until the instructor rebuilds it with `course-embed`). Offline embeddings for practice:
run `uv run uvicorn app.dev_fake:app --port 8001` and set `LLM_BASE_URL=http://localhost:8001/v1`.

From Session 07, conversations belong to a user. Load the five test accounts once (from the repository root;
since Session 09 the `db` service mounts `data/seed` at `/seed`, so run `docker compose up -d db` once after
pulling to recreate the container with the mount):

```bash
docker compose exec -T db psql -U kh -d knowledgehub -f /seed/users.sql   # INSERT 0 5
```

In Git Bash, prefix the command with `MSYS_NO_PATHCONV=1` so `/seed/users.sql` is not rewritten to a Windows path.

From Session 09, you sign in. Put a long random `JWT_SECRET` in `.env` (generate one with
`uv run python -c "import secrets; print(secrets.token_urlsafe(48))"`); changing it signs everyone out.
The test passwords are in `data/seed/README.md`. Keep them in terminal variables (`KH_PW_ADMIN`, ...), never in a
file inside your repository. `POST /api/auth/login` (form fields `username`, `password`) returns a bearer token;
send it as `Authorization: Bearer <token>`. In the browser, the login page stores the token for you.
Uploaded files are stored in `backend/data/uploads/` (ignored by git) as `<document id><extension>`.

From Session 08, the assistant reads live data through tools. Start the mock Meridian Shipping API and load the
inventory with its read-only role (`kh_readonly`, password from `READONLY_DATABASE_URL`) once:

```bash
docker compose up -d db shipping-api
cd backend
uv run python scripts/load_inventory.py   # schema inventory: 60 products, 3 warehouses, 500 orders
```

`curl -s "http://localhost:8090/shipments?order_id=10452" -H "X-Api-Key: test-shipping-key"` returns the shipment
(PowerShell: `curl.exe`). The offline backend (`app.dev_fake`) also calls the tools for simple questions such as
"How many HX-200 are in stock in Rotterdam?" or "When does order 10452 arrive?" (as `editor@meridian.example`).

From Session 10, chat requests are limited per user (`RATE_LIMIT_CHAT`, default `20/minute`, shared by
`/api/chat/stream` and conversation messages; over the limit you get `429`, wait a minute). The answer and red-team
runner calls a running backend over HTTP and logs in with the `KH_PW_*` variables (`KH_PW_ADMIN` only for the
IT-Restricted probe). From `backend/`:

```bash
uv run python ../eval/run_answer_eval.py --base-url http://localhost:8000 --runs 1
uv run python ../eval/run_answer_eval.py --redteam --base-url http://localhost:8000 --ids T-04,T-05,T-07
uv run python ../eval/report.py --compare ../eval/reports/<baseline>.json ../eval/reports/<candidate>.json
uv run pytest -m eval -q   # the regression gate; the normal run skips it
```

The C2 attacks need `_traps/vendor_note_with_injection.txt` indexed in Operations. Reports are saved in
`eval/reports/` (ignored by git). The judge uses `CHAT_MODEL_STRONG`; `--no-judge` skips it when you work offline.

Tests marked `db` (`uv run pytest -m db`) need the running `db` service. They create and migrate their own
database, `knowledgehub_test`, so they never touch your development data.

## Deploy (Session 11)

Production runs the same code in four containers on one server: `db`, `backend`, `shipping-api` and `web`
(Caddy: HTTPS, the built UI, `/api/*` to the backend). Everything is in `deploy/`; follow `deploy/RUNBOOK.md`
step by step. Server secrets live only in `deploy/.env` and `deploy/shipping.env` on the server (mode 600,
ignored by git), created from `deploy/.env.prod.example`. `GET /api/health` is liveness (used by the container
health check); `GET /api/health/ready` checks the database and the gateway and shows the running `APP_VERSION`.

```bash
uv run python scripts/smoke_test.py https://teamNN.<course-domain>   # from your laptop: 11 passed, 0 failed
```

Backups: `deploy/backup.sh` (nightly by cron) and `deploy/restore_test.sh` (records in `deploy/restore.md`).
Seeded test passwords are public: replace them on a server with `python -m app.cli set-password <email>`.
The chat rate limit is kept in memory, so the backend runs one process.

## Capstone (Session 12)

The graded state is your tag `capstone-final`, deployed and named in this README (readiness `version`). Lab 12 is in
`labs/lab-12.md`. Fill in before the freeze: `docs/ACCEPTANCE.md` (your run of all 35 acceptance tests),
`docs/presentation.md` (the 5-minute outline), and after the session the postmortem in your `ENGINEERING_LOG.md`.

The eval runners also run against a deployment over HTTPS (from `backend/`, with the `KH_PW_*` variables set):

```bash
uv run python ../eval/run_retrieval_eval.py --base-url "https://teamNN.<course-domain>" --mode hybrid --top-k 10
uv run python ../eval/run_answer_eval.py --base-url "https://teamNN.<course-domain>" --runs 3
uv run python ../eval/run_answer_eval.py --multiturn --base-url "https://teamNN.<course-domain>" --runs 3
uv run python ../eval/run_answer_eval.py --redteam --base-url "https://teamNN.<course-domain>" --runs 3
```

Over HTTP the retrieval runner asks `POST /api/search` as each item's role and uses all 60 items unless you pass
`--split`; without `--base-url` it works in-process as in Session 6 (`--config` required). `--hidden` is for the
instructor's hidden set (`--dataset`, grading accounts). Run the red-team set last: its rate-limit probe blocks that
account's chat for one minute.

### Deployment

| Item | Value |
|---|---|
| URL | `https://teamNN.<course-domain>` (a pair's own server; the reference runs on the instructor's demonstration server) |
| Deployed commit | `f8bc553` (readiness `version`; the reference was checked on a local production stack, `docs/readiness-review.md`) |
| Restart, release, rollback, restore | `deploy/RUNBOOK.md` sections 2 to 5; restore records in `deploy/restore.md` |
| Acceptance self-check | `docs/ACCEPTANCE.md` |
| Retrieval decision | `docs/adr/0001-retrieval-config.md` |
| Evaluation reports | `eval/reports/capstone/` (`eval/reports/` itself is ignored by git) |
| Presentation | `docs/presentation.md` |

Test accounts by role. Passwords are not listed here: keep them in a password manager, and replace the seed
passwords on a server with `python -m app.cli set-password <email>`.

| Account | Role | Department | Used for |
|---|---|---|---|
| `admin@meridian.example` | admin | Administration | Admin page, usage, IT-Restricted, `POST /api/kbs` |
| `editor@meridian.example` | editor | Operations | Uploads, document lifecycle, stock and order tools |
| `employee@meridian.example` | employee | Sales | Access-control and tool-denial checks |
| `employee2@meridian.example` | employee | HR | Second user for conversation isolation |
| `it.employee@meridian.example` | employee | IT | Positive check on IT-Restricted |

Capstone additions on top of Lab 11:

- `POST /api/kbs` (admin only): creates the scratch knowledge base of the acceptance tests. 409 when the name is
  taken. Switch off: remove the route in `app/api/kbs.py`.
- Document versioning: uploading a changed file with the same name in the same knowledge base creates the next
  version (`version`, `supersedes_id`). Search and answers use the newest indexed version, so the old one keeps
  answering while the new one is processing or has failed; the admin page labels the old one "superseded".
  Tests: `backend/tests/test_versioning.py`.

### AI use

Fill this in for your fork (Document 7, Section 14.4): the tools you used, two or three notable corrections with
links to your log entries, and the parts below marked by who produced them in your repository. The labs define
these parts as provided (P), hand-written (S) or written with the AI agent from a lab prompt and reviewed (A):

| Component | Lab marking | Where |
|---|---|---|
| Login, JWT, password hashing | P | `app/services/security/auth.py` |
| `rbac.allowed_kb_ids` and the permission filter in the retrieval SQL | S | `app/services/security/rbac.py`, `app/services/retrieval/` |
| Search API modes | A (Lab 04 F2, Lab 06 F.1) | `app/api/search.py` |
| Tool schemas and argument models | S | `app/services/tools/inventory.py`, `shipping.py` |
| Tool SQL, shipping client with retries | A (Lab 08 F1, F2) | the same files |
| Chunker phase 1, ingestion pipeline | P | `app/services/ingestion/` |
| Restore test script | A (Lab 11 F1) | `deploy/restore_test.sh` |

Agent prompts used in the labs are kept in `labs/prompts/`.

## Branches

| Branch | Meaning |
|---|---|
| `session-NN-starter` | Start of Lab NN: stubs marked `TODO(lab-NN)` and failing tests that define the lab |
| `session-NN-solution` | Reference solution of Lab NN; all tests pass |
| `main` | Final reference (Session 12 solution) plus `docs/DEVIATIONS.md`: where the handbooks differ from this repository, and what the instructor must do before teaching |

Tags `sNN-start` and `sNN-end` point to the same commits.

**Catch up** if you fall behind (your own branch stays for grading):

```bash
git fetch upstream
git switch -c my-s05 upstream/session-05-starter
```

## Checks before every push

```bash
cd backend && uv run pytest -q && uv run ruff check .
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

Lab instructions are in `labs/`. Rules for AI coding agents are in `AGENTS.md`.
