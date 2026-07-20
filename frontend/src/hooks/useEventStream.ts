import { useState, useEffect, useRef } from 'react';
import type { SSEEvent } from '@/types';
import { api } from '@/lib/api';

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

    let cancelled = false;
    let source: EventSource | null = null;

    const connect = async () => {
      try {
        const { token } = await api.eventToken();
        if (cancelled) return;

        const separator = url.includes('?') ? '&' : '?';
        source = new EventSource(`${url}${separator}event_token=${encodeURIComponent(token)}`);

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
      } catch {
        setConnected(false);
      }
    };

    connect();

    return () => {
      cancelled = true;
      source?.close();
      setConnected(false);
    };
  }, [url]);

  return { connected };
}
