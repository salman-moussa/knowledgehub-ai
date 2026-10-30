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
