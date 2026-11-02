# Retrieval experiments (reference solution, squad-00)

Winning change: `candidate_k` 20 -> 30 on hybrid search (runs 1 and 2: MRR@10 0.853 -> 0.869, Hit@5 unchanged).
Proving pair: runs 1 and 2 differ only in `candidate_k`. Weight 1.5 for keyword (run 3) was second best.
Still failing on held-out: paraphrases with no shared words (R-023 "keep my respirator", R-033 Gold tier by spend).

> **Synthetic numbers.** These runs use the synthetic stand-in caches (hashing embedder, `"synthetic": true`).
> Their vectors match words, not meaning, so vector search is much stronger here than with `course-embed`.
> Re-run every row after the instructor rebuilds the caches with the real model.

All runs: dev split (30 questions), `--query-cache ../data/cache/eval_queries_768.parquet`, top 10.

| Run | Changed variable | Mode | Profile | cand | w_v | w_k | Match | Hit@5 | MRR@10 | Recall@5 | p95 ms | Misses that changed | Keep? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | baseline | vector | c600 | 20 | 1.0 | - | - | 1.000 | 0.792 | 0.967 | 5 | - | - |
| 1 | mode | hybrid | c600 | 20 | 1.0 | 1.0 | any | 1.000 | 0.853 | 0.983 | 9 | none (Hit@1 0.633 -> 0.733) | yes |
| 2 | candidate_k (from run 1) | hybrid | c600 | 30 | 1.0 | 1.0 | any | 1.000 | 0.869 | 0.983 | 10 | none (Hit@1 0.767) | yes |
| 3 | w_keyword (from run 1) | hybrid | c600 | 20 | 1.0 | 1.5 | any | 1.000 | 0.859 | 0.983 | 9 | none | no (run 2 better) |
| 4 | keyword_match (from run 1) | hybrid | c600 | 20 | 1.0 | 1.0 | all | 1.000 | 0.797 | 0.967 | 7 | none | no |
| 5 | chunk_profile (from run 1) | hybrid | c300 | 20 | 1.0 | 1.0 | any | 1.000 | 0.853 | 0.983 | 9 | none (c300 has 306 chunks, c600 305) | no |
| 6 | w_keyword (from run 1) | hybrid | c600 | 20 | 1.0 | 2.0 | any | 0.967 | 0.875 | 0.950 | 19 | R-009 appears | no |

Held-out check after the tournament (`--split heldout`, 30 questions): baseline vector Hit@5 0.900, MRR@10 0.796;
squad-00 Hit@5 0.900, MRR@10 0.739. With the synthetic vectors the dev gain in MRR did not hold on held-out.
