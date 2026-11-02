import { useCallback, useEffect, useState } from "react";
import { ApiError, createConversation, listConversations, listMessages } from "../api/client";
import type { ChatMessage, Conversation, StoredMessage } from "../types/api";

/** Stored messages as chat messages. Tool results are not shown. */
export function toChatMessages(stored: StoredMessage[]): ChatMessage[] {
  return stored.flatMap((m): ChatMessage[] =>
    m.role === "tool"
      ? []
      : [
          {
            id: `stored-${m.id}`,
            role: m.role,
            content: m.content,
            status: "done",
            ...(m.citations ? { citations: m.citations } : {}),
            ...(m.tool_calls ? { toolCalls: m.tool_calls } : {}),
            ...(m.rewritten_query ? { rewrittenQuery: m.rewritten_query } : {}),
          },
        ],
  );
}

function messageOf(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong. Please try again.";
}

/** The current user's conversations (newest first, as the server sends them) and the selected one. */
export function useConversations() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(
    () =>
      listConversations()
        .then(
          (list) => {
            setConversations(list);
            setError(null);
          },
          (err: unknown) => setError(messageOf(err)),
        )
        .finally(() => setLoading(false)),
    [],
  );

  useEffect(() => {
    void refresh(); // load once on mount; the state changes when the request finishes
  }, [refresh]);

  /** Create a conversation for `kbId` and make it the active one. */
  const startNew = useCallback(async (kbId: string): Promise<Conversation> => {
    const conversation = await createConversation(kbId);
    setConversations((prev) => [conversation, ...prev]);
    setActiveId(conversation.id);
    return conversation;
  }, []);

  /** Make `id` active and return its messages; null when it failed (a 404 goes back to the list). */
  const select = useCallback(
    async (id: string): Promise<ChatMessage[] | null> => {
      setActiveId(id);
      try {
        const messages = toChatMessages(await listMessages(id));
        setError(null);
        return messages;
      } catch (err) {
        setActiveId(null);
        setError(err instanceof ApiError && err.status === 404 ? "Conversation not found" : messageOf(err));
        if (err instanceof ApiError && err.status === 404) void refresh();
        return null;
      }
    },
    [refresh],
  );

  /** Leave the active conversation: the next question starts a new one. */
  const clearActive = useCallback(() => setActiveId(null), []);

  return { conversations, activeId, loading, error, refresh, startNew, select, clearActive };
}
