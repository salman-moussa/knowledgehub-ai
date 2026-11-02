/** Document lifecycle states (backend documents.status). */
export type DocumentStatus = "pending" | "processing" | "indexed" | "failed" | "deleted";

const STYLES: Record<DocumentStatus, string> = {
  pending: "bg-slate-100 text-slate-700 ring-slate-300",
  processing: "bg-blue-50 text-blue-800 ring-blue-200",
  indexed: "bg-green-50 text-green-800 ring-green-200",
  failed: "bg-red-50 text-red-800 ring-red-200",
  deleted: "bg-slate-50 text-slate-500 ring-slate-200",
};

/** A coloured label for one status (provided, Session 9). The text is the status itself, so colour is not the only cue. */
export function StatusBadge({ status }: { status: DocumentStatus }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${STYLES[status]}`}>
      {status}
    </span>
  );
}
