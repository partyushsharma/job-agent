// Store images, taken from the real screens in sample mode. Needs Google Chrome.
//   cd mobile && npm run web && node ../packaging/shots.mjs
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { dirname, extname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..'), WEB = join(ROOT, 'mobile/dist'), OUT = join(ROOT, 'store');
const CHROME = process.env.CHROME ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const TYPE = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.ttf': 'font/ttf', '.ico': 'image/x-icon' };
const wait = ms => new Promise(r => setTimeout(r, ms));
mkdirSync(OUT, { recursive: true });

const web = createServer((q, r) => { const f = join(WEB, normalize(decodeURIComponent(q.url.split('?')[0]))), file = existsSync(f) && extname(f) ? f : join(WEB, 'index.html'); r.writeHead(200, { 'Content-Type': TYPE[extname(file)] ?? 'application/octet-stream' }); r.end(readFileSync(file)); });
await new Promise(r => web.listen(0, '127.0.0.1', r));
const profile = mkdtempSync(join(tmpdir(), 'shots-'));      // its own empty profile, never yours
const chrome = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', '--hide-scrollbars', '--disable-extensions', 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
try {
  const at = await new Promise((yes, no) => { let s = ''; chrome.stderr.on('data', d => { s += d; const m = s.match(/ws:\/\/\S+/); if (m) yes(m[0]); }); setTimeout(() => no(new Error('Chrome did not start: ' + s)), 20000); });
  const page = (await (await fetch(`http://${new URL(at).host}/json/list`)).json()).find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl); await new Promise(r => { ws.onopen = r; });
  let n = 0; const open = new Map(), problems = [];
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id) { open.get(m.id)?.(m); open.delete(m.id); } else if (m.method === 'Runtime.exceptionThrown') problems.push(m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text); else if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') problems.push(m.params.args.map(a => a.value ?? a.description).join(' ')); };
  const cdp = (method, params = {}) => new Promise((yes, no) => { const id = ++n; open.set(id, m => m.error ? no(new Error(method + ': ' + m.error.message)) : yes(m.result)); ws.send(JSON.stringify({ id, method, params })); });
  const js = async expression => { const r = await cdp('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result.value; };
  const size = (w, h, scale) => cdp('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: scale, mobile: true });
  const shoot = async (name, clip) => { const r = await cdp('Page.captureScreenshot', { format: 'png', ...(clip ? { clip } : {}) }); writeFileSync(join(OUT, name + '.png'), Buffer.from(r.data, 'base64')); console.log('saved', name); };
  const tap = async text => { const ok = await js(`(() => { const all = [...document.querySelectorAll('[role=button],[role=tab],a,button')].filter(e => e.offsetParent && (e.innerText.trim().startsWith(${JSON.stringify(text)}) || (e.getAttribute('aria-label') ?? '').startsWith(${JSON.stringify(text)}))); all.at(-1)?.click(); return !!all.length; })()`); if (!ok) throw new Error('No button: ' + text); await wait(700); };
  const seen = async text => { if (!(await js(`document.body.innerText.includes(${JSON.stringify(text)})`))) throw new Error('Not on screen: ' + text + '\n' + await js('document.body.innerText.slice(0, 600)')); };
  await cdp('Page.enable'); await cdp('Runtime.enable');
  await cdp('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'light' }] });
  await size(405, 720, 1080 / 405);
  await cdp('Page.navigate', { url: `http://127.0.0.1:${web.address().port}/` });
  for (let i = 0; i < 60 && !(await js(`document.body?.innerText.includes('Connect your computer') ?? false`)); i++) await wait(250);
  await seen('Just looking?');
  await tap('Try it with sample jobs'); await seen('Sample mode'); await seen('Marigold Payments'); await shoot('phone-1-matches');
  await tap('Backend Engineer at Marigold'); await seen('Resume for this job'); await shoot('phone-2-job');
  await tap('‹ Back'); await tap('Review'); await seen('Emails to review'); await tap('Review email to Marigold'); await seen('Check what the post asks for'); await shoot('phone-3-email');
  await tap('Approve and send'); await seen('nothing is really sent'); await tap('Send'); await wait(500); await seen('Nothing to review');
  await tap('Tracker'); await seen('Time to follow up'); await shoot('phone-4-tracker');
  await tap('Write follow-up'); await seen('Follow-up to hiring@quillstone.example'); await tap('‹ Back');
  await wait(4500); await tap('Settings'); await seen('Connect my computer'); await shoot('phone-5-settings');
  await tap('Connect my computer'); await seen('Just looking?');
  const svg = readFileSync(join(ROOT, 'packaging/feature.html'), 'utf8');
  await size(1024, 500, 1); await cdp('Page.navigate', { url: 'data:text/html;base64,' + Buffer.from(svg).toString('base64') }); await wait(500); await shoot('feature-graphic');
  if (problems.length) throw new Error('Errors in the app:\n' + problems.join('\n'));
  console.log('All screens work in sample mode, with no errors.');
} finally { chrome.kill(); web.close(); await wait(500); rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); }
