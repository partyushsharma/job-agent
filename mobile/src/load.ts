import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { call } from './link.ts';
import { App } from './ui.tsx';

/** Loads from the computer, and again whenever the path changes or something was changed elsewhere in the app. Keeps showing old data while it reloads. */
export function useLoad<X>(path: string) {
  const { version } = useContext(App);
  const [data, setData] = useState<X | null>(null), [error, setError] = useState(''), [busy, setBusy] = useState(true), turn = useRef(0);
  const load = useCallback(async () => {
    const mine = ++turn.current;
    setBusy(true);
    try { const d = await call<X>('GET', path); if (mine === turn.current) { setData(d); setError(''); } }
    catch (e) { if (mine === turn.current) setError(e instanceof Error ? e.message : 'Something went wrong.'); }
    finally { if (mine === turn.current) setBusy(false); }
  }, [path]);
  useEffect(() => { void load(); return () => { turn.current++; }; }, [load, version]);
  return { data, error, busy, load };
}
