# ADR 0001: Retrieval configuration for answers

- Status: accepted (reference capstone)
- Date: 2026-11-03
- Applies to: `backend/app/retrieval_default.json` (used by `rag.RAG_RETRIEVAL` for answers and conversations)

## Context

Answers are only as good as the chunks retrieval puts in the context. Lab 06 compared vector, keyword and hybrid
search on the 60-item retrieval set (`data/eval/retrieval_eval.jsonl`), with a `dev` split for tuning and a
`heldout` split for the final check. The course threshold is Hit@5 >= 0.70 on all 60 items (AT-21). Latency
matters too: the first streamed token should arrive within 5 seconds (AT-08).

> **Synthetic numbers.** Every number below comes from the synthetic stand-in embeddings (hashing embedder,
> `"synthetic": true` in `data/cache/*.meta.json`). They match words, not meaning. Re-run every row after the
> embeddings cache and the question cache are rebuilt with `course-embed`, and revisit the decision if the order
> of the options changes.

## Options compared

Dev split (30 questions), top 10, question vectors from `data/cache/eval_queries_768.parquet`
(full table: `eval/EXPERIMENTS.md`):

| Option | Mode | Chunk profile | candidate_k | Hit@5 | MRR@10 | p95 ms |
|---|---|---|---|---|---|---|
| A. Vector only (baseline) | vector | c600 | 20 | 1.000 | 0.792 | 5 |
| B. Hybrid, RRF k = 60 | hybrid | c600 | 20 | 1.000 | 0.853 | 9 |
| C. Hybrid, more candidates | hybrid | c600 | 30 | 1.000 | 0.869 | 10 |
| D. Hybrid, keyword weight 1.5 | hybrid | c600 | 20 | 1.000 | 0.859 | 9 |
| E. Hybrid, all words must match | hybrid | c600 | 20 | 1.000 | 0.797 | 7 |
| F. Hybrid, smaller chunks | hybrid | c300 | 20 | 1.000 | 0.853 | 9 |

Held-out split (30 questions): A Hit@5 0.900, MRR@10 0.796; C Hit@5 0.900, MRR@10 0.739. The MRR gain of C on dev
did not hold on held-out.

All 60 items through the public API of the running system (`run_retrieval_eval.py --base-url ... --mode hybrid
--top-k 10`, option B, 2026-11-03): Hit@5 0.950, MRR@10 0.796, client-side p95 71 ms. The same run in-process gives
the same Hit@5 and MRR@10, so the API adds no ranking difference. Misses: R-002, R-023, R-033 (paraphrases with
few shared words).

## Decision

Option B: hybrid search (vector + `tsvector` keyword, Reciprocal Rank Fusion with k = 60), chunk profile c600
(600 tokens, 90 overlap), `candidate_k` 20, equal weights, keyword match `any`, no reranker.

Why: hybrid keeps the exact-term questions (part numbers such as TL-55, SKUs, supplier names) that vector search
alone ranks lower, and costs only a few milliseconds. Option C was better on dev only; with no held-out gain it
is not worth more candidates. No reranker, because no measurement shows that it helps (Document 7, R13).

## Consequences

- The RAG gate still uses the vector similarity of the best hit (`rag_min_score`), not the RRF score.
- Exact-term and table-row questions depend on the keyword side: a change to the `tsvector` column or to
  `keyword.to_query_text()` must be checked with the retrieval eval.
- Superseded document versions are excluded inside both retrieval queries, so a new version changes results only
  once it is indexed.
- Revisit when the real `course-embed` numbers are in, and before adding a reranker or contextual chunk headers.
