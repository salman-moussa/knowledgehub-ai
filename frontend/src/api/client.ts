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
  const blocks = normalized.split("\n\n");
  const rest = blocks.pop() ?? "";
  const messages: SSEMessage[] = [];
  for (const block of blocks) {
    let event = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line === "" || line.startsWith(":")) continue;
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "event") event = value;
      else if (field === "data") dataLines.push(value);
    }
    if (dataLines.length > 0) messages.push({ event, data: dataLines.join("\n") });
  }
  return { messages, rest };
}

const KNOWN_EVENTS = new Set(["token", "citations", "done", "error"]);

/**
 * Turn a parsed SSE message into a typed event, parsing the JSON in `data`.
 * Returns null for event names this client does not know, so later events
 * (tool_call) do not break older clients.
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

/** Stream an answer. With `kbId` the backend answers from that knowledge base and sends a citations event. */
export async function* streamChat(
  messages: ApiMessage[],
  signal: AbortSignal,
  kbId?: string,
): AsyncGenerator<StreamEvent> {
  const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(kbId ? { messages, kb_id: kbId } : { messages }),
    signal,
  });
  if (!response.ok || response.body === null) {
    throw new ApiError(response.status, await readErrorMessage(response));
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSSE(buffer);
      buffer = parsed.rest;
      for (const message of parsed.messages) {
        const event = toStreamEvent(message);
        if (event) yield event;
      }
    }
    buffer += decoder.decode();
    for (const message of parseSSE(buffer + "\n\n").messages) {
      const event = toStreamEvent(message);
      if (event) yield event;
    }
  } finally {
    reader.releaseLock();
  }
}
