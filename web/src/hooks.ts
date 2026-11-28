import { useCallback, useEffect, useRef, useState } from "react";

export interface AsyncState<T> {
  data: T | undefined;
  error: Error | undefined;
  loading: boolean;
  reload: () => Promise<void>;
  setData: (value: T | undefined) => void;
}

export interface AsyncOptions<T> {
  pollMs?: number;
  pollWhile?: (data: T | undefined) => boolean;
  enabled?: boolean;
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[], options: AsyncOptions<T> = {}): AsyncState<T> {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<Error | undefined>(undefined);
  const [loading, setLoading] = useState<boolean>(options.enabled !== false);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const seq = useRef(0);
  const enabled = options.enabled !== false;

  const reload = useCallback(async () => {
    const id = ++seq.current;
    setLoading(true);
    try {
      const value = await fnRef.current();
      if (id === seq.current) {
        setData(value);
        setError(undefined);
      }
    } catch (err) {
      if (id === seq.current) setError(err instanceof Error ? err : new Error(String(err)));
    } finally {
      if (id === seq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    setData(undefined);
    void reload();
  }, [...deps, enabled]);

  const pollWhile = options.pollWhile;
  const pollMs = options.pollMs;
  useEffect(() => {
    if (!enabled || !pollMs) return;
    if (pollWhile && !pollWhile(data)) return;
    const handle = window.setTimeout(() => void reload(), pollMs);
    return () => window.clearTimeout(handle);
  }, [data, enabled, pollMs, pollWhile, reload]);

  return { data, error, loading, reload, setData };
}

export function useAction<A extends unknown[], R>(fn: (...args: A) => Promise<R>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | undefined>(undefined);
  const run = useCallback(
    async (...args: A): Promise<R | undefined> => {
      setBusy(true);
      setError(undefined);
      try {
        return await fn(...args);
      } catch (err) {
        setError(err instanceof Error ? err : new Error(String(err)));
        return undefined;
      } finally {
        setBusy(false);
      }
    },
    [fn],
  );
  return { run, busy, error, setError };
}

export function useLocalState<T>(key: string, initial: T): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const stored = window.localStorage.getItem(key);
      return stored === null ? initial : (JSON.parse(stored) as T);
    } catch {
      return initial;
    }
  });
  const update = useCallback(
    (next: T) => {
      setValue(next);
      try {
        window.localStorage.setItem(key, JSON.stringify(next));
      } catch {
        return;
      }
    },
    [key],
  );
  return [value, update];
}
