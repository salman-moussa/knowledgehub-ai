import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { streamChat } from "../api/client";
import { useChatStream } from "../hooks/useChatStream";
import type { StreamEvent } from "../types/api";
import { createControlledStreams, type ControlledStream } from "./helpers/controlledStream";

// The hook talks to the backend only through streamChat(); the tests replace it with a controlled stream.
vi.mock("../api/client", () => ({ streamChat: vi.fn() }));

const token = (text: string): StreamEvent => ({ event: "token", data: { text } });
const done: StreamEvent = { event: "done", data: { usage: null, finish_reason: "stop" } };
const TIMEOUT_MESSAGE = "The AI service took too long to respond. Please try again.";
const failure: StreamEvent = { event: "error", data: { code: "llm_timeout", message: TIMEOUT_MESSAGE } };

type Hook = { current: ReturnType<typeof useChatStream> };

let streams: ControlledStream[];

beforeEach(() => {
  const controlled = createControlledStreams();
  streams = controlled.streams;
  vi.mocked(streamChat).mockReset();
  vi.mocked(streamChat).mockImplementation(controlled.streamChat);
});

/** Call send() and return its promise. The stream stays open until the test ends it. */
function startSend(result: Hook, text: string): Promise<void> {
  let sending: Promise<void> = Promise.resolve();
  act(() => {
    sending = result.current.send(text);
  });
  return sending;
}

/** Push events and let the hook process them before the test looks at the state. */
async function deliver(stream: ControlledStream, ...events: StreamEvent[]) {
  await act(async () => {
    stream.push(...events);
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

/** Push the last events, then "done", end the stream and wait until send() has finished. */
async function finish(stream: ControlledStream, sending: Promise<void>, ...events: StreamEvent[]) {
  await act(async () => {
    stream.push(...events, done);
    stream.end();
    await sending;
  });
}

describe("useChatStream", () => {
  it("appends streamed tokens to a single assistant message", async () => {
    const { result } = renderHook(() => useChatStream());
    const sending = startSend(result, "List three checks before using the SH-9 safety harness.");
    expect(result.current.status).toBe("streaming");

    await deliver(streams[0], token("Check"), token(" the"), token(" webbing."));
    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[0]).toMatchObject({
      role: "user",
      content: "List three checks before using the SH-9 safety harness.",
      status: "done",
    });
    expect(result.current.messages[1]).toMatchObject({
      role: "assistant",
      content: "Check the webbing.",
      status: "streaming",
    });

    await finish(streams[0], sending);
    expect(result.current.messages[1].status).toBe("done");
    expect(result.current.status).toBe("idle");
  });

  it("never mutates an earlier state snapshot", async () => {
    const { result } = renderHook(() => useChatStream());
    const sending = startSend(result, "Hi");
    await deliver(streams[0], token("Hel"));

    const snapshot = result.current.messages;
    const copy = JSON.parse(JSON.stringify(snapshot));
    await deliver(streams[0], token("lo"));

    expect(snapshot).toEqual(copy);
    expect(result.current.messages).not.toBe(snapshot);
    expect(result.current.messages[1].content).toBe("Hello");
    await finish(streams[0], sending);
  });

  it("sends the full history with the second question", async () => {
    const { result } = renderHook(() => useChatStream());
    const first = startSend(result, "Which warehouses does Meridian have?");
    await finish(streams[0], first, token("Lisbon, Rotterdam and Casablanca."));

    const second = startSend(result, "Which one is in the Netherlands?");
    expect(streams[1].messages).toEqual([
      { role: "user", content: "Which warehouses does Meridian have?" },
      { role: "assistant", content: "Lisbon, Rotterdam and Casablanca." },
      { role: "user", content: "Which one is in the Netherlands?" },
    ]);
    await finish(streams[1], second, token("Rotterdam."));
    expect(result.current.messages).toHaveLength(4);
  });

  it("stop() aborts the stream and marks the answer as stopped", async () => {
    const { result } = renderHook(() => useChatStream());
    const sending = startSend(result, "Explain in detail how to inspect a fall-protection harness.");
    await deliver(streams[0], token("First, check the webbing"));

    await act(async () => {
      result.current.stop();
      await sending;
    });

    expect(streams[0].signal.aborted).toBe(true);
    expect(result.current.messages[1]).toMatchObject({ content: "First, check the webbing", status: "stopped" });
    expect(result.current.status).toBe("idle");
    expect(result.current.error).toBeNull();
  });

  it('an error event sets status "error" and shows the server message', async () => {
    const { result } = renderHook(() => useChatStream());
    const sending = startSend(result, "Summarise the SH-9 inspection steps.");
    await deliver(streams[0], token("The SH-9 harness"));

    await act(async () => {
      streams[0].push(failure);
      await sending;
    });

    expect(result.current.status).toBe("error");
    expect(result.current.error).toBe(TIMEOUT_MESSAGE);
    expect(result.current.messages[1].status).toBe("error");
  });

  it("aborts the running stream on unmount", async () => {
    const { result, unmount } = renderHook(() => useChatStream());
    startSend(result, "Hi");
    await deliver(streams[0], token("Hel"));

    unmount();

    expect(streams[0].signal.aborted).toBe(true);
  });

  it("retry() resends the last question without the failed answer", async () => {
    const { result } = renderHook(() => useChatStream());
    const sending = startSend(result, "What is the returns policy?");
    await act(async () => {
      streams[0].push(token("Returns are"), failure);
      await sending;
    });
    expect(result.current.status).toBe("error");

    let retrying: Promise<void> = Promise.resolve();
    act(() => {
      retrying = result.current.retry();
    });
    expect(streams[1].messages).toEqual([{ role: "user", content: "What is the returns policy?" }]);
    expect(result.current.error).toBeNull();
    expect(result.current.messages.map((m) => m.role)).toEqual(["user", "assistant"]);

    await finish(streams[1], retrying, token("Returns are accepted within 30 days."));
    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[1]).toMatchObject({
      content: "Returns are accepted within 30 days.",
      status: "done",
    });
  });

  it("ignores blank input and a second send while streaming", async () => {
    const { result } = renderHook(() => useChatStream());
    act(() => {
      void result.current.send("   ");
    });
    expect(streamChat).not.toHaveBeenCalled();
    expect(result.current.messages).toEqual([]);

    const sending = startSend(result, "Hi");
    act(() => {
      void result.current.send("Hi again");
    });
    expect(streamChat).toHaveBeenCalledTimes(1);
    expect(result.current.messages).toHaveLength(2);

    await finish(streams[0], sending, token("Hello"));
    expect(result.current.status).toBe("idle");
  });
});
