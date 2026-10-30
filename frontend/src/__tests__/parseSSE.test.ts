import { describe, expect, it } from "vitest";
import { parseSSE } from "../api/client";

describe("parseSSE", () => {
  it("parses one complete event", () => {
    const result = parseSSE('event: token\ndata: {"text":"Hello"}\n\n');

    expect(result.messages).toEqual([{ event: "token", data: '{"text":"Hello"}' }]);
    expect(result.rest).toBe("");
  });

  it("keeps an incomplete event as rest", () => {
    const result = parseSSE('event: token\ndata: {"text":"A"}\n\nevent: done\ndata: {"usage":null');

    expect(result.messages).toEqual([{ event: "token", data: '{"text":"A"}' }]);
    expect(result.rest).toBe('event: done\ndata: {"usage":null');
  });

  it("handles an event split mid-line across chunks", () => {
    const first = parseSSE('event: token\ndata: {"te');
    expect(first.messages).toEqual([]);

    const second = parseSSE(first.rest + 'xt":"Hi"}\n\n');
    expect(second.messages).toEqual([{ event: "token", data: '{"text":"Hi"}' }]);
    expect(second.rest).toBe("");
  });

  it("parses two events packed into one chunk", () => {
    const result = parseSSE(
      'event: token\ndata: {"text":"Hel"}\n\nevent: token\ndata: {"text":"lo"}\n\n',
    );

    expect(result.messages).toEqual([
      { event: "token", data: '{"text":"Hel"}' },
      { event: "token", data: '{"text":"lo"}' },
    ]);
    expect(result.rest).toBe("");
  });

  it("accepts CRLF line endings", () => {
    const result = parseSSE('event: token\r\ndata: {"text":"A"}\r\n\r\nevent: do');

    expect(result.messages).toEqual([{ event: "token", data: '{"text":"A"}' }]);
    expect(result.rest).toBe("event: do");
  });

  it("ignores comment lines such as keep-alive pings", () => {
    const result = parseSSE(': ping\n\nevent: token\n: a comment inside an event\ndata: {"text":"A"}\n\n');

    expect(result.messages).toEqual([{ event: "token", data: '{"text":"A"}' }]);
  });

  it("joins multiple data lines with a newline", () => {
    const result = parseSSE("data: line one\ndata: line two\n\n");

    expect(result.messages).toEqual([{ event: "message", data: "line one\nline two" }]);
  });

  it("handles the blank-line delimiter split across two chunks", () => {
    const first = parseSSE('event: token\ndata: {"text":"A"}\n');
    expect(first.messages).toEqual([]);

    const second = parseSSE(first.rest + '\nevent: done\ndata: {}\n\n');
    expect(second.messages.map((m) => m.event)).toEqual(["token", "done"]);
    expect(second.rest).toBe("");
  });
});
