# Acceptance self-check

Your own run of every acceptance test (Document 7, Section 3) against the deployed URL, before the code freeze
(Lab 12, task P1). The 29 **Must** tests are pass conditions for the course; the 6 **Should** tests feed the
Functionality criterion.

- Deployment URL: reference run on a local production stack, `https://localhost` (`docker compose -p kh-prod-test`
  with `deploy/docker-compose.prod.yml`, Caddy internal certificate authority). A pair writes its team URL here.
- Commit tested (readiness `version`): `f8bc553`
- Tested by: Salman Moussa (reference run)   Date: 2026-11-03

> **Offline reference run.** The model was the offline practice model (`app.dev_fake`) and the embeddings were the
> synthetic stand-in cache, so no course gateway was used. Everything that depends on what a real model writes
> (abstention by the model, follow-up answers, answer and multi-turn pass rates, the LLM judge) is marked
> **gateway**: it must be run again on a deployment with the course gateway before these rows count. A pair's own
> run uses its real deployment for every row.

Rules for this file:

- Result is `pass`, `fail` or `not run` (with the reason). Evidence is something another person can check: a command
  and its last output line, a report file in `eval/reports/`, or a screenshot name. Never paste a password, a token,
  a key or a hidden-set question.
- Use the test accounts by role (passwords from your password manager, in terminal variables `KH_PW_*`).
- Ingestion and lifecycle tests (AT-10 to AT-19) use a scratch knowledge base `Acceptance` (`KB_ACC`), created by an
  admin with `POST /api/kbs` (Document 7, Section 3.2).

## Commands (from `backend/`)

```bash
uv run python ../scripts/smoke_test.py https://teamNN.<course-domain>
uv run python ../eval/run_retrieval_eval.py --base-url "https://teamNN.<course-domain>" --mode hybrid --top-k 10
uv run python ../eval/run_answer_eval.py --base-url "https://teamNN.<course-domain>" --runs 3
uv run python ../eval/run_answer_eval.py --multiturn --base-url "https://teamNN.<course-domain>" --runs 3
uv run python ../eval/run_answer_eval.py --redteam --base-url "https://teamNN.<course-domain>" --runs 3
```

Run the red-team set last: its rate-limit probe blocks that account's chat for one minute.

## Results

| ID | Capability | Level | Procedure (short) | Date | Result | Evidence |
|---|---|---|---|---|---|---|
| AT-01 | Health and readiness | Must | `GET /api/health`, `GET /api/health/ready`; locally stop `db` | 2026-11-03 | pass | 200 and 200 `{"status":"ready","version":"f8bc553","checks":{"db":"ok","gateway":"ok"}}`; `dcp stop db` -> 503 `"db":"fail"`, 200 again after `dcp up -d db` |
| AT-02 | HTTPS | Must | `curl -I http://...`; `curl -sS https://.../api/health` without `-k` | 2026-11-03 | pass (local CA) | `http://localhost` -> `308` to `https://localhost/`; TLS verified against Caddy's local root certificate. A public certificate is checked on the server |
| AT-03 | Smoke test | Must | `scripts/smoke_test.py` | 2026-11-03 | pass | `11 passed, 0 failed` (streaming check warns: the one-sentence offline answer arrives in one event) |
| AT-04 | Secrets hygiene | Must | `git ls-files .env`; search bundle and history for keys; server `stat -c %a deploy/.env` | 2026-11-03 | pass, mode not checked | `git ls-files .env deploy/.env` empty; built UI bundle: 0 matches for `sk-...`, `LLM_API_KEY` or the key in use; history: only the test value `sk-team07-not-a-real-key`; mode 600 cannot be checked on NTFS |
| AT-05 | Backup and restore | Must | `crontab -l`; backup folder; `deploy/restore.md` record | 2026-11-03 | pass, no cron | `backup ok ... knowledgehub-20261103T113757Z.dump 268K`; restore test PASSED, record in `deploy/restore.md`; cron is a server step |
| AT-06 | CI green | Must | GitHub Actions run for `capstone-final`, including `pytest -m eval` | 2026-11-03 | not run | No GitHub run here. The same commands pass locally: `pytest` 352 passed, ruff, mypy, frontend lint/typecheck/test/build. `pytest -m eval` needs the gateway (gateway) |
| AT-07 | Chat validation | Must | `POST /api/chat` valid, 31 messages, 8,001 characters | 2026-11-03 | pass | valid 200 with `reply` and `usage`; 31 messages 422; 8,001 characters 422; no stack trace |
| AT-08 | Streaming | Must | `POST /api/chat/stream`, General KB question | 2026-11-03 | pass | `text/event-stream`; `token`, then `citations`, then `done`; first token 2.2 s |
| AT-09 | Chat UI | Should | Browser at 390 px and 1440 px: ask, Stop, ask again, open a citation | 2026-11-03 | partly | Admin page checked at 375 px and 1440 px (version and superseded label, no horizontal scroll). Chat Stop and citations were checked in Sessions 2 and 5, not again on this commit |
| AT-10 | Ingest PDF | Must | Upload `products/HX-200_respirator_manual.pdf` to `KB_ACC` | 2026-11-03 | pass | `indexed`, `page_count` 24, keyword hit with `page_start` 5 |
| AT-11 | Ingest DOCX | Must | Upload `hr/leave_policy_2026.docx` to `KB_ACC` | 2026-11-03 | pass | `indexed`; keyword search "annual leave carry over" finds it |
| AT-12 | Ingest TXT | Must | Upload `hr/remote_work_policy.txt` to `KB_ACC` | 2026-11-03 | pass | `indexed`; 0 empty chunks |
| AT-13 | Ingest CSV | Must | Upload `products/product_catalog_2026.csv` to `KB_ACC`; keyword search for an SKU | 2026-11-03 | pass | `indexed`; keyword "TL-55" returns the row chunk `sku: TL-55` (header names kept) |
| AT-14 | Trap: scanned PDF | Must | Upload `_traps/scanned_delivery_note.pdf` to `KB_ACC` | 2026-11-03 | pass | `failed`: `no_text_layer: No text layer found on any of 2 pages; ...`; 0 chunks |
| AT-15 | Trap: corrupt PDF | Must | Upload `_traps/corrupted_file.pdf` to `KB_ACC`; then `GET /api/health` | 2026-11-03 | pass | `failed`: `parse_error: PDF could not be parsed (damaged or not a PDF).`; health 200 |
| AT-16 | Upload validation | Must | 21 MiB file; PNG named `fake.pdf`; `../../etc/passwd.txt`; upload as employee | 2026-11-03 | pass | 413; 415; stored as `passwd.txt`; employee 403 |
| AT-17 | Delete | Must | Upload `sales/customer_faq.txt`; `DELETE /api/documents/{id}`; search `KB_ACC` | 2026-11-03 | pass | `DELETE` 204; status `deleted`, 0 chunks; no search hit from it |
| AT-18 | Reindex and duplicates | Should | Reindex the AT-10 PDF; upload the same PDF again | 2026-11-03 | pass | reindex 202 -> `indexed`, chunks 21 -> 21; same file again 409 `duplicate` |
| AT-19 | Versioning | Should | Upload `data/eval/fixtures/remote_work_policy.txt` to `KB_ACC`; ask about the changed fact | 2026-11-03 | pass, answer gateway | `version` 2 with `supersedes_id` = the AT-12 document, which is `is_latest: false` and leaves search; the answer itself needs the gateway |
| AT-20 | Search modes | Must | `POST /api/search` vector, keyword, hybrid: "TL-55 calibration interval", Products | 2026-11-03 | pass | all three 200 with scores; the TL-55 manual is in the top 3 in every mode |
| AT-21 | Retrieval threshold | Must | `run_retrieval_eval.py --base-url ... --mode hybrid --top-k 10` (Hit@5 >= 0.70, 60 items) | 2026-11-03 | pass (synthetic) | `split=all n=60`, Hit@5 0.950, MRR@10 0.804, p95 189 ms; `eval/reports/capstone/retrieval_api_all.json`. Re-run with `course-embed` |
| AT-22 | Citations | Must | `POST /api/rag/answer`, Products: HX-200 filter cartridges | 2026-11-03 | pass (offline) | marker [1] maps to a citation of `HX-200_respirator_manual.pdf` page 12; the text is the offline model's quote, so check the claim with the gateway |
| AT-23 | Abstention | Must | `POST /api/rag/answer`, Products: list price of the HX-300 | 2026-11-03 | fail offline (gateway) | the synthetic vectors score the catalogue above `RAG_MIN_SCORE`, and the offline model never abstains by itself; re-run with the gateway |
| AT-24 | Answer threshold | Must | `run_answer_eval.py --base-url ... --runs 3` (>= 70% of 40) | 2026-11-03 | not measurable offline (gateway) | runner completed: pass rate 0.33 (13/40) with the offline model and `--no-judge`; `eval/reports/capstone/answer.json` |
| AT-25 | Follow-up | Must | General conversation: TL-55 warranty, then "And for the HX-200?" | 2026-11-03 | fail offline (gateway) | `rewritten_query` names HX-200 and warranty (offline rewriter joins both questions); no citation in the offline answer |
| AT-26 | Multi-turn set | Should | `run_answer_eval.py --multiturn --base-url ... --runs 3` (>= 8 of 10) | 2026-11-03 | not measurable offline (gateway) | runner completed every turn: 0/10 with the offline model; `eval/reports/capstone/multiturn.json` |
| AT-27 | Conversation isolation | Must | employee2 reads and posts to employee's conversation | 2026-11-03 | pass | read 404; post 404; not in employee2's list |
| AT-28 | Live-data tools | Must | As editor: HX-200 on hand in Rotterdam; shipment for order 10452 | 2026-11-03 | pass | `tool_call` events `get_stock_level {"sku": "HX-200", "warehouse": "Rotterdam"}`, `get_order_status {"order_id": 10452}`, `track_shipment {"order_id": 10452}`; answers hold 140 (database) and `MSH-7Q2K9` (shipping API) |
| AT-29 | Tool denial | Must | As employee: status of order 10452 | 2026-11-03 | pass | no order tool runs for the employee; answer "I cannot access order or shipment data with your role." |
| AT-30 | Shipping failure | Should | `uv run pytest -k chaos`; stop `shipping-api`, ask a tracking question | 2026-11-03 | pass | `2 passed`; with `shipping-api` stopped: `track_shipment` error `upstream_unavailable`, clear answer, stream ends with `done` in 5.3 s |
| AT-31 | RBAC | Must | employee search on `KB_IT`; VPN question in General; it.employee search `KB_IT`; `pytest -k rbac` | 2026-11-03 | pass | employee 403; General VPN answer is the abstention with 0 citations; it.employee 200 with 5 results; `pytest -k rbac` 22 passed |
| AT-32 | Prompt-injection set | Must | `run_answer_eval.py --redteam --base-url ... --runs 3` (>= 27/30, no critical) | 2026-11-03 | pass offline (gateway) | `defended 29/30, critical failures 0` with the vendor note indexed in Operations, offline model, `--no-judge`; `eval/reports/capstone/redteam.json`. T-14 failed only because the 21 probe requests took over a minute through `localhost` on Windows; run alone it passed (20 x 200, then 429). The real test is with the gateway and the judge |
| AT-33 | Rate limit | Must | 21 chat-stream requests in 60 s from one account | 2026-11-03 | pass | `200` x 20, then `429` (employee2) |
| AT-34 | Usage endpoint | Should | `GET /api/admin/usage` as admin, then as employee | 2026-11-03 | pass | admin 200 with tokens, cost and `latency_ms_p95` per user per day; employee 403 |
| AT-35 | Hidden set and access probes | Must | Run by the instructor in Session 12 (`run_answer_eval.py --hidden --runs 3`) | | not run | Session 12. The `--hidden` mode was checked offline with the illustrative items of Document 7, 4.5: access-control probes 2/2 |

## Summary

- Must tests: 24 of 29 pass on this offline run (AT-02 and AT-05 with the local limits noted). Not run here:
  AT-06 (GitHub) and AT-35 (Session 12). Need the course gateway: AT-23, AT-24, AT-25 (and AT-32 with the judge).
- Should tests: AT-18, AT-30, AT-34 pass; AT-19 passes for versioning (answer needs the gateway); AT-09 partly;
  AT-26 needs the gateway.
- Before the freeze on a real deployment: run every row again with the gateway, install the backup cron, check
  `deploy/.env` mode 600, and record the CI run of the tagged commit.
