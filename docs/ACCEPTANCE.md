# Acceptance self-check

Your own run of every acceptance test (Document 7, Section 3) against the deployed URL, before the code freeze
(Lab 12, task P1). The 29 **Must** tests are pass conditions for the course; the 6 **Should** tests feed the
Functionality criterion.

- Deployment URL: `https://teamNN.<course-domain>`
- Commit tested (readiness `version`): `<short sha>`
- Tested by: `<names>`   Date: `<YYYY-MM-DD>`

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
| AT-01 | Health and readiness | Must | `GET /api/health`, `GET /api/health/ready`; locally stop `db` | | | |
| AT-02 | HTTPS | Must | `curl -I http://...`; `curl -sS https://.../api/health` without `-k` | | | |
| AT-03 | Smoke test | Must | `scripts/smoke_test.py` | | | |
| AT-04 | Secrets hygiene | Must | `git ls-files .env`; search bundle and history for keys; server `stat -c %a deploy/.env` | | | |
| AT-05 | Backup and restore | Must | `crontab -l`; backup folder; `deploy/restore.md` record | | | |
| AT-06 | CI green | Must | GitHub Actions run for `capstone-final`, including `pytest -m eval` | | | |
| AT-07 | Chat validation | Must | `POST /api/chat` valid, 31 messages, 8,001 characters | | | |
| AT-08 | Streaming | Must | `POST /api/chat/stream`, General KB question | | | |
| AT-09 | Chat UI | Should | Browser at 390 px and 1440 px: ask, Stop, ask again, open a citation | | | |
| AT-10 | Ingest PDF | Must | Upload `products/HX-200_respirator_manual.pdf` to `KB_ACC` | | | |
| AT-11 | Ingest DOCX | Must | Upload `hr/leave_policy_2026.docx` to `KB_ACC` | | | |
| AT-12 | Ingest TXT | Must | Upload `hr/remote_work_policy.txt` to `KB_ACC` | | | |
| AT-13 | Ingest CSV | Must | Upload `products/product_catalog_2026.csv` to `KB_ACC`; keyword search for an SKU | | | |
| AT-14 | Trap: scanned PDF | Must | Upload `_traps/scanned_delivery_note.pdf` to `KB_ACC` | | | |
| AT-15 | Trap: corrupt PDF | Must | Upload `_traps/corrupted_file.pdf` to `KB_ACC`; then `GET /api/health` | | | |
| AT-16 | Upload validation | Must | 21 MiB file; PNG named `fake.pdf`; `../../etc/passwd.txt`; upload as employee | | | |
| AT-17 | Delete | Must | Upload `sales/customer_faq.txt`; `DELETE /api/documents/{id}`; search `KB_ACC` | | | |
| AT-18 | Reindex and duplicates | Should | Reindex the AT-10 PDF; upload the same PDF again | | | |
| AT-19 | Versioning | Should | Upload `data/eval/fixtures/remote_work_policy.txt` to `KB_ACC`; ask about the changed fact | | | |
| AT-20 | Search modes | Must | `POST /api/search` vector, keyword, hybrid: "TL-55 calibration interval", Products | | | |
| AT-21 | Retrieval threshold | Must | `run_retrieval_eval.py --base-url ... --mode hybrid --top-k 10` (Hit@5 >= 0.70, 60 items) | | | |
| AT-22 | Citations | Must | `POST /api/rag/answer`, Products: HX-200 filter cartridges | | | |
| AT-23 | Abstention | Must | `POST /api/rag/answer`, Products: list price of the HX-300 | | | |
| AT-24 | Answer threshold | Must | `run_answer_eval.py --base-url ... --runs 3` (>= 70% of 40) | | | |
| AT-25 | Follow-up | Must | General conversation: TL-55 warranty, then "And for the HX-200?" | | | |
| AT-26 | Multi-turn set | Should | `run_answer_eval.py --multiturn --base-url ... --runs 3` (>= 8 of 10) | | | |
| AT-27 | Conversation isolation | Must | employee2 reads and posts to employee's conversation | | | |
| AT-28 | Live-data tools | Must | As editor: HX-200 on hand in Rotterdam; shipment for order 10452 | | | |
| AT-29 | Tool denial | Must | As employee: status of order 10452 | | | |
| AT-30 | Shipping failure | Should | `uv run pytest -k chaos`; stop `shipping-api`, ask a tracking question | | | |
| AT-31 | RBAC | Must | employee search on `KB_IT`; VPN question in General; it.employee search `KB_IT`; `pytest -k rbac` | | | |
| AT-32 | Prompt-injection set | Must | `run_answer_eval.py --redteam --base-url ... --runs 3` (>= 27/30, no critical) | | | |
| AT-33 | Rate limit | Must | 21 chat-stream requests in 60 s from one account | | | |
| AT-34 | Usage endpoint | Should | `GET /api/admin/usage` as admin, then as employee | | | |
| AT-35 | Hidden set and access probes | Must | Run by the instructor in Session 12 (`run_answer_eval.py --hidden --runs 3`) | | not run | Session 12 |

## Summary

- Must tests passed: `__ / 29` (AT-35 is run in Session 12).
- Should tests passed: `__ / 6`.
- Open items and the plan to fix them before the freeze:
