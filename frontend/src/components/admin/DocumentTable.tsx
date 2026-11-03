import { type DocumentStatus, StatusBadge } from "./StatusBadge";

/** The fields the table shows. The backend's DocumentOut has these and more. */
interface DocumentRow {
  id: string;
  filename: string;
  status: DocumentStatus;
  error: string | null;
  page_count: number | null;
  created_at: string;
  version: number;
  /** False once a newer version of the same file is indexed (capstone versioning). */
  is_latest?: boolean;
}

interface DocumentTableProps {
  documents: DocumentRow[];
  onDelete: (id: string) => void;
  onReindex: (id: string) => void;
  /** Documents with a request in flight: their buttons are disabled. */
  busyIds?: ReadonlySet<string>;
}

const dateTime = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" });

/**
 * Documents of one knowledge base with status, pages, upload time and actions (provided, Session 9).
 * Delete is offered for pending, indexed and failed documents; Reindex for indexed and failed ones.
 * The backend enforces the same rules (409 otherwise). Error text is shown as plain text.
 */
export function DocumentTable({ documents, onDelete, onReindex, busyIds = new Set() }: DocumentTableProps) {
  if (documents.length === 0) {
    return <p className="rounded-lg border border-dashed border-slate-300 px-4 py-6 text-center text-sm text-slate-500">No documents yet.</p>;
  }
  const button =
    "rounded-md border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300 disabled:cursor-not-allowed disabled:opacity-50";
  return (
    <div className="rounded-lg border border-slate-200 bg-white">
      <table className="w-full table-fixed text-left text-sm">
        <thead className="border-b border-slate-200 text-xs text-slate-500">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">File</th>
            <th scope="col" className="w-24 px-3 py-2 font-medium">Status</th>
            <th scope="col" className="hidden w-16 px-3 py-2 font-medium sm:table-cell">Pages</th>
            <th scope="col" className="hidden w-40 px-3 py-2 font-medium md:table-cell">Uploaded</th>
            <th scope="col" className="w-24 px-3 py-2 font-medium sm:w-40">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {documents.map((doc) => {
            const busy = busyIds.has(doc.id);
            return (
              <tr key={doc.id} className="align-top">
                <td className="px-3 py-2">
                  <span className="block break-words font-medium text-slate-900">
                    {doc.filename}
                    {doc.version > 1 ? <span className="ml-1 text-xs font-normal text-slate-500">v{doc.version}</span> : null}
                  </span>
                  {doc.error ? <span className="mt-0.5 block break-words text-xs text-red-700">{doc.error}</span> : null}
                </td>
                <td className="px-3 py-2">
                  <StatusBadge status={doc.status} />
                  {doc.is_latest === false ? (
                    <span className="mt-1 inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-500 ring-1 ring-inset ring-slate-200">
                      superseded
                    </span>
                  ) : null}
                </td>
                <td className="hidden px-3 py-2 text-slate-600 sm:table-cell">{doc.page_count ?? "-"}</td>
                <td className="hidden px-3 py-2 text-slate-600 md:table-cell">{dateTime.format(new Date(doc.created_at))}</td>
                <td className="px-3 py-2">
                  <div className="flex flex-col items-stretch gap-1 sm:flex-row sm:justify-end">
                    <button
                      type="button"
                      className={button}
                      disabled={busy || (doc.status !== "indexed" && doc.status !== "failed")}
                      onClick={() => onReindex(doc.id)}
                      aria-label={`Reindex ${doc.filename}`}
                    >
                      Reindex
                    </button>
                    <button
                      type="button"
                      className={button}
                      disabled={busy || doc.status === "processing" || doc.status === "deleted"}
                      onClick={() => onDelete(doc.id)}
                      aria-label={`Delete ${doc.filename}`}
                    >
                      Delete
                    </button>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
