import { useCallback, useEffect, useRef, useState } from "react";
import { streamChat, streamConversationMessage } from "../api/client";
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
  const kbIdRef = useRef<string | undefined>(undefined); // the knowledge base of the last question, for retry
  const conversationRef = useRef<string | undefined>(undefined); // the conversation of the last question, for retry

  const updateMessage = useCallback((id: string, change: (m: ChatMessage) => ChatMessage) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? change(m) : m)));
  }, []);

  const stop = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  useEffect(() => () => stop(), [stop]);

  const start = useCallback(
    async (text: string, base: ChatMessage[], kbId?: string, conversationId?: string) => {
      const content = text.trim();
      if (content === "" || abortRef.current !== null) return;

      const userMessage: ChatMessage = { id: newId(), role: "user", content, status: "done" };
      const assistantId = newId();
      const history = toApiHistory([...base, userMessage]);
      setMessages([...base, userMessage, { id: assistantId, role: "assistant", content: "", status: "streaming" }]);
      setError(null);
      setStatus("streaming");

      const controller = new AbortController();
      abortRef.current = controller;
      try {
        // A stored conversation gets only the new message: the server loads the history itself.
        const events = conversationId
          ? streamConversationMessage(conversationId, content, controller.signal)
          : streamChat(history, controller.signal, kbId);
        for await (const event of events) {
          if (event.event === "token") {
            const piece = event.data.text;
            updateMessage(assistantId, (m) => ({ ...m, content: m.content + piece }));
          } else if (event.event === "citations") {
            const citations = event.data.citations;
            updateMessage(assistantId, (m) => ({ ...m, citations }));
          } else if (event.event === "tool_call") {
            const call = event.data;
            updateMessage(assistantId, (m) => ({ ...m, toolCalls: [...(m.toolCalls ?? []), call] }));
          } else if (event.event === "done") {
            // In RAG mode the server sends the validated answer (invalid markers removed); it replaces the streamed text.
            const answer = event.data.answer;
            updateMessage(assistantId, (m) => ({ ...m, content: answer ?? m.content, status: "done" }));
            const rewritten = event.data.rewritten_query;
            if (rewritten) updateMessage(userMessage.id, (m) => ({ ...m, rewrittenQuery: rewritten }));
          } else {
            throw new Error(event.data.message);
          }
        }
        setStatus("idle");
      } catch (err) {
        if (controller.signal.aborted) {
          updateMessage(assistantId, (m) => ({ ...m, status: "stopped" }));
          setStatus("idle");
        } else {
          updateMessage(assistantId, (m) => ({ ...m, status: "error" }));
          setError(err instanceof Error ? err.message : "Something went wrong. Please try again.");
          setStatus("error");
        }
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
      }
    },
    [updateMessage],
  );

  /**
   * Send a question. With `kbId` the answer comes from that knowledge base, with citations.
   * With `conversationId` the question is posted to that stored conversation instead.
   */
  const send = useCallback(
    (text: string, kbId?: string, conversationId?: string) => {
      kbIdRef.current = kbId;
      conversationRef.current = conversationId;
      return start(text, messages, kbId, conversationId);
    },
    [start, messages],
  );

  const retry = useCallback(() => {
    let i = messages.length - 1;
    while (i >= 0 && messages[i].role !== "user") i -= 1;
    if (i < 0) return Promise.resolve();
    return start(messages[i].content, messages.slice(0, i), kbIdRef.current, conversationRef.current);
  }, [start, messages]);

  /** Replace the shown messages, for example with a stored conversation. Stops a running answer first. */
  const load = useCallback(
    (next: ChatMessage[]) => {
      stop();
      setMessages(next);
      setError(null);
      setStatus("idle");
    },
    [stop],
  );

  return { messages, status, error, send, stop, retry, load };
}
