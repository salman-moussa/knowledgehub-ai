# Lab 04 — Semantic Search Engine

## 1. Lab overview

**Scenario.** Meridian staff do not search with the words the documents use. A site manager asks about "protecting your lungs"; the manual says "respiratory protection". KnowledgeHub needs search by meaning. Your chunks from Lab 3 are in PostgreSQL; today they get vectors, an index, and a search endpoint.

**Objective.** You complete the pgvector migration, load the shared embeddings cache, and hand-write three things: the batched embedding client with retries and backoff (`embed_texts`), the raw-SQL similarity search with a knowledge-base filter (`vector.search`), and the step that stores vectors (`embed_document_chunks`). An AI coding agent builds `POST /api/search` around your search function; you review it. You embed two documents live and test your intuition about similarity.

**Duration.** 35 minutes in class. The similarity table may be finished with the homework.

**Pair roles.** Driver types; navigator reads the failing test aloud and checks the SQL. Swap at minute 62 (when `vector.search` starts).

**Done looks like:**
- `uv run pytest tests/test_embeddings.py tests/test_search_api.py -q` and `uv run pytest -m db tests/test_vector_search.py -q` are green.
- `POST /api/search` for "protecting your lungs on a dusty site" in the Products KB returns `HX-200_respirator_manual.pdf` first.
- No chunk in the database has a NULL embedding.

## 2. Required software

| Software | Check command | Expected |
|---|---|---|
| uv | `uv --version` | prints a version |
| Docker Desktop (running) | `docker compose ps` | `db` is `running (healthy)` |
| psql (inside the container) | `docker compose exec db psql -U kh -d knowledgehub -c "select 1"` | `1` |
| AI coding agent | `claude --version` or `codex --version` | prints a version |
| curl (optional; Swagger works too) | `curl --version` | prints a version (PowerShell: use `curl.exe` or `Invoke-RestMethod`) |

`openai`, `pgvector`, `pyarrow` and the Lab 3 packages are in `backend/pyproject.toml`. Run `uv sync` in `backend/` after switching branch. pgvector itself is inside the `pgvector/pgvector:pg17` image; you do not install it on your laptop.

## 3. Initial project state

**Branch:**

```bash
git fetch upstream
git switch -c lab-04-pair07 upstream/session-04-starter
cd backend
uv sync
```

**What already works.** Everything from Lab 3 (the starter contains the reference ingestion code); the gateway key in your `.env`; `scripts/load_embeddings_cache.py`; `scripts/similarity.py`; `SearchHit` and `SearchFilters` in `app/schemas.py`.

**Verify in two commands** (from `backend/`):

```bash
uv run alembic current
uv run pytest tests/test_embeddings.py -q
```

Expected: `0003_documents_chunks (head)`, and the embedding tests fail with `NotImplementedError`.

## 4. Starter code structure

```text
backend/
├── alembic/versions/0004_pgvector.py     # TODO(lab-04): migration SQL
├── app/
│   ├── schemas.py                        # SearchHit, SearchFilters (provided); agent adds request/response models
│   ├── api/search.py                     # empty router; agent builds POST /api/search
│   └── services/
│       ├── embeddings.py                 # TODO(lab-04): _retry_delay, _embed_batch, embed_texts, cosine_similarity
│       ├── retrieval/vector.py           # TODO(lab-04): search()
│       └── ingestion/pipeline.py         # TODO(lab-04): embed_document_chunks()
├── scripts/
│   ├── load_embeddings_cache.py          # provided: loads data/cache/embeddings_768.parquet
│   └── similarity.py                     # provided: cosine similarity of two texts
└── tests/
    ├── test_embeddings.py                # provided, failing (no network: fake client)
    ├── test_vector_search.py             # provided, failing (marked db)
    └── test_search_api.py                # created by the agent
data/cache/embeddings_768.parquet         # reference chunks + vectors for the whole corpus
data/cache/embeddings_768.meta.json       # alias, dimension and chunker used to build it
```

The search result type, provided in `app/schemas.py`:

```python
class SearchHit(BaseModel):
    chunk_id: int
    document_id: UUID
    filename: str
    page_start: int | None   # None for DOCX, TXT and CSV
    page_end: int | None
    section: str | None
    content: str
    score: float             # similarity = 1 - cosine distance
```

## 5. Task instructions

### Step 1 — Start the agent on the search endpoint (minutes 45–48)

**Goal:** let the agent build the router while you write the migration.

1. From the repo root, start the agent in plan mode and paste instructor prompt F2, "The `POST /api/search` endpoint" (also in `labs/prompts/lab-04-search-api.txt`).
2. Check the plan lists exactly `api/search.py`, `schemas.py` and `tests/test_search_api.py`. Approve.

**Checkpoint:** the agent is implementing; you move on.

### Step 2 — Complete the migration (minutes 48–51)

**Goal:** add the vector column, the generated `tsv` column and both indexes.

Open `backend/alembic/versions/0004_pgvector.py` and replace the two `raise NotImplementedError` lines:

```python
def upgrade() -> None:
    # 1. CREATE EXTENSION IF NOT EXISTS vector
    # 2. chunks.embedding vector(EMBEDDING_DIM), nullable
    # 3. chunks.tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
    # 4. chunks_embedding_hnsw_idx: USING hnsw (embedding vector_cosine_ops)
    #    WITH (m = 16, ef_construction = 64)
    # 5. chunks_tsv_gin_idx: USING gin (tsv)
    raise NotImplementedError  # TODO(lab-04): one op.execute(...) per statement


def downgrade() -> None:
    # Drop 5, 4, 3, 2 in that order. Keep the extension.
    raise NotImplementedError  # TODO(lab-04)
```

Run:

```bash
uv run alembic upgrade head
uv run alembic downgrade -1
uv run alembic upgrade head
docker compose exec db psql -U kh -d knowledgehub -c "\d chunks"
```

**Checkpoint:** `\d chunks` lists `embedding | vector(768)`, the generated `tsv` column, `chunks_embedding_hnsw_idx` and `chunks_tsv_gin_idx`.

### Step 3 — Load the embeddings cache (minutes 51–52)

**Goal:** give every pair the same reference chunks and vectors for the whole corpus, without calling the API.

```bash
uv run python scripts/load_embeddings_cache.py --reset
```

`--reset` deletes all documents and chunks first (it refuses unless `APP_ENV=development`). That removes your Lab 3 rows, including the injection test file. The script takes an optional path argument; the default is `../data/cache/embeddings_768.parquet`. It refuses to load if `EMBEDDING_MODEL` or `EMBEDDING_DIM` in your `.env` differ from `embeddings_768.meta.json`.

**Checkpoint:** `Loaded 42 documents and 389 chunks into 4 knowledge bases` (numbers may differ slightly with your corpus build).

### Step 4 — The embedding client (minutes 52–62, driver A)

**Goal:** batched calls, retries only for errors that waiting can fix, backoff with jitter, and strict checks on what comes back.

```python
"""Embedding client: batching, retries with backoff, dimension checks."""
from __future__ import annotations

import logging
import math
import random
import time
from collections.abc import Callable, Sequence

from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError

from app.config import settings

logger = logging.getLogger(__name__)

RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)
DEFAULT_BATCH_SIZE = 64


class EmbeddingError(RuntimeError):
    """Embedding failed after retries, or returned unusable vectors."""


def get_client() -> OpenAI:
    # max_retries=0: our own loop retries, so behaviour is visible and testable.
    return OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key.get_secret_value(),
                  timeout=30.0, max_retries=0)


def to_pgvector(vec: Sequence[float]) -> str:
    """Provided. Text form pgvector accepts: '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{x:.8g}" for x in vec) + "]"


def _retry_delay(attempt: int, exc: Exception, base: float = 1.0, cap: float = 30.0) -> float:
    """If exc is a RateLimitError with a numeric Retry-After header
    (exc.response.headers.get("retry-after")), return min(cap, that value).
    Otherwise full jitter: random.uniform(0, min(cap, base * 2 ** attempt))."""
    raise NotImplementedError  # TODO(lab-04)


def _embed_batch(client: OpenAI, batch: list[str], max_retries: int,
                 sleep: Callable[[float], None]) -> list[list[float]]:
    """Up to max_retries + 1 attempts of
    client.embeddings.create(model=settings.embedding_model, input=batch,
                             dimensions=settings.embedding_dim).
    Return the vectors sorted by item.index. On a RETRYABLE error: if it was the
    last attempt raise EmbeddingError(...) from exc; else log a warning
    (attempt, delay, error class name; never the texts) and sleep(delay).
    Any other exception propagates immediately."""
    raise NotImplementedError  # TODO(lab-04)


def embed_texts(texts: Sequence[str], *, batch_size: int = DEFAULT_BATCH_SIZE,
                max_retries: int = 5, client: OpenAI | None = None,
                sleep: Callable[[float], None] = time.sleep) -> list[list[float]]:
    """1. ValueError if any text is empty or whitespace.
    2. For each slice of batch_size texts call _embed_batch.
    3. EmbeddingError if the number of vectors differs from the batch size, or
       any vector length differs from settings.embedding_dim.
    4. Return all vectors in input order."""
    raise NotImplementedError  # TODO(lab-04)


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """dot(a, b) / (|a| * |b|). ValueError on different lengths or a zero vector."""
    raise NotImplementedError  # TODO(lab-04)
```

> **Tip:** `sleep` is a parameter so tests can pass `sleep=lambda s: None` or a list's `append` and run instantly. Never call `time.sleep` directly inside the loop.

**Checkpoint:**

```bash
uv run pytest tests/test_embeddings.py -q
```

```text
........                                                                 [100%]
8 passed in 0.12s
```

### Step 5 — The similarity search (minutes 62–69, driver B)

**Goal:** a parameterised query that ranks one KB's indexed chunks by cosine distance. Swap drivers.

```python
"""Vector similarity search with raw SQL."""
from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import SearchFilters, SearchHit
from app.services.embeddings import embed_texts, to_pgvector

Embedder = Callable[[list[str]], list[list[float]]]


def search(db: Session, query: str, kb_id: UUID, top_k: int = 5,
           filters: SearchFilters | None = None, *,
           embed: Embedder = embed_texts) -> list[SearchHit]:
    [qvec] = embed([query])
    where = ["c.kb_id = :kb_id", "d.status = 'indexed'", "c.embedding IS NOT NULL"]
    params: dict[str, object] = {"qvec": to_pgvector(qvec), "kb_id": kb_id, "top_k": top_k}
    # TODO(lab-04) A: if filters and filters.filenames, append the fixed fragment
    #   "d.filename = ANY(:filenames)" and add params["filenames"].
    # TODO(lab-04) B: write the SQL with text(f"""...""") selecting
    #   c.id AS chunk_id, c.document_id, d.filename, c.page_start, c.page_end,
    #   c.section, c.content, 1 - (c.embedding <=> CAST(:qvec AS vector)) AS score
    #   FROM chunks c JOIN documents d ON d.id = c.document_id
    #   WHERE {" AND ".join(where)}
    #   ORDER BY c.embedding <=> CAST(:qvec AS vector)  LIMIT :top_k
    # TODO(lab-04) C: rows = db.execute(sql, params).mappings().all()
    #   return [SearchHit(**row) for row in rows]
    raise NotImplementedError
```

> **Warning:** Only fixed strings from your own code may go inside the f-string. The query, `kb_id`, filenames and vector travel as bound parameters. Use `CAST(:qvec AS vector)`, not `:qvec::vector`: the `::` confuses SQLAlchemy's parameter parsing.

**Checkpoint:** `uv run pytest -m db tests/test_vector_search.py -q` shows `5 passed`.

### Step 6 — Store vectors for a document (minutes 69–72)

**Goal:** fill `chunks.embedding` for chunks that have none. In `pipeline.py`:

```python
def embed_document_chunks(db: Session, document_id: UUID, *,
                          embed: Embedder = embed_texts) -> int:
    rows = db.execute(
        text("SELECT id, content FROM chunks "
             "WHERE document_id = :doc AND embedding IS NULL ORDER BY chunk_index"),
        {"doc": document_id},
    ).all()
    if not rows:
        return 0
    vectors = embed([r.content for r in rows])
    # TODO(lab-04): one executemany UPDATE:
    #   db.execute(text("UPDATE chunks SET embedding = CAST(:emb AS vector) WHERE id = :id"),
    #              [{"id": ..., "emb": to_pgvector(...)} for each row and vector,
    #               paired with zip(..., strict=True)])
    raise NotImplementedError
    return len(rows)
```

The pipeline calls it when you pass `--embed`, before it sets the document to `indexed`.

**Checkpoint:** `uv run pytest -m db tests/test_pipeline.py -q -k embed` passes.

### Step 7 — Review the agent's endpoint and call it (minutes 72–76)

1. Complete the review checklist in section 6.
2. Run `uv run pytest tests/test_search_api.py -q`.
3. Start the backend: `uv run uvicorn app.main:app --reload --port 8000`.
4. Get the Products KB id and search.

Bash:

```bash
KB=$(docker compose exec -T db psql -U kh -d knowledgehub -tAc "SELECT id FROM knowledge_bases WHERE name='Products'")
curl -s -X POST http://localhost:8000/api/search -H "Content-Type: application/json" \
  -d "{\"query\": \"protecting your lungs on a dusty site\", \"kb_id\": \"$KB\", \"top_k\": 3}"
```

PowerShell:

```powershell
$KB = docker compose exec -T db psql -U kh -d knowledgehub -tAc "SELECT id FROM knowledge_bases WHERE name='Products'"
$body = @{ query = "protecting your lungs on a dusty site"; kb_id = $KB.Trim(); top_k = 3 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/search -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 5
```

**Checkpoint:** the first result's `filename` is `HX-200_respirator_manual.pdf` (full sample in section 9).

### Step 8 — Embed two documents live (minutes 76–78)

Re-chunk two documents with your own chunker and embed them through the gateway. This is the only live embedding in the lab: a few chunks per pair.

```bash
uv run python -m app.services.ingestion.pipeline ../data/corpus/meridian/hr/remote_work_policy.txt --kb General --force --embed
uv run python -m app.services.ingestion.pipeline ../data/corpus/meridian/products/safety_harness_SH-9_spec.docx --kb Products --force --embed
```

**Checkpoint:** each line ends `status=indexed` with `embedded=` equal to `chunks=`, and `SELECT count(*) FROM chunks WHERE embedding IS NULL;` returns 0.

### Step 9 — Similarity intuition (minutes 78–80, finish at home)

You wrote predictions in the concept block. Measure each pair:

```bash
uv run python scripts/similarity.py "protect your lungs" "respirator filter cartridge"
```

Record the measured similarity and one sentence on any surprise in your workbook table, then copy the table to `experiments/similarity.md`.

### Step 10 — Your own test

Add to `tests/test_embeddings.py` and complete:

```python
def test_retry_after_header_is_used() -> None:
    waits: list[float] = []
    client = FakeClient(failures=[rate_limit_error(retry_after="3")])
    vectors = embed_texts(["torque wrench calibration"], client=client, sleep=waits.append)
    # TODO: assert one vector came back
    # TODO: assert waits == [3.0]
    # TODO: assert the fake was called twice
```

`FakeClient` and `rate_limit_error()` are helpers at the top of the test file.

## 6. AI-assisted development instructions

Only the endpoint (step 1) uses the agent. `embeddings.py`, `vector.py`, `embed_document_chunks` and the migration are hand-written; you must explain every line. If the agent edits any of them, reject that file.

**Prompt:** instructor prompt F2, "The `POST /api/search` endpoint".

**Review checklist (complete before accepting the diff):**
- [ ] `git status` shows only `api/search.py`, `schemas.py` and `tests/test_search_api.py` changed.
- [ ] `SearchHit` was not modified.
- [ ] Errors follow the course body `{"detail": {"code": ..., "message": ...}}` with codes `mode_not_available` (501), `kb_not_found` (404) and `embedding_unavailable` (503).
- [ ] Only `EmbeddingError` maps to 503; there is no `except Exception`.
- [ ] `top_k` and query length are validated with `Field(...)` constraints.
- [ ] The query text is never logged.
- [ ] Tests override `get_embedder`; they pass with your network disconnected.
- [ ] `response_model=SearchResponse` is declared.
- [ ] You can explain how a request becomes SQL parameters.

Record one correction or rejection in `ENGINEERING_LOG.md`.

## 7. Manual verification steps

1. **KB filter.** Search "how many days of annual leave do I get" with the Products KB id. Expected: no leave policy chunk appears. Repeat with the General KB id: `leave_policy_2026.docx` ranks first.
2. **Filename filter.** Products search for "maximum user weight" with `"filters": {"filenames": ["safety_harness_SH-9_spec.docx"]}`. Expected: only SH-9 chunks; the top one mentions 140 kg.
3. **Validation.** `"top_k": 0` returns 422; `"mode": "keyword"` returns 501 with code `mode_not_available`.
4. **Plan.** In psql run `EXPLAIN SELECT id FROM chunks ORDER BY embedding <=> (SELECT embedding FROM chunks LIMIT 1) LIMIT 5;`. Expected: a sequential scan, because the table is small. Explain why in your log.
5. **Nearest neighbours.** Pick any chunk id; query its five nearest chunks in the same KB using its own vector. Expected: the first row is the chunk itself with distance 0.

## 8. Automated test requirements

| Test file | Tests that must pass |
|---|---|
| `tests/test_embeddings.py` | `test_batches_respect_batch_size`, `test_preserves_input_order`, `test_retries_rate_limit_then_succeeds`, `test_does_not_retry_auth_error`, `test_gives_up_after_max_retries`, `test_rejects_wrong_dimension`, `test_rejects_empty_text`, `test_cosine_similarity_basics`, and your `test_retry_after_header_is_used` |
| `tests/test_vector_search.py` (db) | `test_search_returns_top_k_sorted_by_score`, `test_search_respects_kb_filter`, `test_search_filename_filter`, `test_search_skips_chunks_without_embedding`, `test_search_skips_failed_documents` |
| `tests/test_pipeline.py` (db) | `test_embed_document_chunks_fills_all_vectors` |
| `tests/test_search_api.py` | the six tests from prompt F2 |

Commands:

```bash
uv run pytest tests/test_embeddings.py tests/test_search_api.py -q
uv run pytest -m db tests/test_vector_search.py tests/test_pipeline.py -q
```

The database tests insert chunks with hand-made 768-dimensional vectors (for example one-hot vectors) inside a rolled-back transaction, so the expected order is known exactly and no API call is made.

## 9. Expected outputs

`POST /api/search` (example; scores depend on the model behind `course-embed`):

```json
{
  "query": "protecting your lungs on a dusty site",
  "kb_id": "2b7e4c1a-9f3d-4e5b-8a6c-0d1e2f3a4b5c",
  "mode": "vector",
  "top_k": 3,
  "latency_ms": 212,
  "results": [
    {
      "rank": 1,
      "chunk_id": 118,
      "document_id": "8c0f5d2e-1a3b-4c6d-9e7f-102938475600",
      "filename": "HX-200_respirator_manual.pdf",
      "page_start": 2,
      "page_end": 3,
      "section": "1 Intended use",
      "score": 0.5873,
      "content": "The HX-200 is a reusable half-mask respirator for protection against airborne dust..."
    },
    {
      "rank": 2,
      "chunk_id": 131,
      "document_id": "8c0f5d2e-1a3b-4c6d-9e7f-102938475600",
      "filename": "HX-200_respirator_manual.pdf",
      "page_start": 12,
      "page_end": 12,
      "section": "6.1 Cartridge replacement",
      "score": 0.5410,
      "content": "Replace both cartridges every 40 hours of use..."
    },
    {
      "rank": 3,
      "chunk_id": 302,
      "document_id": "51a9e7c3-6b2d-4f8e-a0c1-77e6d5c4b3a2",
      "filename": "product_catalog_2026.csv",
      "page_start": null,
      "page_end": null,
      "section": null,
      "score": 0.5122,
      "content": "sku: HX-200\nname: HX-200 Half-Mask Respirator\ncategory: Respiratory protection..."
    }
  ]
}
```

(`content` is shortened here; the API returns the full chunk text.)

Live embed:

```text
[ok]     remote_work_policy.txt            kb=General   chunks=3  embedded=3 (1 batch, 0.9 s)  status=indexed
[ok]     safety_harness_SH-9_spec.docx     kb=Products  chunks=5  embedded=5 (1 batch, 1.1 s)  status=indexed
```

Similarity script:

```text
A: protect your lungs
B: respirator filter cartridge
cosine similarity: 0.61   cosine distance: 0.39   (model alias: course-embed, dim 768)
```

Retry warning in the JSON logs when the gateway throttles (no text content is logged):

```json
{"level": "WARNING", "message": "embedding retry", "attempt": 1, "delay_s": 0.73, "error": "RateLimitError"}
```

## 10. Common errors

| Error message | Meaning |
|---|---|
| `type "vector" does not exist` | The migration did not create the extension, or you are connected to another database. |
| `expected 768 dimensions, not 1536` | A vector of the wrong size reached the column: wrong migration or gateway mapping. |
| `EmbeddingError: expected dimension 768, got 1536` | Your check caught a gateway route that ignores `dimensions`. Tell the instructor. |
| `ValueError: cannot embed empty text` | A chunk or query is empty or whitespace. |
| `openai.AuthenticationError` (401) | `LLM_API_KEY` is wrong or revoked. Not retried, by design. |
| `EmbeddingError: embedding failed after 6 attempts: RateLimitError` | Throttled for too long, or your key's budget is used up. Wait, or ask the instructor. |
| `operator does not exist: vector <=> text` | The parameter was not cast: use `CAST(:qvec AS vector)`. |
| `Loader refused: EMBEDDING_MODEL mismatch` | Your `.env` alias differs from the cache's `meta.json`. |
| HTTP 501 `mode_not_available` | Keyword and hybrid modes arrive in Session 6. |

## 11. Troubleshooting

**1. Migration fails halfway.**
1. Run `uv run alembic current`. If it still shows `0003`, the transaction rolled back; read the first error line.
2. Check the extension: `docker compose exec db psql -U kh -d knowledgehub -c "\dx"` must list `vector`.
3. Fix the statement and run `uv run alembic upgrade head` again.

**2. Retry tests hang or take minutes.**
1. Search your code for `time.sleep(`; the loop must call the injected `sleep`.
2. Check the tests pass `sleep=...`; they do in the provided file.
3. Check the loop runs `max_retries + 1` attempts, not forever.

**3. Search returns nothing.**
1. `SELECT count(*) FROM chunks WHERE kb_id = '<id>' AND embedding IS NOT NULL;` must be more than 0. If 0, rerun step 3.
2. Check you used the right KB: Products holds the product files, General holds HR and sales.
3. Print `params` before `db.execute`; `kb_id` must be the UUID, not the KB name.

**4. The gateway is slow or down.**
1. `uv run python scripts/similarity.py "a" "b"`: if it fails with a connection error, the gateway is unreachable.
2. Everything except steps 8 and 9 works offline: tests use fakes, and the cache holds vectors for search. In psql, search with a chunk's own vector instead of a text query.
3. Do steps 8 and 9 at the start of Session 5 and note it in your log.


## 13. Submission requirements

- **Branch:** `lab-04-<pair>` pushed; PR into your fork's `main` titled "Lab 04: semantic search".
- **Files:** `0004_pgvector.py`, `embeddings.py`, `retrieval/vector.py`, `pipeline.py`, the agent's three files, your new test, `experiments/similarity.md`.
- **Screenshots:** Swagger showing a `POST /api/search` response; the `\d chunks` output.
- **Engineering log:** the Session 4 entry, including the AI output you corrected.
- **Deadline:** before the start of Session 5.

## 14. Grading rubric

| Criterion | Exemplary (5) | Proficient (3–4) | Developing (1–2) | Missing (0) |
|---|---|---|---|---|
| Schema and index | Migration correct (768, HNSW cosine, GIN, generated tsv), reversible, explained | Correct but downgrade untested or explanation thin | Wrong dimension or index type fixed only after help | No migration |
| Embedding client | Batching, retry on the right errors only, backoff with jitter, order and dimension checks, all tests pass | Tests pass; one aspect unexplained | Retries everything or no validation | Not implemented |
| Search SQL and endpoint | Parameterised SQL, KB and filename filters, correct ordering, agent diff reviewed, endpoint works | Works; review checklist incomplete | Filtering in Python or f-string values | Not working |
| Experiment and practice | Similarity table complete with reflections; quiz recorded; log names a rejected AI output | Table partial | Table missing reflections | Nothing submitted |

Total: 20 points.
