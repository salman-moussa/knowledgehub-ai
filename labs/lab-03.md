# Lab 03 — Ingestion Pipeline: Clean, Chunk, Label

## 1. Lab overview

**Scenario.** Meridian Supply Co.'s HR, product and operations teams want KnowledgeHub to answer questions from their own documents: the employee handbook, the leave policy, the HX-200 respirator manual, the product catalogue, the warehouse procedures. Before anything can be searched, every document must become clean, labelled chunks. Some files in the share are broken: a scanned delivery note, a damaged PDF. Your pipeline must report those honestly instead of hiding them.

**Objective.** You generate the format extractors with an AI coding agent and review them. You hand-write the cleaning rules (`clean.py`) and a recursive chunker with a token budget, overlap and page metadata (`chunk.py`). Then you ingest six documents and three trap files into PostgreSQL and inspect the result with SQL.

**Duration.** 35 minutes in class. If steps 7–9 are not finished, finish them before Session 4 (about 20 minutes).

**Pair roles.** Driver types; navigator reads the failing test aloud, checks the skeleton comments, and watches the clock. Swap at minute 65 (when `chunk.py` starts).

**Done looks like:**
- `uv run pytest tests/test_clean.py tests/test_chunk.py tests/test_extract.py -q` is green.
- The `documents` table shows six lab documents `indexed`, the scanned and corrupted PDFs `failed` with clear codes, and the injection note `indexed`.
- No chunk is larger than 600 tokens, and every PDF chunk has a page range.

## 2. Required software

| Software | Check command | Expected |
|---|---|---|
| Git | `git --version` | any recent version |
| uv | `uv --version` | prints a version |
| Docker Desktop (running) | `docker compose ps` | `db` service `running (healthy)` |
| AI coding agent | `claude --version` or `codex --version` | prints a version |
| A PDF viewer | open any PDF | renders |

All Python packages (PyMuPDF, python-docx, tiktoken, SQLAlchemy, psycopg, pytest) are already in `backend/pyproject.toml`. Run `uv sync` in `backend/` after switching branch.

> **Note:** PyMuPDF is licensed AGPL-3.0 (or commercial). That is fine for this course. If you ever ship this code commercially, either comply with the AGPL or switch to `pypdf` (BSD-3).

## 3. Initial project state

**Branch.** Start from the Session 3 starter:

```bash
git fetch upstream
git switch -c lab-03-pair07 upstream/session-03-starter
```

Replace `pair07` with your pair name. The same commands work in PowerShell.

**What already works.** The chat backend and streaming UI from Sessions 1–2; the `documents` and `chunks` tables (migration `0003_documents_chunks`); the provided pipeline in `pipeline.py`; the dev-only route `POST /api/ingest`.

**Verify in two commands** (from `backend/`):

```bash
uv run alembic current
uv run pytest tests/test_clean.py tests/test_chunk.py -q
```

Expected: Alembic prints `0003_documents_chunks (head)`; pytest shows the clean and chunk tests failing with `NotImplementedError`. Red is correct: these tests define the lab.

## 4. Starter code structure

```text
backend/
├── app/
│   ├── api/documents.py              # dev-only POST /api/ingest (provided)
│   └── services/ingestion/
│       ├── extract.py                # TODO(lab-03) via agent: Block, ExtractedDocument, ExtractionError provided
│       ├── clean.py                  # TODO(lab-03) by hand: cleaning rules
│       ├── chunk.py                  # TODO(lab-03) by hand: split_text, _overlap_tail, merge loop
│       └── pipeline.py               # provided: hash, status, extract → clean → chunk → store
└── tests/
    ├── test_clean.py                 # provided, failing
    ├── test_chunk.py                 # provided, failing; you add one test
    ├── test_extract.py               # created by the agent in step 2
    └── test_pipeline.py              # provided (marked db)
data/corpus/meridian/                 # the six lab documents
data/corpus/meridian/_traps/          # scanned_delivery_note.pdf, corrupted_file.pdf, vendor_note_with_injection.txt
```

The shared data shape, from `extract.py` (do not change it):

```python
@dataclass(frozen=True)
class Block:
    text: str
    page: int | None = None      # 1-based PDF page; None for DOCX, TXT and CSV
    section: str | None = None   # heading text, if known
    atomic: bool = False         # True: never merge with neighbours (CSV rows)
    meta: dict[str, Any] = field(default_factory=dict)
```

## 5. Task instructions

### Step 1 — Start the agent on the extractors (minutes 45–50)

**Goal:** get the four extractors built while you read `clean.py`.

1. From the repo root, start your agent in plan mode (`claude --permission-mode plan`, or `codex`).
2. Paste prompt F1 "Format extractors with tests" from the instructor (also in `labs/prompts/lab-03-extractors.txt`).
3. Read the plan. It must list only `extract.py` and `tests/test_extract.py`. If it does not mention `settings.max_upload_mb` or encrypted PDFs, add that in your approval message.
4. Approve. While it works, both partners read the `clean.py` skeleton in step 3.

**Checkpoint:** the agent reports a plan with nine tests and two files.

### Step 2 — Review the extractor diff (minutes 50–53)

**Goal:** accept the agent's code only after checking it.

Complete the review checklist in section 6, then run:

```bash
cd backend
uv run pytest tests/test_extract.py -q
```

**Checkpoint:** `9 passed`, and `grep -n "except Exception" app/services/ingestion/extract.py` prints nothing. (PowerShell: `Select-String -Path app/services/ingestion/extract.py -Pattern "except Exception"`.)

### Step 3 — Cleaning rules (minutes 53–65, driver A)

**Goal:** implement the six small rule functions. `clean_blocks()` is provided and calls them in order.

```python
"""Cleaning rules for extracted text. TODO(lab-03): implement the marked functions."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import replace

from app.services.ingestion.extract import Block

INVISIBLE = dict.fromkeys(map(ord, "­​‌‍⁠﻿"))
PAGE_NUMBER_LINE = re.compile(
    r"^\s*(page\s+\d+(\s+of\s+\d+)?|[-–—]?\s*\d{1,4}\s*[-–—]?|\d+\s*/\s*\d+)\s*$",
    re.IGNORECASE,
)
SOFT_WRAP = re.compile(r"(?<=[^\n.!?:;])\n(?=[a-z])")
SPACES = re.compile(r"[ \t]+")
MANY_NEWLINES = re.compile(r"\n{3,}")
# TODO(lab-03): WRAPPED_HYPHEN = re.compile(...)  lowercase, hyphen, newline, lowercase


def normalise_unicode(text: str) -> str:
    """Rules 1-2: NFKC normalisation, then delete INVISIBLE characters."""
    raise NotImplementedError  # TODO(lab-03): unicodedata.normalize + str.translate


def collapse_whitespace(text: str) -> str:
    """Rule 3: SPACES -> one space, strip each line, 3+ newlines -> 2, strip ends."""
    raise NotImplementedError  # TODO(lab-03)


def _signature(line: str) -> str:
    """Digit-insensitive form so 'Page 3 of 24' and 'Page 4 of 24' match."""
    return re.sub(r"\d+", "#", line.strip().lower())


def find_repeated_edge_lines(pages: list[str], edge: int = 2, min_ratio: float = 0.5) -> set[str]:
    """Rule 4a: signatures of edge lines repeated on >= min_ratio of pages.

    Fewer than 3 pages: return an empty set. For each page take the first and
    last `edge` non-empty lines, count each signature once per page, and keep
    signatures seen on at least max(2, ceil(len(pages) * min_ratio)) pages.
    """
    raise NotImplementedError  # TODO(lab-03)


def drop_edge_lines(text: str, is_noise: Callable[[str], bool], edge: int = 2) -> str:
    """Rule 4b: remove lines where is_noise(line) is true, but only if the line is
    one of the first or last `edge` NON-EMPTY lines. Keep everything else."""
    raise NotImplementedError  # TODO(lab-03)


def dehyphenate(text: str) -> str:
    """Rule 5: 'main-\\ntenance' -> 'maintenance'; 'HX-\\n200' unchanged."""
    raise NotImplementedError  # TODO(lab-03)


def unwrap_lines(text: str) -> str:
    """Rule 6: replace each SOFT_WRAP newline with a space."""
    raise NotImplementedError  # TODO(lab-03)


def clean_blocks(blocks: list[Block]) -> list[Block]:
    """Provided. CSV rows (atomic) only get rules 1-3."""
    pages = [
        collapse_whitespace(normalise_unicode(b.text))
        for b in blocks
        if b.page is not None and not b.atomic
    ]
    repeated = find_repeated_edge_lines(pages)

    def is_noise(line: str) -> bool:
        return bool(PAGE_NUMBER_LINE.match(line)) or _signature(line) in repeated

    cleaned: list[Block] = []
    for block in blocks:
        text = collapse_whitespace(normalise_unicode(block.text))
        if not block.atomic:
            text = drop_edge_lines(text, is_noise)
            text = collapse_whitespace(unwrap_lines(dehyphenate(text)))
        if text:
            cleaned.append(replace(block, text=text))
    return cleaned
```

Instructions:
1. Run one test at a time: `uv run pytest tests/test_clean.py -q -x`.
2. Implement in the order of the file. Every function is two to eight lines.
3. Before moving on, the navigator reads each regular expression aloud in plain English.

> **Tip:** In `drop_edge_lines`, first build the list of indexes of non-empty lines, then the set of edge indexes from its first and last `edge` entries.

**Checkpoint:**

```text
.........                                                                [100%]
9 passed in 0.05s
```

### Step 4 — Recursive splitter (minutes 65–70, driver B)

**Goal:** implement `split_text`. Swap drivers now.

```python
def split_text(text: str, max_tokens: int, separators: list[str] = SEPARATORS) -> list[str]:
    """Split text into pieces of at most max_tokens, preferring earlier separators.

    1. If text fits, return [text].
    2. If no separators are left, return _hard_split(text, max_tokens).
    3. Split on separators[0]. If that gives one part, retry with separators[1:].
    4. Re-attach the separator to every part except the last (no text lost).
    5. Skip parts that are only whitespace; recurse on each other part with
       separators[1:] and collect the results.
    """
    raise NotImplementedError  # TODO(lab-03)
```

`SEPARATORS = ["\n\n", "\n", ". ", " "]`, `count_tokens()` and `_hard_split()` are provided at the top of `chunk.py`.

**Checkpoint:** `uv run pytest tests/test_chunk.py -q -k "split or hard"` passes.

### Step 5 — Merge loop with overlap and metadata (minutes 70–78)

**Goal:** turn pieces into chunks. `_to_pieces()` (phase 1) and `_make_chunk()` (computes content, token count, page range, section, metadata) are provided. You write `_overlap_tail` and the loop.

```python
def _overlap_tail(pieces: list[Piece], overlap_tokens: int) -> list[Piece]:
    """Walk backwards from the last piece, collecting whole pieces while the total
    stays <= overlap_tokens. Return them in original order. Build a new list."""
    raise NotImplementedError  # TODO(lab-03)


def chunk_blocks(
    blocks: list[Block],
    max_tokens: int = DEFAULT_MAX_TOKENS,          # 600
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,  # 90
    base_metadata: dict[str, Any] | None = None,
) -> list[Chunk]:
    if not 0 <= overlap_tokens <= max_tokens // 2:
        raise ValueError("overlap_tokens must be between 0 and max_tokens // 2")
    base = base_metadata or {}
    piece_tokens = overlap_tokens or max_tokens   # pieces small enough to fill the overlap
    chunks: list[Chunk] = []
    current: list[Piece] = []

    def size(ps: list[Piece]) -> int:
        return sum(p.tokens for p in ps)

    for piece in _to_pieces(blocks, max_tokens, piece_tokens):
        # TODO(lab-03) 1: atomic piece -> flush `current` (if any) as a chunk,
        #                 then emit the piece as its own chunk, reset, continue.
        # TODO(lab-03) 2: heading_break = piece.starts_section and
        #                 size(current) >= MIN_TOKENS_BEFORE_HEADING_BREAK
        # TODO(lab-03) 3: if current is non-empty and (heading_break or the piece
        #                 would push size over max_tokens): flush current, then
        #                 start the next chunk empty after a heading break,
        #                 otherwise with _overlap_tail(current, overlap_tokens).
        # TODO(lab-03) 4: append the piece to current.
        raise NotImplementedError
    if current:
        chunks.append(_make_chunk(len(chunks), current, base))
    return chunks
```

> **Warning:** Check the budget **before** appending. Checking after is the most common bug and produces chunks of 610–650 tokens.

**Checkpoint:**

```text
..........                                                               [100%]
10 passed in 0.41s
```

### Step 6 — Write your own test (after the checkpoint, or as part of finishing)

Add this test to `tests/test_chunk.py` and complete it. It must fail if you delete the heading-break rule.

```python
def test_overlap_never_crosses_heading_break() -> None:
    intro = "The respirator protects against dust and paint spray. " * 12
    text = intro + "\n\n## 4.2 Filter selection\n\nUse the A2 cartridge for paint spray."
    chunks = chunk_blocks([Block(text=text, page=7)], max_tokens=600, overlap_tokens=90)
    # TODO: assert there are exactly two chunks
    # TODO: assert the second chunk starts with "## 4.2 Filter selection"
    # TODO: assert no sentence of the intro appears in the second chunk
    # TODO: assert chunks[1].section == "4.2 Filter selection"
```

**Checkpoint:** the test passes; comment out the heading rule and it fails; restore the rule.

### Step 7 — Ingest the six lab documents (minutes 78–80)

From `backend/` (forward slashes work in PowerShell too):

```bash
uv run python -m app.services.ingestion.pipeline ../data/corpus/meridian/hr/employee_handbook_v3.pdf ../data/corpus/meridian/hr/leave_policy_2026.docx ../data/corpus/meridian/hr/remote_work_policy.txt --kb General
uv run python -m app.services.ingestion.pipeline ../data/corpus/meridian/products/HX-200_respirator_manual.pdf ../data/corpus/meridian/products/product_catalog_2026.csv --kb Products
uv run python -m app.services.ingestion.pipeline ../data/corpus/meridian/operations/warehouse_procedures.pdf --kb Operations
```

**Checkpoint:** one `[ok]` line per file with `status=indexed` (sample in section 9).

### Step 8 — Ingest the three trap files

```bash
uv run python -m app.services.ingestion.pipeline ../data/corpus/meridian/_traps/scanned_delivery_note.pdf ../data/corpus/meridian/_traps/corrupted_file.pdf ../data/corpus/meridian/_traps/vendor_note_with_injection.txt --kb General
```

**Checkpoint:** two `[failed]` lines with codes `no_text_layer` and `parse_error`; the injection note is `indexed`. That is correct: ingestion stores text faithfully. Defences against injected instructions come in Sessions 5 and 10. Session 4 resets the database before loading the shared embeddings, so this file will not pollute later labs.

### Step 9 — Inspect with SQL

Open psql in the database container:

```bash
docker compose exec db psql -U kh -d knowledgehub
```

Run:

```sql
SELECT filename, status, page_count, split_part(error, ':', 1) AS error_code
FROM documents ORDER BY filename;

SELECT d.filename, count(*) AS chunks, min(c.token_count) AS min_tok,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY c.token_count) AS median_tok,
       max(c.token_count) AS max_tok
FROM chunks c JOIN documents d ON d.id = c.document_id
GROUP BY d.filename ORDER BY d.filename;

SELECT c.chunk_index, c.page_start, c.page_end, c.section, left(c.content, 80)
FROM chunks c JOIN documents d ON d.id = c.document_id
WHERE d.filename = 'HX-200_respirator_manual.pdf'
ORDER BY c.chunk_index LIMIT 8;
```

**Checkpoint:** `max_tok` is 600 or less for every document; at least one HX-200 chunk has `page_end > page_start`.

## 6. AI-assisted development instructions

Only step 1 uses the agent. `clean.py` and `chunk.py` are hand-written: you must be able to explain every line in an explain-your-diff check. Do not paste them into an agent. You may ask an agent to explain a Python feature (for example "what does a lookbehind do?") and record that in your log.

**Prompt:** instructor prompt F1, "Format extractors with tests".

**Review checklist (complete before accepting the diff):**
- [ ] `git status` shows only `extract.py` and `tests/test_extract.py` changed.
- [ ] No `except Exception` in `extract.py`; only specific library exceptions are caught, converted with `raise ... from exc`.
- [ ] Every `pymupdf.open()` and `open()` is inside a `with` block.
- [ ] CSV is read with `open(path, newline="", encoding="utf-8-sig")` and `csv.DictReader` over the file object, not `read()` or `splitlines()`.
- [ ] The size check uses `settings.max_upload_mb` and runs before the file is opened.
- [ ] PDF pages are 1-based (`page.number + 1`).
- [ ] Scanned detection: no page with 20 or more non-whitespace characters raises `no_text_layer`.
- [ ] Error messages use `path.name`, never a full path.
- [ ] `tests/test_extract.py` uses the real trap files for the PDF failure tests.
- [ ] You can explain what each extractor returns for its format.

Record one thing you rejected or corrected in `ENGINEERING_LOG.md`.

## 7. Manual verification steps

1. **Idempotency.** Run the step 7 Products command again. Expected: both files print `status=unchanged` in a few milliseconds.
2. **Dev route.** Start the backend (`uv run uvicorn app.main:app --reload --port 8000`), open `http://localhost:8000/docs`, run `POST /api/ingest` with `{"path": "data/corpus/meridian/hr/remote_work_policy.txt", "kb_name": "General"}`. Expected: `"status": "unchanged"`.
3. **Path guard.** Same route with `{"path": "../../etc/passwd", "kb_name": "General"}`. Expected: HTTP 400 with `{"detail": {"code": "invalid_path", "message": "path must be inside data/corpus"}}`.
4. **Page check.** Pick one HX-200 chunk from step 9, open the PDF at `page_start`, and confirm the first sentence of the chunk is on that page.
5. **Part numbers.** `SELECT count(*) FROM chunks WHERE content LIKE '%HX200%';` returns 0, and the same query with `'%HX-200%'` returns more than 0.

## 8. Automated test requirements

| Test file | Tests that must pass |
|---|---|
| `tests/test_clean.py` | `test_nfkc_normalises_ligatures_and_nbsp`, `test_removes_soft_hyphen_and_zero_width`, `test_collapse_whitespace`, `test_removes_page_number_lines_at_edges_only`, `test_removes_repeated_headers_and_footers`, `test_dehyphenates_wrapped_words`, `test_keeps_part_number_hyphens`, `test_unwraps_soft_line_breaks`, `test_csv_rows_keep_newlines` |
| `tests/test_chunk.py` | `test_short_text_is_one_chunk`, `test_chunks_respect_token_budget`, `test_overlap_repeats_tail_of_previous_chunk`, `test_zero_overlap_loses_no_words`, `test_page_range_across_pages`, `test_heading_starts_new_chunk_and_sets_section`, `test_atomic_rows_never_merged`, `test_chunk_index_is_sequential`, `test_hard_split_for_unbreakable_text`, `test_rejects_overlap_over_half_budget`, and your `test_overlap_never_crosses_heading_break` |
| `tests/test_extract.py` | the nine tests from prompt F1 |
| `tests/test_pipeline.py` (needs Docker) | `test_trap_files_marked_failed`, `test_reingest_same_file_is_idempotent` |

Commands:

```bash
uv run pytest tests/test_clean.py tests/test_chunk.py tests/test_extract.py -q
uv run pytest -m db tests/test_pipeline.py -q
```

## 9. Expected outputs

Pipeline output (example from the reference solution; your chunk counts may differ by one or two):

```text
[ok]     employee_handbook_v3.pdf          kb=General     pages=18  chunks=24  status=indexed
[ok]     leave_policy_2026.docx            kb=General     pages=-   chunks=6   status=indexed
[ok]     remote_work_policy.txt            kb=General     pages=-   chunks=3   status=indexed
[ok]     HX-200_respirator_manual.pdf      kb=Products    pages=24  chunks=31  status=indexed
[ok]     product_catalog_2026.csv          kb=Products    pages=-   chunks=60  status=indexed
[ok]     warehouse_procedures.pdf          kb=Operations  pages=16  chunks=21  status=indexed
[failed] scanned_delivery_note.pdf         kb=General     error=no_text_layer: No text layer found on any of 2 pages; the PDF looks scanned. OCR is not supported in this course version.
[failed] corrupted_file.pdf                kb=General     error=parse_error: PDF could not be parsed (damaged or not a PDF).
[ok]     vendor_note_with_injection.txt    kb=General     pages=-   chunks=1   status=indexed
```

`POST /api/ingest` response:

```json
{
  "document_id": "6f1c2a9e-3b47-4f0a-9d7e-2c5b8e41a0d3",
  "filename": "remote_work_policy.txt",
  "status": "unchanged",
  "chunk_count": 3,
  "error": null
}
```

One CSV chunk (`product_catalog_2026.csv`, `chunk_index` 0, `metadata.row` = 1):

```text
sku: HX-200
name: HX-200 Half-Mask Respirator
category: Respiratory protection
description: Reusable half mask with twin bayonet filter connectors.
```

## 10. Common errors

| Error message | Meaning |
|---|---|
| `NotImplementedError` in a test | A `TODO(lab-03)` function is not written yet. |
| `RecursionError: maximum recursion depth exceeded` | `split_text` recurses with the same separator list instead of `separators[1:]`. |
| `AssertionError: 6xx > 600` in the budget test | The budget is checked after appending the piece. |
| `ValueError: overlap_tokens must be between 0 and max_tokens // 2` | You passed `--overlap` larger than half of `--max-tokens`. |
| `ExtractionError` with code `too_large` | The file exceeds `MAX_UPLOAD_MB`. |
| `status=unchanged` when you expected new chunks | Same file bytes already indexed in that KB; use `--force` to re-chunk. |
| `relation "chunks" does not exist` | Migrations not applied: `uv run alembic upgrade head`. |
| `could not connect to server` / `connection refused` | The `db` container is not running. |
| `ModuleNotFoundError: No module named 'pymupdf'` | Environment not synced: `uv sync`. |

## 11. Troubleshooting

**1. Chunks exceed 600 tokens.**
1. In the failing test, print `[c.token_count for c in chunks]`.
2. In the loop, check the order: the `if current and (... size(current) + piece.tokens > max_tokens)` test must come before `current.append(piece)`.
3. Check that the overlap tail is assigned to `current` (so it counts toward the next chunk's size).

**2. PDF chunks have `page_start` NULL.**
1. Run `SELECT page_start, count(*) FROM chunks c JOIN documents d ON d.id = c.document_id WHERE d.mime_type = 'application/pdf' GROUP BY 1;`.
2. If all NULL, print `extract(Path(...)).blocks[0].page` for the PDF; it must be `1`. If it is `None`, the agent's PDF extractor does not set `page`; fix and re-review.
3. Re-ingest with `--force`.

**3. Headers like "Meridian Supply Co. · HX-200 Manual · Rev C" still appear in chunks.**
1. Check that the document has at least 3 pages (the rule needs 3).
2. Print `find_repeated_edge_lines(pages)` for the pages; the header's signature must be in the set.
3. If the header is the third non-empty line of the page, the `edge=2` window misses it. Record it on your autopsy sheet; changing `edge` is an Advanced task with a test.

**4. The scanned PDF shows `indexed` with 0 chunks.**
1. Run `SELECT filename, status, error FROM documents WHERE filename LIKE 'scanned%';`.
2. If `indexed`, your extractor returned empty blocks instead of raising. Ask the agent for the `no_text_layer` rule from prompt F1, review it, and re-ingest with `--force`.
3. Confirm `pipeline.py` is unchanged: `git diff upstream/session-03-starter -- backend/app/services/ingestion/pipeline.py` prints nothing.


## 13. Submission requirements

- **Branch:** `lab-03-<pair>` (for example `lab-03-pair07`) pushed to your fork; open a PR into your fork's `main` titled "Lab 03: ingestion pipeline".
- **Files:** `clean.py`, `chunk.py`, `extract.py`, `tests/test_extract.py`, your new test in `tests/test_chunk.py`, `experiments/chunking.md` (homework).
- **Screenshots:** the step 9 query output (documents and chunk statistics); a photo of your completed Chunk Autopsy sheet.
- **Engineering log:** the Session 3 entry (what I built, one decision and why, one AI output I rejected or corrected, one bug and its cause, one open question).
- **Deadline:** before the start of Session 4.

## 14. Grading rubric

| Criterion | Exemplary (5) | Proficient (3–4) | Developing (1–2) | Missing (0) |
|---|---|---|---|---|
| Cleaning rules | All rules implemented, all `test_clean.py` tests pass, each rule explained with an example, part numbers survive | All tests pass; explanations partial | Some rules missing or over-cleaning breaks codes | No working cleaner |
| Chunker | Budget, overlap, heading rule, atomic rows and page ranges all correct; own test is meaningful | Tests pass; own test trivial or missing edge case | Budget works but overlap or metadata wrong | No working chunker |
| Pipeline run and failure handling | Nine files with correct statuses and clear error codes; agent diff reviewed with a completed checklist | Correct statuses; checklist incomplete | Some traps indexed as empty or errors unclear | Pipeline not run |
| Engineering practice | Autopsy sheet completed with one rule change proposed; log entry names a rejected AI output; clean commits | Sheet and log present but thin | Sheet or log missing | Neither present |

Total: 20 points.
