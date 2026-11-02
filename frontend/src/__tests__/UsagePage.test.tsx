import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, getUsage } from "../api/client";
import { AuthContext, type AuthState } from "../hooks/useAuth";
import { UsagePage } from "../pages/UsagePage";
import type { UsageReport, UsageRow } from "../types/api";

vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  getUsage: vi.fn(),
}));

const admin: AuthState = {
  user: { id: "u-admin", email: "admin@meridian.example", role: "admin", department: "Administration" },
  loading: false,
  login: vi.fn(),
  logout: vi.fn(),
};
const NOTE = "Cost is estimated from configured rates; the gateway spend report is authoritative.";

function row(day: string, email: string, cost: number, p95: number): UsageRow {
  return {
    day, user_id: `id-${email}`, email, requests: 2, tokens_in: 1000, tokens_out: 100, cost_usd: cost,
    latency_ms_avg: p95 / 2, latency_ms_p95: p95,
  };
}

function report(rows: UsageRow[]): UsageReport {
  return {
    from_date: "2026-10-27", to_date: "2026-11-02", rows, note: NOTE,
    totals: { requests: 6, tokens_in: 3000, tokens_out: 300, cost_usd: 0.0123, latency_ms_avg: 900, latency_ms_p95: 2400 },
  };
}

function renderPage() {
  return render(
    <AuthContext.Provider value={admin}>
      <UsagePage />
    </AuthContext.Provider>,
  );
}

function tableEmails(): string[] {
  const table = screen.getByRole("table");
  return within(table).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[1].textContent ?? "");
}

beforeEach(() => {
  vi.mocked(getUsage).mockReset();
});

describe("UsagePage", () => {
  it("renders the totals, the note, one bar per day and the rows", async () => {
    vi.mocked(getUsage).mockResolvedValue(report([
      row("2026-11-02", "employee@meridian.example", 0.0021, 2400),
      row("2026-11-01", "editor@meridian.example", 0.0102, 900),
    ]));
    renderPage();

    expect(await screen.findByText("$0.0123")).toBeTruthy(); // 4 decimals: small costs stay visible
    expect(screen.getByText("Cost (estimated)")).toBeTruthy();
    expect(screen.getByText("3,300")).toBeTruthy(); // tokens in + out
    expect(screen.getAllByText("2,400 ms").length).toBeGreaterThan(0); // worst p95
    expect(screen.getByText(NOTE)).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Estimated cost per day" })).getAllByRole("listitem")).toHaveLength(2);
    expect(tableEmails()).toEqual(["editor@meridian.example", "employee@meridian.example"]); // by cost
  });

  it("sorts the table by p95 latency", async () => {
    vi.mocked(getUsage).mockResolvedValue(report([
      row("2026-11-02", "employee@meridian.example", 0.0021, 2400),
      row("2026-11-01", "editor@meridian.example", 0.0102, 900),
    ]));
    renderPage();
    await screen.findByRole("table");

    fireEvent.click(screen.getByRole("button", { name: "p95 latency" }));

    expect(tableEmails()).toEqual(["employee@meridian.example", "editor@meridian.example"]);
  });

  it("shows the permission message on 403", async () => {
    vi.mocked(getUsage).mockRejectedValue(new ApiError(403, "role_forbidden", "Your role cannot perform this action."));
    renderPage();

    expect(await screen.findByText("Only administrators can view usage.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows the empty state when the range has no usage", async () => {
    vi.mocked(getUsage).mockResolvedValue(report([]));
    renderPage();

    expect(await screen.findByText("No usage in this range")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });
});
