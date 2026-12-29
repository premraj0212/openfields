import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

/** Load a path, and keep checking it while `busy` says work is still going on. */
export function useLoad<T>(path: string | null, busy?: (v: T) => boolean) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const current = useRef(path);
  const working = useRef(busy);
  working.current = busy;
  const load = useCallback(async () => {
    if (!path) return;
    try {
      const v = await api<T>(path);
      if (current.current === path) { setData(v); setError(null); }
    } catch (e) { if (current.current === path) setError((e as Error).message); }
  }, [path]);
  useEffect(() => { current.current = path; setData(null); setError(null); load(); }, [path, load]);
  const active = data !== null && !!working.current?.(data);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(load, 1000);
    return () => clearInterval(t);
  }, [active, load]);
  return { data, error, load, setData };
}

/** Run an action, remember its error, and block double clicks. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return { busy, error, run };
}

export function useRoute(): string[] {
  const read = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const on = () => setRoute(read());
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  return route;
}
export const go = (...parts: string[]) => { location.hash = "/" + parts.map(encodeURIComponent).join("/"); };
