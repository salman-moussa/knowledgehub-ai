interface KbItem {
  id: string;
  name: string;
  description?: string | null;
}

interface KbListProps {
  kbs: KbItem[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

/** The knowledge bases the user can read, as a list of buttons (provided, Session 9). */
export function KbList({ kbs, selectedId, onSelect }: KbListProps) {
  if (kbs.length === 0) return <p className="px-1 text-sm text-slate-500">No knowledge bases.</p>;
  return (
    <ul aria-label="Knowledge bases" className="flex flex-col gap-1">
      {kbs.map((kb) => (
        <li key={kb.id}>
          <button
            type="button"
            onClick={() => onSelect(kb.id)}
            aria-current={kb.id === selectedId ? "true" : undefined}
            className="w-full rounded-md px-3 py-2 text-left hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300 aria-[current=true]:bg-slate-900 aria-[current=true]:text-white"
          >
            <span className="block text-sm font-medium">{kb.name}</span>
            {kb.description ? (
              <span className="block truncate text-xs opacity-75" title={kb.description}>
                {kb.description}
              </span>
            ) : null}
          </button>
        </li>
      ))}
    </ul>
  );
}
