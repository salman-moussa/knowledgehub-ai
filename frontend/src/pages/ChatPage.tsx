import { useEffect, useState } from "react";
import { listKbs } from "../api/client";
import { ChatLayout } from "../components/chat/ChatLayout";
import { Composer } from "../components/chat/Composer";
import { ConversationSidebar } from "../components/chat/ConversationSidebar";
import { MessageList } from "../components/chat/MessageList";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { NavBar } from "../components/common/NavBar";
import { useChatStream } from "../hooks/useChatStream";
import { useConversations } from "../hooks/useConversations";
import type { KnowledgeBase } from "../types/api";

export function ChatPage() {
  const { messages, status, error, send, stop, retry, load } = useChatStream();
  const { conversations, activeId, loading, error: listError, refresh, startNew, select, clearActive } =
    useConversations();
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [kbId, setKbId] = useState(""); // "" = plain chat without documents (not stored)
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [kbError, setKbError] = useState<string | null>(null);

  // The knowledge bases this user may read (GET /api/kbs, Session 9). The first one is the default.
  useEffect(() => {
    let cancelled = false;
    listKbs()
      .then((list) => {
        if (cancelled) return;
        setKbs(list);
        setKbId((current) => current || (list[0]?.id ?? ""));
      })
      .catch((err: unknown) => {
        if (!cancelled) setKbError(err instanceof Error ? err.message : "The knowledge bases could not be loaded.");
      });
    return () => {
      cancelled = true;
    };
  }, []);
  const isStreaming = status === "streaming";
  // A stored conversation always answers from the knowledge base it was created with.
  const active = conversations.find((c) => c.id === activeId);
  const selectedKb = active ? active.kb_id : kbId;

  async function handleSend(text: string) {
    setStartError(null);
    if (!selectedKb) {
      await send(text);
      return;
    }
    let id = activeId;
    if (id === null) {
      try {
        id = (await startNew(selectedKb)).id;
      } catch (err) {
        setStartError(err instanceof Error ? err.message : "The conversation could not be created.");
        return;
      }
    }
    await send(text, selectedKb, id);
    void refresh(); // the title and the order change after a turn
  }

  async function handleSelect(id: string) {
    setDrawerOpen(false);
    if (id === activeId || isStreaming) return;
    load((await select(id)) ?? []);
  }

  function handleNew() {
    setDrawerOpen(false);
    clearActive();
    load([]);
  }

  const sidebar = (
    <ConversationSidebar
      conversations={conversations}
      activeId={activeId}
      onSelect={(id) => void handleSelect(id)}
      onNew={handleNew}
      loading={loading}
    />
  );
  const bannerText = error ?? startError ?? listError ?? kbError;

  return (
    <div className="flex h-dvh bg-slate-50">
      <aside className="hidden w-72 shrink-0 border-r border-slate-200 bg-white md:block">{sidebar}</aside>
      {drawerOpen ? (
        <div
          className="fixed inset-0 z-40 md:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Conversations"
          onKeyDown={(event) => {
            if (event.key === "Escape") setDrawerOpen(false);
          }}
        >
          <div className="absolute inset-0 bg-slate-900/30" aria-hidden="true" onClick={() => setDrawerOpen(false)} />
          <div className="absolute inset-y-0 left-0 flex w-72 max-w-[85%] flex-col bg-white shadow-lg">
            <div className="flex justify-end border-b border-slate-200 px-3 py-2">
              <button
                type="button"
                autoFocus
                onClick={() => setDrawerOpen(false)}
                className="rounded-md px-2 py-1 text-sm text-slate-600 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300"
              >
                Close
              </button>
            </div>
            <div className="min-h-0 flex-1">{sidebar}</div>
          </div>
        </div>
      ) : null}
      <div className="min-w-0 flex-1">
        <ChatLayout
          headerEnd={<NavBar />}
          headerStart={
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="rounded-md border border-slate-300 px-2 py-1 text-sm text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300 md:hidden"
            >
              Conversations
            </button>
          }
          banner={
            bannerText ? <ErrorBanner message={bannerText} onRetry={error ? () => void retry() : undefined} /> : null
          }
          composer={
            <div className="flex flex-col gap-2">
              <div className="flex items-center gap-2 text-sm">
                <label htmlFor="kb-select" className="text-slate-600">
                  Answer from
                </label>
                <select
                  id="kb-select"
                  value={selectedKb}
                  onChange={(event) => setKbId(event.target.value)}
                  disabled={isStreaming || active !== undefined}
                  className="min-w-0 rounded-md border border-slate-300 bg-white px-2 py-1 text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300 disabled:bg-slate-100 disabled:text-slate-500"
                >
                  <option value="">No documents (plain chat, not saved)</option>
                  {kbs.map((kb) => (
                    <option key={kb.id} value={kb.id}>
                      {kb.name}
                    </option>
                  ))}
                </select>
              </div>
              <Composer onSend={(text) => void handleSend(text)} onStop={stop} isStreaming={isStreaming} />
            </div>
          }
        >
          {messages.length === 0 ? (
            <EmptyState title="Ask KnowledgeHub" description="Questions about Meridian policies, products and procedures." />
          ) : (
            <MessageList messages={messages} isStreaming={isStreaming} />
          )}
        </ChatLayout>
      </div>
    </div>
  );
}
