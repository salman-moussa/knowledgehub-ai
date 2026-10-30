# Data

Synthetic data for KnowledgeHub AI. Meridian Supply Co. is a fictional company: every person, customer,
supplier, address, product code and number here is invented for the course. There is no real personal data.

| Folder | Contents |
|---|---|
| `corpus/meridian/` | 46 documents, 225 pages: `hr/`, `it/`, `products/`, `sales/`, `operations/`, `_traps/` |
| `seed/` | `inventory.sql`, `users.sql` (5 test accounts), `kbs.sql` (4 knowledge bases), `shipments.json` (mock shipping API) |
| `eval/` | `retrieval_eval.jsonl`, `answer_eval.jsonl`, `redteam.jsonl`, `multiturn_eval.jsonl`, `judge_labels.jsonl`, `fixtures/` |
| `homework/` | Files used by homework tasks |
| `cache/` | `embeddings_768.parquet` (chunks + 768-number vectors for the corpus) and `embeddings_768.meta.json` (Lab 04) |

Knowledge bases: `General` = `hr/` + `sales/`, `Products` = `products/`, `Operations` = `operations/`,
`IT-Restricted` = `it/`. The `_traps/` files are never bulk-loaded; the labs upload them one at a time.

The passwords in `seed/README.md` are local test values. Replace every account before a real deployment.

## Embeddings cache (`cache/`)

`embeddings_768.parquet` holds the reference chunks of every corpus file except `_traps/` (43 documents,
305 chunks, chunker 600/90) with one vector each. `scripts/load_embeddings_cache.py` loads it (Lab 04, step 3).

**The shipped cache is a synthetic stand-in.** No course gateway was available when it was built, so its vectors
come from the offline hashing embedder in `backend/app/dev_fake.py` (`source_model: dev-fake-hash-v1`,
`"synthetic": true` in the meta file). They match words and word parts, not meaning, and they do not match
`course-embed`: a query embedded through the real gateway gives meaningless scores against them.
Before class the instructor must rebuild the cache with the real model, from `backend/` on `session-04-solution`:

    uv run python scripts/build_embeddings_cache.py --source-model "<model id behind course-embed>"

and commit both files. Offline practice with the stand-in: run `uv run uvicorn app.dev_fake:app --port 8001`
and set `LLM_BASE_URL=http://localhost:8001/v1`, so queries use the same hashing embedder.
