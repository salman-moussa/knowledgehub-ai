import type { Citation } from "../../types/api";

interface CitationListProps {
  citations: Citation[];
}

/** The sources under an assistant answer, in the order the answer first cites them. The snippet opens on click. */
export function CitationList({ citations }: CitationListProps) {
  if (citations.length === 0) return null;
  return (
    <ol aria-label="Sources" className="mt-2 flex flex-col gap-1 border-t border-slate-100 pt-2 text-xs text-slate-600">
      {citations.map((citation) => (
        <li key={citation.n}>
          <details>
            <summary className="cursor-pointer select-none hover:text-slate-900">
              {/* TODO(lab-05) step 6: add ", page X" or ", pages X-Y" when page_start is not null */}
              [{citation.n}] {citation.filename}
            </summary>
            <p className="mt-1 whitespace-pre-wrap break-words pl-4 text-slate-500">{citation.snippet}</p>
          </details>
        </li>
      ))}
    </ol>
  );
}
