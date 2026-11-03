# Lab 11 — Deploy KnowledgeHub to Production

## 1. Lab overview

**Scenario.** Meridian Supply Co. wants a pilot of KnowledgeHub that staff in Lisbon, Rotterdam and Casablanca can reach over HTTPS. Before the pilot can start, the IT department asks for four things: the service must report its own health, the database must be backed up every night, someone must have proved that a backup can be restored, and there must be a written way back to the previous version. Your pair has one server for this, already set up for you at `teamNN.<course-domain>`.

**Objective.** Deploy your KnowledgeHub to your server with Docker Compose and Caddy, prove it works with the smoke test, take a backup, restore it into a scratch database, and (Standard tier) roll back to a previous image tag.

**Duration.** 45 minutes in class, then 10 minutes of production readiness review with your squad. Anything left over is part of the capstone hardening homework. Lab 11 is due at the capstone code freeze.

**Pair roles.** The driver types in the terminal. The navigator reads the steps aloud, checks each command before Enter is pressed, and records evidence (command, output, time) in the workbook table. Swap roles at every numbered task.

**What "done" looks like.**

- `https://teamNN.<course-domain>` loads the chat UI with a valid certificate.
- `uv run python scripts/smoke_test.py https://teamNN.<course-domain>` prints `11 passed, 0 failed`.
- `deploy/.env` and `deploy/shipping.env` exist only on the server, with permissions `600`.
- A backup cron entry exists, the newest dump is valid, and `deploy/restore.md` contains a dated restore record with matching row counts.
- Standard tier: two image tags exist and you have rolled back once.

> **Warning:** Two rules for the whole lab. First, code changes happen on your laptop, go through Git, and are pulled on the server. The only files you create on the server are `deploy/.env` and `deploy/shipping.env`. Second, never run `docker compose down -v` on the server. It deletes the database volume.

## 2. Required software

| Where | Software | Check |
|---|---|---|
| Laptop | Git, uv, a browser, your AI coding agent | `git --version`, `uv --version` |
| Laptop | SSH client (built into Windows 10/11, macOS and Linux) | bash: `ssh -V`; PowerShell: `Get-Command ssh` |
| Laptop | Your SSH key pair, whose public key you sent before Session 10 | bash: `ls ~/.ssh/id_ed25519.pub`; PowerShell: `Test-Path $env:USERPROFILE\.ssh\id_ed25519.pub` |
| Server | Ubuntu LTS, Docker Engine, Compose v2 plugin, cron, openssl | Installed for you; checked in Task 1 |
| Both | Your server access card | Team number, host name, SSH user, the name of your production gateway key |

You need your team's production gateway key (`LLM_API_KEY`, a value like `sk-teamNN-xxxx`). It is delivered through the course secrets channel. Never paste it into chat, an AI prompt, a commit or a screenshot.

## 3. Initial project state

You start from your working branch with `session-11-starter` merged into it. Everything from Labs 1–10 works locally, and CI is green except for four new failing tests.

The starter adds two provided Dockerfiles, a `.dockerignore`, `.gitattributes`, the `deploy/` folder with `TODO(lab-11)` markers, the smoke test, a small admin CLI, and the failing readiness tests.

Verify in two commands:

```bash
cd backend && uv run pytest -q tests/test_health_ready.py; cd ..
ssh deploy@teamNN.<course-domain> 'docker compose version'
```

Expected result: four tests fail (`test_ready_ok`, `test_ready_db_down_returns_503`, `test_ready_gateway_down_returns_503`, `test_ready_hides_error_details`), and the server prints `Docker Compose version v2.x.x`. The PowerShell commands are the same, except that you use `cd backend; uv run pytest -q tests/test_health_ready.py; cd ..`.

## 4. Starter code structure

```text
knowledgehub-ai/
├── .dockerignore                    # P  keeps .env, .venv, node_modules and data/ out of builds
├── .gitattributes                   # P  *.sh text eol=lf (scripts must have Linux line endings)
├── backend/
│   ├── Dockerfile                   # P  uv build stage + slim non-root runtime stage
│   ├── app/api/health.py            # S  TODO(lab-11): GET /api/health/ready
│   ├── app/cli.py                   # P  set-password and create-user commands
│   └── tests/test_health_ready.py   # P  four failing tests that define the endpoint
├── frontend/Dockerfile              # P  npm build stage + Caddy runtime stage
├── deploy/
│   ├── docker-compose.prod.yml      # S  TODO(lab-11): health checks, depends_on, env, volumes
│   ├── Caddyfile                    # S  TODO(lab-11): the /api reverse proxy block
│   ├── .env.prod.example            # P  template for deploy/.env (no real values)
│   ├── backup.sh                    # A  stub; your AI agent writes it in Task 10
│   ├── restore_test.sh              # A  created by your AI agent in Task 10
│   ├── restore.md                   # S  you add a dated restore record in Task 10
│   └── RUNBOOK.md                   # P  deploy, release, rollback, first steps in an incident
├── mock-services/shipping-api/      # P  the Meridian Shipping mock (also runs in production)
└── scripts/smoke_test.py            # P  standard-library smoke test, run from your laptop
```

## 5. Task instructions

### Task 1 · Connect to the server and check it (3 minutes)

**Goal.** Prove you can reach your server and that it is ready.

Before you touch the server, spend the first three minutes on an architecture sketch: your server, its four containers (`db`, `backend`, `shipping-api`, `web`), the named volumes, the published ports, and every outbound call. Then connect.

```bash
ssh deploy@teamNN.<course-domain>
docker compose version
df -h / | tail -1
free -m | awk '/Mem:/ {print "RAM MB total/free:", $2, $7}'
getent hosts teamNN.<course-domain>
```

**Checkpoint.** Compose prints a v2 version, the disk has at least 10 GB free, and `getent` prints your server's address next to your host name.

### Task 2 · Complete the production Compose file (on your laptop, hand-written)

**Goal.** Make every service start in the right order and report its health.

Open `deploy/docker-compose.prod.yml`. The image, build and volume lines are given. Write the parts marked `TODO(lab-11)`:

```yaml
name: knowledgehub

x-logging: &default-logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "5"

services:
  db:
    image: pgvector/pgvector:pg17
    restart: unless-stopped
    environment:
      POSTGRES_DB: knowledgehub
      POSTGRES_USER: kh
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?POSTGRES_PASSWORD must be set in deploy/.env}
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ../data/seed:/seed:ro
    # TODO(lab-11): healthcheck with pg_isready for user kh and database knowledgehub.
    #   Use $${POSTGRES_USER} and $${POSTGRES_DB} so the container's shell expands them.
    #   interval 5s, timeout 3s, retries 12, start_period 10s
    networks: [appnet]
    logging: *default-logging

  backend:
    build:
      context: ..
      dockerfile: backend/Dockerfile
    image: knowledgehub-backend:${APP_VERSION:-dev}
    restart: unless-stopped
    # TODO(lab-11): read deploy/.env with env_file, and force APP_ENV to production
    volumes:
      - ../data:/srv/data:ro
      - uploads:/app/uploads
    # TODO(lab-11): start only when db is healthy (long depends_on form)
    # TODO(lab-11): healthcheck that calls the LIVENESS endpoint http://127.0.0.1:8000/api/health
    #   with python -c and urllib.request (no curl in the slim image)
    networks: [appnet]
    logging: *default-logging

  shipping-api:
    build: ../mock-services/shipping-api
    image: knowledgehub-shipping:${APP_VERSION:-dev}
    restart: unless-stopped
    env_file: shipping.env
    networks: [appnet]
    logging: *default-logging

  web:
    build:
      context: ..
      dockerfile: frontend/Dockerfile
      args:
        VITE_API_BASE_URL: https://${SITE_DOMAIN}   # Vite fixes the API base URL at build time
    image: knowledgehub-web:${APP_VERSION:-dev}
    restart: unless-stopped
    environment:
      SITE_DOMAIN: ${SITE_DOMAIN:?SITE_DOMAIN must be set in deploy/.env}
    ports:
      - "80:80"
      - "443:443"
      - "443:443/udp"
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy_data:/data
      - caddy_config:/config
    # TODO(lab-11): start only when backend is healthy
    networks: [appnet]
    logging: *default-logging

networks:
  appnet: {}

volumes:
  pgdata: {}
  uploads: {}
  caddy_data: {}
  caddy_config: {}
```

Rules you must keep: no `ports:` on `db`, `backend` or `shipping-api`; the backend does **not** depend on `shipping-api` (chat must keep working when tracking is down); the backend health check calls liveness, not readiness.

> **Note:** If your Session 9 code stores uploaded originals somewhere other than `/app/uploads`, change the mount path to match your code. The backend image creates `/app/uploads` owned by the non-root `app` user.

**Checkpoint.** On your laptop, `docker compose -f deploy/docker-compose.prod.yml config --quiet` fails only with the message `POSTGRES_PASSWORD must be set in deploy/.env`. That proves the syntax is valid and the guard works.

### Task 3 · Write the Caddy API block (on your laptop, hand-written)

**Goal.** Send every `/api/...` request to the backend without buffering the token stream.

Open `deploy/Caddyfile`. Replace the TODO with a `handle /api/*` block that reverse-proxies to `backend:8000` with `flush_interval -1`. Do not add `encode` to it.

```text
{
	# For repeated test deployments, uncomment to use the staging CA:
	# acme_ca https://acme-staging-v02.api.letsencrypt.org/directory
}

{$SITE_DOMAIN} {
	# TODO(lab-11): handle /api/* -> reverse_proxy backend:8000 with flush_interval -1

	handle {
		root * /srv
		encode zstd gzip
		try_files {path} /index.html
		file_server
	}

	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options "nosniff"
		Referrer-Policy "strict-origin-when-cross-origin"
		X-Frame-Options "DENY"
		-Server
	}

	log {
		output stdout
		format json
	}
}
```

**Checkpoint.** You can explain in one sentence why `encode` is only in the second `handle` block.

### Task 4 · Write the readiness endpoint (on your laptop, hand-written)

**Goal.** `GET /api/health/ready` returns 200 only when the database and the gateway both work, and 503 otherwise, without revealing error details.

Complete the TODOs in `backend/app/api/health.py`. The liveness route already exists.

```python
from __future__ import annotations

import logging
import os
from collections.abc import Callable

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from openai import OpenAI
from sqlalchemy import text

from app.config import settings
from app.db import engine

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])
Check = Callable[[], bool]


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def check_db() -> bool:
    # TODO(lab-11): open a connection from engine, execute text("SELECT 1"), return True.
    # On any exception: log a warning with the exception TYPE only, return False.
    ...


def check_gateway() -> bool:
    # TODO(lab-11): create an OpenAI client with base_url=settings.llm_base_url,
    # api_key=settings.llm_api_key.get_secret_value(), timeout=2.0, max_retries=0; call client.models.list().
    # This costs no tokens. On any exception: log the exception TYPE only, return False.
    ...


def get_readiness_checks() -> dict[str, Check]:
    return {"db": check_db, "gateway": check_gateway}


@router.get("/health/ready")
def ready(checks: dict[str, Check] = Depends(get_readiness_checks)) -> JSONResponse:
    # TODO(lab-11): run each check -> "ok" or "fail".
    # Body: {"status": "ready" | "not_ready", "version": APP_VERSION env or "dev", "checks": {...}}
    # Status code: 200 when every check is ok, otherwise 503.
    ...
```

> **Tip:** Log the exception type, not its message. Authentication errors from an API can echo part of the key, and connection errors can include the database URL.

> **Note:** If your `settings.llm_api_key` is a Pydantic `SecretStr`, pass `settings.llm_api_key.get_secret_value()`. If your `llm.py` already has a client factory, you may reuse it, as long as the readiness client has a short timeout and no retries.

Run the tests:

```bash
cd backend
uv run pytest -q tests/test_health_ready.py
uv run ruff check app/api/health.py
```

**Checkpoint.** `4 passed`. Then write your own test (Section 8) and commit: `git add -A && git commit -m "feat(deploy): production compose, caddy api route, readiness endpoint"`. Push your branch.

### Task 5 · Get the code onto the server

**Goal.** The server has an exact copy of your pushed branch.

```bash
ssh deploy@teamNN.<course-domain>
git clone https://github.com/<your-account>/knowledgehub-ai.git
cd knowledgehub-ai
git switch <your-branch>
echo "alias dcp='docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env'" >> ~/.bashrc
source ~/.bashrc
```

If your fork is private, create a read-only deploy key on the server (`ssh-keygen -t ed25519 -f ~/.ssh/kh_deploy -N ""`), add the `.pub` content to your GitHub repository as a deploy key with read access only, and clone with the SSH URL. Do not put a personal access token in the clone URL.

**Checkpoint.** `git log -1 --oneline` on the server shows the same commit as on your laptop.

### Task 6 · Create the server configuration files

**Goal.** Production configuration exists only on the server, is private, and contains no public test values.

```bash
umask 077
cp deploy/.env.prod.example deploy/.env
chmod 600 deploy/.env

PG=$(openssl rand -hex 24); RO=$(openssl rand -hex 24); JWT=$(openssl rand -hex 32); SH=$(openssl rand -hex 16)
sed -i \
  -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$PG|" \
  -e "s|^SHIPPING_API_KEY=.*|SHIPPING_API_KEY=$SH|" \
  -e "s|^DATABASE_URL=.*|DATABASE_URL=postgresql+psycopg://kh:$PG@db:5432/knowledgehub|" \
  -e "s|^READONLY_DATABASE_URL=.*|READONLY_DATABASE_URL=postgresql+psycopg://kh_readonly:$RO@db:5432/knowledgehub|" \
  -e "s|^JWT_SECRET=.*|JWT_SECRET=$JWT|" \
  deploy/.env
printf 'SHIPPING_API_KEY=%s\n' "$SH" > deploy/shipping.env
unset PG RO JWT SH

nano deploy/.env
```

In `nano`, set `SITE_DOMAIN=teamNN.<course-domain>`, `CORS_ORIGINS=https://teamNN.<course-domain>` and `LLM_API_KEY` (paste from the secrets channel). Save with Ctrl+O, exit with Ctrl+X. Do this with your screen not shared.

```bash
ls -l deploy/.env deploy/shipping.env
stat -c %a deploy/.env
grep -c '^APP_ENV=production' deploy/.env
git check-ignore -v deploy/.env deploy/shipping.env
dcp config --quiet && echo "compose config valid"
```

**Checkpoint.** Both files show `-rw-------`; `stat` prints `600`; `grep` prints `1`; Git reports both files as ignored; Compose prints `compose config valid`. Never run `dcp config` without `--quiet`: it prints every secret.

### Task 7 · Build, migrate and start

**Goal.** Tagged images, the schema at head, and all services running.

```bash
V=$(git rev-parse --short HEAD)
sed -i "s/^APP_VERSION=.*/APP_VERSION=$V/" deploy/.env
dcp build backend
dcp build shipping-api web
dcp run --rm backend alembic upgrade head
dcp up -d
dcp ps
echo "$(date -u +%FT%TZ) $V $(git log -1 --format=%s)" >> ~/releases.log
```

Building `backend` first and the others second keeps memory use lower on a small server.

**Checkpoint.** `dcp ps` shows `db` and `backend` as `(healthy)` and `shipping-api` and `web` as `Up`. The image column shows your tag.

### Task 8 · Load data and replace public test values

**Goal.** The production database has the seed data and the course corpus, and no password that is published in the repository still works.

```bash
for f in users kbs inventory; do
  dcp exec -T db psql -U kh -d knowledgehub -v ON_ERROR_STOP=1 -q -f "/seed/$f.sql"
done

RO=$(sed -nE 's|^READONLY_DATABASE_URL=.*kh_readonly:([^@]+)@.*|\1|p' deploy/.env)
dcp exec -T db psql -U kh -d knowledgehub -v ON_ERROR_STOP=1 -q \
  -c "ALTER ROLE kh_readonly WITH PASSWORD '$RO';"
unset RO

dcp exec backend python scripts/load_embeddings_cache.py /srv/data/cache/embeddings_768.parquet

for u in admin editor employee employee2 it.employee; do
  dcp exec backend python -m app.cli set-password "$u@meridian.example"
done
```

Choose a new password for each of the five test accounts and store them in your password manager. Run the seed loop only once: the seed files are not designed to run twice.

> **Note:** The embeddings cache matches the course default chunking configuration. If you changed chunk size or overlap in Session 6, re-ingest the corpus with live embeddings instead, after estimating the cost with the course formula (for example at a hypothetical $0.02 per million embedding tokens).

**Checkpoint.** The cache loader reports about 42 documents and 0 embedding API calls. Logging in with the old seed password for `admin@meridian.example` fails.

### Task 9 · Verify HTTPS and run the smoke test

**Goal.** Prove from outside, like a user, that the deployment works.

On the server:

```bash
curl -sI http://teamNN.<course-domain> | head -3
curl -s https://teamNN.<course-domain>/api/health/ready
```

On your laptop, bash:

```bash
export SMOKE_EMAIL=employee@meridian.example
uv run python scripts/smoke_test.py https://teamNN.<course-domain>
```

On your laptop, PowerShell:

```powershell
$env:SMOKE_EMAIL = "employee@meridian.example"
uv run python scripts/smoke_test.py https://teamNN.<course-domain>
```

The script asks for the password without showing it. Then open the site in a browser, log in as `editor@meridian.example`, and ask "How many HX-200 respirators are on hand in Rotterdam?" to check that the read-only tool works with the new `kh_readonly` password.

**Checkpoint.** `308 Permanent Redirect`; readiness JSON with `"db":"ok"` and `"gateway":"ok"` and your version; smoke test `11 passed, 0 failed`; the stock question returns a number with a `tool_call` shown in the UI.

### Task 10 · Backup and restore test (AI-assisted scripts)

**Goal.** A nightly backup that you have proved can be restored.

1. On your laptop, use Prompt 1 from Section 6 to have your AI coding agent write `deploy/backup.sh` and `deploy/restore_test.sh`. Review the diff with the checklist in Section 6 before you accept it.
2. Make sure both scripts are executable in Git (needed on Windows): `git update-index --chmod=+x deploy/backup.sh deploy/restore_test.sh`. Commit, push, and `git pull` on the server.
3. On the server:

```bash
mkdir -p ~/backups
deploy/backup.sh
ls -l ~/backups
(crontab -l 2>/dev/null; echo "15 2 * * * $HOME/knowledgehub-ai/deploy/backup.sh >> $HOME/backups/backup.log 2>&1") | crontab -
crontab -l
deploy/restore_test.sh
```

4. Copy the restore test output into `deploy/restore.md` under a heading with the date (UTC), the dump file name and the scratch database name `kh_restore_test`. Commit it from your laptop (paste the text; do not copy any `.env` content).

**Checkpoint.** The dump is `-rw-------`; `crontab -l` shows the line; the restore test prints `OK` for every table, `vector query on restored chunks: OK` and `restore test PASSED`.

### Task 11 · Second release and rollback (Standard tier)

**Goal.** Prove that you can go back to the previous version in under a minute.

1. On your laptop, make a small visible change (for example the footer text in the chat layout), commit and push.
2. On the server, release it with the same commands as Task 7 (`git pull`, new `V`, build, migrate, `up -d`, append to `~/releases.log`).
3. Roll back:

```bash
tail -3 ~/releases.log
docker image ls knowledgehub-backend --format '{{.Tag}}  {{.CreatedSince}}'
sed -i "s/^APP_VERSION=.*/APP_VERSION=<previous-tag>/" deploy/.env
dcp up -d --no-build backend shipping-api web
curl -s https://teamNN.<course-domain>/api/health/ready
```

4. Roll forward again to the new tag the same way, and write both commands into `deploy/RUNBOOK.md` under "Rollback".

**Checkpoint.** The `version` field in the readiness response changes to the previous tag and back, each switch in under a minute.

## 6. AI-assisted development instructions

Only Task 10 uses the AI coding agent to write code. Tasks 2, 3 and 4 are hand-written: you may ask the agent to explain Compose or Caddy concepts or to review your finished file, but not to write it.

**Prompt.** Use Prompt 1, "Backup and restore test scripts", from Document 3, Session 11, Section F. Paste it unchanged. It asks the agent to explain its plan and list files first; approve the plan only when it lists `deploy/backup.sh`, `deploy/restore_test.sh`, `deploy/restore.md` and `.gitattributes`. Standard tier pairs also use Prompt 2 (strict smoke test) after Task 9.

**Review checklist before you accept the diff.** Tick every item, and record any item you had to send back in your engineering log.

- [ ] `set -euo pipefail` at the top of both scripts.
- [ ] Every `docker compose ... exec` uses `-T` (otherwise cron fails with "the input device is not a TTY").
- [ ] The scripts never read, source, print or copy `deploy/.env`, and no password is on a command line.
- [ ] The dump goes to a `.partial` file, is checked for the `PGDMP` header, and only then renamed.
- [ ] `umask 077` or `chmod 600` makes backup files private.
- [ ] Retention deletes only `knowledgehub-*.dump` files in `BACKUP_DIR`.
- [ ] The restore test drops only `kh_restore_test`, never `knowledgehub`.
- [ ] `.gitattributes` contains `*.sh text eol=lf`.
- [ ] You ran the stopped-database case: `dcp stop db; deploy/backup.sh; echo $?` prints a non-zero exit code and leaves no new file; then `dcp start db`.

## 7. Manual verification steps

| # | Do this | Expected result |
|---|---|---|
| 1 | Open `http://teamNN.<course-domain>` in a browser | Redirects to `https://`, padlock shown, chat UI loads |
| 2 | Open `https://teamNN.<course-domain>/admin` directly | The app loads (SPA deep link), then asks you to log in |
| 3 | Log in as employee, ask "How many days of annual leave do full-time employees get?" in General | Answer streams token by token, citation to the leave policy |
| 4 | Ask the same employee session about VPN setup | Abstention text; no `it/` citation |
| 5 | Log in as editor, ask a stock question | `tool_call` event visible; a number from the inventory |
| 6 | On the server: `dcp stop shipping-api`, ask a tracking question, then `dcp start shipping-api` | A clear failure message within 15 seconds; chat itself keeps working |
| 7 | On the server: `dcp stop db`, then `curl -s -o /dev/null -w "%{http_code}\n" https://teamNN.<course-domain>/api/health/ready`, then `dcp start db` | `503` while stopped; `200` again after about 10 seconds |
| 8 | On the server: `dcp logs backend --tail 5` | JSON lines with request id, user id and latency; no key values |
| 9 | On the server: `dcp logs backend | grep -c 'sk-'` | `0` |

## 8. Automated test requirements

These tests must pass, locally and in CI:

| Test | What it proves |
|---|---|
| `tests/test_health_ready.py::test_ready_ok` | 200 and both checks `ok` when both dependencies work |
| `tests/test_health_ready.py::test_ready_db_down_returns_503` | 503 with `db: fail` |
| `tests/test_health_ready.py::test_ready_gateway_down_returns_503` | 503 with `gateway: fail` |
| `tests/test_health_ready.py::test_ready_hides_error_details` | The response never contains exception text |
| The whole existing suite | `uv run pytest` green, including `-m eval` in CI |

Run them:

```bash
cd backend
uv run pytest -q tests/test_health_ready.py
uv run pytest -q
```

**Your own test.** Add this test to `tests/test_health_ready.py` and complete it. It must fail if the endpoint ignores `APP_VERSION`.

```python
import pytest
from fastapi.testclient import TestClient

from app.api.health import get_readiness_checks
from app.main import app


def test_ready_reports_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_VERSION", "abc1234")
    app.dependency_overrides[get_readiness_checks] = lambda: {
        "db": lambda: True,
        "gateway": lambda: True,
    }
    try:
        response = TestClient(app).get("/api/health/ready")
        # TODO(lab-11): assert the status code and that the body's "version" is "abc1234"
    finally:
        app.dependency_overrides.clear()
```

Check that your test fails when you temporarily hard-code `"version": "dev"` in the endpoint, then restore the code.

## 9. Expected outputs

Readiness, healthy:

```json
{"status": "ready", "version": "4f2c9a1", "checks": {"db": "ok", "gateway": "ok"}}
```

Readiness, database stopped (HTTP 503):

```json
{"status": "not_ready", "version": "4f2c9a1", "checks": {"db": "fail", "gateway": "ok"}}
```

`dcp ps`:

```text
NAME                          IMAGE                           STATUS
knowledgehub-backend-1        knowledgehub-backend:4f2c9a1    Up 2 minutes (healthy)
knowledgehub-db-1             pgvector/pgvector:pg17          Up 2 minutes (healthy)
knowledgehub-shipping-api-1   knowledgehub-shipping:4f2c9a1   Up 2 minutes
knowledgehub-web-1            knowledgehub-web:4f2c9a1        Up 1 minute
```

Smoke test:

```text
KnowledgeHub smoke test -> https://team07.<course-domain>
[PASS] http redirects to https (41 ms) 308 -> https://team07.<course-domain>/
[PASS] ui served over https (63 ms) index.html with #root
[PASS] spa deep link /admin (24 ms) index.html with #root
[PASS] security headers (22 ms) hsts, nosniff
[PASS] liveness /api/health (19 ms) ok
[PASS] readiness /api/health/ready (388 ms) db ok, gateway ok, version 4f2c9a1
[PASS] auth required (16 ms) GET /api/kbs -> 401
[PASS] login (231 ms) token received
[PASS] knowledge bases (27 ms) General, Operations, Products; IT-Restricted hidden
[PASS] hybrid search (296 ms) 5 results, top HX-200_respirator_manual.pdf
[PASS] streaming through proxy (2911 ms) first token 702 ms, done 2911 ms, 44 token events
11 passed, 0 failed
```

Restore record in `deploy/restore.md`:

```text
## Restore test 2026-10-26T09:33Z
Dump: knowledgehub-20261026T093105Z.dump   Scratch database: kh_restore_test
users                  live=5        restored=5        OK
knowledge_bases        live=4        restored=4        OK
documents              live=42       restored=42       OK
chunks                 live=1148     restored=1148     OK
conversations          live=3        restored=3        OK
messages               live=8        restored=8        OK
inventory.orders       live=500      restored=500      OK
vector query on restored chunks: OK
restore test PASSED
```

Your counts will differ; what matters is that `live` and `restored` match.

## 10. Common errors

| Error message | Meaning |
|---|---|
| `ValidationError: ... Field required` at backend start-up | A required setting is missing: `deploy/.env` absent, wrong folder, or Compose run without `--env-file` |
| `The "SITE_DOMAIN" variable is not set` or `SITE_DOMAIN must be set` | You ran Compose without the `dcp` alias or from the wrong folder |
| `connection to server at "localhost" ... refused` | `DATABASE_URL` still points at `localhost`; inside Compose the host is `db` |
| `password authentication failed for user "kh"` | Line endings (`\r`) in `deploy/.env`, or `POSTGRES_PASSWORD` changed after the volume was created |
| `password authentication failed for user "kh_readonly"` | Task 8 `ALTER ROLE` was skipped or used a different value |
| `dependency failed to start: container knowledgehub-backend-1 is unhealthy` | The backend health check fails; read `dcp logs backend` |
| `the input device is not a TTY` | A script uses `docker compose exec` without `-T` |
| `/usr/bin/env: 'bash\r': No such file or directory` | The script has Windows line endings |
| `PermissionError: [Errno 13] ... /app/uploads` | The uploads volume or mount path does not match the image's owned directory |
| `exited with code 137` during a build | The server ran out of memory |
| Browser `NET::ERR_CERT_AUTHORITY_INVALID` | Caddy is using the staging CA, or no certificate was issued yet |

## 11. Troubleshooting

**1. HTTPS does not work.**
1. On the laptop: `curl -sI http://teamNN.<course-domain>`. No answer means port 80 is not reachable or DNS is wrong.
2. On the server: `getent hosts teamNN.<course-domain>` must print your server's address.
3. `dcp logs web 2>&1 | grep -i -E 'acme|challenge|error' | tail -5` shows why issuance failed.
4. Check `SITE_DOMAIN` in `deploy/.env` with `grep -c '^SITE_DOMAIN=teamNN' deploy/.env` (use your number). Fix it and run `dcp up -d --force-recreate web`.
5. Never delete the `caddy_data` volume to "reset" Caddy. If the instructor says the CA is rate-limiting, uncomment the staging `acme_ca` line for today.

**2. The backend keeps restarting.**
1. `dcp ps` shows `Restarting`. Read `dcp logs backend --tail 40`.
2. A `ValidationError` names the missing setting. Add it to `deploy/.env`.
3. A database error: check `dcp ps` for `db (healthy)`, then the host in `DATABASE_URL` (`grep -o '@[a-z]*:5432' deploy/.env` must print `@db:5432`).
4. If you edited `deploy/.env` on Windows and copied it up, remove carriage returns: `sed -i 's/\r$//' deploy/.env`.
5. Apply changes with `dcp up -d --force-recreate backend`, not `restart`.

**3. Chat answers arrive all at once.**
1. Run the smoke test and look for the buffering warning on the streaming check.
2. `grep -n -E 'encode|flush_interval' deploy/Caddyfile`. `encode` must only be inside the static `handle` block, and the `/api/*` block must contain `flush_interval -1`.
3. Fix on your laptop, commit, pull on the server, and run `dcp up -d --force-recreate web`.
4. In the browser developer tools, the `chat/stream` response should show `text/event-stream` and grow over time.

**4. The backup or restore test fails.**
1. Run `deploy/backup.sh` by hand and read the error.
2. `file deploy/backup.sh` must not mention `CRLF`; `ls -l deploy/backup.sh` must show `x` permissions.
3. `grep -n 'exec' deploy/backup.sh deploy/restore_test.sh` must show `exec -T` everywhere.
4. If the restore shows `DIFF` only on `messages` or `conversations`, someone chatted after the dump. Run `deploy/backup.sh` again, then the restore test immediately.
5. If `pg_restore` fails on a fresh dump, keep the file and ask the TA: a backup that cannot be restored is the most important finding of the day.


## 13. Submission requirements

- Push your work to your fork on branch `lab-11-<pair>` and create the tag `lab-11-submit` on the commit to grade. Lab 11 is due at the capstone code freeze (23:59 on the evening before Session 12).
- Files: `deploy/docker-compose.prod.yml`, `deploy/Caddyfile`, `backend/app/api/health.py`, `backend/tests/test_health_ready.py` (with your own test), `deploy/backup.sh`, `deploy/restore_test.sh`, `deploy/restore.md` with the dated restore record, `deploy/RUNBOOK.md` with your rollback commands.
- Screenshots: the smoke test output and the restore test output. Check that no secret is visible before you save them.
- The production readiness checklist signed by the reviewing pair (photo or scan in `docs/readiness-review.md`).
- Each student's engineering log entry for Session 11 in their own fork: what you built, one decision and why, one AI output you rejected or corrected (the backup review is a good source), one bug and its cause, one open question.
- Never commit `deploy/.env` or `deploy/shipping.env`. `git status` must not list them.

## 14. Grading rubric

The generic weekly lab rubric from Document 7, Section 7.1, applied with the Lab 11 evidence. Total 20 points. Criterion 4 is scored for each student separately.

| Criterion | Exemplary (5) | Proficient (4) | Developing (2–3) | Insufficient (0–1) |
|---|---|---|---|---|
| 1. Functionality | HTTPS at `teamNN` with 308 redirect; smoke test passes; backup cron set; restore test passes; second tag built and rollback rehearsed | HTTPS, smoke test, backup cron and one restore all done; one minor gap (for example no log rotation) | Deployed, but smoke test partly fails, no restore yet, or manual steps needed; or local Compose without a valid reason | Not deployed, or checks disabled |
| 2. Hand-written code (Compose file, environment configuration, deployment steps, readiness endpoint) | Health checks and `depends_on` conditions correct; nothing but `web` published; server files mode 600 with generated values; Caddy `/api` block streams; readiness returns only `ok` or `fail` | Correct with one small gap (for example `LOG_LEVEL=DEBUG`) | Works, but a condition, health check or production value is missing, or a public test value remains | Missing, or generated by an AI tool where hand-writing was required |
| 3. Verification evidence | Smoke test output, dated restore record with row counts, signed readiness checklist, readiness tests plus an own failure-case test, each interpreted in a sentence | Smoke output, restore record and checklist present and correct | Evidence partial, or pasted without interpretation | No evidence that the deployment was verified |
| 4. Understanding and AI practice (individual) | Explains any line of the Compose file, Caddyfile and backup script on request; plan-before-code visible for the backup prompt; log names a specific rejected AI output | Explains own parts with small prompts; log entry complete | Partial explanation; log entry vague | Cannot explain the submitted files, or no log entry |

## 15. Special activity rules

**Production readiness review (10 minutes, squads).**

- **Pairing.** The two pairs in each squad review each other: pair A reviews pair B for 5 minutes, then the roles swap.
- **What reviewers may do.** Use the browser and `curl` against the other pair's URL, read their repository, and ask the owners to run commands on their server while the reviewers watch. Reviewers never type on another pair's server and never ask to see `deploy/.env` content.
- **What owners may show.** Command output that contains no secrets: `ls -l`, `stat -c %a`, `grep -c`, `dcp ps`, `crontab -l`, `alembic current`, script output. If a command would print a secret, the owner says so and chooses a counting or permission command instead.
- **Recording.** For each of the 12 items, write `pass`, `fail` or `not checked`, plus the evidence in a few words. Rank failed items by severity (high, medium, low) and suggest one concrete fix for each.
- **Sign-off.** Both reviewers and both owners write their names on the sheet. The owners keep it and commit a copy to `docs/readiness-review.md`.
- **Scoring.** The review you give is scored with the peer review rubric in Document 7, Section 8.3 (accuracy, evidence, actionability, prioritisation and tone). The review you receive is feedback, not a grade. Failed items become part of your capstone hardening homework.
