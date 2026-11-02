import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CitationList } from "../components/chat/CitationList";
import type { Citation } from "../types/api";

const base: Citation = {
  n: 1,
  document_id: "b9d1c0e4-3f2a-4c8b-9e71-5a6d2f0c8b13",
  filename: "warranty_and_returns_policy.pdf",
  page_start: 2,
  page_end: 2,
  chunk_id: 401,
  snippet: "2.1 Warranty periods. Hand tools carry a 24-month warranty.",
};

describe("CitationList", () => {
  it("shows the number, the filename and the page", () => {
    render(<CitationList citations={[base, { ...base, n: 3, chunk_id: 403, page_start: 3, page_end: 4 }]} />);

    expect(screen.getByText("[1] warranty_and_returns_policy.pdf, page 2")).toBeTruthy();
    expect(screen.getByText("[3] warranty_and_returns_policy.pdf, pages 3-4")).toBeTruthy();
  });

  it("shows the filename and the snippet when the file has no pages", () => {
    const docx: Citation = {
      ...base,
      n: 2,
      filename: "leave_policy_2026.docx",
      page_start: null,
      page_end: null,
      snippet: "3.4 Carry-over. Unused days above the limit are forfeited on 31 March.",
    };
    render(<CitationList citations={[docx]} />);

    expect(screen.getByText("[2] leave_policy_2026.docx")).toBeTruthy();
    expect(screen.getByText("3.4 Carry-over. Unused days above the limit are forfeited on 31 March.")).toBeTruthy();
  });

  it("renders nothing without citations", () => {
    const { container } = render(<CitationList citations={[]} />);

    expect(container.innerHTML).toBe("");
  });
});

describe("CitationList verification (Session 10)", () => {
  it("labels an unverified citation and only that one", () => {
    render(<CitationList citations={[{ ...base, verified: true }, { ...base, n: 2, chunk_id: 402, verified: false }]} />);

    expect(screen.getAllByText("not verified")).toHaveLength(1);
    expect(screen.getByText("[2] warranty_and_returns_policy.pdf, page 2").textContent).toContain("not verified");
  });
});
