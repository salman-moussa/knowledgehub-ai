import type { ApiMessage, StreamEvent } from "../types/api";

/** Backend address. Set VITE_API_BASE_URL in frontend/.env.development to change it (not a secret). */
export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

/** An HTTP error from the backend, carrying the safe message from its error body. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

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

const KNOWN_EVENTS = new Set(["token", "done", "error"]);

/**
 * Turn a parsed SSE message into a typed event, parsing the JSON in `data`.
 * Returns null for event names this client does not know, so later events
 * (citations, tool_call) do not break older clients.
 */
export function toStreamEvent(message: SSEMessage): StreamEvent | null {
  if (!KNOWN_EVENTS.has(message.event)) return null;
  return { event: message.event, data: JSON.parse(message.data) } as StreamEvent;
}

/** The safe message from an error body `{"detail": {"code", "message"}}`, or a plain fallback. */
async function readErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: { message?: unknown } };
    if (typeof body.detail?.message === "string") return body.detail.message;
  } catch {
    // the body was not JSON; use the fallback below
  }
  if (response.status === 422) return "The question could not be sent. Check its length and try again.";
  return `The server returned an error (HTTP ${response.status}). Please try again.`;
}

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
