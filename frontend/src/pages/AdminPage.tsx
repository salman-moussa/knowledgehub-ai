import { useEffect, useState } from "react";
import { ApiError, deleteDocument, listKbs, reindexDocument, uploadDocument } from "../api/client";
import { DocumentTable } from "../components/admin/DocumentTable";
import { KbList } from "../components/admin/KbList";
import { UploadDropzone } from "../components/admin/UploadDropzone";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { NavBar } from "../components/common/NavBar";
import { Spinner } from "../components/common/Spinner";
import { useAuth } from "../hooks/useAuth";
import { useDocuments } from "../hooks/useDocuments";
import type { KnowledgeBase } from "../types/api";

const NO_PERMISSION = "You do not have permission to manage documents";
const DUPLICATE = "This file is already in the knowledge base";
const MAX_UPLOAD_MB = 20; // the backend's MAX_UPLOAD_MB; the backend enforces it (413)

/** A message for the user. Server messages are shown as plain text (React escapes them). */
function describe(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 403) return NO_PERMISSION;
    if (err.status === 409 && err.code === "duplicate") return DUPLICATE;
    return err.message;
  }
  return "The server could not be reached. Try again.";
}

/**
 * Knowledge management (Lab 09 step 6, Prompt F.2): pick a knowledge base, upload, watch the status, delete
 * and reindex. Hiding this page from employees is usability; the backend refuses them with 403 either way.
 */
export function AdminPage() {
  const { user } = useAuth();
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [kbId, setKbId] = useState<string | null>(null);
  const [kbError, setKbError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyIds, setBusyIds] = useState<ReadonlySet<string>>(new Set());
  const [uploading, setUploading] = useState(false);
  const { docs, error: listError, loading, refresh } = useDocuments(kbId);
  const canManage = user?.role === "admin" || user?.role === "editor";

  useEffect(() => {
    if (!canManage) return;
    let cancelled = false;
    listKbs()
      .then((list) => {
        if (cancelled) return;
        setKbs(list);
        setKbId((current) => current ?? list[0]?.id ?? null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setKbError(describe(err));
      });
    return () => {
      cancelled = true;
    };
  }, [canManage]);

  function selectKb(id: string) {
    setKbId(id);
    setNotice(null);
    setActionError(null);
  }

  async function handleFiles(files: File[]) {
    if (!kbId) return;
    setUploading(true);
    setNotice(null);
    setActionError(null);
    for (const file of files) {
      try {
        const doc = await uploadDocument(kbId, file);
        setNotice(`${doc.filename} uploaded. Processing has started.`);
      } catch (err) {
        setActionError(`${file.name}: ${describe(err)}`);
        break;
      }
    }
    setUploading(false);
    refresh();
  }

  async function runAction(id: string, action: () => Promise<unknown>, done: string) {
    setBusyIds((ids) => new Set(ids).add(id));
    setNotice(null);
    setActionError(null);
    try {
      await action();
      setNotice(done);
    } catch (err) {
      setActionError(describe(err));
    } finally {
      setBusyIds((ids) => {
        const next = new Set(ids);
        next.delete(id);
        return next;
      });
      refresh();
    }
  }

  function handleDelete(id: string) {
    const doc = docs.find((d) => d.id === id);
    if (!doc || !window.confirm(`Delete ${doc.filename}? Its chunks are removed from search at once.`)) return;
    void runAction(id, () => deleteDocument(id), `${doc.filename} deleted.`);
  }

  function handleReindex(id: string) {
    const doc = docs.find((d) => d.id === id);
    void runAction(id, () => reindexDocument(id), `${doc?.filename ?? "The document"} is being reindexed.`);
  }

  const forbidden = !canManage || (listError instanceof ApiError && listError.status === 403);
  const selected = kbs.find((kb) => kb.id === kbId);
  const errorText = kbError ?? actionError ?? (listError && !forbidden ? describe(listError) : null);

  return (
    <div className="min-h-dvh bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex w-full max-w-6xl items-center gap-3 px-4 py-3">
          <h1 className="truncate text-base font-semibold tracking-tight">Knowledge management</h1>
          <NavBar />
        </div>
      </header>
      {forbidden ? (
        <EmptyState title={NO_PERMISSION} description="Ask an editor or an administrator to add or change documents." />
      ) : (
        <div className="mx-auto grid w-full max-w-6xl gap-6 px-4 py-6 md:grid-cols-[15rem_minmax(0,1fr)]">
          <aside>
            {user?.role === "admin" ? (
              // Session 10: admins only; the backend refuses everyone else with 403
              <a href="/admin/usage" className="mb-4 block rounded-md px-1 text-sm text-slate-700 underline-offset-2 hover:underline">
                Usage and cost
              </a>
            ) : null}
            <h2 className="mb-2 px-1 text-xs font-medium uppercase tracking-wide text-slate-500">Knowledge bases</h2>
            <KbList kbs={kbs} selectedId={kbId} onSelect={selectKb} />
          </aside>
          <section aria-label="Documents" className="flex min-w-0 flex-col gap-4">
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="text-sm font-semibold">{selected ? selected.name : "Documents"}</h2>
              {uploading ? <Spinner label="Uploading" /> : null}
            </div>
            <UploadDropzone onFiles={(files) => void handleFiles(files)} disabled={!kbId || uploading} maxMb={MAX_UPLOAD_MB} />
            <div aria-live="polite" className="flex flex-col gap-2">
              {errorText ? <ErrorBanner message={errorText} /> : null}
              {notice ? <p className="text-sm text-slate-600">{notice}</p> : null}
            </div>
            {loading ? (
              <Spinner label="Loading documents" />
            ) : (
              <DocumentTable documents={docs} onDelete={handleDelete} onReindex={handleReindex} busyIds={busyIds} />
            )}
          </section>
        </div>
      )}
    </div>
  );
}
