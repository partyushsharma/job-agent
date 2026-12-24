// Talks to the computer. Every message is sealed; see app/phone.py for the other end.
import * as Crypto from 'expo-crypto';
import { demo, resetDemo } from './demo.ts';
import { fromB64, randomId, randomKey, seal, toB64, unseal, useRandom } from './crypto.ts';
import { readCode } from './pairing.ts';
import { read, secret, wipe, write } from './store.ts';

useRandom(n => Crypto.getRandomBytes(n));

export type Pair = { id: string; key: string; urls: string[]; computer: string };
export class LinkError extends Error {
  kind: 'away' | 'unsure' | 'refused' | 'api';
  constructor(kind: LinkError['kind'], message: string) { super(message); this.kind = kind; }
}

let pair: Pair | null | undefined, clock = 0, good = { url: '', at: 0 };

export async function current(): Promise<Pair | null> {
  if (pair === undefined) { const v = await secret.get('link'); pair = v ? JSON.parse(v) : null; }
  return pair ?? null;
}

const SAMPLE = 'sample';
export const isSample = () => pair?.id === SAMPLE;
/** Sample jobs, no computer. Kept until you leave it, so the app can be closed and opened again. */
export async function startSample() {
  resetDemo();
  pair = { id: SAMPLE, key: '', urls: [], computer: 'Sample jobs' };
  await secret.set('link', JSON.stringify(pair));
}

async function reach(url: string, ms: number): Promise<string> {
  const stop = new AbortController(), t = setTimeout(() => stop.abort(), ms);
  try { const r = await fetch(`${url}/p`, { signal: stop.signal }); if ((await r.text()) !== 'job-agent') throw 0; return url; } finally { clearTimeout(t); }
}
const first = <X,>(tries: Promise<X>[]) => new Promise<X>((yes, no) => { let left = tries.length; tries.forEach(t => t.then(yes, () => { if (!--left) no(new Error('none')); })); });
/** The first address that answers. Remembered briefly, so most calls skip this. */
async function find(urls: string[]): Promise<string> {
  if (good.url && urls.includes(good.url) && Date.now() - good.at < 20_000) return good.url;
  try { const url = await first(urls.map(u => reach(u, 4000))); good = { url, at: Date.now() }; return url; }
  catch { good = { url: '', at: 0 }; throw new LinkError('away', 'Can’t reach your computer. Check that it’s awake, Job agent is running, and both are on the same Wi-Fi.'); }
}

async function post(url: string, id: string, key: Uint8Array, m: string, p: string, b: unknown, again = true): Promise<{ s: number; b: any }> {
  const ask = randomId(), stop = new AbortController(), t = setTimeout(() => stop.abort(), 120_000);
  const lost = () => { good = { url: '', at: 0 }; return m === 'GET' ? new LinkError('away', 'Lost the connection to your computer.') : new LinkError('unsure', 'Lost the connection before your computer answered. Refresh to see whether it went through.'); };
  let r: Response, text: string;
  try {
    r = await fetch(`${url}/p`, { method: 'POST', body: JSON.stringify({ d: id, ...seal(key, { k: 'ask', id: ask, t: (Date.now() + clock) / 1000, m, p, b }) }), signal: stop.signal, headers: { 'Content-Type': 'text/plain' } });
    text = await r.text();
  } catch { throw lost(); } finally { clearTimeout(t); }
  if (r.status !== 200 && r.status !== 403) throw lost();
  if (r.status === 403) throw new LinkError('refused', 'Your computer didn’t accept this phone. If it was removed there, connect it again.');
  const reply = unseal(key, JSON.parse(text));
  if (reply.k !== 'reply' || reply.id !== ask) throw new LinkError('refused', 'Got an unexpected answer. Please try again.');
  if (reply.s === 425 && again) { clock = reply.b.now * 1000 - Date.now() + 50; return post(url, id, key, m, p, b, false); }   // clocks differ; it was not processed
  return reply;
}

export async function call<T = any>(m: string, p: string, b?: unknown): Promise<T> {
  const me = await current();
  if (!me) throw new LinkError('refused', 'Connect your computer first.');
  const r = isSample() ? demo(m, p, b ?? null) : await post(await find(me.urls), me.id, fromB64(me.key), m, p, b ?? null);
  if (r.s >= 400) throw new LinkError('api', typeof r.b?.detail === 'string' ? r.b.detail : 'Please check what you entered and try again.');
  return r.b;
}

export async function connect(code: string, name: string): Promise<Pair> {
  const o = readCode(code), key = randomKey();
  good = { url: '', at: 0 };
  const r = await post(await find(o.urls), o.id, o.key, 'PAIR', '', { name, key: toB64(key) });
  if (r.s !== 200) throw new LinkError('refused', 'Pairing didn’t work. Create a new code and try again.');
  pair = { id: o.id, key: toB64(key), urls: o.urls, computer: r.b.computer };
  await secret.set('link', JSON.stringify(pair));
  return pair;
}

export async function disconnect() { await secret.drop('link'); await wipe(); pair = null; good = { url: '', at: 0 }; }

// ---------- jobs shared while the computer is out of reach ----------
export type NewJob = { url: string; title: string; company: string; location: string; description: string };
export const queued = () => read<NewJob[]>('queue', []);
export async function enqueue(j: NewJob) { await write('queue', [...(await queued()).filter(x => x.url !== j.url), j]); }

let flushing: Promise<number> | null = null;
/** Sends waiting jobs. Adding the same job twice is harmless, so a retry is safe. */
export function flush(): Promise<number> {
  flushing ??= (async () => {
    let sent = 0;
    for (const j of await queued()) {
      try { await call('POST', '/api/jobs', j); sent++; }
      catch (e) { if (!(e instanceof LinkError) || e.kind !== 'api') break; }   // refused as invalid: drop it, or it would block the rest
      await write('queue', (await queued()).filter(x => x.url !== j.url));
    }
    return sent;
  })().finally(() => { flushing = null; });
  return flushing;
}
