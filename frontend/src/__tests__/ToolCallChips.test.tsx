import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { toStreamEvent } from "../api/client";
import { MessageBubble } from "../components/chat/MessageBubble";
import type { ToolCallInfo } from "../types/api";

const STOCK: ToolCallInfo = {
  id: "call_1",
  name: "get_stock_level",
  arguments: '{"sku": "HX-200", "warehouse": "Rotterdam"}',
  ok: true,
  error: null,
  iteration: 1,
};

describe("tool calls in the UI", () => {
  it("parses the tool_call event", () => {
    const event = toStreamEvent({ event: "tool_call", data: JSON.stringify(STOCK) });

    expect(event).toEqual({ event: "tool_call", data: STOCK });
  });

  it("shows one chip per call and the error code of a failed call", () => {
    const failed: ToolCallInfo = { ...STOCK, id: "call_2", name: "track_shipment", ok: false, error: "upstream_unavailable" };
    render(
      <MessageBubble
        message={{ id: "a1", role: "assistant", content: "128 available.", status: "done", toolCalls: [STOCK, failed] }}
      />,
    );

    const chips = screen.getByRole("list", { name: "Live data used" });
    expect(chips.textContent).toContain("get_stock_level");
    expect(screen.getByText("track_shipment: upstream_unavailable")).toBeTruthy();
    expect(screen.getByText("128 available.")).toBeTruthy();
  });

  it("shows no chips for an answer without tools", () => {
    render(<MessageBubble message={{ id: "a2", role: "assistant", content: "Hello", status: "done" }} />);

    expect(screen.queryByRole("list", { name: "Live data used" })).toBeNull();
  });
});
