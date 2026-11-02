import { useCallback, useEffect, useState } from "react";
import { listDocuments } from "../api/client";
import type { DocumentOut } from "../types/api";

export const POLL_MS = 2000;

interface Loaded {
  kbId: string;
  docs: DocumentOut[];
  error: unknown;
}

/**
 * The documents of one knowledge base. While a document is pending or processing it polls every POLL_MS with a
 * setTimeout chained after each response (never overlapping); it stops when nothing is moving, when the KB
 * changes and on unmount. A late response for another KB is ignored (cancelled flag, and results are keyed by KB).
 */
export function useDocuments(kbId: string | null) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    if (!kbId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const tick = async () => {
      try {
        const docs = await listDocuments(kbId);
        if (cancelled) return;
        setLoaded({ kbId, docs, error: null });
        if (docs.some((d) => d.status === "pending" || d.status === "processing")) {
          timer = setTimeout(() => void tick(), POLL_MS);
        }
      } catch (err) {
        if (!cancelled) setLoaded({ kbId, docs: [], error: err });
      }
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [kbId, version]);

  const current = loaded !== null && loaded.kbId === kbId ? loaded : null;
  return { docs: current?.docs ?? [], error: current?.error ?? null, loading: kbId !== null && current === null, refresh };
}
