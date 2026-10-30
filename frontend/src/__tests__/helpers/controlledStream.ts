import type { ApiMessage, StreamEvent } from "../../types/api";

/** One fake stream, driven by the test. */
export interface ControlledStream {
  /** The history the hook sent. */
  messages: ApiMessage[];
  /** The abort signal the hook passed in. */
  signal: AbortSignal;
  /** Deliver events to the hook, in order. */
  push(...events: StreamEvent[]): void;
  /** Finish the stream normally, like the server closing the response. */
  end(): void;
}

/**
 * A stand-in for streamChat(). Every call creates a new ControlledStream and adds it to `streams`.
 * The stream yields only what the test pushes and stays open until end(). When the signal is
 * aborted it throws an AbortError, just like a real fetch.
 */
export function createControlledStreams() {
  const streams: ControlledStream[] = [];

  function streamChat(messages: ApiMessage[], signal: AbortSignal): AsyncGenerator<StreamEvent> {
    const queue: StreamEvent[] = [];
    let ended = false;
    let wake: () => void = () => {};
    const wakeUp = () => wake();
    signal.addEventListener("abort", wakeUp);
    streams.push({
      messages,
      signal,
      push: (...events) => {
        queue.push(...events);
        wakeUp();
      },
      end: () => {
        ended = true;
        wakeUp();
      },
    });

    async function* run(): AsyncGenerator<StreamEvent> {
      try {
        while (true) {
          if (signal.aborted) throw new DOMException("The user aborted a request.", "AbortError");
          const next = queue.shift();
          if (next) {
            yield next;
          } else if (ended) {
            return;
          } else {
            await new Promise<void>((resolve) => {
              wake = resolve;
            });
          }
        }
      } finally {
        signal.removeEventListener("abort", wakeUp);
      }
    }
    return run();
  }

  return { streams, streamChat };
}
