import { useEffect, useRef } from "react";
import type { ChatMessage } from "../../types/api";
import { MessageBubble } from "./MessageBubble";

interface MessageListProps {
  messages: ChatMessage[];
  /** While true, aria-busy tells screen readers to wait instead of announcing every token. */
  isStreaming: boolean;
}

export function MessageList({ messages, isStreaming }: MessageListProps) {
  const scrollRef = useRef<HTMLDivElement>(null);

  // Keep the newest text in view while tokens arrive.
  useEffect(() => {
    const element = scrollRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [messages]);

  return (
    <div
      ref={scrollRef}
      role="log"
      aria-live="polite"
      aria-busy={isStreaming}
      aria-label="Conversation"
      className="min-h-0 flex-1 overflow-y-auto"
    >
      <ol className="mx-auto flex w-full max-w-3xl flex-col gap-4 px-4 py-6">
        {messages.map((message) => (
          <li key={message.id}>
            <MessageBubble message={message} />
          </li>
        ))}
      </ol>
    </div>
  );
}
