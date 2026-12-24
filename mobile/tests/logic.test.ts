import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { test } from 'node:test';
import { fromB64, fromUtf8, randomId, randomKey, seal, toB64, unseal, utf8 } from '../src/crypto.ts';
import { decide, type Digest } from '../src/notices.ts';
import { isHome, readCode } from '../src/pairing.ts';
import { readShare } from '../src/share.ts';

const HARD = 'Re: ₹12–18 LPA “quotes” नमस्ते 👩🏽‍💻\n\t\u0000 end';

test('text and base64 survive the round trip', () => {
  assert.equal(fromUtf8(utf8(HARD)), HARD);
  for (let n = 0; n < 70; n++) { const b = Uint8Array.from({ length: n }, (_, i) => (i * 37 + n) & 255); assert.deepEqual(fromB64(toB64(b)), b); assert.equal(toB64(b), Buffer.from(b).toString('base64')); }
  assert.throws(() => fromB64('a!b'));
});

test('phone and computer understand each other', () => {
  const key = randomKey(), py = (code: string, input: string) => execFileSync('../.venv/bin/python', ['-c', code, toB64(key)], { input, encoding: 'utf8' });
  const base = 'import sys,json,base64\nsys.path.insert(0,"..")\nfrom app import phone\nk=base64.b64decode(sys.argv[1])\n';
  assert.equal(JSON.parse(py(base + 'print(json.dumps(phone.unseal(k,json.load(sys.stdin))))', JSON.stringify(seal(key, { t: HARD })))).t, HARD);
  assert.equal(unseal(key, JSON.parse(py(base + 'print(json.dumps(phone.seal(k,json.load(sys.stdin))))', JSON.stringify({ t: HARD })))).t, HARD);
});

test('a changed message or wrong key is refused', () => {
  const key = randomKey(), m = seal(key, { a: 1 }), c = fromB64(m.c); c[c.length - 1] ^= 1;
  assert.throws(() => unseal(key, { ...m, c: toB64(c) })); assert.throws(() => unseal(randomKey(), m)); assert.match(randomId(), /^[0-9a-f]{32}$/);
});

const code = (o: object) => 'JOBAGENT1:' + Buffer.from(JSON.stringify({ u: ['http://192.168.1.4:8767', 'http://My-Mac.local:8767'], d: 'a'.repeat(16), k: toB64(randomKey()), e: Date.now() / 1000 + 300, ...o })).toString('base64url');
test('pairing codes', () => {
  assert.equal(readCode(code({})).urls.length, 2);
  assert.throws(() => readCode(code({ e: Date.now() / 1000 - 300 })), /expired/);
  assert.throws(() => readCode(code({ u: ['https://evil.example', 'http://8.8.8.8:80'] })), /not valid/);
  assert.throws(() => readCode(code({ k: 'AAAA' })), /not valid/);
  assert.throws(() => readCode('https://example.com'), /isn’t a Job agent code/);
  for (const u of ['http://192.168.1.4.evil.io:80', 'http://10.0.0.1:80/x', 'http://172.32.0.1:80', 'http://a.local.evil.io:80', 'http://x@10.0.0.1:80']) assert.ok(!isHome(u), u);
});

test('shared text', () => {
  const r = (t: string) => { const { description, ...x } = readShare(t); return x; };
  assert.deepEqual(r('Check out this job at Acme: https://www.linkedin.com/jobs/view/4012345678'), { url: 'https://www.linkedin.com/jobs/view/4012345678', title: '', company: 'Acme', location: '' });
  assert.deepEqual(r('Acme Labs is hiring a Backend Engineer in Pune https://lnkd.in/abc.'), { url: 'https://lnkd.in/abc', title: 'Backend Engineer', company: 'Acme Labs', location: 'Pune' });
  assert.deepEqual(r('Backend Engineer at Acme, Bengaluru\nhttps://x.io/j?id=1'), { url: 'https://x.io/j?id=1', title: 'Backend Engineer', company: 'Acme', location: 'Bengaluru' });
  assert.equal(r('https://www.naukri.com/job-listings-python-developer-acme-pune-3-to-5-years-221224001234').title, 'Python Developer Acme Pune');
  assert.deepEqual(r(''), { url: '', title: '', company: '', location: '' });
  assert.equal(readShare('A long post. '.repeat(60)).description.length > 400, true);
});

const D = (o: Partial<Digest>): Digest => ({ now: 'T2', strong: 0, best: [], drafts: [], due: [], sent_today: 0, daily_limit: 10, auto: false, gmail: false, resume_name: 'cv.pdf', last_refresh: null, ...o });
const job = (id: number) => ({ id, title: 'SDE ' + id, company: 'Co' });
test('notifications', () => {
  const first = decide(D({ strong: 9, drafts: [job(1)], due: [job(2)] }), null, 'd1');
  assert.deepEqual(first.notices, []); assert.deepEqual(first.seen, { at: 'T2', drafts: [1], dueDay: 'd1' });
  const r = decide(D({ strong: 3, best: [job(1), job(2), job(3)], drafts: [job(1), job(4)], due: [job(2)] }), first.seen, 'd2');
  assert.deepEqual(r.notices.map(n => [n.go, n.title]), [['jobs', '3 new strong matches'], ['review', 'An email is ready to review'], ['tracker', 'Time to follow up']]);
  assert.equal(r.notices[0].body, 'SDE 1, Co; SDE 2, Co; and 1 more');
  assert.deepEqual(decide(D({ drafts: [job(1), job(4)], due: [job(2)] }), r.seen, 'd2').notices, []);
});
