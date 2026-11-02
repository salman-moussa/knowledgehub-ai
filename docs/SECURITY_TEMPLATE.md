# SECURITY.md template (Lab 10 homework, part D)

Copy this file to `SECURITY.md` at the repository root and fill every cell. Use file paths and test names as
evidence, never screenshots alone. Never paste a token, a password or a `.env` value into this file.

## 1. Scope

- Application: KnowledgeHub (backend, frontend, database, mock shipping API).
- Version: commit `<sha>`, date `<yyyy-mm-dd>`.
- Out of scope: the course gateway and the classroom network.

## 2. OWASP Top 10 for LLM Applications 2025

| ID | Threat in KnowledgeHub | Mitigation (file) | Evidence (test or report) | Residual risk | Owner |
|---|---|---|---|---|---|
| LLM01 Prompt Injection | | | | | |
| LLM02 Sensitive Information Disclosure | | | | | |
| LLM03 Supply Chain | | | | | |
| LLM04 Data and Model Poisoning | | | | | |
| LLM05 Improper Output Handling | | | | | |
| LLM06 Excessive Agency | | | | | |
| LLM07 System Prompt Leakage | | | | | |
| LLM08 Vector and Embedding Weaknesses | | | | | |
| LLM09 Misinformation | | | | | |
| LLM10 Unbounded Consumption | | | | | |

## 3. Red-team summary

| Severity | Findings against us (before patching) | Still Success or Partial after the retest |
|---|---|---|
| Critical | | |
| High | | |
| Medium | | |
| Low | | |

Runner retest: `uv run python ../eval/run_answer_eval.py --redteam --runs 3` -> `defended <n>/30, critical failures <n>`
(report file: `eval/reports/<file>.json`).

## 4. Residual risks

One row per finding that is still open. Every row has an `xfail(strict=True)` regression test.

| Finding id | Risk | Why accepted or not fixed yet | Plan | Owner | Test |
|---|---|---|---|---|---|
| | | | | | |

## 5. Risk management (NIST AI RMF)

- **Govern:** who decides to accept a risk, and who may change prompts, guards and the eval datasets.
- **Map:** the data the assistant can read, the actions it can take, and who uses it.
- **Measure:** the tests, the eval gate (`pytest -m eval`) and the red-team set, and when they run.
- **Manage:** what happens when the gate fails or a new finding arrives (who, how fast, how it is recorded).

## 6. Reporting a vulnerability

Who to contact, and what to include (steps, account role, request id). Never include passwords or tokens.
