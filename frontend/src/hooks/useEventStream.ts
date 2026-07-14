import { useState, useEffect, useRef } from 'react';
import type { SSEEvent } from '@/types';

interface UseEventStreamResult {
  connected: boolean;
}

export function useEventStream(
  url: string | null,
  onEvent: (event: SSEEvent) => void
): UseEventStreamResult {
  const [connected, setConnected] = useState(false);
  const cbRef = useRef(onEvent);
  cbRef.current = onEvent;

  useEffect(() => {
    if (!url) return;

    const source = new EventSource(url);

    source.onopen = () => setConnected(true);

    source.onmessage = (e: MessageEvent) => {
      try {
        cbRef.current?.(JSON.parse(e.data));
      } catch {
        // Ignore malformed frames
      }
    };

    source.onerror = () => {
      setConnected(false);
    };

    return () => {
      source.close();
      setConnected(false);
    };
  }, [url]);

  return { connected };
}
