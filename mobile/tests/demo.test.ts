import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { test } from 'node:test';
import { demo, resetDemo } from '../src/demo.ts';

const get = (m: string, p: string, b: any = null) => { const r = demo(m, p, b); assert.equal(r.s, 200, `${m} ${p}: ${JSON.stringify(r.b)}`); return r.b; };
const kind = (v: any) => v === null ? 'null' : Array.isArray(v) ? 'list' : typeof v;
/** Same fields and kinds as the real answer. Empty and null values say nothing about their form, so they match anything. */
function same(real: any, fake: any, where: string) {
  if (real === null || fake === null) return;
  assert.equal(kind(fake), kind(real), where);
  if (Array.isArray(real)) { if (real.length && fake.length) same(real[0], fake[0], where + '[]'); return; }
  if (typeof real !== 'object') return;
  for (const k of Object.keys(fake)) assert.ok(k in real, `${where}.${k} is not in the real answer`);
  for (const k of Object.keys(real)) if (Object.keys(fake).length) { assert.ok(k in fake, `${where}.${k} is missing from the sample`); same(real[k], fake[k], `${where}.${k}`); }
}

test('sample answers have the same form as the real ones', () => {
  resetDemo();
  const real = JSON.parse(execFileSync('../.venv/bin/python', ['-W', 'ignore', '../tests/shapes.py'], { encoding: 'utf8' }));
  const job = { url: 'https://a.io', title: 'SDE', company: 'A', location: '', description: '' }, text = { subject: 'Hello there', body: 'x'.repeat(30) };
  const calls: Record<string, () => any> = {
    jobs: () => get('GET', '/api/jobs?limit=40&contact=false&q='), drafts: () => get('GET', '/api/drafts'), tracker: () => get('GET', '/api/tracker'), digest: () => get('GET', '/api/digest?since=x'), job: () => get('GET', '/api/jobs/1'), refresh: () => get('POST', '/api/refresh'),
    'POST draft': () => get('POST', '/api/drafts', { contact_id: 3 }), 'PUT draft': () => get('PUT', '/api/drafts/1', text), send: () => get('POST', '/api/drafts/1/send', text), status: () => get('POST', '/api/jobs/2/status', { status: 'applied' }),
    'outreach saved': () => get('POST', '/api/jobs/2/outreach', { person: 'Priya', profile_url: 'https://www.linkedin.com/in/p', kind: 'note' }), outreach: () => get('GET', '/api/outreach?profile_url=' + encodeURIComponent('https://www.linkedin.com/in/p')), 'outreach none': () => get('GET', '/api/outreach?profile_url=x'),
    kit: () => get('GET', '/api/jobs/2/kit?person=Priya%20Nair'), description: () => get('PUT', '/api/jobs/2/description', { description: 'x' }), track: () => get('PATCH', '/api/tracker/2', { notes: 'x' }), answers: () => get('POST', '/api/answers/match', { text: 'Why us?' }), 'POST job': () => get('POST', '/api/jobs', job),
    replied: () => get('POST', '/api/drafts/1/replied'), stop: () => get('POST', '/api/drafts/1/stop') };
  assert.deepEqual(Object.keys(calls).sort(), Object.keys(real).sort());
  for (const [name, call] of Object.entries(calls)) same(real[name], call(), name);
});

test('looking around in sample mode', () => {
  resetDemo();
  assert.equal(get('GET', '/api/jobs?contact=true&q=').jobs.length, 2); assert.equal(get('GET', '/api/jobs?contact=false&q=pune').total, 1);
  assert.equal(get('GET', '/api/digest').drafts.length, 1); assert.equal(get('GET', '/api/digest').due.length, 1);
  const text = { subject: 'Edited subject', body: 'Edited text that is long enough.' };
  get('POST', '/api/drafts/1/send', text); assert.equal(demo('POST', '/api/drafts/1/send', text).s, 409);
  assert.equal(get('GET', '/api/drafts').find((d: any) => d.id === 1).body, text.body); assert.equal(get('GET', '/api/digest').sent_today, 1);
  assert.equal(get('GET', '/api/tracker').length, 2);
  const f = get('POST', '/api/drafts/2/followup'); assert.equal(get('GET', '/api/drafts').find((d: any) => d.id === f.id).kind, 'followup');
  get('PATCH', '/api/tracker/6', { follow_up_on: null }); assert.equal(get('GET', '/api/digest').due.length, 0);
  assert.equal(demo('GET', '/api/jobs/999', null).s, 404); assert.equal(demo('POST', '/api/erase', {}).s, 403);
  get('GET', '/api/jobs').jobs[0].title = 'changed'; assert.notEqual(get('GET', '/api/jobs').jobs[0].title, 'changed');
  resetDemo(); assert.equal(get('GET', '/api/tracker').length, 1);
});
