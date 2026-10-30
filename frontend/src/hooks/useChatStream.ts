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
    setMessages((prev) => prev.map((m) => (m.id === id ? change(m) : m)));
  }, []);

  const stop = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  useEffect(() => () => stop(), [stop]);

  const start = useCallback(
    async (text: string, base: ChatMessage[]) => {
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
        for await (const event of streamChat(history, controller.signal)) {
          if (event.event === "token") {
            const piece = event.data.text;
            updateMessage(assistantId, (m) => ({ ...m, content: m.content + piece }));
          } else if (event.event === "done") {
            updateMessage(assistantId, (m) => ({ ...m, status: "done" }));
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

  const send = useCallback((text: string) => start(text, messages), [start, messages]);

  const retry = useCallback(() => {
    let i = messages.length - 1;
    while (i >= 0 && messages[i].role !== "user") i -= 1;
    if (i < 0) return Promise.resolve();
    return start(messages[i].content, messages.slice(0, i));
  }, [start, messages]);

  return { messages, status, error, send, stop, retry };
}
