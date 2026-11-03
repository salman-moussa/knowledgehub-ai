import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, listDocuments, listKbs, uploadDocument } from "../api/client";
import { AuthContext, type AuthState } from "../hooks/useAuth";
import { POLL_MS } from "../hooks/useDocuments";
import { AdminPage } from "../pages/AdminPage";
import type { DocumentOut, DocumentStatus } from "../types/api";

vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  listKbs: vi.fn(),
  listDocuments: vi.fn(),
  uploadDocument: vi.fn(),
  deleteDocument: vi.fn(),
  reindexDocument: vi.fn(),
}));

const KB = { id: "93bc9287-997c-5950-ad3c-a0592573d6a6", name: "Products", description: "Product manuals" };
const editor: AuthState = {
  user: { id: "u-editor", email: "editor@meridian.example", role: "editor", department: "Operations" },
  loading: false,
  login: vi.fn(),
  logout: vi.fn(),
};

function doc(id: string, filename: string, status: DocumentStatus, extra: Partial<DocumentOut> = {}): DocumentOut {
  return {
    id, kb_id: KB.id, filename, mime_type: "application/pdf", version: 1, status, error: null, page_count: null,
    created_at: "2026-10-26T10:14:03Z", indexed_at: null, ...extra,
  };
}

function renderPage() {
  return render(
    <AuthContext.Provider value={editor}>
      <AdminPage />
    </AuthContext.Provider>,
  );
}

beforeEach(() => {
  vi.mocked(listKbs).mockReset().mockResolvedValue([KB]);
  vi.mocked(listDocuments).mockReset();
  vi.mocked(uploadDocument).mockReset();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("AdminPage", () => {
  it("renders documents with their status badges", async () => {
    vi.mocked(listDocuments).mockResolvedValue([
      doc("d1", "TL-55_torque_wrench_manual.pdf", "indexed", { page_count: 14 }),
      doc("d2", "scanned_delivery_note.pdf", "failed", { error: "no_text_layer: this PDF has no text" }),
    ]);
    renderPage();

    expect(await screen.findByText("TL-55_torque_wrench_manual.pdf")).toBeTruthy();
    expect(screen.getByText("indexed")).toBeTruthy();
    expect(screen.getByText("failed")).toBeTruthy();
    expect(screen.getByText("no_text_layer: this PDF has no text")).toBeTruthy();
    expect(vi.mocked(listDocuments)).toHaveBeenCalledWith(KB.id);
  });

  it("labels a version that a newer indexed version supersedes", async () => {
    vi.mocked(listDocuments).mockResolvedValue([
      doc("d2", "remote_work_policy.txt", "indexed", { version: 2, supersedes_id: "d1" }),
      doc("d1", "remote_work_policy.txt", "indexed", { is_latest: false }),
    ]);
    renderPage();

    expect(await screen.findByText("v2")).toBeTruthy();
    expect(screen.getAllByText("superseded")).toHaveLength(1);
  });

  it("shows the permission message when listing documents returns 403", async () => {
    vi.mocked(listDocuments).mockRejectedValue(new ApiError(403, "kb_forbidden", "You do not have access."));
    renderPage();

    expect(await screen.findByText("You do not have permission to manage documents")).toBeTruthy();
    expect(screen.queryByText("Drop a file here or choose a file")).toBeNull();
  });

  it("polls while a document is processing and stops once all are indexed", async () => {
    vi.useFakeTimers();
    vi.mocked(listDocuments)
      .mockResolvedValueOnce([doc("d1", "manual.pdf", "processing")])
      .mockResolvedValue([doc("d1", "manual.pdf", "indexed", { page_count: 14 })]);
    renderPage();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByText("processing")).toBeTruthy();
    expect(vi.mocked(listDocuments)).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_MS);
    });
    expect(screen.getByText("indexed")).toBeTruthy();
    expect(vi.mocked(listDocuments)).toHaveBeenCalledTimes(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_MS * 5);
    });
    expect(vi.mocked(listDocuments)).toHaveBeenCalledTimes(2); // nothing is moving: no more requests
  });

  it("shows the duplicate message when the upload returns 409", async () => {
    vi.mocked(listDocuments).mockResolvedValue([]);
    vi.mocked(uploadDocument).mockRejectedValue(
      new ApiError(409, "duplicate", "This file is already in the knowledge base."),
    );
    const { container } = renderPage();
    await screen.findByText("No documents yet.");

    const input = container.querySelector<HTMLInputElement>('input[type="file"]');
    await waitFor(() => expect(input!.disabled).toBe(false)); // the upload is ignored until a knowledge base is selected
    const file = new File(["%PDF-1.7"], "manual.pdf", { type: "application/pdf" });
    fireEvent.change(input!, { target: { files: [file] } });

    await waitFor(() => expect(screen.getByText("manual.pdf: This file is already in the knowledge base")).toBeTruthy());
    expect(vi.mocked(uploadDocument)).toHaveBeenCalledWith(KB.id, file);
  });
});
