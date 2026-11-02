import type { Citation } from "../../types/api";

interface CitationListProps {
  citations: Citation[];
}

/** "[1] file.pdf, page 2", "[1] file.pdf, pages 3-4", or "[1] file.docx" when the file has no pages. */
function citationLabel({ n, filename, page_start, page_end }: Citation): string {
  if (page_start === null) return `[${n}] ${filename}`;
  if (page_end === null || page_end === page_start) return `[${n}] ${filename}, page ${page_start}`;
  return `[${n}] ${filename}, pages ${page_start}-${page_end}`;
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
              {citationLabel(citation)}
              {citation.verified === false ? (
                <span className="ml-2 rounded bg-amber-50 px-1.5 py-0.5 text-amber-800">not verified</span>
              ) : null}
            </summary>
            <p className="mt-1 whitespace-pre-wrap break-words pl-4 text-slate-500">{citation.snippet}</p>
          </details>
        </li>
      ))}
    </ol>
  );
}
