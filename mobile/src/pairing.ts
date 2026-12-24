// Reads the code shown on the computer's Setup page.
import { fromB64, fromUtf8 } from './crypto.ts';

export type Offer = { urls: string[]; id: string; key: Uint8Array; expires: number };
const HOME = /^http:\/\/(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}|127\.0\.0\.1|[a-z0-9-]{1,63}\.local):\d{2,5}$/i;
/** Only addresses inside a home network, so a stranger's code can't point the app at the internet. */
export const isHome = (url: string) => HOME.test(url);

export function readCode(text: string, now = Date.now()): Offer {
  const m = text.trim().match(/^JOBAGENT1:([\w=-]+)$/);
  if (!m) throw new Error('This isn’t a Job agent code. Open Setup on your computer and choose “Connect a phone”.');
  let o: any;
  try { o = JSON.parse(fromUtf8(fromB64(m[1]))); } catch { throw new Error('This code is incomplete. Try scanning it again.'); }
  const urls = (Array.isArray(o.u) ? o.u : []).filter((u: unknown) => typeof u === 'string' && isHome(u));
  let key: Uint8Array;
  try { key = fromB64(String(o.k)); } catch { key = new Uint8Array(); }
  if (key.length !== 32 || !/^[0-9a-f]{16}$/.test(String(o.d)) || !urls.length) throw new Error('This code is not valid. Create a new one on your computer.');
  if (!(o.e * 1000 > now - 60_000)) throw new Error('This code has expired. Create a new one on your computer.');
  return { urls, id: o.d, key, expires: o.e };
}
