// Sealed messages to the computer. Same format as app/phone.py: NaCl secretbox, base64.
import nacl from 'tweetnacl';

const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
const LOOK = new Uint8Array(128).fill(255);
[...A].forEach((c, i) => { LOOK[c.charCodeAt(0)] = i; });

export function toB64(b: Uint8Array): string {
  const out: string[] = [];
  for (let i = 0; i < b.length; i += 3) {
    const n = (b[i] << 16) | ((b[i + 1] ?? 0) << 8) | (b[i + 2] ?? 0);
    out.push(A[n >> 18] + A[(n >> 12) & 63] + (i + 1 < b.length ? A[(n >> 6) & 63] : '=') + (i + 2 < b.length ? A[n & 63] : '='));
  }
  return out.join('');
}

export function fromB64(text: string): Uint8Array {
  const s = text.replace(/-/g, '+').replace(/_/g, '/').replace(/=+$/, '');
  const out = new Uint8Array(Math.floor((s.length * 3) / 4));
  let bits = 0, have = 0, at = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i), v = c < 128 ? LOOK[c] : 255;
    if (v === 255) throw new Error('Not base64');
    bits = ((bits << 6) | v) & 0xffffff; have += 6;
    if (have >= 8) { have -= 8; out[at++] = (bits >> have) & 255; }
  }
  return out;
}

export function utf8(s: string): Uint8Array {
  const out: number[] = [];
  for (const ch of s) {
    let c = ch.codePointAt(0)!;
    if (c >= 0xd800 && c <= 0xdfff) c = 0xfffd;      // half of a broken emoji
    if (c < 0x80) out.push(c);
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
    else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
  }
  return Uint8Array.from(out);
}

export function fromUtf8(b: Uint8Array): string {
  const out: string[] = [];
  for (let i = 0; i < b.length;) {
    const c = b[i++];
    const n = c < 0x80 ? c : c < 0xe0 ? ((c & 31) << 6) | (b[i++] & 63) : c < 0xf0 ? ((c & 15) << 12) | ((b[i++] & 63) << 6) | (b[i++] & 63)
      : ((c & 7) << 18) | ((b[i++] & 63) << 12) | ((b[i++] & 63) << 6) | (b[i++] & 63);
    out.push(String.fromCodePoint(n));
  }
  return out.join('');
}

export type Sealed = { n: string; c: string };
export const randomKey = () => nacl.randomBytes(32);
export const randomId = () => [...nacl.randomBytes(16)].map(b => b.toString(16).padStart(2, '0')).join('');
export const useRandom = (fill: (n: number) => Uint8Array) => nacl.setPRNG((x, n) => { x.set(fill(n)); });

export function seal(key: Uint8Array, data: unknown): Sealed {
  const n = nacl.randomBytes(24);
  return { n: toB64(n), c: toB64(nacl.secretbox(utf8(JSON.stringify(data)), n, key)) };
}

export function unseal(key: Uint8Array, msg: Sealed): any {
  const plain = nacl.secretbox.open(fromB64(msg.c), fromB64(msg.n), key);
  if (!plain) throw new Error('This message is not from your computer.');
  return JSON.parse(fromUtf8(plain));
}
