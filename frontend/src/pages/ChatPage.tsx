import { ChatLayout } from "../components/chat/ChatLayout";
import { Composer } from "../components/chat/Composer";
import { MessageList } from "../components/chat/MessageList";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { useChatStream } from "../hooks/useChatStream";

export function ChatPage() {
  const { messages, status, error, send, stop, retry } = useChatStream();
  const isStreaming = status === "streaming";
  return (
    <ChatLayout
      banner={error ? <ErrorBanner message={error} onRetry={() => void retry()} /> : null}
      composer={<Composer onSend={(text) => void send(text)} onStop={stop} isStreaming={isStreaming} />}
    >
      {messages.length === 0 ? (
        <EmptyState title="Ask KnowledgeHub" description="Questions about Meridian policies, products and procedures." />
      ) : (
        <MessageList messages={messages} isStreaming={isStreaming} />
      )}
    </ChatLayout>
  );
}
