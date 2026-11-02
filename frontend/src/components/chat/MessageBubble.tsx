import type { ChatMessage } from "../../types/api";
import { Spinner } from "../common/Spinner";
import { CitationList } from "./CitationList";
import { ToolCallChips } from "./ToolCallChips";

interface MessageBubbleProps {
  message: ChatMessage;
}

export function MessageBubble({ message }: MessageBubbleProps) {
  const isUser = message.role === "user";
  const waitingForFirstToken = message.status === "streaming" && message.content === "";
  const bubbleStyle = isUser
    ? "bg-slate-900 text-white"
    : message.status === "error"
      ? "border border-red-200 bg-white text-slate-900"
      : "border border-slate-200 bg-white text-slate-900";

  return (
    <div className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
      <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${bubbleStyle}`}>
        <span className="sr-only">{isUser ? "You said:" : "Assistant said:"}</span>
        {message.toolCalls ? <ToolCallChips calls={message.toolCalls} /> : null}
        {waitingForFirstToken ? (
          <Spinner label="Assistant is typing" />
        ) : (
          <p className="whitespace-pre-wrap break-words">{message.content}</p>
        )}
        {message.citations ? <CitationList citations={message.citations} /> : null}
        {message.status === "stopped" ? <p className="mt-1 text-xs text-slate-500">Stopped</p> : null}
        {message.status === "error" ? <p className="mt-1 text-xs font-medium text-red-700">Failed</p> : null}
      </div>
      {message.rewrittenQuery ? (
        <p className="mt-1 max-w-[85%] text-right text-xs text-slate-500">Searched for: {message.rewrittenQuery}</p>
      ) : null}
    </div>
  );
}
