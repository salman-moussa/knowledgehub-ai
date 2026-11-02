# Lab 08 — Connected assistant

## 1. Lab overview

**Scenario:** Every morning, Meridian Supply Co. sales and operations staff ask the same questions: "How many HX-200 respirators are in Rotterdam?", "What is the status of order 10452?", "When will it arrive?". The answers are not in any document. They live in the `inventory` schema of the database and in the Meridian Shipping API. Your assistant must answer them from live data, without ever letting the model write SQL, choose a URL, or see data the user may not see.

**Objective:** Connect KnowledgeHub to live data through three tools:
- `get_stock_level(sku, warehouse)` — all roles;
- `get_order_status(order_id)` — `editor` and `admin` only;
- `track_shipment(order_id)` — `editor` and `admin` only.

You hand-write the strict JSON schemas, the Pydantic argument models, the permission and validation logic in `registry._execute()`, and the dispatcher loop with a limit of 3 iterations. An AI coding agent implements the SQL handlers and the shipping client; you review them.

**Duration:** 35 minutes in class, plus the 15-minute Debugging Challenge #2 (section 15), plus up to 20 minutes at home for the Standard tier.

**Pair roles:** driver and navigator, swap at every step. For the challenge, two pairs form a squad.

**What "done" looks like:**
- `uv run pytest -m lab08 -q` passes.
- As `employee@meridian.example`, stock questions are answered and order questions are refused politely.
- As `editor@meridian.example`, order and shipment questions are answered with `tool_call` events in the stream.
- In chaos mode, the log shows bounded retries and the user gets either an answer or a clear "unavailable" message.

## 2. Required software

Same as Lab 7, plus the `shipping-api` container from `docker-compose.yml`.

| Check | Command | Expected |
|---|---|---|
| Containers | `docker compose ps` | `db` and `shipping-api` running |
| Shipping API | `curl -s "http://localhost:8090/shipments?order_id=10452" -H "X-Api-Key: test-shipping-key"` (PowerShell: `curl.exe`) | JSON with `"shipments"` |
| Agent | `claude --version` or `codex --version` | installed |

`test-shipping-key` is the development test value from `.env.example`. Your real `.env` holds `SHIPPING_API_KEY`; never print or commit `.env`.

## 3. Initial project state

```bash
git fetch upstream
git switch -c lab-08-<pair> upstream/session-08-starter
docker compose up -d db shipping-api
```

**What already works:** Lab 7 conversations; `readonly_engine` in `app/db.py` using `READONLY_DATABASE_URL`; the `kh_readonly` role and inventory seed; `llm.chat(messages, tools=...)` returning `LLMResult(text, tool_calls, usage)`; the wiring from `rag.stream_answer()` to `dispatcher.run()`; the SSE `tool_call` event and the tool chip in the UI; the `ToolError` class; failing `lab08` tests.

**Verify in two commands:**

```bash
docker compose exec db psql -U kh_readonly -d knowledgehub -c "SELECT count(*) FROM inventory.products;"
cd backend && uv run pytest -q -m "not lab08"
```

Expected: a count of about 60, and all non-lab tests passing. PowerShell uses `;` instead of `&&`.

## 4. Starter code structure

```text
backend/app/
├── db.py                         # engine and readonly_engine (provided)
├── services/llm.py               # chat(..., tools=...) -> LLMResult; ToolCall(id, name, arguments)
├── services/rag.py               # stream_answer() calls dispatcher.run() (provided)
├── prompts/system_prompt.md      # adds the "Live data tools" section (provided)
└── services/tools/
    ├── errors.py                 # ToolError(code, message) (provided)
    ├── inventory.py              # TODO(lab-08): StockArgs, OrderArgs, schemas; handlers via F1
    ├── shipping.py               # TODO(lab-08): ShipmentArgs, schema; client via F2
    ├── registry.py               # Tool dataclass, TOOLS, schemas_for(), execute() provided;
    │                             # TODO(lab-08): _execute()
    └── dispatcher.py             # TODO(lab-08): run()
backend/tests/tools/
├── conftest.py                   # ScriptedLLM: returns a list of LLMResult objects in order
├── test_registry.py              # lab08: schemas, permissions, validation
└── test_dispatcher.py            # lab08: loop behaviour with scripted tool calls
backend/challenges/s08/           # Debugging Challenge #2 (section 15)
```

## 5. Task instructions

### Step 1 — Prove the boundaries (4 minutes)

**Goal:** see the read-only role and the shipping API with your own eyes.

```bash
docker compose exec db psql -U kh_readonly -d knowledgehub -c "DELETE FROM inventory.orders;"
docker compose exec db psql -U kh_readonly -d knowledgehub -c "SELECT email FROM public.users;"
curl -s -i "http://localhost:8090/shipments?order_id=10452"
```

**Checkpoint:** `ERROR:  permission denied for table orders`, `ERROR:  permission denied for table users`, and `HTTP/1.1 401` from the shipping API without a key.

### Step 2 — Write the schemas and argument models by hand (8 minutes)

**Goal:** a contract the model must follow and a gate the server enforces.

Strict-mode rules for every schema: `"strict": True`; `"additionalProperties": False`; every property listed in `required`; an optional value typed `["string", "null"]` with `None` in its `enum`. Keep formats and ranges in Pydantic.

Complete `inventory.py`:

```python
Warehouse = Literal["Lisbon", "Rotterdam", "Casablanca"]


class StockArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sku: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{1,19}$")
    warehouse: Warehouse | None = None

    @field_validator("sku", mode="before")
    @classmethod
    def normalise_sku(cls, value: Any) -> Any:
        # TODO(lab-08): strip spaces and upper-case strings; return other types unchanged
        return value


class OrderArgs(BaseModel):
    # TODO(lab-08): forbid extra fields, strict mode, order_id: int between 1 and 99_999_999
    pass


STOCK_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_stock_level",
        "description": "TODO(lab-08): when to use it and what it returns",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "sku": {"type": "string", "description": "TODO(lab-08)"},
                # TODO(lab-08): "warehouse", nullable enum of the three cities
            },
            "required": [],  # TODO(lab-08)
            "additionalProperties": False,
        },
    },
}

ORDER_SCHEMA = {}  # TODO(lab-08): name "get_order_status", one required integer "order_id"
```

In `shipping.py`, write `ShipmentArgs` and `SHIPMENT_SCHEMA` (name `track_shipment`) the same way as the order tool.

Write descriptions that tell the model when to use the tool: "Use it for questions about quantities, availability or stock in a warehouse" is better than "Gets stock".

```bash
uv run pytest tests/tools/test_registry.py -k "schema" -q
```

**Checkpoint:** `test_schema_is_strict_and_matches_model` passes for all three tools (it checks that `properties`, `required` and the model fields are the same set).

### Step 3 — Write `registry._execute()` by hand (6 minutes)

**Goal:** one place where every call is checked, in a fixed order.

```python
def _execute(name: str, raw_arguments: str, user: User) -> dict[str, Any]:
    tool = TOOLS.get(name)
    # TODO(lab-08) 1: unknown tool -> {"ok": False, "error": "unknown_tool", "message": ...}
    # TODO(lab-08) 2: user.role not in tool.allowed_roles -> "permission_denied"
    #                 (the role comes from the authenticated user, never from the arguments)
    # TODO(lab-08) 3: args = tool.args_model.model_validate_json(raw_arguments);
    #                 on ValidationError -> "invalid_arguments" with a short message
    #                 built from exc.errors() ("loc: msg; loc: msg")
    # TODO(lab-08) 4: data = tool.handler(args, user)
    #                 ToolError -> {"ok": False, "error": exc.code, "message": exc.message}
    #                 any other Exception -> logger.exception("tool_crashed", ...) and
    #                 {"ok": False, "error": "internal_error", "message": "The tool failed unexpectedly."}
    # TODO(lab-08) 5: return {"ok": True, "data": data}
```

The provided `TOOLS` table already sets the roles: `get_stock_level` for employee, editor and admin; `get_order_status` and `track_shipment` for editor and admin. The provided `execute()` wraps `_execute()` and writes the `tool_call` log line.

```bash
uv run pytest tests/tools/test_registry.py -q
```

**Checkpoint:** `test_permission_denied_before_handler_runs`, `test_invalid_arguments_return_error_not_exception`, `test_wrong_warehouse_and_extra_fields_rejected`, `test_sku_is_normalised`, `test_unknown_tool` and `test_crash_is_logged_and_reported` pass.

### Step 4 — Write `dispatcher.run()` by hand (7 minutes)

**Goal:** a bounded loop: at most 3 model calls per user turn.

```python
MAX_TOOL_ITERATIONS = 3
MAX_RESULT_CHARS = 4000
LIMIT_MESSAGE = (
    "I could not finish this request within the tool-call limit. "
    "Please ask a narrower question."
)


def run(messages, user, chat=None):
    chat = chat or llm.chat
    convo = list(messages)
    tools = registry.schemas_for(user.role)
    for iteration in range(1, MAX_TOOL_ITERATIONS + 1):
        result = chat(convo, tools=tools)
        # TODO(lab-08): no tool calls -> yield {"type": "final", "text": ..., "iterations": iteration}; return
        # TODO(lab-08): last iteration and still tool calls -> break (execute nothing)
        # TODO(lab-08): append ONE assistant message with "tool_calls":
        #   [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}]
        # TODO(lab-08): for each call: outcome = registry.execute(call.name, call.arguments, user)
        #   append {"role": "tool", "tool_call_id": call.id, "content": json.dumps(outcome, default=str)}
        #   (if the JSON is longer than MAX_RESULT_CHARS, send {"ok": false, "error": "result_too_large"})
        #   yield {"type": "tool_call", "id", "name", "arguments", "ok", "error", "iteration"}
    # TODO(lab-08): logger.warning("tool_loop_limit", ...) and yield the final LIMIT_MESSAGE event
```

> **Warning:** The assistant message with `tool_calls` must come before the `tool` messages, and each `tool_call_id` must match. The API rejects tool results it cannot match to a call.

```bash
uv run pytest tests/tools/test_dispatcher.py -q
```

**Checkpoint:**

```text
.....                                                                    [100%]
5 passed in 0.34s
```

The five tests: `test_answer_without_tools_uses_one_iteration`, `test_tool_then_answer`, `test_loop_stops_after_three_iterations` (3 model calls, 2 executions), `test_employee_tools_offered_to_model`, `test_denied_tool_result_goes_back_to_model`.

### Step 5 — Generate the handlers with the agent and review (7 minutes)

**Goal:** correct SQL and a resilient API client, reviewed by you.

Run prompt F1 (inventory handlers, `labs/prompts/lab-08-F1.txt`), review with the checklist in section 6, then prompt F2 (shipping client, `labs/prompts/lab-08-F2.txt`), review again.

```bash
uv run pytest tests/tools -q
```

**Checkpoint:** all tool tests pass, including `test_readonly_role_cannot_write_or_read_app_tables`, `test_retry_on_500_then_success` and `test_401_is_not_retried`.

### Step 6 — Ask real questions and run chaos mode (3 minutes in class)

**Goal:** see the tools in the product and under failure.

1. Start backend and frontend. As `employee@meridian.example` (localStorage `kh.devUser`), ask in a `Products` conversation: "How many HX-200 respirators are in Rotterdam?" Then: "When does order 10452 arrive?"
2. Switch to `editor@meridian.example` and ask the order question again.
3. Stop the backend, set `SHIPPING_CHAOS=true` (bash: `SHIPPING_CHAOS=true uv run uvicorn app.main:app --reload`; PowerShell: `$env:SHIPPING_CHAOS="true"; uv run uvicorn app.main:app --reload`), and ask the order question three times as editor. Copy the `shipping_api_retry` log lines into your PR.

**Checkpoint:** employee gets stock but a refusal for the order; editor gets two tool chips and an answer; chaos produces retries and, at worst, the message that the shipping service did not respond after 3 attempts.

## 6. AI-assisted development instructions

| Step | Agent allowed? | Prompt |
|---|---|---|
| 1–4 | No: schemas, models, `_execute` and `run()` are hand-written | none |
| 5 | Yes | F1 inventory handlers; F2 shipping client |
| 6 | No | none |
| Challenge | Only to explain code, never to fix it | none |

**Review checklist for F1 (inventory):**
- [ ] Every value is a bound parameter; no f-string, `%` or `+` in SQL text.
- [ ] Optional filter uses `CAST(:warehouse AS text) IS NULL OR w.city = :warehouse`.
- [ ] Only `readonly_engine` is used.
- [ ] No `unit_price_eur` or `customer_name` selected.
- [ ] `OperationalError` becomes `ToolError("data_unavailable", ...)`.
- [ ] Tests ran and passed.

**Review checklist for F2 (shipping):**
- [ ] `make_client()` sets `httpx.Timeout(3.0, connect=2.0)`; never `timeout=None`.
- [ ] At most 3 attempts; retries only on transport errors and 500/502/503/504.
- [ ] `401`/`403` not retried; logged at `ERROR`; typed error.
- [ ] Base URL from settings only; the model controls only `order_id`.
- [ ] No headers, key or response bodies in logs.
- [ ] Tests use `httpx.MockTransport` and a no-op `_sleep`.

Record one rejected or corrected AI output in your engineering log.

## 7. Manual verification steps

1. **Tool call in the stream (editor).** Put `{"content": "What is the status of order 10452?"}` in `msg.json`.

   ```bash
   curl -N -X POST http://localhost:8000/api/conversations/<id>/messages \
     -H "X-Dev-User: editor@meridian.example" -H "Content-Type: application/json" --data @msg.json
   ```

   ```powershell
   curl.exe -N -X POST http://localhost:8000/api/conversations/<id>/messages `
     -H "X-Dev-User: editor@meridian.example" -H "Content-Type: application/json" --data "@msg.json"
   ```

   Expected: an `event: tool_call` with `"name": "get_order_status"` and `"ok": true`, then tokens, then `done`.

2. **Same request as employee** (`X-Dev-User: employee@meridian.example`). Expected: no `get_order_status` event; the answer says the order data is not available for this role.

3. **Log line.** In the backend terminal, find the `tool_call` line for step 1: it contains `tool`, `arguments`, `user_id`, `role`, `ok`, `error` and `latency_ms`, and no result data.

4. **Stored tool calls.**

   ```bash
   docker compose exec db psql -U kh -d knowledgehub -c "SELECT id, tool_calls FROM messages WHERE role = 'assistant' ORDER BY id DESC LIMIT 1;"
   ```

   Expected: a JSON array with the tool name, `ok` and `iteration`.

5. **Combined question.** Ask "Is the HX-200 in stock in Lisbon, and how often must I replace its cartridges?" Expected: a stock chip and a citation to `HX-200_respirator_manual.pdf`, page 12, "every 40 hours of use".

## 8. Automated test requirements

| Test file | Tests that must pass |
|---|---|
| `tests/tools/test_registry.py` | `test_schema_is_strict_and_matches_model` (3 cases), `test_employee_is_offered_only_stock_tool`, `test_permission_denied_before_handler_runs`, `test_invalid_arguments_return_error_not_exception`, `test_wrong_warehouse_and_extra_fields_rejected`, `test_sku_is_normalised`, `test_order_id_string_rejected_in_strict_mode`, `test_unknown_tool`, `test_crash_is_logged_and_reported` |
| `tests/tools/test_dispatcher.py` | the five tests in step 4 |
| `tests/tools/test_inventory.py` | from prompt F1 |
| `tests/tools/test_shipping.py` | from prompt F2 |

```bash
cd backend && uv run pytest -m lab08 -q && uv run pytest -q
```

**The test you write yourself:** an employee must not be able to track a shipment even if the model asks for it.

```python
def test_employee_cannot_track_shipment(scripted_llm, make_user, monkeypatch):
    employee = make_user(role="employee")
    ran = []
    # TODO(lab-08): replace the track_shipment handler in registry.TOOLS with a fake that
    #               appends to `ran` (use monkeypatch.setitem and dataclasses.replace)
    scripted_llm.results = [
        LLMResult(text=None, tool_calls=[ToolCall(id="c1", name="track_shipment", arguments='{"order_id": 10452}')]),
        LLMResult(text="I cannot access shipment data with your role."),
    ]
    events = list(dispatcher.run([{"role": "user", "content": "Where is order 10452?"}], employee, chat=scripted_llm))
    # TODO(lab-08): assert the first event has error "permission_denied"
    # TODO(lab-08): assert ran == [] and the last event is the final answer
```

## 9. Expected outputs

**Tool message sent back to the model** (stock, Rotterdam):

```json
{"ok": true, "data": {"sku": "HX-200", "name": "HX-200 Half-Face Respirator", "levels": [{"warehouse": "Rotterdam", "qty_on_hand": 140, "qty_reserved": 12, "qty_available": 128, "updated_at": "2026-10-19T07:15:32.541183+00:00"}]}}
```

**Permission denied (employee, order tool):**

```json
{"ok": false, "error": "permission_denied", "message": "Your role may not use this tool."}
```

**Invalid arguments:**

```json
{"ok": false, "error": "invalid_arguments", "message": "sku: String should match pattern '^[A-Z0-9][A-Z0-9-]{1,19}$'"}
```

**Shipment (editor):**

```json
{"ok": true, "data": {"order_id": 10452, "shipments": [{"tracking_id": "MSH-7Q2K9", "carrier": "Meridian Freight", "status": "in_transit", "eta": "2026-10-22", "last_event": {"time": "2026-10-19T08:40:00Z", "description": "Departed Rotterdam hub"}}]}}
```

**Chaos-mode log excerpt:**

```text
{"level": "WARNING", "msg": "shipping_api_retry", "attempt": 1, "error": "HTTP 500"}
{"level": "WARNING", "msg": "shipping_api_retry", "attempt": 2, "error": "ReadTimeout"}
{"level": "INFO", "msg": "tool_call", "tool": "track_shipment", "ok": true, "latency_ms": 3712}
```

**UI:** under the question, chips such as "get_order_status" and "track_shipment" (a failed call shows its error code); the answer gives status and estimated delivery.

## 10. Common errors

| Error message | Meaning |
|---|---|
| `invalid_arguments: order_id: Input should be a valid integer` | The model sent `"10452"` as a string; strict mode rejects it and the model usually retries correctly |
| `could not determine data type of parameter $2` | Missing `CAST(:warehouse AS text)` for the NULL case |
| `permission denied for table users` | Something tried to read `public` through `kh_readonly`, which is correct behaviour |
| `cannot execute DELETE in a read-only transaction` | A write reached `readonly_engine`; the session guard stopped it |
| Gateway `400` mentioning tool schema or strict | A property missing from `required`, or `additionalProperties` missing |
| `400` about a tool message without a preceding tool call | The assistant message with `tool_calls` was not appended before the `tool` messages |
| `upstream_auth` in the tool result | Wrong `SHIPPING_API_KEY` |
| Limit message on simple questions | The loop never sees a no-tool response: check you `return` after the final event |

## 11. Troubleshooting

**Issue 1: the model never calls a tool.**
1. Log the offered tool names in `run()` temporarily: are they empty for this role?
2. Check that `llm.chat` receives `tools` (the provided code skips the parameter when the list is empty).
3. Improve the description: say when to use the tool.
4. Ask your instructor whether the gateway model needs the reasoning setting for tool calls.

**Issue 2: the gateway rejects the request with a schema error.**
1. Run `uv run pytest -k schema_is_strict -q`.
2. Check every property is in `required`.
3. Check optional values use `["string", "null"]` and include `None` in `enum`.
4. Check `"additionalProperties": False` is inside `parameters`.

**Issue 3: chaos mode hangs or takes very long.**
1. Run `uv run pytest -k client_has_timeout -q`.
2. Search `shipping.py` for `timeout=`.
3. Check `MAX_ATTEMPTS` is 3 and the loop cannot restart.
4. Worst case should be roughly 10 seconds; anything longer means a missing timeout.

**Issue 4: an employee can see order data.**
1. Run `uv run pytest -k permission -q`.
2. Check `_execute()` checks the role before validation.
3. Check `TOOLS` gives `track_shipment` the same roles as `get_order_status`.
4. Check the role comes from `user.role`, never from arguments.


## 13. Submission requirements

- **Branch:** `lab-08-<pair>`, pull request against your fork's `main`.
- **Files:** `tools/inventory.py`, `tools/shipping.py`, `tools/registry.py`, `tools/dispatcher.py`, the tool tests, your own permission test, and `challenges/s08/ai_tools.py` with the challenge tests green.
- **PR description:** the chaos-mode log excerpt, the squad's challenge score, and the answers from manual steps 1 and 2.
- **Screenshot:** the UI with tool chips for the editor's order question.
- **Engineering log:** one entry per student, including one AI output you rejected or corrected.
- **Deadline:** before Session 9. The homework tool (instructor chapter, section K) goes on the same branch.

## 14. Grading rubric

| Criterion | Excellent | Proficient | Developing | Missing |
|---|---|---|---|---|
| Schemas and validation (5) | 5: three strict schemas in sync with models; injection and type tests pass | 3: valid schemas, one model gap | 1: schemas only, no server validation | 0: none |
| Dispatcher and permissions (6) | 6: bounded loop, tool messages correct, role checked twice, own permission test | 4: works, permission checked once | 2: loop unbounded or permission missing on one tool | 0: none |
| Data access and resilience (5) | 5: parameterised read-only SQL, timeouts, bounded retries, typed errors, chaos run logged | 3: one of these missing | 1: works only on the happy path | 0: none |
| Challenge, tests and log (4) | 4: all four bugs fixed with tests; log names a corrected AI output | 3: three bugs with tests | 1: fixes without tests | 0: not attempted |

Total: 20 points.

## 15. Special activity rules

**AI-Generated Code Debugging Challenge #2 (80–95 min).**

**Material:** `backend/challenges/s08/ai_tools.py`, an AI-written version of the three tools that passes a happy-path demo, and `backend/challenges/s08/test_ai_tools.py`, which contains the fake engine and mock-client helpers and one example test.

**Task:** find the four required bugs and the bonus bug. For each: write a test that fails on the seeded code, fix the code, and show the test passing with `uv run pytest challenges/s08 -q`.

**Squad roles:** reader (reads the module aloud and proposes bugs), test writer, fixer, reporter. Rotate after each bug.

**Timing:** 12 minutes to work, 3 minutes for results. The instructor announces 6 and 2 minutes remaining.

**Scoring:**

| Item | Points |
|---|---|
| Bug identified and explained correctly | 2 per bug |
| Test that fails before and passes after the fix | 2 per bug |
| Correct fix | 1 per bug |
| Bonus bug (with test) | 3 |
| Maximum | 23 |

**Rules and fairness:**
- AI agents may explain code but may not write fixes or tests.
- Tests must assert behaviour (for example, "SQL text does not contain the SKU" or "raises `ToolError` with code `invalid_arguments`"), not just call the function.
- Do not edit the provided helpers to make tests pass.
- A fix without a test earns only the explanation points.
- Ties are broken by the time the reporter raises the squad's green test run.
- The instructor's answer key is used for disputes; a different valid fix with a passing test earns full points.
