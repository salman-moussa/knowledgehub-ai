import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { streamChat } from "../api/client";
import { useChatStream } from "../hooks/useChatStream";
import { toChatMessages } from "../hooks/useConversations";
import type { StreamEvent, ToolCallInfo } from "../types/api";
import { createControlledStreams, type ControlledStream } from "./helpers/controlledStream";

// Session 8: tool_call events arrive before the answer and become chips on the assistant message.
vi.mock("../api/client", () => ({ streamChat: vi.fn() }));

const STOCK: ToolCallInfo = {
  id: "call_1",
  name: "get_stock_level",
  arguments: '{"sku": "HX-200", "warehouse": "Rotterdam"}',
  ok: true,
  error: null,
  iteration: 1,
};
const DENIED: ToolCallInfo = { ...STOCK, id: "call_2", name: "get_order_status", ok: false, error: "permission_denied" };

let streams: ControlledStream[];

beforeEach(() => {
  const controlled = createControlledStreams();
  streams = controlled.streams;
  vi.mocked(streamChat).mockReset();
  vi.mocked(streamChat).mockImplementation(controlled.streamChat);
});

describe("useChatStream with tool calls", () => {
  it("adds each tool_call event to the assistant message, in order", async () => {
    const { result } = renderHook(() => useChatStream());
    let sending: Promise<void> = Promise.resolve();
    act(() => {
      sending = result.current.send("How many HX-200 are in Rotterdam?");
    });
    const events: StreamEvent[] = [
      { event: "tool_call", data: STOCK },
      { event: "tool_call", data: DENIED },
      { event: "token", data: { text: "Rotterdam has 128 available." } },
      { event: "done", data: { usage: null, finish_reason: "stop" } },
    ];
    await act(async () => {
      streams[0].push(...events);
      streams[0].end();
      await sending;
    });

    const answer = result.current.messages[1];
    expect(answer.toolCalls).toEqual([STOCK, DENIED]);
    expect(answer.content).toBe("Rotterdam has 128 available.");
    expect(answer.status).toBe("done");
  });

  it("keeps stored tool calls when a conversation is loaded", () => {
    const [assistant] = toChatMessages([
      {
        id: 7,
        role: "assistant",
        content: "Rotterdam has 128 available.",
        rewritten_query: null,
        citations: [],
        tool_calls: [STOCK],
        created_at: "2026-10-19T08:00:00Z",
      },
    ]);

    expect(assistant.toolCalls).toEqual([STOCK]);
  });
});
