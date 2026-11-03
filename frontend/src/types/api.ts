// Shared types. They mirror the backend schemas and the SSE events of POST /api/chat/stream.

export type Role = "user" | "assistant";
export type MessageStatus = "streaming" | "done" | "stopped" | "error";

export interface ChatMessage {
  id: string;
  role: Role;
  content: string;
  status: MessageStatus;
  /** RAG mode only: the validated sources, in first-use order. */
  citations?: Citation[];
  /** Conversations only, on user messages: the standalone query retrieval searched for, when it was rewritten. */
  rewrittenQuery?: string;
  /** Conversations only, on assistant messages: the live data tools the backend ran for this answer (Session 8). */
  toolCalls?: ToolCallInfo[];
}

/** One executed tool call: the `tool_call` SSE event and an entry of a stored message's `tool_calls`. */
export interface ToolCallInfo {
  id: string;
  name: string;
  /** The arguments as the model wrote them (JSON text). */
  arguments: string;
  ok: boolean;
  /** An error code such as "permission_denied" when ok is false. */
  error: string | null;
  iteration: number;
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

/** Usage stored with a conversation answer (POST /api/conversations/{id}/messages). */
export interface TurnUsage {
  tokens_in: number;
  tokens_out: number;
  latency_ms: number;
  cost_usd: number;
}

/**
 * `abstained` and `answer` (the validated text) are sent only in RAG mode.
 * `message_id` and `rewritten_query` are sent only by conversation streams.
 */
export interface DoneData {
  usage: Usage | TurnUsage | null;
  finish_reason: string | null;
  abstained?: boolean;
  answer?: string;
  message_id?: number;
  rewritten_query?: string | null;
}

export type StreamEvent =
  | { event: "token"; data: { text: string } }
  | { event: "citations"; data: { citations: Citation[] } }
  | { event: "tool_call"; data: ToolCallInfo }
  | { event: "done"; data: DoneData }
  | { event: "error"; data: { code: string; message: string } };

/** One validated source of a RAG answer (backend schema Citation). Pages are null for DOCX, TXT and CSV. */
export interface Citation {
  n: number;
  document_id: string;
  filename: string;
  page_start: number | null;
  page_end: number | null;
  chunk_id: number;
  snippet: string;
  /** Session 10: false when the cited text does not support the sentence; missing or null = not checked. */
  verified?: boolean | null;
}

/** A stored conversation (GET /api/conversations). The title is null until the first question. */
export interface Conversation {
  id: string;
  kb_id: string;
  title: string | null;
  updated_at: string;
}

/** A stored message (GET /api/conversations/{id}/messages). */
export interface StoredMessage {
  id: number;
  role: "user" | "assistant" | "tool";
  content: string;
  rewritten_query: string | null;
  citations: Citation[] | null;
  tool_calls?: ToolCallInfo[] | null;
  created_at: string;
}

/** Roles from the backend (users.role). */
export type UserRole = "admin" | "editor" | "employee";

/** The signed-in user (GET /api/auth/me). Role and department come from the database on every request. */
export interface User {
  id: string;
  email: string;
  role: UserRole;
  department: string | null;
}

/** A knowledge base the user may read (GET /api/kbs). */
export interface KnowledgeBase {
  id: string;
  name: string;
  description: string | null;
}

export type DocumentStatus = "pending" | "processing" | "indexed" | "failed" | "deleted";

/** One document of a knowledge base (backend DocumentOut): upload response and GET /api/kbs/{id}/documents. */
export interface DocumentOut {
  id: string;
  kb_id: string;
  filename: string;
  mime_type: string;
  version: number;
  status: DocumentStatus;
  error: string | null;
  page_count: number | null;
  created_at: string;
  indexed_at: string | null;
  /** Capstone versioning: the previous version of the same file, and false once a newer version is indexed. */
  supersedes_id?: string | null;
  is_latest?: boolean;
}

/** One user on one UTC day (GET /api/admin/usage, Session 10). Cost is estimated from configured rates. */
export interface UsageTotals {
  requests: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  latency_ms_avg: number;
  latency_ms_p95: number;
}

export interface UsageRow extends UsageTotals {
  day: string;
  user_id: string;
  email: string;
}

export interface UsageReport {
  from_date: string;
  to_date: string;
  rows: UsageRow[];
  totals: UsageTotals;
  note: string;
}
