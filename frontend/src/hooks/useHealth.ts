import { useState, useEffect } from 'react';
import { api } from '@/lib/api';

interface HealthState {
  status: string;
  active_sessions: number;
  ok: boolean;
}

export function useHealth(): HealthState {
  const [health, setHealth] = useState<HealthState>({
    status: 'checking',
    active_sessions: 0,
    ok: false,
  });

  useEffect(() => {
    const check = async () => {
      try {
        const d = await api.health();
        setHealth({ ...d, ok: true });
      } catch {
        setHealth({ status: 'offline', active_sessions: 0, ok: false });
      }
    };
    check();
    const t = setInterval(check, 15000);
    return () => clearInterval(t);
  }, []);

  return health;
}
