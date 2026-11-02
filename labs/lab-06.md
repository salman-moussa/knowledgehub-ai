# Lab 06 — RAG Retrieval Tournament

## 1. Lab overview

**Scenario:** Meridian Supply Co.'s product support team searches by part number all day ("TL-55 calibration interval", "SH-9 inspection"), while HR and sales staff ask in plain language ("how many leave days can I move to next year?"). In Lab 5 you saw answers fail because the right chunk never reached the model. Meridian wants one retriever that serves both groups, and it wants proof, not opinions.

**Objective:** Build keyword search and hybrid search with Reciprocal Rank Fusion, tune your configuration on the development questions, freeze it, and compete on 30 held-out questions that only the instructor has.

**Duration:** 50 minutes (minutes 45–95 of the session).

**Squad roles:** A squad is two pairs (four students). Pair A builds keyword search; pair B builds hybrid fusion. Inside each pair, driver and navigator swap at each step. For the tuning phase, choose a **tester** (runs the evaluations), a **reporter** (keeps the experiment table and writes the winning-change note), and two **analysts** (read the misses and propose the next change).

**What "done" looks like:**
- `uv run pytest tests/test_keyword.py tests/test_hybrid.py -q` passes on your squad branch.
- `eval/EXPERIMENTS.md` shows at least three dev runs, each changing one variable.
- `eval/configs/squad-NN.json` is committed, pushed and its commit hash posted by minute 82.
- Your squad appears on the leaderboard and can explain why its configuration works.

> **Note:** Your lab grade does not depend on your leaderboard position. It depends on correct code, honest experiments and following the rules in Section 15.

## 2. Required software

Same as Lab 5: Git, uv, Python, Docker Desktop with the `db` container, an editor, and Claude Code or Codex CLI. `psql` is useful for Step 1. The gateway is only needed for live `/api/search` calls and the Advanced reranker; evaluation runs use cached question vectors.

## 3. Initial project state

The squad works on one branch named after its lead pair, `lab-06-<pair>` (for example `lab-06-pair-03`). One member of the lead pair creates it; the others fetch it.

```bash
git fetch upstream
git switch -c lab-06-<pair> upstream/session-06-starter
git push -u origin lab-06-<pair>
```

The other three members (PowerShell is identical):

```bash
git fetch <squad-fork-remote>
git switch lab-06-<pair>
```

**What already works:** everything from Lab 5; `vector.search()` now also fills `vector_score` and `vector_rank`; `RetrievalConfig` in `app/schemas.py`; the evaluation runner; profile loading; `hybrid.retrieve()`, which dispatches to vector, keyword or hybrid search from a config.

**Verify in two commands (in `backend/`):**

```bash
uv run python scripts/load_profile.py c600
uv run python ../eval/run_retrieval_eval.py --config ../eval/configs/baseline.json --split dev --query-cache ../data/cache/eval_queries_768.parquet --brief
```

Expected: `Loaded profile c600 ...` and a baseline line with `Hit@5 0.767  MRR@10 0.637` (your numbers may differ slightly if the embedding model was remapped).

## 4. Starter code structure

```text
backend/
├── app/
│   ├── schemas.py                    # SearchHit (+ vector_score, vector_rank, keyword_rank), RetrievalConfig
│   └── services/retrieval/
│       ├── vector.py                 # Lab 4, now fills vector_score and vector_rank
│       ├── keyword.py                # TODO(lab-06): KEYWORD_SQL, to_query_text(), search()   <- pair A
│       ├── hybrid.py                 # TODO(lab-06): rrf_scores(), search(); retrieve() provided <- pair B
│       ├── rerank.py                 # empty; Advanced only
│       └── context.py                # Lab 5, unchanged
├── scripts/load_profile.py           # loads c300 / c600 / c900 chunks + vectors from data/cache/profiles/
└── tests/
    ├── test_keyword.py               # failing: defines pair A's work
    └── test_hybrid.py                # failing: defines pair B's work
eval/
├── run_retrieval_eval.py             # PROTECTED. Metrics, report, --split, --query-cache, --only, --show-hits
├── configs/baseline.json             # vector, c600, candidate_k 20
└── EXPERIMENTS.md                    # your experiment table (create it)
data/
├── eval/retrieval_eval.jsonl         # PROTECTED. 30 dev questions
├── eval/retrieval_eval_extra.jsonl   # PROTECTED. Reviewed peer questions from Lab 5 homework
└── cache/                            # PROTECTED. profiles/c300|c600|c900.parquet, eval_queries_768.parquet
```

## 5. Task instructions

### Step 1 — Pair A: keyword search (hand-written, minutes 47–60)

**Goal:** A PostgreSQL full-text retriever with two matching modes.

**Instructions:** Complete `app/services/retrieval/keyword.py`:

```python
from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import SearchHit

_WORD = re.compile(r"\w[\w-]*")   # keeps codes like TL-55 and MER-HR-014 together

KEYWORD_SQL = text(
    """
    -- TODO(lab-06): select chunk_id, document_id, filename, page_start, page_end, section,
    -- content and ts_rank_cd(c.tsv, q, 32) AS score
    -- FROM chunks c JOIN documents d, CROSS JOIN websearch_to_tsquery('english', :query) AS q
    -- WHERE: the KB, indexed documents only, and c.tsv @@ q
    -- ORDER BY score DESC, then c.id for a deterministic order; LIMIT :top_k
    """
)


def to_query_text(question: str, match: Literal["any", "all"]) -> str:
    """'all': pass the question as typed (websearch syntax, AND between words).
    'any': join the words with ' or ' so a chunk needs only some of them."""
    # TODO(lab-06)
    raise NotImplementedError("TODO(lab-06)")


def search(
    db: Session,
    query: str,
    kb_id: UUID,
    top_k: int = 10,
    *,
    match: Literal["any", "all"] = "any",
) -> list[SearchHit]:
    # TODO(lab-06): build the query text; return [] if it is blank;
    # execute KEYWORD_SQL with bound parameters; set keyword_rank = 1, 2, 3, ...
    raise NotImplementedError("TODO(lab-06)")
```

Try your SQL in `psql` first with a literal question, then move it into `KEYWORD_SQL` with `:query`, `:kb_id` and `:top_k`.

> **Warning:** The question text must only ever reach the database as the bound parameter `:query`. Never build SQL with an f-string, `%` or `format()`.

**Checkpoint:**

```text
$ uv run pytest tests/test_keyword.py -q
......                                                                   [100%]
6 passed in 0.84s
```

### Step 2 — Pair B: Reciprocal Rank Fusion (hand-written, minutes 47–60)

**Goal:** Fuse the vector and keyword rankings with weighted RRF, k = 60.

**Instructions:** Complete `rrf_scores()` and `search()` in `app/services/retrieval/hybrid.py`. `retrieve()` below them is provided; do not change it.

```python
RRF_K = 60


def rrf_scores(
    rankings: list[list[int]], weights: list[float] | None = None, k: int = RRF_K
) -> dict[int, float]:
    """rankings: lists of chunk ids, best first. Score = sum of weight / (k + rank), rank from 1.
    Raise ValueError if the number of weights differs from the number of rankings."""
    # TODO(lab-06)
    raise NotImplementedError("TODO(lab-06)")


def search(
    db: Session,
    query: str,
    kb_id: UUID,
    top_k: int = 10,
    *,
    candidate_k: int = 20,
    w_vector: float = 1.0,
    w_keyword: float = 1.0,
    keyword_match: Literal["any", "all"] = "any",
) -> list[SearchHit]:
    # TODO(lab-06):
    # 1. vec = vector.search(db, query, kb_id, top_k=candidate_k)
    # 2. kw = keyword.search(db, query, kb_id, top_k=candidate_k, match=keyword_match)
    # 3. scores = rrf_scores([...ids of vec...], [...ids of kw...]], weights=[w_vector, w_keyword])
    # 4. order chunk ids by (-score, chunk_id); keep top_k
    # 5. return one SearchHit per id (model_copy) with score = RRF score, and
    #    vector_score, vector_rank, keyword_rank taken from the input lists (None if absent)
    raise NotImplementedError("TODO(lab-06)")
```

Check your understanding on paper first: vector ids [1, 2, 3] and keyword ids [3, 4, 1] give chunk 1 = 1/61 + 1/63 = 0.03227, chunk 3 = 0.03227, chunks 2 and 4 = 0.01613. Order: 1, 3, 2, 4.

**Checkpoint:**

```text
$ uv run pytest tests/test_hybrid.py -q
.......                                                                  [100%]
7 passed in 0.12s
```

### Step 3 — Merge and test together (minute 60)

Pair A and pair B commit on their own short branches or directly on `lab-06-<pair>` (pull before you push). Then everyone runs:

```bash
uv run pytest tests/test_keyword.py tests/test_hybrid.py -q
```

**Checkpoint:** 13 passed.

### Step 4 — Baseline and first hybrid run (minutes 60–64)

Create your config from the baseline: copy `eval/configs/baseline.json` to `eval/configs/squad-NN.json` and set `"squad": "squad-NN"`, `"mode": "hybrid"`. Run:

```bash
uv run python ../eval/run_retrieval_eval.py --config ../eval/configs/squad-NN.json --split dev \
  --query-cache ../data/cache/eval_queries_768.parquet
```

PowerShell: the same command on one line without the backslash.

Create `eval/EXPERIMENTS.md` with the table below and record both the baseline and this run.

| Run | Changed variable | Mode | Profile | cand | w_v | w_k | Match | Hit@5 | MRR@10 | Recall@5 | p95 ms | Misses that changed | Keep? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | baseline | vector | c600 | 20 | 1.0 | - | - | 0.767 | 0.637 | 0.744 | 54 | - | - |
| 1 | mode | hybrid | c600 | 20 | 1.0 | 1.0 | any | | | | | | |

**Checkpoint:** run 1 is filled in; the misses list printed by the runner is shorter than the baseline's.

### Step 5 — Tune on dev, one variable at a time (minutes 64–80)

**Goal:** Improve Hit@5 first, then MRR@10, without overfitting.

**Protocol:**
1. Analysts read the misses (`--only <id> --show-hits 10`) and propose one change with a reason.
2. Tester changes exactly one value in the config, or loads another profile, and runs the evaluation.
3. Reporter records the row, including which misses appeared or disappeared, and whether to keep the change.

**Variables you may change (validated by `RetrievalConfig`):**

| Variable | Allowed values | What it trades |
|---|---|---|
| `mode` | `vector`, `keyword`, `hybrid` | Coverage of codes versus paraphrases |
| `chunk_profile` | `c300`, `c600`, `c900` | Precision versus context per chunk; load with `uv run python scripts/load_profile.py c300` (about 15 s) |
| `candidate_k` | 10 to 50 | Recall before fusion versus noise and SQL time |
| `w_vector`, `w_keyword` | 0.0 to 3.0 | Which retriever dominates the fusion |
| `keyword_match` | `any`, `all` | Recall versus strictness of keyword search |
| `rerank` | `true`, `false` | Ordering quality versus latency (Advanced) |

Code changes are also allowed if they are general (Section 15, rule 3), for example normalising "TL 55" to "TL-55". Keep `tests/test_keyword.py` and `tests/test_hybrid.py` green after every code change.

> **Tip:** Your Session 3 chunk-size homework predicted which profile suits which question type. Check your prediction with one run per profile, keeping everything else fixed.

**Checkpoint:** at least three tuning rows (runs 2, 3, 4) in the table.

### Step 6 — Freeze (minute 80, hash posted by minute 82)

```bash
git add eval/configs/squad-NN.json eval/EXPERIMENTS.md backend/app/services/retrieval/
git commit -m "lab-06: squad-NN tournament entry"
git tag s06-submit
git push origin lab-06-<pair> --tags
git rev-parse --short HEAD
```

Post `squad-NN <short-hash>` in the course chat. The instructor runs exactly that commit.

**Checkpoint:** your hash appears in the instructor's entry list on the projector.

### Step 7 — Winning-change note (minutes 82–88)

While the official runs happen, the reporter writes three lines at the top of `eval/EXPERIMENTS.md`: the change you believe helped most, the run pair that proves it, and one question type that still fails. If you are in the top three, this is what you present in 2 minutes. Everyone else starts the decision record homework.

## 6. AI-assisted development instructions

AI coding agents are allowed during the tournament under the normal course policy. The hand-written parts (Steps 1 and 2) must be typed by you; use the agent for:

- **Prompt F.1** (Instructor Handbook, Session 06): `/api/search` keyword and hybrid modes with API tests. Standard tier, usually after the tournament.
- **Prompt F.2:** `eval/sweep.py`, a grid runner for dev experiments. Useful if your squad finishes building before minute 60.
- **Prompt F.3:** reranking with `course-rerank`. Advanced only.

Your instructor posts the exact prompts on the course board. Keep the PROCESS part: plan first, list files, wait for approval, run tests.

**Review checklist before accepting any agent diff:**
- [ ] No protected file changed (`git diff --stat upstream/session-06-starter -- data/eval data/corpus data/cache eval/run_retrieval_eval.py backend/uv.lock` prints nothing).
- [ ] No new dependency in `pyproject.toml` or `uv.lock`.
- [ ] `keyword.py` and `hybrid.py` were not modified by the agent (unless you asked, and you reviewed every line).
- [ ] No SQL built with string formatting.
- [ ] The sweep script refuses `--split heldout`.
- [ ] Tests run by you, green.
- [ ] Every squad member can explain the change.

## 7. Manual verification steps

1. Keyword SQL in `psql` (use the libpq URL, `postgresql://kh:kh@localhost:5432/knowledgehub`):

```sql
SELECT d.filename, c.page_start, round(ts_rank_cd(c.tsv, q, 32)::numeric, 4) AS score
FROM chunks AS c
JOIN documents AS d ON d.id = c.document_id
CROSS JOIN websearch_to_tsquery('english', 'TL-55 calibration interval') AS q
WHERE c.tsv @@ q
ORDER BY score DESC, c.id
LIMIT 3;
```

Expected: `TL-55_torque_wrench_manual.pdf`, page 8, first.

2. In a Python shell (`uv run python`), check that "all" fails and "any" succeeds on a natural question:

```python
from app.db import SessionLocal
from app.services.retrieval import keyword
from sqlalchemy import text
db = SessionLocal()
kb = db.execute(text("SELECT id FROM knowledge_bases WHERE name='Products'")).scalar_one()
len(keyword.search(db, "How often must the TL-55 be calibrated?", kb, match="all"))   # 0
[h.filename for h in keyword.search(db, "How often must the TL-55 be calibrated?", kb)][:1]
```

Expected: `0`, then `['TL-55_torque_wrench_manual.pdf']`.

3. Hybrid ranks: `[ (h.chunk_id, h.vector_rank, h.keyword_rank) for h in hybrid.search(db, "TL-55 calibration interval", kb, top_k=3) ]` shows the page 8 chunk with both ranks set, at or near position 1.
4. One question in the runner: `--only r014 --show-hits 10` shows the first relevant rank improved compared with the baseline (6).

## 8. Automated test requirements

```bash
uv run pytest tests/test_keyword.py tests/test_hybrid.py -q
```

| Test file | Tests that must pass |
|---|---|
| `test_keyword.py` | `test_finds_part_number_first`, `test_any_mode_matches_natural_question`, `test_all_mode_requires_every_term`, `test_stopword_only_query_returns_empty`, `test_filters_by_kb_and_status`, `test_sets_keyword_rank` |
| `test_hybrid.py` | `test_rrf_formula_k60`, `test_rrf_ties_broken_by_chunk_id`, `test_rrf_weights_scale_contributions`, `test_rrf_requires_one_weight_per_ranking`, `test_hybrid_merges_duplicate_chunk`, `test_hybrid_keeps_ranks_and_vector_score`, `test_hybrid_respects_top_k` |

`test_keyword.py` uses the seeded test database fixture from Lab 4; `test_hybrid.py` replaces `vector.search` and `keyword.search` with fakes and needs no database.

**The test you write yourselves** (add to `tests/test_hybrid.py`):

```python
from app.services.retrieval.hybrid import rrf_scores


def test_both_lists_beat_single_first_place() -> None:
    # chunk 1 is first in the vector list only; chunk 2 is fifth in both lists
    vector_ids = [1, 10, 11, 12, 2]
    keyword_ids = [20, 21, 22, 23, 2]
    scores = rrf_scores([vector_ids, keyword_ids])
    # TODO: assert chunk 2 scores higher than chunk 1, and assert the exact value of
    # scores[2] to 6 decimal places, computed by hand from 1 / (60 + rank)
    ...
```

## 9. Expected outputs

**Dev run after a good hybrid change (example, your numbers will differ):**

```text
Retrieval eval  dataset=data/eval/retrieval_eval.jsonl  split=dev  n=30
config: mode=hybrid profile=c600 candidate_k=30 w_vector=1.0 w_keyword=1.5 match=any rerank=false
Hit@1    0.667
Hit@3    0.833
Hit@5    0.900
Hit@10   0.933
Recall@5 0.878
MRR@10   0.762
latency_ms  p50 39  p95 66   (query vectors from cache)
by tag   part-number 1.000 (8) | policy 0.923 (13) | numeric 0.900 (10) | table 0.800 (5) | paraphrase 0.857 (7)
misses (first relevant rank > 5): r009 r024 r030
report: eval/reports/2026-10-19T11-12-44_squad-04_dev.json
```

**Frozen config `eval/configs/squad-04.json`:**

```json
{"squad": "squad-04", "mode": "hybrid", "chunk_profile": "c600", "candidate_k": 30, "w_vector": 1.0, "w_keyword": 1.5, "keyword_match": "any", "rerank": false}
```

**Leaderboard (projected by the instructor):**

```text
pos  squad     mode    profile  cand  w_v  w_k  match  Hit@5   MRR@10  p95_ms  status
1    squad-04  hybrid  c600     30    1.0  1.5  any    0.933   0.781   64      ok
2    squad-02  hybrid  c300     20    1.0  1.0  any    0.933   0.752   58      ok
3    squad-05  hybrid  c600     20    1.0  1.0  any    0.900   0.741   61      ok
```

## 10. Common errors

| Error message | Meaning |
|---|---|
| `operator does not exist: tsvector @@ text` | The question was compared directly; wrap it in `websearch_to_tsquery('english', :query)` |
| `NOTICE: text-search query contains only stop words or doesn't contain lexemes, ignored` | The question has no searchable words; return `[]` |
| `ValueError: zip() argument 2 is shorter than argument 1` | Number of weights differs from number of rankings (`strict=True` caught it) |
| `profile mismatch: config c300, database c600` | Load the profile named in your config before running |
| `ValidationError: candidate_k ... less than or equal to 50` | Config value outside the allowed range |
| `refusing --split heldout: held-out questions are not available` | Expected; only the instructor runs the held-out half |
| `AssertionError` in `test_rrf_formula_k60` with values like 0.0333 | Ranks start at 0 (`enumerate` without `start=1`) |
| `KeyError` while building fused hits | A chunk id from one list is missing in your lookup dict; build it from both lists |

## 11. Troubleshooting

**1. Keyword search returns nothing.** Print the query text your function builds and run `SELECT websearch_to_tsquery('english', '<that text>');` in `psql`. If it is AND-joined, you are in `all` mode. If it is empty, the question contained only stop words. If it looks right, check the `kb_id` you pass: part numbers live in `Products`, not `General`.

**2. Hybrid is worse than vector.** Look at `keyword_rank` of the top results with `--only <id> --show-hits 10`. If keyword hits that match only common words ("policy", "use") flood the list, try `keyword_match: "all"` for that run, or lower `w_keyword`. Change one value at a time.

**3. Results differ between two identical runs.** Accuracy must be identical; if it is not, your fusion has no tiebreak or the profile changed between runs (another squad member ran `load_profile.py`). Agree that only the tester loads profiles. Latency may differ by a few milliseconds; that is normal.

**4. Merge conflict at minute 60.** Pair A owns `keyword.py` and `test_keyword.py`; pair B owns `hybrid.py` and `test_hybrid.py`. If both touched `schemas.py`, keep the starter version: no schema change is needed for this lab.


## 13. Submission requirements

- **Branch and tag:** `lab-06-<pair>` with tag `s06-submit` on the frozen commit, pushed by minute 82. Commits after the tag are allowed for the Standard and Advanced tiers and the homework, but the tournament uses the tag.
- **Files:** `backend/app/services/retrieval/keyword.py`, `hybrid.py`, `tests/test_hybrid.py` (with your own test), `eval/configs/squad-NN.json`, `eval/EXPERIMENTS.md`.
- **Pull request:** one squad pull request from the lead pair's `lab-06-<pair>` into the lead pair fork's `main`, listing all four members. The second pair pushes the same commits to its own `lab-06-<pair>` branch so both pairs have the work for Session 7.
- **Screenshot:** the terminal output of your best dev run.
- **Engineering log:** each student's own Session 6 entry, including one experiment that did not help.
- **Deadline:** tournament entry at minute 82; everything else before Session 7.

## 14. Grading rubric

| Criterion | Excellent (5) | Good (3–4) | Partial (1–2) | Missing (0) |
|---|---|---|---|---|
| Keyword search | Correct SQL with `websearch_to_tsquery`, `ts_rank_cd`, KB and status filters, bound parameters, deterministic order; both match modes; tests pass; both partners explain AND versus OR | Correct and tested; one mode weak or explanation thin | Runs but misses a filter or ranks wrongly | Missing, or SQL built with string formatting |
| Hybrid RRF | Weighted RRF with k = 60, ranks from 1, tiebreak by chunk id, rank fields kept, duplicates merged; own test with a hand-computed value; explained line by line | Correct; one edge case untested | Fuses but wrong formula or non-deterministic order | Missing |
| Experiment evidence | At least four dev runs with one variable each; misses read and noted; final choice follows from the table | Three runs; justification partial | Runs logged but several variables changed at once | No experiment table |
| Tournament conduct and explanation | Rules followed; config reproducible from the tag; winning-change note names the cause and the proving run pair | Rules followed; note vague | Late or incomplete entry | Disqualified for a rule breach |

Total: 20 points.

## 15. Special activity rules

### Rules

1. **Protected files.** Do not modify `data/eval/`, `data/corpus/`, `data/cache/`, `eval/run_retrieval_eval.py` or `backend/uv.lock`. The instructor's script compares them with `session-06-starter`; any difference disqualifies the entry automatically.
2. **No hard-coded answers.** No lookup tables, `if` branches, synonym lists or boosts that refer to specific evaluation questions, their wording, their ids or their expected files and pages.
3. **General rules only.** A query rule (for example code normalisation or stop-phrase removal) is allowed if it is written as a general pattern that would help any Meridian user, and you can explain it without naming an evaluation question. In doubtful cases ask the instructor before the freeze; the instructor's decision is final.
4. **Same model, same data.** Everyone uses `course-embed` and the provided chunk profiles. No new dependencies, no external services. The only allowed network call during retrieval is `course-rerank` through the gateway (Advanced).
5. **Dev only.** Tune on the dev split and `retrieval_eval_extra.jsonl`. Do not try to obtain held-out questions; sharing or using leaked held-out data disqualifies every squad involved and is an academic integrity matter.

AI coding agents are allowed under the course policy. Every squad member must be able to explain the frozen code.

### Scoring

| Order | Metric | Direction | Computed on |
|---|---|---|---|
| 1 | Hit@5 | Higher is better | 30 held-out questions, top 10 results requested from `hybrid.retrieve()` with your config |
| 2 | MRR@10 | Higher is better | Same results |
| 3 | p95 latency | Lower is better | 90 timed queries (3 passes over 30 questions after one discarded warm-up pass), nearest-rank p95 |

- **Ties:** equal Hit@5, MRR@10 equal when rounded to three decimals, and p95 values within 10 percent of each other share the same position.
- **Latency budget:** an entry with p95 above 1,500 ms is placed after all entries within budget, ordered by the same rules.
- Query vectors come from a cache for every squad, so latency measures your SQL, fusion and (if used) reranking, not network noise in the classroom.
- `RRF_K` stays 60 for everyone.

### Timing

| Minutes | Phase |
|---|---|
| 45–47 | Briefing |
| 47–60 | Build (pair A keyword, pair B fusion) |
| 60–80 | Tune on dev |
| 80 | Freeze: commit, tag `s06-submit`, push |
| by 82 | Post `squad-NN <short-hash>` in the course chat |
| 82–88 | Official held-out runs on the instructor machine; squads write the winning-change note |
| 88–95 | Leaderboard reveal (bottom to top) and 2-minute explanations by the top three squads |

The projected clock is the official clock. A hash posted after minute 82 is not ranked, but the squad's lab is still graded.

### Fairness

- All official runs happen on the instructor machine, against one database per chunk profile prepared before class, with the same gateway and the same cached held-out query vectors.
- For each entry the script checks out the posted commit in a clean worktree, verifies the protected files, runs `tests/test_keyword.py` and `tests/test_hybrid.py` (an entry with failing tests is not ranked), and then runs the evaluation.
- The held-out questions are written by the instructor and are not taken from student contributions.
- Retrieval is deterministic, so accuracy reruns give identical results. Only latency can vary, which the 10 percent tie rule absorbs.

### Leaderboard procedure

1. At minute 82 the instructor copies the posted hashes into `entries_today.csv` and shows the list on the projector. Squads check their own row.
2. The instructor runs `eval/tournament.py` once for all entries and shows any disqualification with its reason.
3. At minute 88 the leaderboard is revealed from the bottom up. Each row shows the config, Hit@5, MRR@10, p95 and status.
4. The top three squads each explain their winning change in 2 minutes and answer one evidence question.
5. **Appeals:** during the session, a squad may ask to see its JSON report. The instructor reruns an entry once only if the squad shows a setup error on the instructor's side (for example the wrong profile database). Otherwise results are final.
6. After class, the leaderboard and all reports are posted on the course board, and the held-out questions are merged into `data/eval/retrieval_eval.jsonl` on `session-06-solution`, giving the full 60-question set for later sessions.
