import { useState } from "react";
import { KNOWLEDGE_BASES } from "../api/knowledgeBases";
import { ChatLayout } from "../components/chat/ChatLayout";
import { Composer } from "../components/chat/Composer";
import { MessageList } from "../components/chat/MessageList";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { useChatStream } from "../hooks/useChatStream";

export function ChatPage() {
  const { messages, status, error, send, stop, retry } = useChatStream();
  const [kbId, setKbId] = useState(""); // "" = plain chat without documents
  const isStreaming = status === "streaming";
  return (
    <ChatLayout
      banner={error ? <ErrorBanner message={error} onRetry={() => void retry()} /> : null}
      composer={
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-2 text-sm">
            <label htmlFor="kb-select" className="text-slate-600">
              Answer from
            </label>
            <select
              id="kb-select"
              value={kbId}
              onChange={(event) => setKbId(event.target.value)}
              disabled={isStreaming}
              className="min-w-0 rounded-md border border-slate-300 bg-white px-2 py-1 text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300"
            >
              <option value="">No documents (plain chat)</option>
              {KNOWLEDGE_BASES.map((kb) => (
                <option key={kb.id} value={kb.id}>
                  {kb.name}
                </option>
              ))}
            </select>
          </div>
          <Composer onSend={(text) => void send(text, kbId || undefined)} onStop={stop} isStreaming={isStreaming} />
        </div>
      }
    >
      {messages.length === 0 ? (
        <EmptyState title="Ask KnowledgeHub" description="Questions about Meridian policies, products and procedures." />
      ) : (
        <MessageList messages={messages} isStreaming={isStreaming} />
      )}
    </ChatLayout>
  );
}
