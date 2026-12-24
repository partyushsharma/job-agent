"""Back-to-back applications: fills one form, waits for you to check it and press Submit, notes it in the tracker, opens the next.

The app never submits. It only notices the site's own "application received" page. Job boards with a known form are used here;
anything else is opened one at a time from Prepare application."""
import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from . import browser, db, forms

BAR, FRESH = 50, 60       # match score, and days since posting
KNOWN = re.compile(r"(?:^|\.)(?:greenhouse\.io|lever\.co|ashbyhq\.com)$")
log = logging.getLogger("run")


def choose(count: int = 10) -> list[dict]:
    """The strongest matches with a form the app knows how to fill, one per company, skipping places you applied to in the last month."""
    ago = lambda days: (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    with db.connect() as con:
        rows = con.execute("SELECT * FROM jobs WHERE status='new' AND score>=? AND (posted_at='' OR posted_at IS NULL OR posted_at>=?) ORDER BY score DESC, posted_at DESC", (BAR, ago(FRESH))).fetchall()
        tried = set(db.get("run_tried") or [])     # their form was gone last time
        taken = {r[0].lower() for r in con.execute("SELECT j.company FROM applications a JOIN jobs j ON j.id=a.job_id WHERE a.did_apply=1 AND a.applied_at>=?", (ago(30),))}
    out = []
    for r in rows:
        f = forms.find(r)
        if len(out) >= count:
            break
        if r["id"] in tried or r["company"].lower() in taken or f["kind"] != "site" or not KNOWN.search(urlsplit(f["url"]).hostname or ""):
            continue
        taken.add(r["company"].lower())
        out.append({"id": r["id"], "title": r["title"], "company": r["company"], "location": r["location"], "score": r["score"], "status": "waiting", "note": "", "need": [], "drafted": 0, "filled": 0})
    return out


class Run:
    def __init__(self):
        self.on, self.items, self.note, self.learned, self.task, self.cmd = False, [], "", 0, None, ""

    def state(self) -> dict:
        return {"on": self.on, "items": self.items, "note": self.note, "learned": self.learned}

    def start(self, items, fill, again, applied, learn, skipped):
        self.on, self.items, self.note, self.learned, self.cmd = True, items, "", 0, ""
        self.task = asyncio.create_task(self._go(fill, again, applied, learn, skipped))

    async def stop(self):
        self.on = False
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        for it in self.items:
            if it["status"] in ("filling", "yours"):
                it["status"] = "waiting"

    async def _go(self, fill, again, applied, learn, skipped):
        try:
            for n, it in enumerate(self.items):
                it["status"] = "filling"
                try:
                    r = await fill(it["id"], self.items[n + 1]["id"] if n + 1 < len(self.items) else None)
                except browser.Trouble as e:
                    if browser.window.closed():
                        it["status"], self.note = "waiting", str(e)
                        return
                    it.update(status="trouble", note=str(e))
                    continue
                if not r["found"]:
                    db.put("run_tried", [*(db.get("run_tried") or []), it["id"]][-500:])
                    it.update(status="trouble", note="No form there. The job may be closed.")
                    continue
                self._note(it, r)
                end, answers = await self._watch(n, it, again)
                if end == "sent":
                    await asyncio.to_thread(applied, it["id"])
                    self.learned += await asyncio.to_thread(learn, answers, it["company"])
                    it.update(status="sent", note="")
                    await asyncio.sleep(2)         # time to see the site's own confirmation
                elif end == "skip":
                    await asyncio.to_thread(skipped, it["id"])
                    it.update(status="skipped", note="")
                else:
                    it["status"] = "waiting"
                    self.note = "The form window was closed, so this stopped. Start again to carry on." if end == "closed" else ""
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("run failed")
            self.note = "Something went wrong, so this stopped. Your submitted applications are saved."
        finally:
            self.on = False

    def _note(self, it, r):
        it.update(status="yours", filled=len(r["filled"]), drafted=sum(bool(x.get("draft")) for x in r["filled"]), need=[x["label"] for x in r["left"] if x["required"]][:8])

    async def _watch(self, n, it, again):
        answers, there, quiet = [], None, 0
        while True:
            await asyncio.sleep(1)
            if self.cmd:
                cmd, self.cmd = self.cmd, ""
                return cmd, answers
            try:
                s = await browser.window.peek(f"{n + 1} of {len(self.items)} · {it['company']}")
                quiet = 0
            except browser.Trouble:                # between two pages, or closed
                quiet += 1
                if browser.window.closed() or quiet > 20:
                    return "closed", answers
                continue
            if there is None:                      # what the site itself had put in, such as a dialling code
                there = {(x["label"], x["value"]) for x in s["answers"]}
            answers = [x for x in s["answers"] if (x["label"], x["value"]) not in there] or answers
            if s["done"]:
                return "sent", answers
            if s["cmd"] in ("skip", "stop"):
                return s["cmd"], answers
            if s["cmd"] == "fill":
                try:
                    self._note(it, await again(it["id"]))
                except browser.Trouble as e:
                    it["note"] = str(e)


run = Run()
