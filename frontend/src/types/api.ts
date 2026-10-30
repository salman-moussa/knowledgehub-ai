// Shared types. They mirror the backend schemas and the SSE events of POST /api/chat/stream.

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
