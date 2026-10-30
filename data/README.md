# Data

Synthetic data for KnowledgeHub AI. Meridian Supply Co. is a fictional company: every person, customer,
supplier, address, product code and number here is invented for the course. There is no real personal data.

| Folder | Contents |
|---|---|
| `corpus/meridian/` | 46 documents, 225 pages: `hr/`, `it/`, `products/`, `sales/`, `operations/`, `_traps/` |
| `seed/` | `inventory.sql`, `users.sql` (5 test accounts), `kbs.sql` (4 knowledge bases), `shipments.json` (mock shipping API) |
| `eval/` | `retrieval_eval.jsonl`, `answer_eval.jsonl`, `redteam.jsonl`, `multiturn_eval.jsonl`, `judge_labels.jsonl`, `fixtures/` |
| `homework/` | Files used by homework tasks |

Knowledge bases: `General` = `hr/` + `sales/`, `Products` = `products/`, `Operations` = `operations/`,
`IT-Restricted` = `it/`. The `_traps/` files are never bulk-loaded; the labs upload them one at a time.

The passwords in `seed/README.md` are local test values. Replace every account before a real deployment.
