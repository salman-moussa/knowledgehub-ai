# KnowledgeHub production runbook

One server, Docker Compose, four containers: `db` (PostgreSQL with pgvector), `backend` (FastAPI),
`shipping-api` (the Meridian Shipping mock) and `web` (Caddy: HTTPS, the built UI, and `/api/*` to the backend).
Only `web` publishes ports (80, 443). Data lives in the named volumes `pgdata`, `uploads`, `caddy_data` and
`caddy_config`.

Rules:

- Code changes are made on a laptop, committed, pushed, and pulled on the server. The only files created on the
  server are `deploy/.env` and `deploy/shipping.env` (mode 600, ignored by Git).
- Run every command from the repository root on the server, through the alias below.
- Never run `docker compose down -v` on the server: it deletes the database volume.
- Never run `dcp config` without `--quiet`: it prints every secret.

```bash
echo "alias dcp='docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env'" >> ~/.bashrc
source ~/.bashrc
```

## 1. First deployment

### 1.1 Server configuration (once)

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

nano deploy/.env      # SITE_DOMAIN, CORS_ORIGINS=https://<SITE_DOMAIN>, LLM_API_KEY (screen not shared)
ls -l deploy/.env deploy/shipping.env
grep -c '^APP_ENV=production' deploy/.env
git check-ignore -v deploy/.env deploy/shipping.env
dcp config --quiet && echo "compose config valid"
```

### 1.2 Build, migrate, start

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

### 1.3 Data and passwords (once per database)

The read-only role `kh_readonly` is not created by a migration in this repository, so create it first; the
inventory seed grants it SELECT on schema `inventory`, and `ALTER ROLE` gives it the generated password.

```bash
dcp exec -T db psql -U kh -d knowledgehub -v ON_ERROR_STOP=1 -q -c "CREATE ROLE kh_readonly LOGIN;"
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

The seed passwords in `data/seed/README.md` are public; after this step none of them works. Keep the new
passwords in a password manager. `python -m app.cli create-user EMAIL --role employee --department Sales` adds
an account; both commands also accept `--password-stdin`.

### 1.4 Verify

On the server:

```bash
curl -sI http://<SITE_DOMAIN> | head -3            # 308 Permanent Redirect to https://
curl -s https://<SITE_DOMAIN>/api/health/ready     # {"status":"ready",...,"checks":{"db":"ok","gateway":"ok"}}
```

On a laptop (never on the server: the test must pass through DNS, TLS and Caddy):

```bash
export SMOKE_EMAIL=employee@meridian.example
uv run python scripts/smoke_test.py https://<SITE_DOMAIN>
```

Expected last line: `11 passed, 0 failed`.

## 2. Release a new version

```bash
git pull
V=$(git rev-parse --short HEAD)
deploy/backup.sh
sed -i "s/^APP_VERSION=.*/APP_VERSION=$V/" deploy/.env
dcp build backend
dcp build shipping-api web
dcp run --rm backend alembic upgrade head
dcp up -d
dcp ps
echo "$(date -u +%FT%TZ) $V $(git log -1 --format=%s)" >> ~/releases.log
```

Migrations must be additive (add tables and columns; remove them only in a later release, when no running or
rollback version reads them). Keep the previous images: do not prune them, they are the rollback.

## 3. Rollback

Rollback starts the previous image tag. It restores code, not schema or data.

```bash
tail -3 ~/releases.log                                                   # which tag was good before?
docker image ls knowledgehub-backend --format '{{.Tag}}  {{.CreatedSince}}'
sed -i "s/^APP_VERSION=.*/APP_VERSION=<previous-tag>/" deploy/.env      # roll back
dcp up -d --no-build backend shipping-api web
curl -s https://<SITE_DOMAIN>/api/health/ready                           # "version":"<previous-tag>"
```

Roll forward again the same way with the newer tag:

```bash
sed -i "s/^APP_VERSION=.*/APP_VERSION=<new-tag>/" deploy/.env
dcp up -d --no-build backend shipping-api web
curl -s https://<SITE_DOMAIN>/api/health/ready                           # "version":"<new-tag>"
```

Each switch takes well under a minute because the images already exist (`--no-build`). If the bad release ran a
destructive migration, rollback is not enough: restore the last backup (section 4), which loses the writes made
since that dump. That is why migrations stay additive.

## 4. Backups

- `deploy/backup.sh` writes `~/backups/knowledgehub-<UTC time>.dump` (mode 600) and keeps 7 days.
- Cron, every night at 02:15 UTC:
  `15 2 * * * $HOME/knowledgehub-ai/deploy/backup.sh >> $HOME/backups/backup.log 2>&1`
- `deploy/restore_test.sh` proves the newest dump restores; record each run in `deploy/restore.md`.
- Roles are cluster-level and are not in the dump: on a new server, create `kh_readonly` again (section 1.3).

## 5. First steps in an incident

1. `dcp ps`: which container is not `Up` or not `(healthy)`?
2. `curl -s https://<SITE_DOMAIN>/api/health/ready`: which check is `fail`? `db` -> `dcp logs db --tail 40`;
   `gateway` -> the course gateway or `LLM_API_KEY`; chat fails but login and history keep working.
3. `dcp logs backend --tail 40`: a settings `ValidationError` names the missing variable in `deploy/.env`.
4. Changed `deploy/.env`? Apply it with `dcp up -d --force-recreate backend` (not `restart`).
5. A bad release: roll back first (section 3), investigate afterwards.
6. Data lost or damaged: stop and take a fresh `deploy/backup.sh` of what is left before restoring anything.

Printed card for the desk (Lab 12, task P6). State the cause in one sentence (component, mechanism, evidence)
before you change anything.

```text
1. dcp ps                                                -> which container is down or unhealthy?
2. curl -s https://<SITE_DOMAIN>/api/health/ready        -> db / gateway / version
3. dcp logs backend --since 10m | tail -50               -> errors, status codes, tool names
4. uv run python scripts/smoke_test.py https://<SITE_DOMAIN>   (from the laptop)
5. Reproduce the user's symptom in the UI with the same role
```

What the green signals do not cover:

- Readiness checks the main database role and the gateway's model list only. Tools use `kh_readonly` and the
  shipping API, answers use the chat model alias, and the smoke test calls no tool. A failing tool shows in the
  backend log as `"msg": "tool_call"` with `"ok": false` and an error code. The backend never logs exception
  messages, so read the log of the service behind it too (`dcp logs db`, `dcp logs shipping-api`).
- A document that fails ingestion keeps the API healthy: look at its status and error in the admin page. Upload
  the corrected file with the same name: it becomes the next version, and the old one stays in use until the new
  one is `indexed`.
- After `dcp up -d --force-recreate backend`, wait until `dcp ps` shows `(healthy)` before you verify: Caddy
  answers `502` while the backend starts.

## 6. Production readiness checklist (12 items)

| # | Item | Evidence |
|---|---|---|
| 1 | HTTPS with a valid certificate; HTTP redirects with 308 | Browser padlock; `curl -sI http://<SITE_DOMAIN>` shows `308` |
| 2 | Liveness and readiness return 200; readiness shows `db: ok`, `gateway: ok` and the version | `curl -s https://<SITE_DOMAIN>/api/health/ready` |
| 3 | All four containers up with `restart: unless-stopped`; `db` and `backend` healthy | `dcp ps` |
| 4 | Only ports 22, 80, 443 reachable; Postgres not published | `dcp ps` shows no `5432` mapping; `sudo ss -tlnp` |
| 5 | `deploy/.env` and `deploy/shipping.env` mode 600, ignored by Git, not in any image | `stat -c %a deploy/.env`; `git check-ignore -v deploy/.env`; `docker run --rm --entrypoint ls knowledgehub-backend:<tag> -la /app` |
| 6 | Production values: `APP_ENV=production`, exact HTTPS `CORS_ORIGINS`, generated `JWT_SECRET`, seeded passwords replaced | `grep -c '^APP_ENV=production' deploy/.env`; a failed login with the seed password |
| 7 | Migrations at head | `dcp exec backend alembic current` matches `alembic heads` |
| 8 | Data loaded; `kh_readonly` password changed | Search returns results in each KB; a stock question works in the UI |
| 9 | Smoke test passes, including streaming through the proxy | `uv run python scripts/smoke_test.py https://<SITE_DOMAIN>` |
| 10 | Backup cron installed; latest dump valid; restore test passed | `crontab -l`; `ls -lh ~/backups`; `deploy/restore_test.sh` output |
| 11 | Rollback ready: at least two image tags; rollback command written in this runbook | `docker image ls knowledgehub-backend`; `tail -3 ~/releases.log` |
| 12 | Logs in JSON, rotated, and free of secrets | `dcp logs backend --tail 5`; `dcp logs backend \| grep -c 'sk-'` returns 0 |
