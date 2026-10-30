import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";

interface ComposerProps {
  onSend: (text: string) => void;
  onStop: () => void;
  isStreaming: boolean;
}

/** Text input with one button: Send when idle, Stop while an answer streams. Enter sends, Shift+Enter adds a line. */
export function Composer({ onSend, onStop, isStreaming }: ComposerProps) {
  const [text, setText] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const canSend = !isStreaming && text.trim() !== "";

  function submit() {
    if (!canSend) return;
    onSend(text);
    setText("");
    inputRef.current?.focus();
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    submit();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form className="flex items-end gap-2" onSubmit={handleSubmit}>
      <label htmlFor="composer-input" className="sr-only">
        Your question
      </label>
      <textarea
        id="composer-input"
        ref={inputRef}
        rows={2}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Ask about Meridian policies, products or procedures"
        className="min-w-0 flex-1 resize-none rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus-visible:border-slate-500 focus-visible:ring-2 focus-visible:ring-slate-300"
      />
      {/* One element for both states, so keyboard focus stays on it when Stop turns back into Send.
          aria-disabled instead of disabled: a disabled button would drop the focus. */}
      <button
        type={isStreaming ? "button" : "submit"}
        onClick={isStreaming ? onStop : undefined}
        aria-disabled={!isStreaming && !canSend}
        className={`h-11 shrink-0 rounded-xl px-4 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 aria-disabled:cursor-not-allowed aria-disabled:opacity-40 ${
          isStreaming
            ? "border border-slate-300 bg-white text-slate-900 hover:bg-slate-100 focus-visible:ring-slate-400"
            : "bg-slate-900 text-white hover:bg-slate-700 focus-visible:ring-slate-500"
        }`}
      >
        {isStreaming ? "Stop" : "Send"}
      </button>
    </form>
  );
}
