import { useCallback, useEffect, useState } from "react";
import { ApiError, getUsage } from "../api/client";
import { EmptyState } from "../components/common/EmptyState";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { NavBar } from "../components/common/NavBar";
import { Spinner } from "../components/common/Spinner";
import type { UsageReport, UsageRow } from "../types/api";

const NO_PERMISSION = "Only administrators can view usage.";
type SortKey = "cost_usd" | "latency_ms_p95";

/** YYYY-MM-DD in UTC, `daysAgo` days before today. The backend counts calendar days in UTC. */
function utcDay(daysAgo = 0): string {
  return new Date(Date.now() - daysAgo * 86_400_000).toISOString().slice(0, 10);
}

/** Small values must stay visible: $0.0012, not $0.00. */
function formatCost(value: number): string {
  return `$${value.toFixed(4)}`;
}

function formatMs(value: number): string {
  return `${Math.round(value).toLocaleString("en-US")} ms`;
}

function costPerDay(rows: UsageRow[]): [string, number][] {
  const byDay = new Map<string, number>();
  for (const row of rows) byDay.set(row.day, (byDay.get(row.day) ?? 0) + row.cost_usd);
  return [...byDay.entries()].sort(([a], [b]) => b.localeCompare(a));
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-4 py-3">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums text-slate-900">{value}</p>
    </div>
  );
}

/**
 * Usage and estimated cost per user per day (Lab 10 homework, Prompt F.2). Admins only: the backend answers
 * everyone else with 403. Values are rendered as text; no chart library, the bars are divs.
 */
export function UsagePage() {
  const [fromDate, setFromDate] = useState(() => utcDay(6));
  const [toDate, setToDate] = useState(() => utcDay(0));
  const [report, setReport] = useState<UsageReport | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [sortKey, setSortKey] = useState<SortKey>("cost_usd");

  /** State changes only when the request settles. */
  const show = useCallback((request: Promise<UsageReport>) => {
    request
      .then((next) => {
        setReport(next);
        setError(null);
      })
      .catch((err: unknown) => {
        setReport(null);
        setError(err);
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    show(getUsage(utcDay(6), utcDay(0))); // the first load uses the default range; Refresh uses the inputs
  }, [show]);

  function load(from: string, to: string) {
    setLoading(true);
    show(getUsage(from, to));
  }

  const forbidden = error instanceof ApiError && error.status === 403;
  const errorText = error && !forbidden
    ? error instanceof ApiError ? error.message : "The server could not be reached. Try again."
    : null;
  const rows = report ? [...report.rows].sort((a, b) => b[sortKey] - a[sortKey]) : [];
  const days = report ? costPerDay(report.rows) : [];
  const maxDayCost = Math.max(0, ...days.map(([, cost]) => cost));
  const worstP95 = Math.max(0, ...(report?.rows.map((r) => r.latency_ms_p95) ?? []));

  return (
    <div className="min-h-dvh bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex w-full max-w-6xl items-center gap-3 px-4 py-3">
          <h1 className="truncate text-base font-semibold tracking-tight">Usage and cost</h1>
          <NavBar />
        </div>
      </header>
      {forbidden ? (
        <EmptyState title={NO_PERMISSION} description="Ask an administrator if you need these numbers." />
      ) : (
        <main className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-6">
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              load(fromDate, toDate);
            }}
          >
            <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
              From (UTC)
              <input type="date" value={fromDate} max={toDate} onChange={(e) => setFromDate(e.target.value)}
                className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900" />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
              To (UTC)
              <input type="date" value={toDate} min={fromDate} onChange={(e) => setToDate(e.target.value)}
                className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900" />
            </label>
            <button type="submit" disabled={loading}
              className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-50">
              Refresh
            </button>
            {loading ? <Spinner label="Loading usage" /> : null}
          </form>

          {errorText ? <ErrorBanner message={errorText} /> : null}

          {report ? (
            <>
              <section aria-label="Totals" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Tile label="Requests" value={report.totals.requests.toLocaleString("en-US")} />
                <Tile label="Tokens (in + out)"
                  value={(report.totals.tokens_in + report.totals.tokens_out).toLocaleString("en-US")} />
                <Tile label="Cost (estimated)" value={formatCost(report.totals.cost_usd)} />
                <Tile label="Worst p95 latency" value={formatMs(worstP95)} />
              </section>
              <p className="text-xs text-slate-500">{report.note}</p>

              {rows.length === 0 ? (
                <EmptyState title="No usage in this range"
                  description="Only answers in saved conversations are counted. Pick another range." />
              ) : (
                <>
                  <section aria-label="Estimated cost per day" className="flex flex-col gap-2">
                    <h2 className="text-sm font-semibold">Estimated cost per day</h2>
                    <ul className="flex flex-col gap-1.5">
                      {days.map(([day, cost]) => (
                        <li key={day} className="grid grid-cols-[6rem_minmax(0,1fr)_5.5rem] items-center gap-2 text-xs">
                          <span className="tabular-nums text-slate-600">{day}</span>
                          <span className="h-3 rounded bg-slate-100">
                            <span className="block h-3 rounded bg-slate-500"
                              style={{ width: `${maxDayCost > 0 ? (cost / maxDayCost) * 100 : 0}%` }} />
                          </span>
                          <span className="text-right tabular-nums text-slate-700">{formatCost(cost)}</span>
                        </li>
                      ))}
                    </ul>
                  </section>

                  <section aria-label="Usage per user per day" className="flex flex-col gap-2">
                    <h2 className="text-sm font-semibold">Per user per day</h2>
                    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                      <table className="w-full min-w-[46rem] text-left text-sm">
                        <thead className="border-b border-slate-200 text-xs text-slate-500">
                          <tr>
                            <th className="px-3 py-2 font-medium">Day</th>
                            <th className="px-3 py-2 font-medium">User</th>
                            <th className="px-3 py-2 text-right font-medium">Requests</th>
                            <th className="px-3 py-2 text-right font-medium">Tokens in</th>
                            <th className="px-3 py-2 text-right font-medium">Tokens out</th>
                            <SortHeader label="Cost (est.)" active={sortKey === "cost_usd"}
                              onClick={() => setSortKey("cost_usd")} />
                            <th className="px-3 py-2 text-right font-medium">Avg latency</th>
                            <SortHeader label="p95 latency" active={sortKey === "latency_ms_p95"}
                              onClick={() => setSortKey("latency_ms_p95")} />
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100 tabular-nums">
                          {rows.map((row) => (
                            <tr key={`${row.day}-${row.user_id}`}>
                              <td className="whitespace-nowrap px-3 py-2 text-slate-600">{row.day}</td>
                              <td className="max-w-56 truncate px-3 py-2" title={row.email}>{row.email}</td>
                              <td className="px-3 py-2 text-right">{row.requests}</td>
                              <td className="px-3 py-2 text-right">{row.tokens_in.toLocaleString("en-US")}</td>
                              <td className="px-3 py-2 text-right">{row.tokens_out.toLocaleString("en-US")}</td>
                              <td className="px-3 py-2 text-right">{formatCost(row.cost_usd)}</td>
                              <td className="px-3 py-2 text-right">{formatMs(row.latency_ms_avg)}</td>
                              <td className="px-3 py-2 text-right">{formatMs(row.latency_ms_p95)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                </>
              )}
            </>
          ) : null}
        </main>
      )}
    </div>
  );
}

function SortHeader({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <th aria-sort={active ? "descending" : "none"} className="px-3 py-2 text-right font-medium">
      <button type="button" onClick={onClick}
        className={`rounded px-1 hover:bg-slate-100 ${active ? "text-slate-900" : "text-slate-500"}`}>
        {label}{active ? " ↓" : ""}
      </button>
    </th>
  );
}
