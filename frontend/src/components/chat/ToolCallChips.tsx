import type { ToolCallInfo } from "../../types/api";

interface ToolCallChipsProps {
  calls: ToolCallInfo[];
}

/** The live data tools the backend ran for an answer, as small chips. A failed call shows its error code. */
export function ToolCallChips({ calls }: ToolCallChipsProps) {
  if (calls.length === 0) return null;
  return (
    <ul aria-label="Live data used" className="mb-2 flex flex-wrap gap-1.5">
      {calls.map((call) => (
        <li
          key={call.id}
          title={call.arguments}
          className={`rounded-full border px-2 py-0.5 font-mono text-xs ${
            call.ok ? "border-slate-200 bg-slate-50 text-slate-700" : "border-red-200 bg-red-50 text-red-700"
          }`}
        >
          {call.ok ? call.name : `${call.name}: ${call.error ?? "failed"}`}
        </li>
      ))}
    </ul>
  );
}
