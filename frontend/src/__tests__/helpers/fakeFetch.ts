import { vi } from "vitest";

/** One SSE event as text, exactly as the backend sends it. */
export const sse = (event: string, data: unknown): string =>
  `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;

export interface SentBody {
  messages: { role: string; content: string }[];
}

/**
 * Replace global fetch. Each call returns a 200 response whose body delivers `chunks` in order,
 * one chunk per read(). With { hang: true } the stream stays open after the last chunk until
 * the request is aborted. Records every request body and abort signal.
 */
export function installFakeFetch(chunks: (string | Uint8Array)[], options: { hang?: boolean } = {}) {
  const encoder = new TextEncoder();
  const signals: AbortSignal[] = [];
  const bodies: SentBody[] = [];
  const fetchMock = vi.fn(async (_url: string, init: RequestInit) => {
    if (init.signal) signals.push(init.signal);
    bodies.push(JSON.parse(String(init.body)) as SentBody);
    let index = 0;
    const reader = {
      async read(): Promise<ReadableStreamReadResult<Uint8Array>> {
        if (index < chunks.length) {
          const chunk = chunks[index++];
          return { done: false, value: typeof chunk === "string" ? encoder.encode(chunk) : chunk };
        }
        if (options.hang) {
          await new Promise<never>((_resolve, reject) => {
            init.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
          });
        }
        return { done: true, value: undefined };
      },
      releaseLock() {},
      async cancel() {},
    };
    return { ok: true, status: 200, body: { getReader: () => reader } } as unknown as Response;
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, signals, bodies };
}
