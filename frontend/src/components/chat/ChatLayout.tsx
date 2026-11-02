import type { ReactNode } from "react";

interface ChatLayoutProps {
  /** Shown at the start of the header, for example the button that opens the conversation drawer on mobile. */
  headerStart?: ReactNode;
  /** Shown above the conversation, for example an ErrorBanner. */
  banner?: ReactNode;
  /** The input area, pinned to the bottom. */
  composer: ReactNode;
  /** The conversation: a MessageList or an EmptyState. */
  children: ReactNode;
}

export function ChatLayout({ headerStart, banner, composer, children }: ChatLayoutProps) {
  return (
    <div className="flex h-dvh flex-col bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex w-full max-w-3xl items-baseline gap-3 px-4 py-3">
          {headerStart}
          <h1 className="text-base font-semibold tracking-tight">KnowledgeHub</h1>
          <span className="truncate text-sm text-slate-500">Meridian Supply Co.</span>
        </div>
      </header>
      {banner ? <div className="mx-auto w-full max-w-3xl px-4 pt-3">{banner}</div> : null}
      <main className="flex min-h-0 flex-1 flex-col">{children}</main>
      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto w-full max-w-3xl px-4 py-3">{composer}</div>
      </footer>
    </div>
  );
}
