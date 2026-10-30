import { ChatLayout } from "../components/chat/ChatLayout";
import { Composer } from "../components/chat/Composer";
import { MessageList } from "../components/chat/MessageList";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { useChatStream } from "../hooks/useChatStream";

export function ChatPage() {
  // TODO(lab-02): call useChatStream() and derive isStreaming from status
  // TODO(lab-02): banner = ErrorBanner when there is an error (onRetry calls retry)
  // TODO(lab-02): composer = Composer with onSend, onStop and isStreaming
  // TODO(lab-02): children = EmptyState when there are no messages, otherwise MessageList
}
