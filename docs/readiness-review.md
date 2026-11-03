# Production readiness review

The 12-item checklist from `deploy/RUNBOOK.md` section 6 (Session 11), checked against the reference capstone.

- Deployment checked: local production stack on the course laptop (`docker compose -p kh-prod-test`,
  `SITE_DOMAIN=localhost`, Caddy internal certificate authority, offline model `app.dev_fake`).
- Version: `f8bc553` (readiness `version`).   Date: 2026-11-03.
- Reviewed by: Salman Moussa (reference run). A pair's own review is signed by the squad that checked it.

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | HTTPS with a valid certificate; HTTP redirects with 308 | pass (local CA) | `http://localhost` -> `308` to `https://localhost/`; TLS verified with Caddy's root certificate |
| 2 | Liveness and readiness 200; `db: ok`, `gateway: ok`, version | pass | `{"status":"ready","version":"f8bc553","checks":{"db":"ok","gateway":"ok"}}` |
| 3 | All four containers up, `restart: unless-stopped`; `db` and `backend` healthy | pass | `dcp ps`: db and backend `(healthy)`, shipping-api and web `Up` |
| 4 | Only 22, 80, 443 reachable; Postgres not published | pass (local) | only `web` publishes ports (bound to 127.0.0.1 locally); no `5432` mapping |
| 5 | `deploy/.env` and `deploy/shipping.env` mode 600, ignored, not in an image | partly | `git check-ignore` lists both; `.dockerignore` excludes them; mode 600 cannot be checked on NTFS |
| 6 | Production values; seeded passwords replaced | partly | `APP_ENV=production`, generated `JWT_SECRET` and database passwords; seed passwords kept on this local stack only |
| 7 | Migrations at head | pass | `alembic upgrade head` -> `0005_conversations` |
| 8 | Data loaded; `kh_readonly` password set | pass | 43 documents, 305 chunks loaded; editor stock question returns 140 on hand via `kh_readonly` |
| 9 | Smoke test passes, including streaming | pass | `11 passed, 0 failed` (streaming check warns: one-sentence offline answers arrive in one event) |
| 10 | Backup and restore test | pass (no cron) | `backup ok ... 268K`; `restore test PASSED` with matching row counts; cron not available on Windows |
| 11 | Rollback ready: two image tags | pass | images `b6af320` and `f8bc553`; release by `APP_VERSION` and `up -d --no-build` |
| 12 | Logs in JSON, rotated, free of secrets | pass | JSON lines with request id and latency; json-file rotation in the compose file; no `sk-` key in the logs |

Open before a real go-live: a real domain and certificate, cron on the server, mode 600 on the server, new
passwords for every account, and the course gateway instead of the offline model.
