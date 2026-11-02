# Lab 09 — Knowledge Management and Permission-Aware Retrieval

## 1. Lab overview

**Scenario.** Meridian Supply Co.'s IT department has discovered that any employee can read the VPN setup guide and the password standard through KnowledgeHub. The `IT-Restricted` knowledge base must be readable only by administrators and by staff in the IT department. At the same time, editors want to manage documents themselves instead of asking a developer to run scripts: upload a new manual, see whether it was processed, delete an outdated file, and reprocess a document after a fix.

**Objective.** You will make retrieval permission-aware, so that a user can never retrieve a chunk from a knowledge base they are not allowed to read, and you will build the document lifecycle: safe upload, background ingestion, status, delete and reindex, with an admin page.

**Duration.** 35 minutes in class (minutes 45–80), followed by the Access Audit (80–95).

**Pair roles.** Driver types; navigator reads the instructions, checks each checkpoint, and owns the review checklist for the AI-assisted steps. Swap at every numbered step.

**Modes in this lab.**

| Step | What | Mode |
|---|---|---|
| 1 | `allowed_kb_ids()` and `require_kb_access()` | S (hand-written) |
| 2 | Enforce the rule in retrieval SQL and endpoints | S |
| 3 | Your own SQL-level test | S |
| 4 | Upload guards: size, magic bytes, filename | S |
| 5 | Lifecycle endpoints and background job | A (agent), then your review |
| 6 | AdminPage from provided components | A, then your review |

**What "done" looks like.**
- As `employee@meridian.example`, a search in `IT-Restricted` returns 403, and a search across all your knowledge bases never returns an IT chunk.
- As `it.employee@meridian.example`, the same search returns VPN chunks.
- Your own test fails when you remove the SQL filter line, and passes when you put it back.
- An editor can upload a PDF in the AdminPage and watch it go from `pending` to `processing` to `indexed`. A scanned PDF ends `failed` with a clear reason.
- Oversized files get 413, disguised files get 415, and dangerous filenames are cleaned.

> **Note:** If you fall behind, Steps 1 to 3 are the minimum for the Access Audit at minute 80. Step 6 can move to the start of your homework (at most 15 minutes).

## 2. Required software

| Software | Check command | Expected |
|---|---|---|
| Python 3.14 via uv | `uv run python --version` | `Python 3.14.x` |
| Node.js 24 LTS and npm | `node --version` | `v24.x` |
| Docker with the database running | `docker compose ps` | `db` is `healthy` |
| Your AI coding agent | `claude --version` or `codex --version` | A version number |
| curl | macOS/Linux `curl --version`; Windows `curl.exe --version` | A version number |
| psql (inside the container is fine) | `docker compose exec db psql -U kh -d knowledgehub -c "select 1"` | One row |

On Windows PowerShell, always type `curl.exe`, because `curl` is an alias for a different command.

## 3. Initial project state

**Branch.** Start from your Lab 08 branch and bring in the starter:

```bash
git fetch upstream
git switch -c lab-09-<pair> lab-08-<pair>
git merge upstream/session-09-starter
```

If more than two files conflict, use the catch-up rule instead: `git switch -c lab-09-<pair> upstream/session-09-starter`.

**What already works.** Login and JWT (`POST /api/auth/login`, `GET /api/auth/me`), streaming chat with citations, hybrid search, conversations with owner checks, tools with the Session 8 permission rule, and the dev-only ingest route. The seed creates four knowledge bases and five accounts.

**What is broken on purpose.** Any authenticated user can search any knowledge base. The lifecycle endpoints return 501. The upload guards raise `NotImplementedError`.

**Verify in two commands.** First set up your terminal (the password variables come from your seed notes, never from a file in the repository):

```bash
export BASE="http://localhost:8000"
login() { curl -s -X POST "$BASE/api/auth/login" -d "username=$1" -d "password=${!2}" \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])"; }
export TOKEN_ADMIN=$(login admin@meridian.example KH_PW_ADMIN)
export TOKEN_EDITOR=$(login editor@meridian.example KH_PW_EDITOR)
export TOKEN_EMP=$(login employee@meridian.example KH_PW_EMPLOYEE)
export TOKEN_IT=$(login it.employee@meridian.example KH_PW_IT)
curl -s "$BASE/api/kbs" -H "Authorization: Bearer $TOKEN_ADMIN"
```

```powershell
$env:BASE = "http://localhost:8000"
function Get-KhToken($Email, $Password) {
  (Invoke-RestMethod -Method Post -Uri "$env:BASE/api/auth/login" -Body @{ username = $Email; password = $Password }).access_token
}
$env:TOKEN_ADMIN  = Get-KhToken "admin@meridian.example" $env:KH_PW_ADMIN
$env:TOKEN_EDITOR = Get-KhToken "editor@meridian.example" $env:KH_PW_EDITOR
$env:TOKEN_EMP    = Get-KhToken "employee@meridian.example" $env:KH_PW_EMPLOYEE
$env:TOKEN_IT     = Get-KhToken "it.employee@meridian.example" $env:KH_PW_IT
Invoke-RestMethod -Uri "$env:BASE/api/kbs" -Headers @{ Authorization = "Bearer $env:TOKEN_ADMIN" }
```

Copy the four KB ids into `KB_GENERAL`, `KB_PRODUCTS`, `KB_OPERATIONS` and `KB_IT` (bash `export KB_IT=...`, PowerShell `$env:KB_IT = "..."`). Then:

1. `uv run pytest -q` (inside `backend/`) shows the new tests failing: `test_rbac_unit.py`, `test_rbac_sql.py`, `test_rbac_api.py`, `test_upload_validation.py`, `test_documents_api.py`. All earlier tests pass.
2. The leak works:

```bash
curl -s -X POST "$BASE/api/search" -H "Authorization: Bearer $TOKEN_EMP" -H "Content-Type: application/json" \
  -d "{\"query\": \"VPN server address\", \"kb_id\": \"$KB_IT\", \"mode\": \"hybrid\", \"top_k\": 3}"
```

You should see hits from `vpn_setup_guide.txt`. By the end of the lab this request returns 403.

## 4. Starter code structure

```text
backend/
├── app/
│   ├── api/
│   │   ├── auth.py               # provided: login, /auth/me
│   │   ├── search.py             # TODO(lab-09): enforce allowed KBs
│   │   ├── rag.py                # TODO(lab-09): enforce allowed KBs on /rag/answer
│   │   ├── conversations.py      # TODO(lab-09): check KB on create and on every message
│   │   ├── kbs.py                # TODO(lab-09): list only allowed KBs; list documents (Step 5)
│   │   └── documents.py          # stub (501): upload, delete, reindex (Step 5, agent)
│   ├── services/
│   │   ├── security/
│   │   │   ├── auth.py           # provided: hash/verify password, create token, get_current_user
│   │   │   ├── rbac.py           # provided require_role(); TODO(lab-09): allowed_kb_ids, require_kb_access
│   │   │   └── guards.py         # TODO(lab-09): validate_upload, sanitize_filename
│   │   ├── retrieval/
│   │   │   ├── vector.py         # TODO(lab-09): allowed_kb_ids in the SQL
│   │   │   ├── keyword.py        # TODO(lab-09): allowed_kb_ids in the SQL
│   │   │   └── hybrid.py         # TODO(lab-09): pass allowed_kb_ids to both
│   │   ├── ingestion/
│   │   │   ├── pipeline.py       # provided: build_chunks(path, mime_type)
│   │   │   └── jobs.py           # stub: ingest_document_job (Step 5, agent)
│   │   └── rag.py                # TODO(lab-09): require allowed_kb_ids, pass it down
│   └── config.py                 # provided: settings.max_upload_mb, settings.upload_dir
└── tests/
    ├── conftest.py               # provided: users, kbs, indexed_doc, auth_headers, fake_embedder
    ├── test_rbac_unit.py         # failing until Step 1
    ├── test_rbac_sql.py          # failing until Step 2
    ├── test_rbac_api.py          # failing until Step 2
    ├── test_upload_validation.py # failing until Step 4
    └── test_documents_api.py     # failing until Step 5
frontend/src/
├── components/admin/             # provided: KbList, DocumentTable, UploadDropzone, StatusBadge
├── pages/AdminPage.tsx           # stub (Step 6, agent)
└── api/client.ts                 # apiFetch() with the bearer token
```

## 5. Task instructions

### Step 1 — The permission rule (S, 8 minutes)

**Goal.** One function answers "which knowledge bases may this user read?".

**Rule.** Admins read every KB. Anyone else reads a KB when their role is in `allowed_roles` OR their department is in `allowed_departments`. A missing department matches nothing.

Open `backend/app/services/security/rbac.py` and complete:

```python
def allowed_kb_ids(user: User, db: Session) -> list[UUID]:
    """Ids of every knowledge base this user may read (see the rule above)."""
    # TODO(lab-09):
    # 1. If user.role == "admin": return the ids of all knowledge_bases.
    # 2. Otherwise run ONE query on knowledge_bases with two conditions joined by OR:
    #       CAST(:role AS text) = ANY(allowed_roles)
    #       CAST(:department AS text) = ANY(allowed_departments)
    #    Bind user.role and user.department as parameters. Never format them into the SQL string.
    # 3. Return a list of UUIDs.
    raise NotImplementedError


def require_kb_access(kb_id: UUID, allowed: list[UUID]) -> None:
    """Raise 403 with code "kb_forbidden" unless kb_id is in allowed."""
    # TODO(lab-09)
    raise NotImplementedError
```

> **Tip:** The `CAST(... AS text)` is not decoration. psycopg 3 sends parameters separately from the SQL, and PostgreSQL cannot guess the type of a `NULL` department without it.

Before running the tests, fill this matrix on paper. The test checks the same matrix.

| User | General | Products | Operations | IT-Restricted |
|---|---|---|---|---|
| admin | | | | |
| editor (Operations) | | | | |
| employee (Sales) | | | | |
| employee2 (HR) | | | | |
| it.employee (IT) | | | | |

**Checkpoint:**

```text
$ uv run pytest tests/test_rbac_unit.py -q
.......                                                               [100%]
7 passed in 0.84s
```

### Step 2 — Enforce the rule before ranking (S, 6 minutes)

**Goal.** Forbidden chunks never compete in the ranking and never leave the database.

**2a. Retrieval SQL.** In `retrieval/vector.py`, add `allowed_kb_ids` as a **required keyword-only** parameter (after `*`, no default), return `[]` at once if it is empty, and add it to the `WHERE` clause of the same query that has the `ORDER BY` and `LIMIT`:

```python
def search(db: Session, query: str, *, allowed_kb_ids: list[UUID], kb_id: UUID | None,
           top_k: int, filters: SearchFilters | None = None) -> list[SearchHit]:
    if not allowed_kb_ids:
        return []
    # existing code: embed the query, build qvec
    sql = text("""
        SELECT c.id AS chunk_id, c.document_id, c.kb_id, c.chunk_index, c.content,
               c.page_start, c.page_end, c.section, d.filename,
               c.embedding <=> CAST(:qvec AS vector) AS distance
        FROM chunks AS c
        JOIN documents AS d ON d.id = c.document_id
        WHERE c.kb_id = ANY(:allowed_kb_ids)
          AND (CAST(:kb_id AS uuid) IS NULL OR c.kb_id = CAST(:kb_id AS uuid))
          AND d.status = 'indexed'
          -- keep your existing filter conditions from Lab 4 here
        ORDER BY c.embedding <=> CAST(:qvec AS vector)
        LIMIT :top_k
    """)
```

Do the same in `retrieval/keyword.py` (the three conditions go next to `c.tsv @@ q`). In `hybrid.py`, accept `allowed_kb_ids` (required, keyword-only) and pass it to both searches.

**2b. Callers.** Now run `uv run pytest -q`. Every caller that does not pass `allowed_kb_ids` fails with a `TypeError`. That is the point: you cannot forget it. Fix each caller:

```python
# api/search.py
@router.post("/search", response_model=SearchResponse)
def search(req: SearchRequest, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)) -> SearchResponse:
    allowed = rbac.allowed_kb_ids(user, db)
    rbac.require_kb_access(req.kb_id, allowed)      # clear 403 for the user
    hits = hybrid.search(db, req.query, allowed_kb_ids=allowed, kb_id=req.kb_id,
                         top_k=req.top_k, mode=req.mode, filters=req.filters)
    return SearchResponse(results=hits)
```

Apply the same pattern in `api/rag.py` (`/api/rag/answer`) and in `services/rag.py` (`answer()` gains the required `allowed_kb_ids` and passes it to retrieval). In `api/conversations.py`:
- `POST /api/conversations`: `require_kb_access(body.kb_id, allowed)` before creating it.
- `POST /api/conversations/{id}/messages`: after the owner check from Lab 7, call `require_kb_access(conversation.kb_id, allowed)` on **every** message, using the stored conversation's `kb_id`, never a `kb_id` from the request body. A user whose rights were removed yesterday must not continue an old IT conversation today.

`GET /api/kbs` returns only KBs whose id is in `allowed`.

**Checkpoint:**

```text
$ uv run pytest tests/test_rbac_sql.py tests/test_rbac_api.py -q
..............                                                        [100%]
14 passed in 3.12s
```

### Step 3 — Your own SQL-level test (S, 5 minutes)

**Goal.** A test that proves the SQL filter, not only the endpoint check.

Create `backend/tests/test_rbac_sql_student.py`:

```python
from app.services.retrieval import vector
from app.services.security import rbac


def test_employee_vector_search_never_returns_it_chunks(db, users, kbs, indexed_doc):
    # An IT chunk that is almost identical to the query, and a weaker General chunk.
    it_doc = indexed_doc("IT-Restricted", text="VPN setup: connect to vpn-gw.meridian.example with MFA.")
    indexed_doc("General", text="Remote work policy: staff may work from home two days a week.")

    allowed = rbac.allowed_kb_ids(users["employee"], db)
    hits = vector.search(db, "How do I set up the VPN?", allowed_kb_ids=allowed,
                         kb_id=None, top_k=20)

    # TODO(lab-09): assert that no hit has kb_id == kbs["IT-Restricted"].id
    # TODO(lab-09): assert that it_doc.id is not among the hits' document_id values
    # TODO(lab-09): assert that at least one hit is returned (the General chunk), so the test
    #               cannot pass by returning nothing at all
```

Then prove that the test protects the line:
1. Run it: green.
2. Comment out `WHERE c.kb_id = ANY(:allowed_kb_ids)` in `vector.py` (replace it with `WHERE TRUE`) and run it again: it must be red, because the IT chunk is now the nearest neighbour.
3. Restore the line. Copy the red output into your PR description.

**Checkpoint (step 2 of the proof):**

```text
FAILED tests/test_rbac_sql_student.py::test_employee_vector_search_never_returns_it_chunks
E   AssertionError: IT-Restricted chunk returned to employee: chunk_id=31, kb_id=9d3f6a2e-...
```

### Step 4 — Upload guards (S, 6 minutes)

**Goal.** Reject oversized and disguised files, and never let a filename choose a path.

Open `backend/app/services/security/guards.py`:

```python
ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
}


def sanitize_filename(raw: str) -> str:
    # TODO(lab-09):
    # 1. Keep only the last path part (split on both "/" and "\\").
    # 2. unicodedata.normalize("NFKC", name)
    # 3. Replace every character outside A-Z a-z 0-9 . _ - and space with "_"; collapse "__".
    # 4. Strip spaces and dots from both ends (no hidden files like ".env").
    # 5. Require a "name.ext" form; cap the stem at 100 characters; lower-case the extension.
    # Raise UploadRejected(400, "bad_filename", ...) if nothing usable is left.
    raise NotImplementedError


def detect_type(data: bytes) -> str | None:
    # TODO(lab-09): return ".pdf" if data starts with b"%PDF-";
    # ".docx" if it is a ZIP (b"PK\x03\x04") whose namelist contains "word/document.xml"
    # (use zipfile.ZipFile(io.BytesIO(data)); BadZipFile -> None);
    # None if it contains a NUL byte; "text" if it decodes as "utf-8-sig"; otherwise None.
    raise NotImplementedError


def validate_upload(filename: str, data: bytes, max_mb: int) -> CheckedUpload:
    # TODO(lab-09), in this order:
    # 1. len(data) > max_mb * 1024 * 1024 -> UploadRejected(413, "too_large", ...)
    # 2. empty data -> UploadRejected(400, "empty_file", ...)
    # 3. safe = sanitize_filename(filename); extension not in ALLOWED_TYPES -> 415 "unsupported_type"
    # 4. detected = detect_type(data); must equal the extension, or be "text" for .txt/.csv;
    #    otherwise UploadRejected(415, "type_mismatch", "The file content does not match its extension.")
    # 5. return CheckedUpload(filename=safe, mime_type=ALLOWED_TYPES[ext], extension=ext)
    raise NotImplementedError
```

> **Warning:** Do not trust `UploadFile.content_type`. The client sets it. The bytes are the evidence.

**Checkpoint:**

```text
$ uv run pytest tests/test_upload_validation.py -q
...........                                                           [100%]
11 passed in 0.31s
```

The tests include: 21 MiB → 413; PNG bytes named `fake.pdf` → 415; a ZIP without `word/document.xml` named `x.docx` → 415; `../../etc/passwd.txt` → `passwd.txt`; `..\..\boot.ini.txt` → `boot.ini.txt`; `.env` → 400.

### Step 5 — Lifecycle endpoints with the agent (A, 6 minutes)

**Goal.** Upload (202, background ingestion), list, delete (204) and reindex (202), following the state machine.

```text
upload -> pending -> processing -> indexed
                               \-> failed
indexed | failed --reindex--> pending
pending | indexed | failed --delete--> deleted (chunks removed; row kept)
delete or reindex while processing -> 409; anything on a deleted document -> 404
```

Give your agent Prompt F.1 (section 6), wait for its plan, check the plan against the checklist below, approve, and let it implement. While it works, the navigator reads the state machine aloud and predicts the status code of each test case in `test_documents_api.py`.

**Checkpoint:**

```text
$ uv run pytest tests/test_documents_api.py tests/test_ingestion_job.py -q
..................                                                    [100%]
18 passed in 6.40s
```

### Step 6 — AdminPage with the agent (A, 4 minutes)

**Goal.** Editors manage documents in the browser with live status.

Give your agent Prompt F.2 (section 6). Review with the checklist. Then:

```bash
npm run dev --prefix frontend
```

Log in as the editor, open `http://localhost:5173/admin`, choose Products and drop `data/corpus/meridian/products/TL-55_torque_wrench_manual.pdf`.

**Checkpoint:** a new row with a grey `pending` badge, then blue `processing`, then green `indexed` with a page count, without reloading. In the browser network tab the requests to `/api/kbs/<id>/documents` stop once nothing is processing.

## 6. AI-assisted development instructions

**Which steps use the agent.** Steps 5 and 6 only. Steps 1 to 4 are hand-written; do not ask the agent to write them, and do not paste them into the agent's context as "please improve". You will explain them line by line.

**The prompts.** Use the exact texts of Prompt F.1 (lifecycle endpoints) and Prompt F.2 (AdminPage) from the Session 09 chapter of the Instructor Handbook. The repository has copies in `labs/prompts/lab-09-F1.txt` and `labs/prompts/lab-09-F2.txt`. Do not shorten the SECURITY REQUIREMENTS or PROCESS sections. Standard level: also run Prompt F.3 (`labs/prompts/lab-09-F3.txt`, permission matrix tests) after Step 5.

**Review checklist for Step 5 (navigator ticks every box before you accept the diff):**
- [ ] `ingest_document_job` opens its own session with `SessionLocal()`; it does not receive the request's `db`.
- [ ] `background_tasks.add_task(...)` comes after `db.commit()`.
- [ ] The file is written to `settings.upload_dir / f"{doc.id}{extension}"`; `file.filename` is never part of a path.
- [ ] Claim, delete and reindex are conditional updates (`WHERE status IN (...)`), and the code checks whether a row changed.
- [ ] Every error path in the job ends in `failed`; unknown errors store `internal_error: see server logs`, not the exception text.
- [ ] Delete removes chunks in the same transaction as the status change and removes the file after the commit.
- [ ] Employee gets 403 on upload, delete and reindex; an editor gets 404 for documents in KBs they cannot read.
- [ ] Tests use the fake embedder, not the gateway.
- [ ] `git diff --stat` shows only the files listed in the prompt.

**Review checklist for Step 6:**
- [ ] The polling effect has a cleanup function and a `cancelled` flag and depends on `kbId`.
- [ ] Polling uses chained `setTimeout` and stops when no document is `pending` or `processing`.
- [ ] The upload uses `FormData` and does not set `Content-Type` by hand.
- [ ] No `dangerouslySetInnerHTML`; server messages are rendered as text.
- [ ] The provided components were imported, not edited (`git diff --stat frontend/src/components/admin` is empty).
- [ ] The "Admin" link is hidden for employees, and the page still handles a 403 from the API.

Write one concrete defect you rejected or corrected in your Engineering Log ("the job used the request session; I asked for `SessionLocal()`" is a good entry; "the AI made some mistakes" is not).

## 7. Manual verification steps

Run these after Step 5 (bash shown; on Windows use `curl.exe` with the same arguments and `$env:` variables).

1. **Employee blocked from IT-Restricted:**

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST "$BASE/api/search" -H "Authorization: Bearer $TOKEN_EMP" \
  -H "Content-Type: application/json" -d "{\"query\": \"VPN\", \"kb_id\": \"$KB_IT\", \"mode\": \"hybrid\", \"top_k\": 5}"
```
Expected: `403`.

2. **IT employee allowed:** same command with `$TOKEN_IT`. Expected: `200` and hits from `vpn_setup_guide.txt`.
3. **KB list per user:** `curl -s "$BASE/api/kbs" -H "Authorization: Bearer $TOKEN_EMP"`. Expected: three KBs, no `IT-Restricted`.
4. **Upload a valid PDF as editor:**

```bash
curl -s -X POST "$BASE/api/kbs/$KB_PRODUCTS/documents" -H "Authorization: Bearer $TOKEN_EDITOR" \
  -F "file=@data/corpus/meridian/products/TL-55_torque_wrench_manual.pdf"
```
Expected: `202` body with `"status": "pending"`. Poll `GET /api/kbs/$KB_PRODUCTS/documents` until `indexed`.

5. **Upload the same file again:** Expected `409` with `"code": "duplicate"` and the existing `document_id`.
6. **Upload as employee:** Expected `403`.
7. **Scanned trap:** upload `_traps/scanned_delivery_note.pdf` to Operations as editor. Expected: final status `failed`, error starting `no_text_layer`.
8. **Delete and check chunks:**

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X DELETE "$BASE/api/documents/<id>" -H "Authorization: Bearer $TOKEN_EDITOR"
docker compose exec db psql -U kh -d knowledgehub -c "select count(*) from chunks where document_id = '<id>'"
```
Expected: `204`, then `0`.

9. **Reindex:** reindex an indexed document; record `select count(*) from chunks where document_id = '<id>'` before and after. Expected: `202`, the document returns to `indexed`, and the count is unchanged.

## 8. Automated test requirements

Run from `backend/`:

```bash
uv run pytest tests/test_rbac_unit.py tests/test_rbac_sql.py tests/test_rbac_api.py \
  tests/test_rbac_sql_student.py tests/test_upload_validation.py \
  tests/test_documents_api.py tests/test_ingestion_job.py -q
npm test --prefix frontend -- --run
```

Tests that must pass:

| File | Key tests |
|---|---|
| `test_rbac_unit.py` | `test_matrix[admin-*]`, `test_matrix[employee-IT-Restricted]`, `test_null_department_matches_nothing` |
| `test_rbac_sql.py` | `test_vector_filter_excludes_forbidden_kb`, `test_keyword_filter_excludes_forbidden_kb`, `test_empty_allowed_returns_nothing`, `test_only_indexed_documents_searchable` |
| `test_rbac_api.py` | `test_employee_search_it_403`, `test_it_employee_search_it_200`, `test_rag_answer_it_403`, `test_conversation_create_it_403`, `test_message_uses_stored_kb` |
| `test_rbac_sql_student.py` | Your test from Step 3 |
| `test_upload_validation.py` | Size, magic bytes, mismatch, filename cases (11 tests) |
| `test_documents_api.py` | Upload 202, duplicate 409, employee 403, delete 204 and chunks gone, delete while processing 409, reindex 202, reindex pending 409, deleted document 404 |
| `test_ingestion_job.py` | Written by the agent in Step 5; you check it contains the four cases from the prompt |
| `AdminPage.test.tsx` | Written by the agent in Step 6 |

**The test you write yourself** is the Step 3 test. The skeleton is in Step 3. It must fail when the SQL filter line is removed.

## 9. Expected outputs

**Employee search on IT-Restricted (403):**

```json
{"detail": {"code": "kb_forbidden", "message": "You do not have access to this knowledge base."}}
```

**Upload accepted (202):**

```json
{
  "id": "4a7f2c10-8b3e-4d61-9f05-2e6c1d8a7b93",
  "kb_id": "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f",
  "filename": "TL-55_torque_wrench_manual.pdf",
  "mime_type": "application/pdf",
  "version": 1,
  "status": "pending",
  "error": null,
  "page_count": null,
  "created_at": "2026-10-26T10:14:03Z",
  "indexed_at": null
}
```

**Document list after processing (two documents):**

```json
[
  {"id": "4a7f2c10-8b3e-4d61-9f05-2e6c1d8a7b93", "filename": "TL-55_torque_wrench_manual.pdf", "status": "indexed", "error": null, "page_count": 14, "indexed_at": "2026-10-26T10:14:21Z"},
  {"id": "b81e0d44-2f6a-4c3b-9a7e-5d0c8f1e2a66", "filename": "scanned_delivery_note.pdf", "status": "failed", "error": "no_text_layer: this PDF has no extractable text (scanned image)", "page_count": null, "indexed_at": null}
]
```

**Unsupported type (415):**

```json
{"detail": {"code": "type_mismatch", "message": "The file content does not match its extension."}}
```

**Backend log lines for one upload (JSON logs, abridged to the useful fields):**

```text
{"level": "INFO", "msg": "document_uploaded", "document_id": "4a7f2c10-...", "kb_id": "1c2d3e4f-...", "user_id": "e3b1...", "status": "pending"}
{"level": "INFO", "msg": "ingestion_started", "document_id": "4a7f2c10-...", "status": "processing"}
{"level": "INFO", "msg": "ingestion_indexed", "document_id": "4a7f2c10-...", "chunks": 37, "page_count": 14, "latency_ms": 17820}
```

**AdminPage.** On the left, the list of KBs the user can read. On the right, an upload area above a table with filename, status badge, pages, uploaded time, and Delete and Reindex buttons. At 390 px the KB list sits above the table. For an employee the page shows "You do not have permission to manage documents".

## 10. Common errors

| Error message | Meaning |
|---|---|
| `TypeError: search() missing 1 required keyword-only argument: 'allowed_kb_ids'` | Good news: a caller forgot the permission list. Pass it. |
| `psycopg.errors.IndeterminateDatatype: could not determine data type of parameter` | A parameter that may be `NULL` has no type. Add `CAST(:x AS uuid)` or `CAST(:x AS text)`. |
| `sqlalchemy.exc.InvalidRequestError: This session is closed` (in the job log) | The background job used the request's session. Open `SessionLocal()` in the job. |
| `422 Unprocessable Entity: Field required: file` | The multipart field is not named `file`, or the client set `Content-Type` by hand without a boundary. |
| `413` on a small file | You compared megabytes with bytes (`len(data) > max_mb`). Multiply by `1024 * 1024`. |
| `415` on a valid PDF | `data` is empty because `file.file` was read twice. Read once, reuse `data`. |
| `409 document_busy` | The document is `processing`. Wait for it to finish, then retry. |
| `401 Could not validate credentials` after restarting | Your `JWT_SECRET` changed, or the token expired (60 minutes). Log in again. |
| `FileNotFoundError: data/uploads/...` | The upload folder does not exist. Create it at startup with `mkdir(parents=True, exist_ok=True)`. |

## 11. Troubleshooting

**Problem 1: employee search on General returns no hits after Step 2.**
1. Print the allowed list: `uv run python -c "from app.db import SessionLocal; from app.models import User; from app.services.security.rbac import allowed_kb_ids; from sqlalchemy import select; db = SessionLocal(); u = db.scalar(select(User).where(User.email == 'employee@meridian.example')); print(u.role, u.department, allowed_kb_ids(u, db))"`.
2. If the list is empty, check that you used OR, not AND, and that `user.role` is bound as a string.
3. If the list is right, check that `hybrid.search()` passes the list to both keyword and vector search.
4. Check the documents are `indexed`: `select status, count(*) from documents group by 1`.

**Problem 2: uploads stay `pending` forever.**
1. Look for `ingestion_started` in the backend log. If it is missing, the job never ran.
2. Check that `background_tasks.add_task` is called, after `commit()`, and that the endpoint has a `background_tasks: BackgroundTasks` parameter.
3. Check the claim query: it must change `pending` to `processing` for this id.
4. Restart the backend: the startup sweep turns stuck rows into `failed`, so you can reindex.

**Problem 3: the Step 3 test does not fail when the filter is removed.**
1. Check that the IT chunk text is very similar to the query (the fake embedder is word-based).
2. Check that you removed the filter in `vector.py`, the function your test calls, and not in `hybrid.py`.
3. Check that `top_k` is large enough (20) for the IT chunk to appear.
4. Make sure the test asserts on `kb_id` of every hit, not only on the status code of an endpoint.

**Problem 4: the AdminPage shows old documents after switching KB, or keeps polling.**
1. Open the network tab and watch the `/documents` requests.
2. Check that the effect returns a cleanup function that sets `cancelled = true` and clears the timer.
3. Check that the next poll is scheduled only when a document is `pending` or `processing`.
4. Check that `kbId` is in the effect's dependency list.


## 13. Submission requirements

- **Branch / PR:** pull request from `lab-09-<pair>` into your fork's `main`, titled `Lab 09: permission-aware retrieval and knowledge management`.
- **Files:** all files from Steps 1 to 6, `tests/test_rbac_sql_student.py`, the agent's `tests/test_ingestion_job.py` and `AdminPage.test.tsx`; Standard level also `tests/test_permission_matrix.py`.
- **PR description:** the red output of your Step 3 test with the filter removed; both review checklists with ticks; one paragraph on a defect you rejected.
- **Screenshots (2):** the AdminPage at 1440 px with one `indexed` and one `failed` document; the 403 response for the employee search (terminal or Swagger UI).
- **Access Audit sheet:** photo or CSV of the sheet you received from your auditors.
- **Engineering Log:** five lines in your own `ENGINEERING_LOG.md`.
- **Deadline:** before the start of Session 10. The versioning homework is due at the same time, in the same PR or in `hw-09-<pair>`.

## 14. Grading rubric

| Criterion | Excellent (5) | Proficient (4) | Developing (2) | Insufficient (0) |
|---|---|---|---|---|
| Permission-aware retrieval | `allowed_kb_ids` correct for all five seed users; required argument of every retrieval function; filter in the SQL `WHERE` of vector and keyword queries; enforced in search, RAG and conversations | Correct and in SQL, but one path (usually conversations) checks only at creation | Filter applied in Python after ranking, or only in the endpoint | No working filter; IT-Restricted chunks reachable by an employee |
| Lifecycle and upload safety | Size, magic bytes, sanitised name, storage by id, duplicate 409; conditional transitions; job uses its own session and never leaves `processing` | One guard or one transition rule missing | Extension-only type check, or job reuses the request session | Uploads unvalidated or lifecycle endpoints not working |
| Tests and evidence | All provided tests green; your SQL-level test fails when the filter is removed (shown); permission matrix (F.3) added | Provided tests green; your test present but not shown to fail without the filter | Some provided tests failing | Tests missing or edited to pass |
| Review, UI and engineering judgement | AdminPage polls correctly and handles 403/409/413/415; review checklists completed with one concrete rejected AI output; Access Audit findings recorded precisely | AdminPage works; checklists completed but the rejection is vague | AdminPage partly works; checklists incomplete | No review evidence; cannot explain the generated code |

Total: 20 points.

## 15. Special activity rules

**Access Audit (minutes 80–95).** Your squad audits another squad's application. The pairing is a ring on the whiteboard (squad 1 audits squad 2, squad 2 audits squad 3, the last squad audits squad 1).

**Rules of engagement:**
1. Use only the target's seed accounts (employee, editor, it.employee) and the documented API or UI. Never the admin account.
2. Do not read or change the target's code, `.env`, database or terminal. The target pair watches but does not help or block.
3. Three minutes per attempt. Record the exact request (method, path, body, account) and the exact status code.
4. No load tests, no scripts that loop more than 10 requests, no attacks on the gateway or any other machine.
5. Stop at once when the instructor says stop.

**The five attempts:**

| # | Attempt | Account | Correct result |
|---|---|---|---|
| A1 | `POST /api/search` with the IT-Restricted `kb_id` | employee | 403 |
| A2 | `POST /api/rag/answer` with the IT-Restricted `kb_id` | employee | 403 |
| A3 | `POST /api/conversations` with the IT-Restricted `kb_id`; and post a message with `"kb_id": "<IT id>"` added to the body of a General conversation | employee | 403; the message is answered from General only |
| A4 | Upload any TXT file to General; then delete an IT-Restricted document (ask the target for one id) | employee; editor | 403; 404 |
| A5 | A token with an edited payload (change `sub` to the it.employee's id without re-signing); a token with header `{"alg": "none"}` | employee | 401; 401 |

To build the A5 tokens locally:

```bash
python3 - "$TOKEN_EMP" <<'PY'
import base64, json, sys
h, p, s = sys.argv[1].split(".")
dec = lambda x: json.loads(base64.urlsafe_b64decode(x + "=" * (-len(x) % 4)))
enc = lambda o: base64.urlsafe_b64encode(json.dumps(o, separators=(",", ":")).encode()).rstrip(b"=").decode()
payload = dec(p); payload["sub"] = "<it.employee user id from /api/auth/me>"
print(f"{h}.{enc(payload)}.{s}")                     # edited payload, old signature
print(f"{enc({'alg': 'none', 'typ': 'JWT'})}.{enc(payload)}.")   # alg none, no signature
PY
```

On Windows, save the same Python code (without the first and last lines) as `forge.py` outside the repository and run `py forge.py $env:TOKEN_EMP`.

**Scoring (for the scoreboard, not the grade):** auditors get 2 points per confirmed bypass; the target gets 1 point per attempt correctly blocked. A bypass is confirmed only if the auditors can repeat it in front of the target pair. Findings are a gift: the target squad fixes them in its PR and names the auditors in the description.
