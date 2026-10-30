// Instructor fix of useChatStreamAI.ts (Debugging Challenge #1). Published after the Lab 02 deadline.
// Fix 1: immutable updates by id. Fix 2: `messages` in the dependency list. Fix 3: abort on unmount.
// Fix 4 (and bonus): a buffered parser (parseSSE) and decode(value, { stream: true }).
import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE_URL, parseSSE } from "../api/client";
import type { ChatMessage } from "../types/api";

export function useChatStreamAI() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const stop = useCallback(() => {
    abortRef.current?.abort();
  }, []);
  useEffect(() => () => stop(), [stop]); // fix 3

  const send = useCallback(
    async (text: string) => {
      const userMessage: ChatMessage = {
        id: Math.random().toString(36).slice(2),
        role: "user",
        content: text,
        status: "done",
      };
      const assistantMessage: ChatMessage = {
        id: Math.random().toString(36).slice(2),
        role: "assistant",
        content: "",
        status: "streaming",
      };
      const history = [...messages, userMessage].map(({ role, content }) => ({ role, content }));

      setMessages((prev) => [...prev, userMessage, assistantMessage]);
      setIsStreaming(true);
      setError(null);

      const controller = new AbortController();
      abortRef.current = controller;

      try {
        const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ messages: history }),
          signal: controller.signal,
        });
        if (!response.ok || !response.body) {
          throw new Error(`Request failed with status ${response.status}`);
        }
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true }); // fix 4 + bonus
          const parsed = parseSSE(buffer); // fix 4
          buffer = parsed.rest;
          for (const message of parsed.messages) {
            const data = JSON.parse(message.data);
            if (message.event === "token") {
              setMessages((prev) =>
                prev.map((m) => (m.id === assistantMessage.id ? { ...m, content: m.content + data.text } : m)),
              ); // fix 1
            } else if (message.event === "done") {
              setMessages((prev) => prev.map((m) => (m.id === assistantMessage.id ? { ...m, status: "done" } : m)));
            } else if (message.event === "error") {
              setError(data.message);
            }
          }
        }
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setError("Something went wrong. Please try again.");
        }
      } finally {
        setIsStreaming(false);
      }
    },
    [messages], // fix 2
  );

  return { messages, isStreaming, error, send, stop };
}
