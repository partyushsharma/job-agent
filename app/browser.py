"""Fills a company's application form in a Chrome window you can see, using a separate, empty profile (not your own Chrome).

There is no code here that presses Submit, ticks a consent box or answers an "I'm not a robot" check: those are yours.
The app talks to Chrome over a private pipe, so no other program on this computer can steer the window."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
from . import config, drafts, forms
try:
    import fcntl
except ImportError:            # Windows, where the form window isn't offered
    fcntl = None

MAC = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE, OUTBOX = config.DATA / "browser", config.DATA / "upload"
HEADLESS = os.getenv("FORM_HEADLESS") == "1"       # for the tests


class Trouble(Exception):
    pass


def chrome() -> str | None:
    return next((p for p in (os.getenv("CHROME"), MAC, os.path.expanduser("~" + MAC), shutil.which("google-chrome"), shutil.which("chromium")) if p and os.path.exists(p)), None)


def available() -> bool:
    return sys.platform != "win32" and bool(chrome())


# Finds the fields a person can see, with the question each one belongs to.
SCAN = r"""(() => {
  const txt = e => (e ? (e.innerText ?? e.textContent) : '' || '').replace(/\s+/g, ' ').trim();
  const shown = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0; };
  const byId = ids => (ids || '').split(/\s+/).map(i => txt(document.getElementById(i))).join(' ').trim();
  const block = e => { let p = e.parentElement; for (let i = 0; p && i < 7; i++, p = p.parentElement) { const t = txt(p); if (t && t.length > 1 && t !== txt(e)) return t.slice(0, 300); } return ''; };
  const label = e => byId(e.getAttribute('aria-labelledby')) || (e.id && txt(document.querySelector(`label[for="${CSS.escape(e.id)}"]`))) || e.getAttribute('aria-label') || txt(e.closest('label')).replace(txt(e), '') || '';
  const own = e => (e.id && txt(document.querySelector(`label[for="${CSS.escape(e.id)}"]`))) || txt(e.closest('label')) || e.getAttribute('aria-label') || e.value;
  const out = [], groups = new Map(); let n = 0;
  for (const e of document.querySelectorAll('input,textarea,select')) {
    const t = e.tagName === 'INPUT' ? (e.type || 'text').toLowerCase() : e.tagName.toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset', 'password', 'search'].includes(t) || e.disabled || e.readOnly || /captcha/i.test(e.name + e.id)) continue;
    if (e.closest('[role=dialog][hidden],[aria-hidden=true]') && t !== 'file') continue;
    if (t === 'radio' || t === 'checkbox') {
      const box = e.closest('fieldset,[role=radiogroup],[role=group]'), key = t + '|' + (e.name || (box ? 'b' + [...document.querySelectorAll('fieldset,[role=radiogroup],[role=group]')].indexOf(box) : 'x' + n));
      if (!shown(e) && !shown(e.closest('label') || e.parentElement)) continue;
      if (!groups.has(key)) { const q = box ? (txt(box.querySelector('legend')) || byId(box.getAttribute('aria-labelledby')) || box.getAttribute('aria-label') || '') : ''; const g = {kind: t, label: q, near: block(box || e), options: [], ids: [], required: e.required, has: false}; groups.set(key, g); out.push(g); }
      const g = groups.get(key); e.dataset.ja = ++n; g.ids.push(n); g.options.push(own(e)); g.has ||= e.checked; g.required ||= e.required; continue;
    }
    if (t !== 'file' && !shown(e)) continue;
    e.dataset.ja = ++n; const l = label(e), f = {id: n, kind: e.getAttribute('role') === 'combobox' ? 'combobox' : t, label: l || (t === 'file' ? '' : block(e)), near: block(e), name: e.name || e.id || '', required: e.required || e.getAttribute('aria-required') === 'true' || /[*✱]\s*$/.test(l || block(e)),
      has: t === 'file' ? e.files.length > 0 : !!e.value || !!(e.getAttribute('role') === 'combobox' && e.closest('[class*=control]')?.querySelector('[class*=single-value],[class*=singleValue]')), max: e.maxLength > 0 ? e.maxLength : 0};
    if (t === 'select') { f.options = [...e.options].filter(o => o.value).map(o => txt(o)); f.has = !!e.value && e.selectedIndex > 0; }
    out.push(f);
  }
  return {host: location.host, title: document.title, fields: out, frames: [...document.querySelectorAll('iframe')].map(f => f.src).filter(s => /greenhouse\.io|lever\.co|ashbyhq|workable/.test(s))};
})()"""

SET = r"""((id, v, kind) => {
  const e = document.querySelector(`[data-ja="${id}"]`); if (!e) return false;
  const fire = (...t) => t.forEach(x => e.dispatchEvent(new Event(x, {bubbles: true})));
  if (kind === 'radio' || kind === 'checkbox') { if (!e.checked) (e.closest('label') || document.querySelector(`label[for="${CSS.escape(e.id || 'none')}"]`) || e).click(); return e.checked; }
  if (kind === 'select') { const o = [...e.options].find(o => o.text.replace(/\s+/g, ' ').trim() === v); if (!o) return false; e.value = o.value; fire('input', 'change'); return e.value === o.value; }
  e.focus(); Object.getOwnPropertyDescriptor(e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, 'value').set.call(e, v); fire('input', 'change'); e.blur();
  return e.value.length > 0;
})"""

# Search-as-you-type lists: type, wait for the choices, take one only if it plainly matches.
CHOOSE = r"""(async (id, v, commit) => {
  const e = document.querySelector(`[data-ja="${id}"]`), wait = ms => new Promise(r => setTimeout(r, ms)), clean = s => s.toLowerCase().replace(/[^a-z0-9+#]+/g, ' ').trim(); if (!e) return null;
  const set = x => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, x); e.dispatchEvent(new Event('input', {bubbles: true})); };
  const list = () => [...document.querySelectorAll('[role=option]')].filter(o => o.getBoundingClientRect().height > 0);
  e.scrollIntoView({block: 'center'}); e.focus(); (e.closest('[class*=control]') || e).dispatchEvent(new MouseEvent('mousedown', {bubbles: true, button: 0}));
  await wait(250);
  if (!commit) { const o = list().map(o => o.innerText.replace(/\s+/g, ' ').trim()).slice(0, 80); e.blur(); await wait(80); return o; }
  let hit = null;
  for (const typed of [false, true]) { if (typed) set(v); for (let i = 0; i < (typed ? 14 : 1) && !hit; i++) { if (typed) await wait(250); const all = list(), t = clean(v), same = all.filter(o => clean(o.innerText) === t), starts = all.filter(o => clean(o.innerText).startsWith(t + ' ')); hit = same[0] || (typed && commit === 'place' ? starts[0] : starts.length === 1 ? starts[0] : null); } if (hit) break; }
  if (!hit) { set(''); e.blur(); return false; }
  hit.scrollIntoView({block: 'nearest'}); hit.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, button: 0})); hit.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, button: 0})); hit.click(); await wait(200); e.blur(); return true;
})"""

MARK = r"""((good, todo, drafts) => { for (const [ids, c] of [[good, '#1a8f68'], [todo, '#d98200'], [drafts, '#3b6fd1']]) for (const id of ids) { const e = document.querySelector(`[data-ja="${id}"]`), t = e && (e.type === 'file' || e.type === 'radio' || e.type === 'checkbox' ? e.closest('label,fieldset') || e.parentElement : e.closest('[class*=control]') || e); if (t) { t.style.outline = `2px solid ${c}`; t.style.outlineOffset = '2px'; } }
  const first = [...todo, ...drafts].map(id => document.querySelector(`[data-ja="${id}"]`)).find(Boolean); (first || document.body).scrollIntoView({block: 'center'}); })"""


PAGE_TEXT = "(document.body?.innerText || '').slice(0, 20000)"
RECHECK = r"""[...document.querySelectorAll('[role=combobox][data-ja]')].filter(e => { const c = e.closest('[class*=control]'); return c && (c.querySelector('[class*=single-value],[class*=singleValue]') || {}).innerText; }).map(e => +e.dataset.ja)"""


# Reads what you typed into the fields the app left to you, and looks for the site's own "we got it" page.
# The small panel it adds has three buttons; none of them touches the form's Submit.
PEEK = r"""((asked, title) => {
  const txt = e => (e?.innerText || '').replace(/\s+/g, ' ').trim(), at = id => document.querySelector(`[data-ja="${id}"]`);
  const answers = asked.map(f => {
    if (f.kind === 'radio' || f.kind === 'checkbox') { const i = f.ids.findIndex(id => at(id)?.checked); return i < 0 ? null : {label: f.label, value: f.options[i]}; }
    const e = at(f.ids[0]); if (!e) return null;
    const v = e.tagName === 'SELECT' ? (e.selectedIndex > 0 ? txt(e.selectedOptions[0]) : '') : e.getAttribute('role') === 'combobox' ? txt(e.closest('[class*=control]')?.querySelector('[class*=single-value],[class*=singleValue]')) || e.value : e.value;
    return v ? {label: f.label, value: v} : null;
  }).filter(Boolean);
  const fields = [...document.querySelectorAll('input,textarea,select')].filter(e => !['hidden', 'submit', 'button', 'search'].includes(e.type) && e.getBoundingClientRect().height > 1).length;
  const said = /application (?:has been |was |is )?(?:successfully )?(?:submitted|received|sent)|successfully (?:applied|submitted)|(?:thank you|thanks) for (?:applying|your (?:application|interest))|we(?:'ve| have) received your application/i.test((document.body?.innerText || '').slice(0, 6000));
  const done = fields < 3 && (said || /\/(?:confirmation|thanks|thank-you|thank_you)\b/i.test(location.pathname));
  let box = document.getElementById('job-agent-panel');
  if (!box && document.body && title) {
    box = document.createElement('div'); box.id = 'job-agent-panel'; box.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483647'; const root = box.attachShadow({mode: 'closed'}), card = document.createElement('div');
    card.style.cssText = 'font:14px/1.4 system-ui;background:#1c2421;color:#fff;border-radius:12px;padding:12px 14px;width:250px;box-shadow:0 4px 18px rgb(0 0 0/.3)';
    const line = (t, css) => { const d = document.createElement('div'); d.textContent = t; d.style.cssText = css; card.append(d); };
    line(title, 'font-weight:600'); line('Check it, finish the orange fields, then press the site’s own Submit button.', 'margin:4px 0 10px;color:#cfd8d3');
    for (const [t, c] of [['Fill this page', 'fill'], ['Skip', 'skip'], ['Stop', 'stop']]) { const b = document.createElement('button'); b.type = 'button'; b.textContent = t; b.style.cssText = 'font:inherit;margin-right:6px;padding:5px 9px;border-radius:7px;border:1px solid #57645e;background:#2a3531;color:#fff;cursor:pointer'; b.onclick = () => { box.dataset.cmd = c; }; card.append(b); }
    root.append(card); document.body.append(box);
  }
  const cmd = box?.dataset.cmd || ''; if (box) box.dataset.cmd = '';
  return {answers, done, cmd};
})"""


class Window:
    def __init__(self):
        self.asked = []
        self.proc = self.reader = self.out = self.session = self.target = None
        self.n, self.waiting, self.lock = 0, {}, asyncio.Lock()

    async def _start(self):
        if self.proc and self.proc.poll() is None:
            return
        path = chrome()
        if not path or sys.platform == "win32":
            raise Trouble("This needs Google Chrome on a Mac. Install it from google.com/chrome, then try again.")
        PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
        a, b = os.pipe(), os.pipe()                # we write a[1] and read b[0]; Chrome uses the other ends as 3 and 4
        r, w = (fcntl.fcntl(x, fcntl.F_DUPFD, 20) for x in (a[0], b[1]))
        os.close(a[0]), os.close(b[1])
        args = [path, "--remote-debugging-pipe", f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check", "--disable-sync", "--window-size=1100,900",
                *(["--headless=new"] if HEADLESS else []), "about:blank"]
        self.proc = subprocess.Popen(["/bin/sh", "-c", f'exec "$@" 3<&{r} 4>&{w} {r}<&- {w}>&-', "sh", *args], pass_fds=(r, w), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(r), os.close(w)
        self.out, self.session, self.target, self.waiting = a[1], None, None, {}
        stream = asyncio.StreamReader(limit=64 * 1024 * 1024)
        await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(stream), os.fdopen(b[0], "rb", 0))
        self.reader = asyncio.create_task(self._read(stream))

    async def _read(self, stream):
        try:
            while True:
                m = json.loads((await stream.readuntil(b"\0"))[:-1])
                if (f := self.waiting.pop(m.get("id"), None)) and not f.done():
                    f.set_result(m)
        except (asyncio.IncompleteReadError, OSError, ValueError):
            pass
        for f in self.waiting.values():
            if not f.done():
                f.set_exception(Trouble("The form window was closed."))

    async def _call(self, method, params=None, browser=False, timeout=25):
        self.n += 1
        f = self.waiting[self.n] = asyncio.get_running_loop().create_future()
        msg = {"id": self.n, "method": method, "params": params or {}, **({} if browser else {"sessionId": self.session})}
        try:
            await asyncio.to_thread(os.write, self.out, json.dumps(msg).encode() + b"\0")
            m = await asyncio.wait_for(f, timeout)
        except (OSError, asyncio.TimeoutError):
            raise Trouble("The form window stopped answering. Close it and try again.")
        if "error" in m:
            raise Trouble("The page changed while it was being filled in. Try again.")
        return m["result"]

    async def _js(self, code, timeout=25):
        r = await self._call("Runtime.evaluate", {"expression": code, "awaitPromise": True, "returnByValue": True}, timeout=timeout)
        if "exceptionDetails" in r:
            raise Trouble("The app couldn't read this page.")
        return r["result"].get("value")

    async def _tab(self):
        """The tab in front: the one we opened, or the newest one if the site opened its form in another."""
        tabs = [t for t in (await self._call("Target.getTargets", browser=True))["targetInfos"] if t["type"] == "page"]
        ids = [t["targetId"] for t in tabs]
        if not ids:
            self.target = (await self._call("Target.createTarget", {"url": "about:blank"}, browser=True))["targetId"]
        elif self.target not in ids or tabs[0]["targetId"] != self.target and tabs[0]["url"].startswith("http"):
            self.target = ids[0]
        elif self.session:
            return
        self.session = (await self._call("Target.attachToTarget", {"targetId": self.target, "flatten": True}, browser=True))["sessionId"]
        await self._call("Emulation.setFocusEmulationEnabled", {"enabled": True})      # lists only open in a page that has the focus

    async def _settle(self, seconds=15):
        """Waits until the page has loaded and its fields stop appearing."""
        last, still = -1, 0
        for _ in range(seconds * 2):
            await asyncio.sleep(.5)
            try:
                n = await self._js("document.readyState === 'complete' ? document.querySelectorAll('input,textarea,select').length : -1", 8)
            except Trouble:
                n = -1
            still = still + 1 if n == last and n >= 0 else 0
            last = n
            if still >= (2 if n > 2 else 6):
                return

    async def open(self, url: str, **kw) -> dict:
        if forms.off_limits(url) or not url.startswith(("https://", "http://127.0.0.1:")):
            raise Trouble("The app doesn't fill in forms on this site.")
        async with self.lock:
            await self._start()
            await self._tab()
            await self._call("Page.navigate", {"url": url})
            await self._settle()
            return await self._fill(**kw)

    async def again(self, **kw) -> dict:
        """Fills the page the window shows now, for sites where you have to click through to the form."""
        async with self.lock:
            if not self.proc or self.proc.poll() is not None:
                raise Trouble("The form window is closed. Open the form again.")
            await self._tab()
            if forms.off_limits(await self._js("location.href")):
                raise Trouble("The app doesn't fill in forms on this site.")
            return await self._fill(**kw)

    def closed(self) -> bool:
        return not self.proc or self.proc.poll() is not None

    async def peek(self, title: str) -> dict:
        async with self.lock:
            if self.closed():
                raise Trouble("The form window is closed.")
            await self._tab()
            if forms.off_limits(await self._js("location.href", 5)):
                raise Trouble("The app doesn't work on this site.")
            return await self._js(f"{PEEK}({json.dumps(self.asked)}, {json.dumps(title)})", 5)

    async def _fill(self, profile, answers, country, resume, job=None, fit=None, project="") -> dict:
        page = await self._js(SCAN)
        if not [f for f in page["fields"] if f["kind"] not in ("checkbox",)] and page["frames"]:
            await self._call("Page.navigate", {"url": page["frames"][0]})
            await self._settle()
            page = await self._js(SCAN)
        filled, left, good, todo, wrote, asked = [], [], [], [], [], []
        plain = bool(job) and drafts.NO_AI.search(f"{job['description']}\n{await self._js(PAGE_TEXT)}")      # they asked for your own words
        what = lambda f: " ".join((f["label"] or f.get("near") or "").split())[:160]
        isresume = lambda f: f["kind"] == "file" and re.search(r"resume|\bcv\b", f"{f['label']} {f['name']} {f['near'][:120]}", re.I) and not re.search(r"cover", f"{f['label']} {f['name']}", re.I)
        files = [f for f in page["fields"] if f["kind"] == "file"]
        target = next((f for f in files if re.search(r"resume|\bcv\b", f"{f['label']} {f['name']}", re.I) and not re.search(r"cover", f["name"] + f["label"], re.I)), None) or next((f for f in files if isresume(f)), None)
        if target and not target["has"] and resume:
            doc = await self._call("Runtime.evaluate", {"expression": f"document.querySelector('[data-ja=\"{target['id']}\"]')"})
            await self._call("DOM.setFileInputFiles", {"files": [str(resume)], "objectId": doc["result"]["objectId"]})
            filled.append({"label": "Resume", "value": resume.name, "why": "Attached"})
            await asyncio.sleep(1)
            await self._settle(8)                  # some sites read the resume and fill a few fields themselves
            page = await self._js(SCAN)
        for f in page["fields"]:
            if f["kind"] == "file":
                if not f["has"] and f["required"] and not isresume(f):
                    left.append({"label": what(f) or "A file", "why": "Attach this file yourself.", "required": True, "id": 0})
                continue
            if f["has"]:
                continue
            ids = f.get("ids") or [f["id"]]
            options = f.get("options") or []
            if f["kind"] == "combobox" and not forms.NEVER.search(what(f)):
                options = await self._js(f"{CHOOSE}({f['id']}, '', false)") or []
            v = forms.value(f["label"] or f["near"], options if len(options) < 80 else [], profile, answers, country)
            ok = draft = False
            if not v["value"] and job and not plain and not options and f["kind"] in ("textarea", "text") and not forms.NEVER.search(what(f)):
                text = await drafts.open_answer(what(f), profile, job, fit, project)
                if text and len(text) <= (f.get("max") or 5000):
                    v, draft = {"value": text, "why": "Drafted for you. Read it and make it yours."}, True
            if v["value"]:
                if f["kind"] in ("radio", "checkbox"):
                    ok = await self._js(f"{SET}({f['ids'][options.index(v['value'])]}, '', '{f['kind']}')")
                elif f["kind"] in ("combobox", "text") and not options and re.search(r"\b(?:location|city)\b", what(f), re.I) and (f["kind"] == "combobox" or "location" in f["name"].lower()):
                    ok = await self._place(f["id"], v["value"].split(",")[0].strip())
                elif f["kind"] == "combobox":
                    ok = await self._js(f"{CHOOSE}({f['id']}, {json.dumps(v['value'])}, {json.dumps('place' if re.search('location|city', what(f), re.I) else 'exact')})")
                elif f["kind"] in ("date", "month", "time", "number") and not re.fullmatch(r"[\d.]+", v["value"]):
                    v["why"] = f"Your saved answer is “{v['value'][:40]}”."
                else:
                    ok = await self._js(f"{SET}({f['id']}, {json.dumps(v['value'][:f['max']] if f.get('max') else v['value'])}, {json.dumps(f['kind'])})")
            if ok:
                filled.append({"label": what(f), "value": v["value"], "why": v["why"], **({"draft": True} if draft else {})})
                (wrote if draft else good).append(ids[0])
            else:
                left.append({"label": what(f) or "A field without a name", "why": v["why"] if not v["value"] or not ok and v["why"].startswith("Your saved") else "The page didn't accept this automatically.", "required": bool(f["required"]), "id": ids[0]})
                asked.append({"label": what(f), "kind": f["kind"], "ids": ids, "options": f.get("options") or []})
                if f["required"]:
                    todo += ids[:1]
        done = {i for f in (await self._js(RECHECK)) for i in [f]}      # filling the phone number also sets its country, for example
        left = [x for x in left if x.pop("id") not in done]
        todo = [i for i in todo if i not in done]
        self.asked = asked
        await self._js(f"{MARK}({json.dumps(good)}, {json.dumps(todo)}, {json.dumps(wrote)})")
        await self._call("Page.bringToFront")
        left.sort(key=lambda x: not x["required"])
        if not page["fields"] and re.search(r"\b50[0-9]\b|bad gateway|not found|no longer|unavailable", page["title"], re.I):
            raise Trouble(f"{page['host']} showed an error page: {page['title'][:80]}. Try again in a few minutes.")
        return {"kind": "site", "host": page["host"], "title": page["title"], "filled": filled, "left": left, "found": bool(page["fields"])}

    async def _click(self, at):
        for kind in ("mousePressed", "mouseReleased"):
            await self._call("Input.dispatchMouseEvent", {"type": kind, "x": at[0], "y": at[1], "button": "left", "clickCount": 1})

    async def _place(self, field: int, v: str) -> bool:
        """City boxes look places up as you type, and only take a real click on one of the suggestions."""
        spot = await self._js(f"(() => {{ const e = document.querySelector('[data-ja=\"{field}\"]'); if (!e) return null; e.scrollIntoView({{block: 'center'}}); const r = (e.closest('[class*=control]') || e).getBoundingClientRect(); return [r.x + 30, r.y + r.height / 2]; }})()")
        if not spot:
            return False
        await self._click(spot)
        await asyncio.sleep(.2)
        for ch in v:                               # one key at a time, as these boxes wait for keys rather than text
            await self._call("Input.dispatchKeyEvent", {"type": "keyDown", "text": ch, "key": ch, "unmodifiedText": ch})
            await self._call("Input.dispatchKeyEvent", {"type": "keyUp", "key": ch})
        for _ in range(16):
            await asyncio.sleep(.3)
            at = await self._js("(() => { const t = " + json.dumps(v.lower()) + """; const o = [...document.querySelectorAll('[role=option],.dropdown-location')].filter(x => x.getBoundingClientRect().height > 0).find(x => x.innerText.trim().toLowerCase().startsWith(t));
                if (!o) return null; o.scrollIntoView({block: 'nearest'}); const r = o.getBoundingClientRect(); return [r.x + Math.min(r.width / 2, 60), r.y + r.height / 2]; })()""")
            if at:
                await self._click(at)
                await asyncio.sleep(.3)
                return True
        await self._js(f"{SET}({field}, '', 'text')")
        return False

    async def close(self):
        if self.reader:
            self.reader.cancel()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            await asyncio.to_thread(self.proc.wait, 10)
        if self.out:
            os.close(self.out)
        self.__init__()


window = Window()


def resume_copy(name: str, data: bytes):
    """Sites show the file's name to the recruiter, so the upload needs the real one."""
    OUTBOX.mkdir(parents=True, exist_ok=True, mode=0o700)
    p = OUTBOX / (re.sub(r"[/\\\0]", "_", name) or "resume.pdf")
    if not p.exists() or p.read_bytes() != data:
        for old in OUTBOX.iterdir():
            old.unlink()
        p.write_bytes(data)
        p.chmod(0o600)
    return p


async def forget():
    await window.close()
    for p in (PROFILE, OUTBOX):
        await asyncio.to_thread(shutil.rmtree, p, True)
