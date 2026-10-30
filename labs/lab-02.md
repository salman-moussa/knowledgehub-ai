# Lab 02 — Streaming Chat UI: Parser, Hook and Live Answers

## 1. Lab overview

**Scenario.** Warehouse supervisors at Meridian Supply Co. tried the Lab 01 endpoint on a long question about safety-harness checks. They waited eight seconds at a blank screen and assumed it had crashed. The internal tools team now needs a chat page that shows answers while they are written. Users must be able to stop a long answer. Failures must be explained in plain words, with a way to try again.

**Objective.** Get the backend streaming endpoint from your AI agent and review it carefully. Then hand-write the client side: an SSE parser that survives random chunk boundaries, a stream reader, and a React hook that manages messages, stop, errors and retry. Finally, wire them into the provided chat layout.

**Duration.** 35 minutes in class, plus up to 20 minutes afterwards. Submit before the start of Session 03. The Debugging Challenge (section 15) follows the lab in class.

**Pair roles.** In step 1 the navigator drives the agent and the driver reads the review checklist aloud. From step 2 on, swap at each step. The navigator keeps Vitest running in watch mode and reports which test turned green.

**What "done" looks like.**
- `uv run pytest -q` in `backend/` shows 18 passed.
- `npm test` in `frontend/` shows 16 passed: 7 provided parser tests, 1 parser test you write, and 8 hook tests.
- At `http://localhost:5173`, answers stream word by word. Stop leaves a partial answer marked "Stopped". With the backend stopped, an error banner appears with a Retry button, and Retry works once the backend is back.
- `npm run lint`, `npm run typecheck` and `npm run build` pass.

## 2. Required software

| Software | Check command | Expected |
|---|---|---|
| Everything from Lab 01 | `cd backend` then `uv run pytest -q` | 12 passed on the starter |
| Node.js 24 LTS | `node --version` | v24 line |
| npm | `npm --version` | A version line |
| Frontend dependencies | `cd frontend` then `npm ci` | Completes without errors (already done at the Setup Clinic) |
| A Chromium-based browser or Firefox | Open developer tools (F12) | Network and Console tabs available |
| AI coding agent | As in Lab 01 | Step 1 only |

## 3. Initial project state

**Branch.** Start from the Session 02 starter. It contains the reference solution of Lab 01, so everyone starts from the same backend. Your own Lab 01 work stays on `lab-01-<pair>` for grading.

```bash
git fetch upstream
git switch -c lab-02-pair07 upstream/session-02-starter   # use your own pair number
```

**What already works.** `POST /api/chat` from Lab 01. `LLMService.stream_chat()` in `llm.py` yields text chunks, then the finish reason and usage. `FakeLLM.stream_chat()` exists in `conftest.py`. The chat layout components render. The page shows an empty chat with a composer, but sending does nothing yet.

**Verify in two commands.**

```bash
cd backend && uv run pytest -q
```

```text
............                                                   [100%]
12 passed in 0.70s
```

```bash
cd frontend && npm test
```

```text
 Test Files  2 failed (2)
      Tests  15 failed (15)
```

The 15 failing tests define this lab. Start both servers in two terminals and keep them running:

```bash
# terminal 1
cd backend && uv run uvicorn app.main:app --reload --port 8000
# terminal 2
cd frontend && npm run dev
```

## 4. Starter code structure

```text
backend/
├── app/api/chat.py                    POST /chat (Lab 01); the agent adds POST /chat/stream in step 1
├── app/services/llm.py                stream_chat() -> Iterator[StreamChunk(text, usage, finish_reason)]
├── app/dev_fake.py                    offline backend with a canned streaming model (backup only)
└── tests/conftest.py                  FakeLLM.tokens, .stream_error_at, .error
frontend/src/
├── types/api.ts                       ChatMessage, ApiMessage, Usage, StreamEvent
├── api/client.ts                      API_BASE_URL, ApiError, toStreamEvent()   TODO(lab-02): parseSSE, read loop
├── hooks/useChatStream.ts             TODO(lab-02): the hook
├── pages/ChatPage.tsx                 TODO(lab-02): wire the hook to the layout
├── components/chat/ChatLayout.tsx     props: banner?, composer, children
├── components/chat/MessageList.tsx    props: messages, isStreaming   (role="log", aria-busy, auto-scroll)
├── components/chat/MessageBubble.tsx  props: message                 (shows "Stopped" / "Failed" labels)
├── components/chat/Composer.tsx       props: onSend, onStop, isStreaming (Enter sends, Shift+Enter new line)
├── components/common/ErrorBanner.tsx  props: message, onRetry?       (role="alert")
├── components/common/EmptyState.tsx   props: title, description, children?
├── challenge/                         Debugging Challenge files: do not open until section 15
└── __tests__/
    ├── parseSSE.test.ts               7 failing tests (+1 you write)
    ├── useChatStream.test.ts          8 failing tests
    └── helpers/                       controlledStream.ts, fakeFetch.ts
```

The shared types in `types/api.ts`:

```ts
export type Role = "user" | "assistant";
export type MessageStatus = "streaming" | "done" | "stopped" | "error";

export interface ChatMessage {
  id: string;
  role: Role;
  content: string;
  status: MessageStatus;
}

export interface ApiMessage {
  role: Role;
  content: string;
}

export interface Usage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export type StreamEvent =
  | { event: "token"; data: { text: string } }
  | { event: "done"; data: { usage: Usage | null; finish_reason: string | null } }
  | { event: "error"; data: { code: string; message: string } };
```

## 5. Task instructions

### Step 1 · Backend stream endpoint with the AI agent (about 7 minutes)

**Goal.** Add `POST /api/chat/stream`, built by the agent and reviewed by you.

**Instructions.** Follow section 6: paste the prompt, review the plan, approve, review the diff with the checklist, run the tests. Then look at the raw stream:

```bash
curl -N -X POST http://localhost:8000/api/chat/stream -H "Content-Type: application/json" \
  --data '{"messages":[{"role":"user","content":"Say hello to the Lisbon team in one sentence."}]}'
```

On Windows, save the JSON body in `body_stream.json` with your editor, then run:

```powershell
curl.exe -N -X POST http://localhost:8000/api/chat/stream -H "Content-Type: application/json" --data "@body_stream.json"
```

**Checkpoint.** `uv run pytest -q` shows `18 passed`. `curl -N` prints `event: token` blocks gradually, then one `event: done`.

### Step 2 · The SSE parser (hand-written, about 9 minutes)

**Goal.** Turn a growing text buffer into complete events. Keep the unfinished end for later.

**Instructions.** In `frontend/src/api/client.ts`, implement `parseSSE`. It is a pure function: no network, no state. That is why it is easy to test.

```ts
export interface SSEMessage {
  event: string;
  data: string;
}

/**
 * Parse every complete SSE event in `buffer`.
 * Returns the parsed events and the unfinished remainder. The caller keeps the
 * remainder and puts the next chunk after it.
 */
export function parseSSE(buffer: string): { messages: SSEMessage[]; rest: string } {
  const normalized = buffer.replace(/\r\n/g, "\n");
  const messages: SSEMessage[] = [];

  // TODO(lab-02) 1. Split `normalized` into blocks on "\n\n".
  //                 The LAST piece is not finished yet: it becomes `rest`.
  // TODO(lab-02) 2. For each finished block, read it line by line:
  //                 - skip empty lines and comment lines (they start with ":")
  //                 - split the line at the FIRST ":" into field and value
  //                 - remove one leading space from the value, if present
  //                 - field "event" sets the event name (default "message")
  //                 - field "data" adds the value to a list of data lines
  // TODO(lab-02) 3. If the block had at least one data line, push
  //                 { event, data: dataLines.join("\n") } onto `messages`.

  return { messages, rest: normalized };
}
```

> **Tip:** `"a\n\nb\n\n".split("\n\n")` gives `["a", "b", ""]`. The last element, here `""`, is exactly the remainder you need. `Array.prototype.pop()` removes and returns it.

**Checkpoint.**

```bash
npm test -- parseSSE
```

```text
 ✓ src/__tests__/parseSSE.test.ts (7 tests)
 Test Files  1 passed (1)
      Tests  7 passed (7)
```

### Step 3 · The stream reader (hand-written, about 4 minutes)

**Goal.** Read the `fetch` body chunk by chunk, decode it safely, and yield typed events.

**Instructions.** In the same file, complete the loop inside `streamChat`. The request and the error handling are provided:

```ts
export async function* streamChat(messages: ApiMessage[], signal: AbortSignal): AsyncGenerator<StreamEvent> {
  const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ messages }),
    signal,
  });
  if (!response.ok || response.body === null) {
    throw new ApiError(response.status, await readErrorMessage(response));
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    // TODO(lab-02): loop until read() reports done:
    //   - decode each chunk with decoder.decode(value, { stream: true }) and append it to buffer
    //   - parse with parseSSE(buffer); keep parsed.rest as the new buffer
    //   - for each message: const event = toStreamEvent(message); if (event) yield event;
    // TODO(lab-02): after the loop, flush the decoder (decoder.decode()) and parse what is left,
    //   adding "\n\n" so that a final event without a trailing blank line is not lost.
  } finally {
    reader.releaseLock();
  }
}
```

`toStreamEvent()` is provided. It parses the JSON in `data` and returns `null` for event names it does not know. That keeps the client working when later sessions add `citations` and `tool_call` events.

**Checkpoint.** Your editor shows no type errors in `client.ts`. (`npm run typecheck` still reports the unfinished hook until step 4.) There is no separate unit test for this loop: the hook tests mock `streamChat`, and the manual checks in step 5 exercise it.

### Step 4 · The `useChatStream` hook (hand-written, about 11 minutes)

**Goal.** Manage the conversation state while tokens arrive, with stop, error and retry.

**Instructions.** Complete `frontend/src/hooks/useChatStream.ts`. The structure is given. Fill in the `TODO` parts and make the tests turn green one at a time.

```ts
import { useCallback, useEffect, useRef, useState } from "react";
import { streamChat } from "../api/client";
import type { ApiMessage, ChatMessage } from "../types/api";

export type ChatStatus = "idle" | "streaming" | "error";

const MAX_HISTORY = 30; // the backend accepts at most 30 messages

let idCounter = 0;
function newId(): string {
  idCounter += 1;
  return `msg-${Date.now()}-${idCounter}`;
}

/** Messages the backend will accept: no failed or empty messages, at most 30. */
export function toApiHistory(messages: ChatMessage[]): ApiMessage[] {
  return messages
    .filter((m) => m.status !== "error" && m.content.trim() !== "")
    .map(({ role, content }) => ({ role, content }))
    .slice(-MAX_HISTORY);
}

export function useChatStream() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [status, setStatus] = useState<ChatStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const updateMessage = useCallback((id: string, change: (m: ChatMessage) => ChatMessage) => {
    // TODO(lab-02): immutable update of the one message with this id
  }, []);

  const stop = useCallback(() => {
    // TODO(lab-02): abort the running stream, if any
  }, []);

  // TODO(lab-02): abort a running stream when the component using this hook unmounts

  const start = useCallback(
    async (text: string, base: ChatMessage[]) => {
      const content = text.trim();
      // TODO(lab-02): ignore blank text, and ignore a call while a stream is running

      // TODO(lab-02): create the user message and an empty assistant message (status "streaming");
      //               compute history with toApiHistory([...base, userMessage]);
      //               set messages to [...base, userMessage, assistantMessage]; clear error; status "streaming"

      const controller = new AbortController();
      abortRef.current = controller;
      try {
        // TODO(lab-02): for await (const event of streamChat(history, controller.signal)):
        //   token -> append event.data.text to the assistant message
        //   done  -> mark the assistant message "done"
        //   error -> throw new Error(event.data.message)
        // then set status "idle"
      } catch (err) {
        // TODO(lab-02): if controller.signal.aborted -> message "stopped", status "idle"
        //               otherwise -> message "error", setError(...), status "error"
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
      }
    },
    [updateMessage],
  );

  const send = useCallback((text: string) => start(text, messages), [start, messages]);

  const retry = useCallback(() => {
    // TODO(lab-02): find the last user message at index i;
    //               start again with its content and base = messages.slice(0, i)
    return Promise.resolve();
  }, [start, messages]);

  return { messages, status, error, send, stop, retry };
}
```

> **Note:** `send` passes the current `messages` as `base`, and `retry` passes the messages before the last question. `start` never reads `messages` from its closure, so it cannot use a stale value. This is the bug the challenge will ask you to spot.

**Checkpoint.**

```bash
npm test -- useChatStream
```

```text
 ✓ src/__tests__/useChatStream.test.ts (8 tests)
      Tests  8 passed (8)
```

### Step 5 · Wire the page and test it by hand (about 4 minutes)

**Goal.** Connect the hook to the provided components.

**Instructions.** Complete `frontend/src/pages/ChatPage.tsx`:

```tsx
import { ChatLayout } from "../components/chat/ChatLayout";
import { Composer } from "../components/chat/Composer";
import { MessageList } from "../components/chat/MessageList";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { useChatStream } from "../hooks/useChatStream";

export function ChatPage() {
  // TODO(lab-02): call useChatStream() and derive isStreaming from status
  // TODO(lab-02): banner = ErrorBanner when there is an error (onRetry calls retry)
  // TODO(lab-02): composer = Composer with onSend, onStop and isStreaming
  // TODO(lab-02): children = EmptyState when there are no messages, otherwise MessageList
}
```

Then open `http://localhost:5173` and run the manual checks in section 7.

**Checkpoint.** `npm test` shows `15 passed`, or `16 passed` after you add your own test in section 8. `npm run lint && npm run typecheck && npm run build` are clean.

### Step 6 · Commit and log

```bash
git add backend frontend/src
git commit -m "feat: stream chat replies over SSE with a buffered parser and useChatStream hook"
git push -u origin lab-02-pair07
```

Each student writes their own Engineering Log entry for Session 02.

## 6. AI-assisted development instructions

Use the agent **only in step 1** (the backend endpoint) and, at home, for the homework polish (prompt F2 in Document 3). Steps 2–5 are hand-written. You will be asked to explain your parser and hook line by line.

**How to run step 1.**
1. Commit first: `git commit --allow-empty -m "chore: start lab 02"`, so `git diff` later shows only the agent's changes.
2. Start the agent in plan mode (Claude Code: `claude --permission-mode plan`; Codex CLI: `codex`; or GitHub Copilot agent mode).
3. Paste the prompt below and read the plan. Reject the plan if it calls `llm.chat()`, builds SSE strings by hand, uses `StreamingResponse`, or adds a dependency.
4. Approve. When it finishes, complete the checklist.

```text
ENGINEERING OBJECTIVE
Add POST /api/chat/stream to the KnowledgeHub backend. It streams the assistant's reply as
Server-Sent Events: "token" events while the model generates, then one "done" event with
usage, or one "error" event if the gateway fails.

PROJECT CONTEXT
- Repository knowledgehub-ai, branch based on session-02-starter. Read AGENTS.md first.
- Backend: FastAPI, Pydantic v2, uv. backend/app/api/chat.py already contains POST /chat,
  build_messages(req), DEFAULT_TEMPERATURE and the ChatRequest validation from Lab 01.
- backend/app/services/llm.py provides LLMService.stream_chat(messages, temperature), a
  synchronous generator of StreamChunk(text, usage, finish_reason), and raises LLMError
  subclasses (each has .code and .safe_message) before or during iteration.
- backend/tests/conftest.py: FakeLLM.stream_chat yields fake_llm.tokens one by one and raises
  fake_llm.error at index fake_llm.stream_error_at when that is set.
- FastAPI provides native SSE: from fastapi.sse import EventSourceResponse, ServerSentEvent.
  Each yielded ServerSentEvent's data is JSON-encoded.

CONSTRAINTS
- Use response_class=EventSourceResponse and yield ServerSentEvent objects. Do not build SSE
  strings by hand, do not use StreamingResponse, do not add sse-starlette or any dependency.
- The endpoint is a plain def generator (stream_chat is synchronous).
- Must call llm.stream_chat(), never llm.chat(). No simulated streaming.
- Reuse ChatRequest and build_messages(); do not change POST /chat, llm.py or conftest.py.

REQUIRED IMPLEMENTATION
1. In backend/app/api/chat.py add POST /chat/stream:
   - event "token", data {"text": <chunk text>} for every non-empty chunk text;
   - remember the last usage and finish_reason;
   - after the loop, one event "done", data {"usage": {prompt_tokens, completion_tokens,
     total_tokens} or null, "finish_reason": <str or null>};
   - on LLMError: log one warning with the error code only, yield one event "error",
     data {"code": exc.code, "message": exc.safe_message}, and stop (no "done").
2. Create backend/tests/test_chat_stream.py with a small helper that parses the SSE body into
   (event, data) pairs, and these tests:
   - test_stream_returns_event_stream_content_type
   - test_stream_emits_tokens_in_order_then_done (done carries usage)
   - test_stream_error_mid_stream_emits_error_and_no_done (stream_error_at=2, LLMTimeoutError)
   - test_stream_validation_error_returns_422_json (31 messages)
   - test_stream_token_with_newline_stays_one_event (fake token "line one\nline two")
   - test_stream_prepends_system_prompt

SECURITY REQUIREMENTS
- Never log tokens, message content, headers or the API key.
- Error events contain only exc.code and exc.safe_message, never str(exc).
- Validation happens before streaming starts (invalid requests get a normal 422 JSON response).

ACCEPTANCE CRITERIA
- All existing tests still pass; the 6 new tests pass.
- curl -N against the running server shows token events arriving before the answer is complete.
- ruff and mypy report no new errors.

TESTS
Run: cd backend && uv run pytest -q && uv run ruff check . && uv run mypy app

FILES EXPECTED TO CHANGE
backend/app/api/chat.py, backend/tests/test_chat_stream.py (new)

PROCESS
First explain your plan and list files you will change. Wait for my approval before editing.
Do not delete or rewrite unrelated code without asking. After implementing, run the tests
and show results.
```

**Review checklist (complete every item, and paste it into your pull request).**

- [ ] `git diff --stat` lists only `backend/app/api/chat.py` and `backend/tests/test_chat_stream.py`. `pyproject.toml` and `uv.lock` are unchanged.
- [ ] The route is `@router.post("/chat/stream", response_class=EventSourceResponse)` on a plain `def`.
- [ ] The endpoint iterates `llm.stream_chat(...)`. The text `llm.chat(` does not appear inside it.
- [ ] Events are `ServerSentEvent(event=..., data={...})`. No `f"data: ..."` strings.
- [ ] Exactly one final event: `done` on success, or `error` on failure, never both.
- [ ] The error event uses `exc.code` and `exc.safe_message`. The log line contains only the code.
- [ ] The test helper splits the body on blank lines and decodes the JSON. It does not just search for substrings.
- [ ] `curl -N` shows tokens arriving gradually (proof that the streaming is real, not simulated).

> **Warning:** Every test can pass on a "fake streaming" implementation that waits for the full answer and then slices it. The checklist item about `llm.chat(` and the `curl -N` check are what catch it.

If your agent fails the review twice, take the reference endpoint instead (`git checkout upstream/session-02-solution -- backend/app/api/chat.py backend/tests/test_chat_stream.py`). Still complete the checklist on it, and record what happened in your Engineering Log.

## 7. Manual verification steps

Both servers must be running (backend on 8000, frontend on 5173).

| # | Action | Expected result |
|---|---|---|
| 1 | Open `http://localhost:5173` | The empty state with a title and the composer |
| 2 | Ask "List three checks before using the SH-9 safety harness." | Words appear progressively in one assistant bubble; the Send button turns into Stop |
| 3 | Ask "Explain in detail how to inspect a fall-protection harness." and press Stop after two seconds | The partial text stays and is labelled "Stopped"; the button returns to Send; Network tab shows the request as cancelled |
| 4 | Ask a follow-up: "Which of those checks is most often missed?" | The answer refers to the earlier list, which proves the history was sent |
| 5 | Stop the backend (Ctrl+C in terminal 1) and send a question | A red error banner with a plain message and a Retry button; the failed bubble is labelled "Failed" |
| 6 | Start the backend again and press Retry | The same question is answered; the failed bubble is gone; only one copy of the question is shown |
| 7 | Use only the keyboard: Tab to the composer, type, Enter to send, Tab to Stop, Enter | Everything works without a mouse; focus is visible |
| 8 | Developer tools, Elements: inspect the message list | `role="log"`, and `aria-busy="true"` while streaming, `false` afterwards |
| 9 | Browser width 390 px (device toolbar) | No horizontal scrolling; the composer is visible (full polish is homework) |

## 8. Automated test requirements

**Commands.**

```bash
cd backend && uv run pytest -q
cd frontend && npm test && npm run lint && npm run typecheck && npm run build
```

**Tests that must pass.**

| File | Tests |
|---|---|
| `backend/tests/test_chat_stream.py` (agent) | `test_stream_returns_event_stream_content_type`, `test_stream_emits_tokens_in_order_then_done`, `test_stream_error_mid_stream_emits_error_and_no_done`, `test_stream_validation_error_returns_422_json`, `test_stream_token_with_newline_stays_one_event`, `test_stream_prepends_system_prompt` |
| `frontend/src/__tests__/parseSSE.test.ts` (provided) | parses one complete event · keeps an incomplete event as rest · handles an event split mid-line across chunks · parses two events packed into one chunk · accepts CRLF line endings · ignores comment lines such as keep-alive pings · joins multiple data lines with a newline |
| `frontend/src/__tests__/useChatStream.test.ts` (provided) | appends streamed tokens to a single assistant message · never mutates an earlier state snapshot · sends the full history with the second question · stop() aborts the stream and marks the answer as stopped · an error event sets status "error" and shows the server message · aborts the running stream on unmount · retry() resends the last question without the failed answer · ignores blank input and a second send while streaming |

**Your own test.** Add this to `parseSSE.test.ts` and complete it. It covers a case the provided tests do not: the blank line that ends an event is itself split between two chunks.

```ts
it("handles the blank-line delimiter split across two chunks", () => {
  const first = parseSSE('event: token\ndata: {"text":"A"}\n');
  // TODO: assert that first.messages is empty (the event is not finished yet)

  const second = parseSSE(first.rest + '\nevent: done\ndata: {}\n\n');
  // TODO: assert the event names are ["token", "done"]
  // TODO: assert second.rest is ""
});
```

To see how the provided hook tests drive the stream, read `src/__tests__/helpers/controlledStream.ts`. `push(...events)` delivers events, `end()` finishes the stream, and an abort makes it throw an `AbortError`, just like a real `fetch`.

## 9. Expected outputs

**Raw stream (`curl -N`).**

```text
event: token
data: {"text":"Hello"}

event: token
data: {"text":" Lisbon team, have a safe"}

event: token
data: {"text":" and productive day!"}

event: done
data: {"usage":{"prompt_tokens":58,"completion_tokens":11,"total_tokens":69},"finish_reason":"stop"}

```

**Stream that fails mid-answer** (still HTTP 200):

```text
event: token
data: {"text":"The SH-9 harness"}

event: error
data: {"code":"llm_timeout","message":"The AI service took too long to respond. Please try again."}

```

**Validation failure** (HTTP 422, normal JSON, no stream): the same body as in Lab 01, for example `"List should have at most 30 items after validation, not 31"`.

**Frontend tests.**

```text
 ✓ src/__tests__/parseSSE.test.ts (8 tests)
 ✓ src/__tests__/useChatStream.test.ts (8 tests)

 Test Files  2 passed (2)
      Tests  16 passed (16)
```

**The page.** While streaming: the user bubble on the right; the assistant bubble on the left, growing; a small typing indicator until the first token; the Stop button in the composer. After Stop: the partial answer with a grey "Stopped" label. On failure: a red banner at the top, for example "The AI service took too long to respond. Please try again." with a Retry button.

## 10. Common errors

| Error message | Meaning |
|---|---|
| `Access to fetch at 'http://localhost:8000/api/chat/stream' from origin 'http://localhost:5174' has been blocked by CORS policy` | Vite started on a port that is not in `CORS_ORIGINS`. Free port 5173 or ask the TA |
| `TypeError: Failed to fetch` | The backend is not running, or `VITE_API_BASE_URL` points to the wrong address |
| `SyntaxError: Unexpected end of JSON input` | You parsed a `data` value before the event was complete: the parser is not buffering |
| `AbortError: The user aborted a request.` shown in the error banner | The catch block does not check `controller.signal.aborted` before treating the error as a failure |
| Text appears twice ("HHeelllloo") in `npm run dev` | An updater mutates state, and `StrictMode` calls it twice |
| `�` in answers | `decoder.decode(value)` without `{ stream: true }` |
| `422` on the second message after a Stop | An empty assistant message was sent in history. Use `toApiHistory` |
| `ImportError: cannot import name 'EventSourceResponse'` | Backend dependencies are out of date: run `uv sync --locked` |
| Hook test: `Test timed out in 5000ms` | The test's stream never finished. Check that your hook leaves the loop on `done` and does not start a second stream |

## 11. Troubleshooting

**Issue 1: nothing streams. The answer appears all at once.**
1. Run `curl -N` against the backend (step 1). If the events also arrive all at once there, the backend or something between is buffering. Check that the endpoint uses `stream_chat`, and try `127.0.0.1` instead of `localhost`.
2. If `curl -N` streams but the page does not, the problem is in the frontend. Check that your token update creates a new array and a new message object (`prev.map(...)` with `{ ...m, content: ... }`).
3. Check that `streamChat` yields inside the loop, not after it.

**Issue 2: CORS error in the console.**
1. Read the port in the `npm run dev` output. It must be 5173.
2. If another program uses 5173, close it, or ask the TA to add your port to `CORS_ORIGINS` in your `.env` and restart the backend.
3. Never set `allow_origins=["*"]` in code to make the error go away.

**Issue 3: the parser tests fail on the "split mid-line" case.**
1. Print the result of `normalized.split("\n\n")` for the test input.
2. Check that you take the last piece as `rest` before parsing the others.
3. Check that you split each line at the **first** colon only. JSON data contains colons too.

**Issue 4: Stop shows an error banner instead of "Stopped".**
1. In the catch block, check `controller.signal.aborted` **first**.
2. Make sure you use the `controller` created in this call, not `abortRef.current`, which the `finally` block may already have cleared.
3. Run `npm test -- useChatStream -t "stop"`.


## 13. Submission requirements

| Item | Requirement |
|---|---|
| Branch | `lab-02-<pair>`, pushed to your fork. Do not merge your challenge branch into it |
| Pull request | Into your fork's `main`, titled `Lab 02 — <pair>`. Include the completed agent review checklist from section 6 |
| Files | `backend/app/api/chat.py`, `backend/tests/test_chat_stream.py`, `frontend/src/api/client.ts`, `frontend/src/hooks/useChatStream.ts`, `frontend/src/pages/ChatPage.tsx`, `frontend/src/__tests__/parseSSE.test.ts` (with your test) |
| Screenshots | Three screenshots or one short screen recording: streaming in progress, a stopped answer, the error banner |
| Challenge | A photo of your squad's challenge sheet (one per squad, linked from each pair's pull request) |
| Engineering Log | One entry per student, including one AI output you rejected or corrected (from step 1 or the challenge) |
| Deadline | Before the start of Session 03 |

## 14. Grading rubric

Total: 20 points (4 criteria × 5 points).

| Criterion | Excellent (5) | Proficient (4) | Developing (2–3) | Beginning (0–1) |
|---|---|---|---|---|
| SSE parser and stream reading | Buffer-based parser passes all tests, including your own edge case; decoder uses `{ stream: true }` and is flushed; unknown events ignored | All provided tests pass; own test trivial | Parser works only when events line up with chunks | Parser missing or fails most tests |
| `useChatStream` hook | Immutable updates by id; Stop gives "stopped"; errors set status and message; Retry removes the failed turn; unmount aborts; all 8 hook tests pass | One behaviour weak, such as Retry keeping the failed message | Streaming works, but Stop, error or cleanup is missing | Hook missing or does not stream |
| UI integration and accessibility | Page streams live; all four states visible; `role="log"` and `aria-busy` kept; keyboard-only use works; lint, typecheck and build clean | Works with one minor issue | Works only on the happy path | Page not wired |
| AI-assisted backend and Engineering Log | Checklist completed with evidence (curl output, test names); one real correction or rejection logged; backend tests green | Checklist complete; log complete | Checklist partial; log thin | No review; no log |

## 15. Special activity rules: AI-Generated Code Debugging Challenge #1

**What it is.** A 15-minute squad race in the review block (minutes 80–95). Your squad reviews `frontend/src/challenge/useChatStreamAI.ts`, a streaming hook written by an AI assistant. It compiles and seems to work in a quick manual test. It contains **four seeded bugs**. Find them, prove each one with a test, and fix them.

**Squads and roles.** A squad is your pair plus one neighbouring pair: two laptops, four people. Assign roles before the timer starts (if a squad has three people, the reporter also reads):

| Role | Job |
|---|---|
| Reader | Reads the code aloud, line by line, and asks "what if?" at every assumption |
| Tester | Writes tests in `src/__tests__/challenge.test.tsx` on laptop 1 |
| Fixer | Edits `useChatStreamAI.ts` on laptop 2 |
| Reporter | Fills in the squad sheet with the time of each claim, and claims points |

**Setup (do it before minute 80).**

```bash
git switch -c challenge-02-squad03     # use your squad number; never merge this branch
npm test -- challenge --watch
```

**Timing.**

| Minutes | Activity |
|---|---|
| 80–90 | Hunt: find, test and fix. At minute 88 the instructor reveals one hint card |
| 90–95 | Reveal: squads read out claims; the instructor runs the reference tests on the projector; scores go on the board |

**Scoring.**

| Item | Points |
|---|---|
| Bug identified: the symptom a user would see **and** the root cause, in one line each on the sheet | 2 per bug |
| A test that **fails on the original AI code** and passes after your fix | 2 per bug |
| A correct fix | 1 per bug |
| Bonus: a hidden sub-bug related to characters such as `€` (identified and tested) | 2 |
| Other real defects (the instructor decides) | 1 each, maximum 2 |
| Maximum | 24 |

Ties are broken by the time of the squad's last accepted claim. Points count towards participation, not towards the Lab 02 grade.

**Rules and fairness.**
- No AI tools and no web search during the challenge. The purpose is to train your own review skills on AI output.
- Do not open `session-02-solution` or any other squad's screen.
- A test only counts if you show it failing on the original file. Run it before applying the fix, or with `git stash`.
- Do not edit the helpers, `ChatProbe.tsx` or the shared types to make a test pass.
- Every squad member must be able to explain any bug the squad claims. The instructor may ask anyone.
- Claims are checked in the reveal. A wrong claim scores zero but loses nothing.

**Helpers you may use.** `src/__tests__/helpers/fakeFetch.ts` replaces `fetch` with a fake that delivers the chunks you choose:

```ts
import { vi } from "vitest";

/** One SSE event as text, exactly as the backend sends it. */
export const sse = (event: string, data: unknown): string =>
  `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;

export interface SentBody {
  messages: { role: string; content: string }[];
}

/**
 * Replace global fetch. Each call returns a 200 response whose body delivers `chunks` in order,
 * one chunk per read(). With { hang: true } the stream stays open after the last chunk until
 * the request is aborted. Records every request body and abort signal.
 */
export function installFakeFetch(chunks: (string | Uint8Array)[], options: { hang?: boolean } = {}) {
  const encoder = new TextEncoder();
  const signals: AbortSignal[] = [];
  const bodies: SentBody[] = [];
  const fetchMock = vi.fn(async (_url: string, init: RequestInit) => {
    if (init.signal) signals.push(init.signal);
    bodies.push(JSON.parse(String(init.body)) as SentBody);
    let index = 0;
    const reader = {
      async read(): Promise<ReadableStreamReadResult<Uint8Array>> {
        if (index < chunks.length) {
          const chunk = chunks[index++];
          return { done: false, value: typeof chunk === "string" ? encoder.encode(chunk) : chunk };
        }
        if (options.hang) {
          await new Promise<never>((_resolve, reject) => {
            init.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
          });
        }
        return { done: true, value: undefined };
      },
      releaseLock() {},
      async cancel() {},
    };
    return { ok: true, status: 200, body: { getReader: () => reader } } as unknown as Response;
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, signals, bodies };
}
```

`src/challenge/ChatProbe.tsx` is a minimal component that uses the AI hook. It renders a button labelled "Send test message" and one list item per message, with the text `role: content`. Use it with `render` and `screen` from React Testing Library when you need to check what the user actually sees.

A test skeleton to start from:

```tsx
import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useChatStreamAI } from "../challenge/useChatStreamAI";
import { installFakeFetch, sse } from "./helpers/fakeFetch";

afterEach(() => {
  vi.unstubAllGlobals();
});

it("bug N: <what the user should experience>", async () => {
  const fake = installFakeFetch([sse("token", { text: "Hello" }), sse("done", { usage: null, finish_reason: "stop" })]);
  const { result } = renderHook(() => useChatStreamAI());
  await act(async () => {
    await result.current.send("Hi");
  });
  // TODO: assert on result.current, fake.bodies, fake.signals, or (with ChatProbe) the screen
});
```

**After the challenge.** Write the bug your squad missed, or the one that surprised you most, in your Engineering Log under "one AI output I rejected or corrected".
