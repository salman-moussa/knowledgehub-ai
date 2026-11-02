import { useEffect, useState } from "react";
import type { Conversation } from "../../types/api";

interface ConversationSidebarProps {
  conversations: Conversation[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  loading?: boolean;
  /** Reference time for "5 min ago" (tests pass a fixed value). */
  now?: number;
}

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86_400_000],
  ["hour", 3_600_000],
  ["minute", 60_000],
];
const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** The current time, updated every minute so "5 minutes ago" stays true. */
function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

function timeAgo(iso: string, now: number): string {
  const elapsed = now - new Date(iso).getTime();
  for (const [unit, ms] of UNITS) {
    if (elapsed >= ms) return relative.format(-Math.floor(elapsed / ms), unit);
  }
  return "just now";
}

/** Previous conversations, newest first. Each item is a button; the active one has aria-current. */
export function ConversationSidebar({
  conversations,
  activeId,
  onSelect,
  onNew,
  loading = false,
  now,
}: ConversationSidebarProps) {
  const clock = useNow();
  const current = now ?? clock;
  const sorted = [...conversations].sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at));
  return (
    <nav aria-label="Conversations" className="flex h-full flex-col">
      <div className="border-b border-slate-200 p-3">
        <button
          type="button"
          onClick={onNew}
          className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-900 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300"
        >
          New conversation
        </button>
      </div>
      {loading ? (
        <p className="p-4 text-sm text-slate-500">Loading conversations...</p>
      ) : sorted.length === 0 ? (
        <p className="p-4 text-sm text-slate-500">No conversations yet</p>
      ) : (
        <ul className="min-h-0 flex-1 overflow-y-auto p-2">
          {sorted.map((conversation) => {
            const active = conversation.id === activeId;
            return (
              <li key={conversation.id}>
                <button
                  type="button"
                  onClick={() => onSelect(conversation.id)}
                  aria-current={active ? "true" : undefined}
                  className={`w-full rounded-md px-3 py-2 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300 ${
                    active ? "bg-slate-200 text-slate-900" : "text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  <span className="block truncate text-sm">{conversation.title ?? "Untitled conversation"}</span>
                  <span className="block text-xs text-slate-500">{timeAgo(conversation.updated_at, current)}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </nav>
  );
}
