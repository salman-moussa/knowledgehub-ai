import { EmptyState } from "../components/common/EmptyState";
import { NavBar } from "../components/common/NavBar";

/**
 * TODO(lab-09): Lab 09 step 6 (Prompt F.2). Compose the provided components in components/admin/
 * (KbList, DocumentTable, UploadDropzone, StatusBadge) with a useDocuments(kbId) hook that polls while a
 * document is pending or processing. Add the /admin route in App.tsx and the "Admin" link in NavBar.
 */
export function AdminPage() {
  return (
    <div className="min-h-dvh bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex w-full max-w-6xl items-center gap-3 px-4 py-3">
          <h1 className="text-base font-semibold tracking-tight">Knowledge management</h1>
          <NavBar />
        </div>
      </header>
      <EmptyState title="Not built yet" description="Lab 09 step 6 builds this page." />
    </div>
  );
}
