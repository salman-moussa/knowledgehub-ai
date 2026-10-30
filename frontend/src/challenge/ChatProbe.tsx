import { useChatStreamAI } from "./useChatStreamAI";

/** Minimal UI for the AI hook, for tests that check what the user sees. Do not edit. */
export function ChatProbe() {
  const { messages, send } = useChatStreamAI();
  return (
    <div>
      <button type="button" onClick={() => void send("Hello")}>
        Send test message
      </button>
      <ul>
        {messages.map((message) => (
          <li key={message.id}>{`${message.role}: ${message.content}`}</li>
        ))}
      </ul>
    </div>
  );
}
