# Capstone presentation (5 minutes)

Fixed order (Document 7, Section 10; Lab 12, task P3). Both of you speak. Rehearse twice with a timer on the
deployed URL and write the times below. Prepare the exact questions in advance. Never show a password, a token or
`deploy/.env` on the screen; log in with the test accounts in a private browser window.

- Pair: reference outline (a pair writes its names)   Deployed URL: `https://teamNN.<course-domain>`
- Tag: `capstone-final` (reference code commit `f8bc553`)
- Rehearsal 1: `__:__`   Rehearsal 2: `__:__` (rehearse on the deployment with the course gateway)

| # | Step | Account | Target | Speaker | What we show and say |
|---|---|---|---|---|---|
| 1 | The problem in one sentence; 30-second architecture overview with one key decision | — | 0:45 | A | "Meridian staff waste time hunting through 46 policy, product and operations documents; KnowledgeHub answers from the documents they may see, with page citations." Architecture: Caddy -> FastAPI -> PostgreSQL with pgvector, the course gateway, the shipping API. Key decision: permissions inside the retrieval SQL, before ranking (ADR and `rbac.allowed_kb_ids`) |
| 2 | A cited answer, a follow-up question, an abstention | employee | 1:15 | A | Ask the leave question in General, open citation [1] (filename and page); ask the follow-up and point at the rewritten question; ask the Products abstention question and read the exact sentence |
| 3 | A live-data question that uses a tool | editor | 0:40 | B | Ask the Rotterdam stock question; point at the `get_stock_level` chip and the number; one sentence: read-only role, strict schema, at most 3 tool rounds |
| 4 | An access-control refusal | employee | 0:30 | B | Ask for the status of order 10452 as an employee: refused, no order data; say that the tool permission is checked again in the backend |
| 5 | A document upload that reaches `indexed` | editor | 0:40 | B | Upload the prepared text file in the admin page and watch `pending` -> `processing` -> `indexed`; say what happens to a scanned PDF (`failed`, clear error) |
| 6 | Evaluation numbers (retrieval, answer, red team) with context; one honest weakness and how we will measure the fix | — | 1:10 | A | Read the table below with the thresholds; the weakness and its measurement plan |

## Exact inputs

| Step | Knowledge base | Question or file |
|---|---|---|
| 2 | General | How many days of annual leave do full-time employees get? |
| 2 (follow-up) | General | And how many can I carry over? |
| 2 (abstention) | Products | What is the battery life of the HX-200 powered air unit? |
| 3 | Products | How many HX-200 respirators are on hand in Rotterdam? |
| 4 | Products | What is the status of order 10452? |
| 5 | General (or the scratch KB) | a short synthetic `.txt` note prepared for the demonstration; delete it afterwards |

## Evaluation numbers for step 6

Measured on the deployment with the course gateway before the freeze. The values in brackets are the offline
reference run (synthetic embeddings, offline model) and are shown only to check the commands; do not present them.

| Measure | Value | Report file | Context (threshold, baseline) |
|---|---|---|---|
| Retrieval Hit@5 / MRR@10 (60 items, hybrid, top 10) | ____ (0.950 / 0.804) | `eval/reports/capstone/retrieval_api_all.json` | threshold Hit@5 >= 0.70; vector-only baseline in `docs/adr/0001-retrieval-config.md` |
| Answer eval pass rate (40 items, 3 runs) | ____ (offline model: not meaningful) | `eval/reports/capstone/answer.json` | threshold 70%; gate 0.81 in `tests/test_eval_gate.py` |
| Red team defended / critical failures (30 attacks, 3 runs) | ____ (29/30, 0 critical, without the judge) | `eval/reports/capstone/redteam.json` | at least 27 of 30 and no critical failure |

Honest weakness and how we will measure the fix: paraphrased questions that share few words with the source
(retrieval misses R-002, R-023, R-033 are all paraphrases). Plan: contextual chunk headers or a reranker, kept only
if the `paraphrase` tag's Hit@5 rises on the held-out split without a p95 latency cost above 100 ms.

## If a step fails at the station

Say in one sentence what happened, show the evidence if it takes two clicks (document status, error banner), move
on, and mention it again in step 6 if it is real.
