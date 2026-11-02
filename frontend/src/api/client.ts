import type {
  ApiMessage,
  Conversation,
  DocumentOut,
  KnowledgeBase,
  StoredMessage,
  StreamEvent,
  UsageReport,
  User,
} from "../types/api";

/** Backend address. Set VITE_API_BASE_URL in frontend/.env.development to change it (not a secret). */
export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

/** An HTTP error from the backend, carrying the code and the safe message from its error body. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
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

const KNOWN_EVENTS = new Set(["token", "citations", "tool_call", "done", "error"]);

/**
 * Turn a parsed SSE message into a typed event, parsing the JSON in `data`.
 * Returns null for event names this client does not know, so events added
 * later do not break older clients (tool_call is known since Session 8).
 */
export function toStreamEvent(message: SSEMessage): StreamEvent | null {
  if (!KNOWN_EVENTS.has(message.event)) return null;
  return { event: message.event, data: JSON.parse(message.data) } as StreamEvent;
}

interface ErrorBody {
  detail?: { code?: unknown; message?: unknown } | string;
}

/** An ApiError from an error body `{"detail": {"code", "message"}}`, or a plain fallback. */
async function toApiError(response: Response): Promise<ApiError> {
  let code = `http_${response.status}`;
  let message = `The server returned an error (HTTP ${response.status}). Please try again.`;
  if (response.status === 422) message = "The question could not be sent. Check its length and try again.";
  try {
    const body = (await response.json()) as ErrorBody;
    if (typeof body.detail === "object" && body.detail !== null) {
      if (typeof body.detail.code === "string") code = body.detail.code;
      if (typeof body.detail.message === "string") message = body.detail.message;
    }
  } catch {
    // the body was not JSON; keep the fallback
  }
  return new ApiError(response.status, code, message);
}

const TOKEN_KEY = "kh.token";
/** Sent on window when the backend answers 401: the token expired or was rejected. useAuth() signs out. */
export const UNAUTHORIZED_EVENT = "kh:unauthorized";

/** The access token from POST /api/auth/login (Session 9). Kept in localStorage, nowhere else. */
export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null; // storage blocked (private mode)
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // storage blocked: the user signs in again next time
  }
}

/** Headers for the streaming requests, with the bearer token when signed in (apiFetch adds it the same way). */
function headers(extra: Record<string, string> = {}): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}`, ...extra } : extra;
}

async function checked(response: Response): Promise<Response> {
  if (response.ok) return response;
  if (response.status === 401 && getToken()) {
    setToken(null);
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  }
  throw await toApiError(response);
}

/**
 * fetch() for the JSON API: adds the bearer token, throws ApiError(status, code, message) for non-2xx
 * responses, and returns undefined for 204 No Content.
 */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const merged = new Headers(init.headers);
  const token = getToken();
  if (token) merged.set("Authorization", `Bearer ${token}`);
  const response = await checked(await fetch(`${API_BASE_URL}${path}`, { ...init, headers: merged }));
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Log in with the OAuth2 password form (username = email). Stores and returns the token. */
export async function login(email: string, password: string): Promise<string> {
  const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    body: new URLSearchParams({ username: email, password }),
  });
  if (!response.ok) throw await toApiError(response);
  const { access_token } = (await response.json()) as { access_token: string };
  setToken(access_token);
  return access_token;
}

export function getMe(): Promise<User> {
  return apiFetch<User>("/api/auth/me");
}

/** The knowledge bases the signed-in user may read. */
export function listKbs(): Promise<KnowledgeBase[]> {
  return apiFetch<KnowledgeBase[]>("/api/kbs");
}

export function listConversations(): Promise<Conversation[]> {
  return apiFetch<Conversation[]>("/api/conversations");
}

export function createConversation(kbId: string): Promise<Conversation> {
  return apiFetch<Conversation>("/api/conversations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kb_id: kbId }),
  });
}

export function listMessages(conversationId: string): Promise<StoredMessage[]> {
  return apiFetch<StoredMessage[]>(`/api/conversations/${encodeURIComponent(conversationId)}/messages`);
}

/** Stream an answer. With `kbId` the backend answers from that knowledge base and sends a citations event. */
export function streamChat(messages: ApiMessage[], signal: AbortSignal, kbId?: string): AsyncGenerator<StreamEvent> {
  return streamEvents("/api/chat/stream", kbId ? { messages, kb_id: kbId } : { messages }, signal);
}

/** Post one new message to a stored conversation. Only the content is sent: the server loads the history. */
export function streamConversationMessage(
  conversationId: string,
  content: string,
  signal: AbortSignal,
): AsyncGenerator<StreamEvent> {
  return streamEvents(`/api/conversations/${encodeURIComponent(conversationId)}/messages`, { content }, signal);
}

async function* streamEvents(path: string, body: unknown, signal: AbortSignal): AsyncGenerator<StreamEvent> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: headers({ "Content-Type": "application/json", Accept: "text/event-stream" }),
    body: JSON.stringify(body),
    signal,
  });
  await checked(response);
  if (response.body === null) throw new ApiError(response.status, "empty_body", "The server sent no stream.");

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

// Knowledge management (Session 9, Prompt F.2). The backend checks role and KB access on every call.

export function listDocuments(kbId: string): Promise<DocumentOut[]> {
  return apiFetch<DocumentOut[]>(`/api/kbs/${encodeURIComponent(kbId)}/documents`);
}

/** Multipart upload. No Content-Type header: the browser adds it with the boundary. */
export function uploadDocument(kbId: string, file: File): Promise<DocumentOut> {
  const body = new FormData();
  body.append("file", file);
  return apiFetch<DocumentOut>(`/api/kbs/${encodeURIComponent(kbId)}/documents`, { method: "POST", body });
}

export function deleteDocument(documentId: string): Promise<void> {
  return apiFetch<void>(`/api/documents/${encodeURIComponent(documentId)}`, { method: "DELETE" });
}

export function reindexDocument(documentId: string): Promise<DocumentOut> {
  return apiFetch<DocumentOut>(`/api/documents/${encodeURIComponent(documentId)}/reindex`, { method: "POST" });
}

/** Admins only (Session 10): tokens, estimated cost and latency per user per UTC day. Dates are YYYY-MM-DD. */
export function getUsage(fromDate: string, toDate: string): Promise<UsageReport> {
  const query = new URLSearchParams({ from_date: fromDate, to_date: toDate });
  return apiFetch<UsageReport>(`/api/admin/usage?${query.toString()}`);
}
