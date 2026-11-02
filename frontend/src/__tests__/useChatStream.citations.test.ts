import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { streamChat } from "../api/client";
import { useChatStream } from "../hooks/useChatStream";
import type { Citation, StreamEvent } from "../types/api";
import { createControlledStreams, type ControlledStream } from "./helpers/controlledStream";

// RAG mode of the hook: a citations event and a done event that carries the validated answer.
vi.mock("../api/client", () => ({ streamChat: vi.fn() }));

const KB_GENERAL = "efc6d895-0699-5e27-9e7a-29cf18c77cb0";
const CITATION: Citation = {
  n: 1,
  document_id: "b9d1c0e4-3f2a-4c8b-9e71-5a6d2f0c8b13",
  filename: "warranty_and_returns_policy.pdf",
  page_start: 2,
  page_end: 2,
  chunk_id: 401,
  snippet: "2.1 Warranty periods. Hand tools, including the TL-55 torque wrench, carry a 24-month warranty...",
};

const token = (text: string): StreamEvent => ({ event: "token", data: { text } });

let streams: ControlledStream[];

beforeEach(() => {
  const controlled = createControlledStreams();
  streams = controlled.streams;
  vi.mocked(streamChat).mockReset();
  vi.mocked(streamChat).mockImplementation(controlled.streamChat);
});

type Hook = { current: ReturnType<typeof useChatStream> };

/** Send a question, deliver all events, end the stream and wait until send() has finished. */
async function ask(result: Hook, kbId: string | undefined, ...events: StreamEvent[]) {
  let sending: Promise<void> = Promise.resolve();
  act(() => {
    sending = result.current.send("How long is the TL-55 warranty?", kbId);
  });
  const stream = streams[streams.length - 1];
  await act(async () => {
    stream.push(...events);
    stream.end();
    await sending;
  });
}

describe("useChatStream with citations", () => {
  it("stores the citations and replaces the streamed text with the validated answer", async () => {
    const { result } = renderHook(() => useChatStream());

    await ask(
      result,
      KB_GENERAL,
      token("TL-55 torque wrenches have a 24-month warranty [1]"),
      token(" [4]."),
      { event: "citations", data: { citations: [CITATION] } },
      {
        event: "done",
        data: {
          usage: null,
          finish_reason: "stop",
          abstained: false,
          answer: "TL-55 torque wrenches have a 24-month warranty [1].",
        },
      },
    );

    expect(vi.mocked(streamChat).mock.calls[0][2]).toBe(KB_GENERAL);
    expect(result.current.messages[1]).toEqual({
      id: result.current.messages[1].id,
      role: "assistant",
      content: "TL-55 torque wrenches have a 24-month warranty [1].",
      status: "done",
      citations: [CITATION],
    });
  });

  it("keeps the streamed text and adds no citations in plain chat", async () => {
    const { result } = renderHook(() => useChatStream());

    await ask(result, undefined, token("Hello"), { event: "done", data: { usage: null, finish_reason: "stop" } });

    expect(vi.mocked(streamChat).mock.calls[0][2]).toBeUndefined();
    expect(result.current.messages[1].content).toBe("Hello");
    expect(result.current.messages[1].citations).toBeUndefined();
  });
});
