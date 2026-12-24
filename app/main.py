import asyncio
import json
import logging
import re
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from typing import Literal
import httpx
from pydantic import BaseModel, Field
from . import alerts, autostart, browser, config, contacts, db, drafts, forms, gmail, kit, llm, match, phone, picks, proof, resume, run, schedule, skills, sources, tracker, vault

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
ADDRESS = re.compile(contacts.EMAIL.pattern + r"\Z")
MAX_RESUME, MAX_LINKEDIN = 8 * 1024 * 1024, 50 * 1024 * 1024


async def auto_draft():
    """Drafts, never sends: up to five emails for the strongest new matches that share an address."""
    if not db.get("profile") or not db.prefs()["auto_draft"]:
        return
    with db.connect() as con:
        ids = [r[0] for r in con.execute(
            "SELECT min(c.id) FROM jobs j JOIN contacts c ON c.job_id=j.id AND c.kind='email' "
            "WHERE j.status='new' AND j.score>=? AND NOT EXISTS(SELECT 1 FROM drafts d WHERE d.job_id=j.id) "
            "GROUP BY j.id ORDER BY j.score DESC LIMIT 5", (config.STRONG,))]
    for i in ids:
        try:
            await create_draft(i)
        except HTTPException:                      # already written to them, or on the do-not-contact list
            pass


async def auto_pick() -> dict:
    """With automatic sending on: queues the jobs most likely to answer, best first, up to the daily limit.
    Good matches that ask for something extra become ordinary drafts for you to finish. Nothing is sent from here."""
    done = {"queued": 0, "drafted": 0}
    if not schedule.settings()["auto"] or not db.get("profile") or not (config.DATA / "resume.bin").exists() or not gmail.connected():
        return done
    with db.connect() as con:
        rows = con.execute("SELECT j.*, c.id contact_id, c.value email FROM jobs j JOIN contacts c ON c.job_id=j.id AND c.kind='email' "
                           "WHERE j.status='new' AND j.score>=? AND NOT EXISTS(SELECT 1 FROM drafts d WHERE d.job_id=j.id)", (picks.BAR,)).fetchall()
        wrote = {r[0].lower() for r in con.execute("SELECT to_email FROM drafts WHERE status!='discarded'")}
        room = db.prefs()["daily_limit"] - con.execute("SELECT count(*) FROM drafts WHERE status='draft' AND approved_at IS NOT NULL").fetchone()[0]
        shelf = 10 - con.execute("SELECT count(*) FROM drafts WHERE status='draft' AND approved_at IS NULL").fetchone()[0]
    domain = lambda e: e.lower() if e.lower().split("@")[-1] in picks.FREE else e.lower().split("@")[-1]
    taken = {domain(e) for e in wrote}             # one person per company, whatever the number of openings
    linked = any(db.get("answers", {}).get(k) for k in ("github", "portfolio"))
    found = [(picks.judge(r, json.loads(r["reasons"]), r["email"], linked=linked), r) for r in rows]
    for v, r in sorted(found, key=lambda x: -x[0]["points"]):
        if v["no"] or domain(r["email"]) in taken or (shelf if v["ask"] else room) <= 0:
            continue
        taken.add(domain(r["email"]))
        try:
            new = await create_draft(r["contact_id"])
        except HTTPException:                      # already written to them, or on the do-not-contact list
            continue
        with db.connect() as con:
            if v["ask"]:
                con.execute("UPDATE drafts SET why=? WHERE id=?", ("Not sent automatically. " + v["ask"], new))
            else:
                con.execute("UPDATE drafts SET why=?, auto=?, approved_at=? WHERE id=? AND status='draft'", (v["why"], max(1, v["points"]), db.now(), new))
        shelf, room = (shelf - 1, room) if v["ask"] else (shelf, room - 1)
        done["drafted" if v["ask"] else "queued"] += 1
    if not schedule.settings()["auto"]:            # switched off while the last one was being written
        with db.connect() as con:
            con.execute("UPDATE drafts SET approved_at=NULL, auto=0 WHERE status='draft' AND auto>0")
    return done


async def draft_new():
    await auto_pick()
    await auto_draft()


def start_drafting():
    task = getattr(app.state, "drafting", None)
    if not task or task.done():
        app.state.drafting = asyncio.create_task(draft_new())


async def search_and_draft() -> dict:
    report = await sources.refresh()
    if not report.get("busy"):
        start_drafting()
    return report


async def daily():
    """While the app is open, look for new jobs once a day."""
    while True:
        try:
            last = db.get("last_refresh")
            due = not last or datetime.fromisoformat(last["at"]) < datetime.now(timezone.utc) - timedelta(hours=24)
            if db.get("profile"):
                await proof.keep_fresh()
            if due and db.get("profile"):
                await search_and_draft()
        except Exception:
            logging.exception("daily refresh failed")
        await asyncio.sleep(900)


async def daily_send():
    while True:
        try:
            if await schedule.tick(deliver) == "sent":
                logging.info("Sent a scheduled email")
        except Exception:
            logging.exception("daily sending failed")
        await asyncio.sleep(schedule.EVERY)


@asynccontextmanager
async def lifespan(_):
    db.init()
    await asyncio.to_thread(note_links)
    phone.link.api = app
    if db.get("phones"):
        try:
            await phone.link.start()
        except RuntimeError as e:
            logging.error("Phone link is off: %s", e)
    tasks = [asyncio.create_task(daily()), asyncio.create_task(daily_send())]
    yield
    for t in tasks:
        t.cancel()
    await run.run.stop()
    await browser.window.close()
    await phone.link.stop()


app = FastAPI(title="Job agent", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    """This app can send email, so other websites open in the browser must not be able to drive it."""
    if request.headers.get("host") not in (f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}"):
        return JSONResponse({"detail": "Open the app at 127.0.0.1"}, 400)
    if request.method not in ("GET", "HEAD") and request.headers.get("x-job-agent") != "1":
        return JSONResponse({"detail": "Blocked"}, 403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    return r


# ---------- setup ----------
def sent_today(con) -> int:
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    return con.execute("SELECT count(*) FROM drafts WHERE status IN ('sent','sending','unknown') AND sent_at>?", (since,)).fetchone()[0]


@app.get("/api/state")
async def state():
    with db.connect() as con:
        n = lambda q: con.execute(q).fetchone()[0]
        counts = {"jobs": n("SELECT count(*) FROM jobs"), "drafts": n("SELECT count(*) FROM drafts WHERE status='draft' AND approved_at IS NULL"),
                  "scheduled": n("SELECT count(*) FROM drafts WHERE status='draft' AND approved_at IS NOT NULL"),
                  "sent": n("SELECT count(*) FROM drafts WHERE status IN ('sent','unknown')"), "sent_today": sent_today(con),
                  "tracked": n("SELECT count(*) FROM applications"), "due": tracker.due(con)}
    return {"profile": db.get("profile"), "resume_name": db.get("resume_name"), "prefs": db.prefs(), "counts": counts,
            "last_refresh": db.get("last_refresh"), "model": await llm.status(),
            "gmail": {"configured": gmail.configured(), "connected": gmail.connected(), "until": gmail.signed_in_until(), "own_key": gmail.own_key()}, "schedule": schedule.status(), "max_daily": config.MAX_DAILY_LIMIT,
            "answers": db.get("answers", {}), "answer_fields": kit.FIELDS, "welcomed": bool(db.get("welcomed")), "steps_hidden": bool(db.get("steps_hidden")),
            "app": {"version": config.VERSION, "packaged": config.PACKAGED, "site": config.SITE, "email": config.SUPPORT,
                    "autostart": autostart.is_on() if autostart.available() else None}}


@app.get("/api/hello")
def hello():
    """Lets a second copy of the app see that one is already running."""
    return {"app": "job-agent", "version": config.VERSION}


@app.post("/api/welcome")
def welcome():
    db.put("welcomed", db.now())
    return {"ok": True}


@app.post("/api/steps/hide")
def hide_steps():
    db.put("steps_hidden", True)
    return {"ok": True}


class Switch(BaseModel):
    on: bool


@app.put("/api/autostart")
def set_autostart(s: Switch):
    try:
        autostart.turn(s.on)
    except ValueError as e:
        raise HTTPException(409, str(e))
    except OSError:
        raise HTTPException(500, "Your computer didn't allow that change.")
    return {"on": autostart.is_on()}


@app.post("/api/model/download")
async def model_download():
    if not config.OLLAMA:
        raise HTTPException(400, "This model isn't run by Ollama on this computer.")
    if not llm.pulling["on"]:
        llm.pulling["on"] = True
        app.state.pull = asyncio.create_task(llm.pull())
    return {"ok": True}


class Erase(BaseModel):
    confirm: Literal["ERASE"]


@app.post("/api/erase")
async def erase(_: Erase):
    """Deletes everything the app holds on this computer and ends its Gmail permission. Emails already sent stay in Gmail."""
    with db.connect() as con:
        sending = con.execute("SELECT 1 FROM drafts WHERE status='sending'").fetchone()
    if sending or sources.busy():
        raise HTTPException(409, "The app is in the middle of " + ("sending an email" if sending else "checking for jobs") + ". Try again in a minute.")
    for name in ("drafting", "first_search"):
        task = getattr(app.state, name, None)
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    await run.run.stop()
    run.run.items = []
    fits.clear()
    revoked = await gmail.disconnect()
    await phone.link.forget_all()
    await asyncio.to_thread(db.wipe)
    for p in [config.DATA / "resume.bin", config.CLIENT_PATH, config.TOKEN_PATH, *config.DATA.glob("app-before-*.db*")]:
        p.unlink(missing_ok=True)
    for p in config.DATA.glob("app.log*"):         # kept open while running, so emptied rather than removed
        p.write_bytes(b"")
    vault.forget()
    await browser.forget()
    try:
        autostart.turn(False)
    except OSError:
        pass
    return {"ok": True, "revoked": revoked}


@app.post("/api/resume")
async def upload(file: UploadFile = File(...)):
    data = await file.read(MAX_RESUME + 1)
    if len(data) > MAX_RESUME:
        raise HTTPException(400, "Please use a file under 8 MB.")
    name = re.sub(r"[^\w .()-]", "_", (file.filename or "resume.pdf").split("/")[-1])[-100:]
    try:
        text = await asyncio.to_thread(resume.read_file, name, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "This file could not be opened. Try exporting it again as a PDF.")
    profile = await resume.build_profile(text)
    path = config.DATA / "resume.bin"
    path.write_bytes(data)
    path.chmod(0o600)
    db.put("resume_name", name)
    proof.note_resume(text, profile)
    profile = proof.absorb(profile, db.get("linkedin"))
    db.put("profile", profile)
    p = db.prefs()
    if not p["target_roles"] and profile["title"]:
        db.put("prefs", {**p, "target_roles": [profile["title"]]})
    await asyncio.to_thread(match.rescore_all)
    if not db.get("last_refresh"):                 # first resume: look for jobs now, not at the next daily check
        app.state.first_search = asyncio.create_task(search_and_draft())
    return profile


class Profile(BaseModel):
    name: str = Field(max_length=80)
    title: str = Field("", max_length=100)
    phone: str = Field("", max_length=30)
    linkedin: str = Field("", max_length=200)
    years: float | None = Field(None, ge=0, le=60)
    skills: list[str] = Field(max_length=100)
    achievements: list[str] = Field(max_length=30)


@app.put("/api/profile")
async def save_profile(p: Profile):
    old = db.get("profile")
    if not old:
        raise HTTPException(400, "Upload your resume first.")
    new = {**old, **p.model_dump()}
    new["skills"] = list(dict.fromkeys(skills.canonical(s) for s in p.skills if s.strip()))
    new["achievements"] = [a.strip().rstrip(".") for a in p.achievements if a.strip()]
    if li := db.get("linkedin"):                   # one you took out here must not come back with the next resume
        keep = {s.lower() for s in new["skills"]}
        db.put("linkedin", {**li, **{k: [s for s in li[k] if s.lower() in keep] for k in ("skills", "added")}})
    db.put("profile", new)
    await asyncio.to_thread(match.rescore_all)
    return new


# ---------- skills and what proves them ----------
class Pasted(BaseModel):
    text: str = Field(min_length=20, max_length=300_000)


async def take_linkedin(found: list[str]) -> dict:
    p = need_profile()
    if not found:
        raise HTTPException(400, "No skills found there. Open your LinkedIn skills page, select everything, copy it and paste it here.")
    earlier = {s.lower() for s in (db.get("linkedin") or {}).get("added", [])}
    p["skills"] = [s for s in p["skills"] if s.lower() not in earlier]
    li = {"skills": found[:100], "added": [], "at": db.now()}
    db.put("profile", proof.absorb(p, li))
    await asyncio.to_thread(match.rescore_all)
    return {"found": len(li["skills"]), "added": li["added"]}


@app.post("/api/linkedin/text")
async def linkedin_text(p: Pasted):
    return await take_linkedin(await asyncio.to_thread(proof.from_text, p.text))


@app.post("/api/linkedin/file")
async def linkedin_file(file: UploadFile = File(...)):
    data = await file.read(MAX_LINKEDIN + 1)
    if len(data) > MAX_LINKEDIN:
        raise HTTPException(400, "Please use a file under 50 MB.")
    try:
        found = await asyncio.to_thread(proof.read_linkedin, file.filename or "", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "This file could not be opened. Download it from LinkedIn again.")
    return await take_linkedin(found)


@app.delete("/api/linkedin")
async def linkedin_forget():
    p, earlier = need_profile(), {s.lower() for s in (db.get("linkedin") or {}).get("added", [])}
    db.put("profile", {**p, "skills": [s for s in p["skills"] if s.lower() not in earlier]})
    db.put("linkedin", None)
    await asyncio.to_thread(match.rescore_all)
    return {"ok": True}


@app.post("/api/github")
async def github_read():
    try:
        g = await proof.read_github((db.get("answers") or {}).get("github") or "")
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"projects": len(g["projects"])}


@app.get("/api/proof")
async def read_proof():
    return await asyncio.to_thread(proof.overview, need_profile(), db.prefs())


class Skills(BaseModel):
    skills: list[str] = Field(min_length=1, max_length=30)


@app.post("/api/skills")
async def add_skills(s: Skills):
    p = need_profile()
    have = {x.lower() for x in p["skills"]}
    new = [n for n in dict.fromkeys(skills.canonical(x.strip()[:60]) for x in s.skills if x.strip()) if n.lower() not in have]
    if len(have) + len(new) > 100:
        raise HTTPException(400, "Your list can hold 100 skills. Remove some in Setup first.")
    count = "SELECT count(*) FROM jobs WHERE status='new' AND score>=50"
    with db.connect() as con:
        before = con.execute(count).fetchone()[0]
    if new:
        db.put("profile", {**p, "skills": [*p["skills"], *new]})
        await asyncio.to_thread(match.rescore_all)
    with db.connect() as con:
        return {"added": new, "before": before, "now": con.execute(count).fetchone()[0]}


class Prefs(BaseModel):
    target_roles: list[str] = Field(max_length=15)
    locations: list[str] = Field(max_length=30)
    country: str = Field(max_length=60)
    remote_ok: bool
    daily_limit: int = Field(ge=1, le=config.MAX_DAILY_LIMIT)
    auto_draft: bool = True
    boards: dict[str, list[str]]


@app.put("/api/prefs")
async def save_prefs(p: Prefs):
    boards = {k: [re.sub(r"[^\w-]", "", n.lower()) for n in p.boards.get(k, [])][:60] for k in sources.BOARDS}
    db.put("prefs", {**p.model_dump(), "boards": {k: [n for n in v if n] for k, v in boards.items()}})
    await asyncio.to_thread(match.rescore_all)
    return db.prefs()


class Schedule(BaseModel):
    on: bool
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    weekdays: bool = True
    auto: bool | None = None                       # left out: keep what it is
    auto_from: date | None = None                  # the same


@app.put("/api/schedule")
async def save_schedule(s: Schedule):
    if s.auto and not config.AUTO_SEND:
        raise HTTPException(409, "This copy sends only emails you approve.")
    schedule.save(s.on, s.time, s.weekdays, schedule.settings()["auto"] if s.auto is None else s.auto, s.auto_from and s.auto_from.isoformat())
    if schedule.settings()["auto"]:
        start_drafting()
    return schedule.status()


@app.post("/api/refresh")
async def refresh():
    return await search_and_draft()


# ---------- jobs ----------
def job_out(con, r, full=False) -> dict:
    j = dict(r)
    j["reasons"], j["skills"] = json.loads(j["reasons"]), json.loads(j["skills"])
    j["contacts"] = [dict(c) for c in con.execute("SELECT id,kind,value,name,context,found_at FROM contacts WHERE job_id=?", (j["id"],))]
    d = con.execute("SELECT id,status,approved_at FROM drafts WHERE job_id=? AND status!='discarded' ORDER BY id LIMIT 1", (j["id"],)).fetchone()
    j["draft"] = dict(d) if d else None
    j["site"] = kit.site(j["url"], j["source"])
    j["needs_description"] = j["source"] == "Added by you" and not j["description"].strip()
    if not full:
        j.pop("description")
    return j


@app.get("/api/jobs")
def jobs(status: str = "new", contact: bool = False, min_score: int = 0, q: str = "", limit: int = 60):
    sql, args = "SELECT * FROM jobs j WHERE status=? AND score>=?", [status, min_score]
    if contact:
        sql += " AND EXISTS(SELECT 1 FROM contacts c WHERE c.job_id=j.id AND c.kind='email')"
    if q:
        sql += " AND (title LIKE ? OR company LIKE ? OR location LIKE ?)"
        args += [f"%{q}%"] * 3
    with db.connect() as con:
        total = con.execute(sql.replace("*", "count(*)", 1), args).fetchone()[0]
        rows = con.execute(sql + " ORDER BY score DESC, posted_at DESC LIMIT ?", [*args, min(limit, 200)]).fetchall()
        return {"total": total, "jobs": [job_out(con, r) for r in rows]}


def find_job(con, job_id):
    r = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Job not found.")
    return r


@app.get("/api/jobs/{job_id}")
def one_job(job_id: int):
    with db.connect() as con:
        return job_out(con, find_job(con, job_id), full=True)


def has_applied(con, job_id) -> bool:
    return bool(con.execute("SELECT 1 FROM applications WHERE job_id=? AND did_apply=1", (job_id,)).fetchone())


class Status(BaseModel):
    status: str = Field(pattern="^(new|applied|skipped)$")


@app.post("/api/jobs/{job_id}/status")
def set_status(job_id: int, s: Status):
    with db.connect() as con:
        j = find_job(con, job_id)
        if s.status == "applied":
            if not has_applied(con, job_id):
                where = kit.site(j["url"], j["source"])
                tracker.record(con, job_id, f"Applied on {where}", where)
                con.execute("UPDATE applications SET did_apply=1 WHERE job_id=?", (job_id,))
        else:
            if con.execute("SELECT 1 FROM drafts WHERE job_id=? AND status IN ('sent','unknown')", (job_id,)).fetchone() \
                    or con.execute("SELECT 1 FROM outreach WHERE job_id=?", (job_id,)).fetchone():
                raise HTTPException(409, "You've already written to someone about this job, so it stays in the tracker.")
            con.execute("DELETE FROM applications WHERE job_id=?", (job_id,))
            con.execute("UPDATE jobs SET status=? WHERE id=?", (s.status, job_id))
    return {"ok": True}


class NewJob(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    company: str = Field(min_length=1, max_length=120)
    location: str = Field("", max_length=200)
    url: str = Field(pattern=r"^https?://\S+$", max_length=1000)
    description: str = Field("", max_length=20000)


@app.post("/api/jobs")
def add_job(j: NewJob):
    """For Naukri, LinkedIn and any other site: you paste the job, the app never visits it."""
    j.url = alerts.clean_url(j.url) or j.url
    with db.connect() as con:                      # adding a job again must not wipe a description you pasted
        old = con.execute("SELECT description FROM jobs WHERE source='Added by you' AND external_id=?", (j.url,)).fetchone()
    if old and not j.description.strip():
        j.description = old[0]
    item = sources.job("Added by you", j.url, j.title, j.company, j.location, "remote" in f"{j.title} {j.location}".lower(),
                       j.url, j.description.strip(), db.now())
    sources.save([item])
    with db.connect() as con:
        return job_out(con, con.execute("SELECT * FROM jobs WHERE source='Added by you' AND external_id=?", (j.url,)).fetchone())


class Contact(BaseModel):
    email: str = Field(max_length=200)
    name: str = Field("", max_length=60)


@app.post("/api/jobs/{job_id}/contacts")
def add_contact(job_id: int, c: Contact):
    if not ADDRESS.match(c.email.strip()):
        raise HTTPException(400, "That doesn't look like an email address.")
    with db.connect() as con:
        find_job(con, job_id)
        con.execute("INSERT INTO contacts(job_id,kind,value,name,context,found_at) VALUES(?,'email',?,?,'Added by you',?) "
                    "ON CONFLICT(job_id,kind,value) DO UPDATE SET name=excluded.name",
                    (job_id, c.email.strip(), " ".join(c.name.split()), db.now()))
    return {"ok": True}


@app.delete("/api/contacts/{contact_id}")
def delete_contact(contact_id: int):
    with db.connect() as con:
        con.execute("DELETE FROM contacts WHERE id=?", (contact_id,))
    return {"ok": True}


# ---------- drafts ----------
def check_recipient(con, email, kind="first", skip_id=0):
    if con.execute("SELECT 1 FROM suppressed WHERE email=?", (email.lower(),)).fetchone():
        raise HTTPException(409, f"{email} is on your do-not-contact list.")
    if con.execute("SELECT 1 FROM drafts WHERE lower(to_email)=? AND kind=? AND status!='discarded' AND id!=?",
                   (email.lower(), kind, skip_id)).fetchone():
        raise HTTPException(409, f"You already have an email to {email}. Each person gets one email and at most one follow-up.")


class DraftFor(BaseModel):
    contact_id: int


@app.post("/api/drafts")
async def make_draft(d: DraftFor):
    return {"id": await create_draft(d.contact_id)}


async def create_draft(contact_id: int) -> int:
    profile = db.get("profile")
    if not profile:
        raise HTTPException(400, "Upload your resume first.")
    with db.connect() as con:
        c = con.execute("SELECT * FROM contacts WHERE id=? AND kind='email'", (contact_id,)).fetchone()
        if not c:
            raise HTTPException(404, "Contact not found.")
        j = dict(find_job(con, c["job_id"]))
        check_recipient(con, c["value"])
    fit = await drafts.fit_line(profile, j)
    matched = json.loads(j["reasons"]).get("matched", [])
    link = "\n".join(x for x in (proof.line(matched, profile), drafts.work_link(j, db.get("answers", {}))) if x)
    subject, body = drafts.compose(profile, j, matched, fit, c["name"], link)
    try:
        with db.connect() as con:
            return con.execute("INSERT INTO drafts(job_id,to_email,subject,body,created_at) VALUES(?,?,?,?,?)",
                              (j["id"], c["value"], subject, body, db.now())).lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, f"You already have an email to {c['value']}.")


@app.get("/api/drafts")
def list_drafts():
    with db.connect() as con:
        return [dict(r) for r in con.execute(
            "SELECT d.*, j.title, j.company, j.url, j.source, j.score, "
            "(SELECT c.context FROM contacts c WHERE c.job_id=d.job_id AND lower(c.value)=lower(d.to_email)) context, "
            "EXISTS(SELECT 1 FROM drafts f WHERE f.kind='followup' AND f.status!='discarded' AND lower(f.to_email)=lower(d.to_email)) has_followup, "
            "EXISTS(SELECT 1 FROM suppressed s WHERE s.email=lower(d.to_email)) stopped "
            "FROM drafts d JOIN jobs j ON j.id=d.job_id WHERE d.status!='discarded' ORDER BY coalesce(d.sent_at,d.created_at) DESC")]


def find_draft(con, draft_id):
    r = con.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Email not found.")
    return r


class Edit(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=20, max_length=6000)


@app.put("/api/drafts/{draft_id}")
def edit_draft(draft_id: int, e: Edit):
    with db.connect() as con:
        if not con.execute("UPDATE drafts SET subject=?, body=?, approved_at=NULL, auto=0 WHERE id=? AND status='draft'", (e.subject, e.body, draft_id)).rowcount:
            raise HTTPException(409, "This email can no longer be edited.")
    return {"ok": True}


@app.delete("/api/drafts/{draft_id}")
def discard(draft_id: int):
    with db.connect() as con:
        con.execute("UPDATE drafts SET status='discarded' WHERE id=? AND status='draft'", (draft_id,))
    return {"ok": True}


@app.post("/api/drafts/{draft_id}/schedule")
def schedule_draft(draft_id: int, e: Edit):
    """You approve this exact text. Any later edit takes the approval away."""
    if not schedule.settings()["on"]:
        raise HTTPException(409, "Turn on daily sending in Setup first.")
    if not gmail.connected():
        raise HTTPException(400, "Connect Gmail in Setup first.")
    with db.connect() as con:
        d = find_draft(con, draft_id)
        check_recipient(con, d["to_email"], d["kind"], draft_id)
        if not con.execute("UPDATE drafts SET subject=?, body=?, approved_at=?, auto=0, why='', error='' WHERE id=? AND status='draft'",
                           (e.subject, e.body, db.now(), draft_id)).rowcount:
            raise HTTPException(409, "This email was already sent or is being sent.")
    return schedule.status()


@app.delete("/api/drafts/{draft_id}/schedule")
def unschedule_draft(draft_id: int):
    with db.connect() as con:
        if not con.execute("UPDATE drafts SET approved_at=NULL, auto=0 WHERE id=? AND status='draft'", (draft_id,)).rowcount:
            raise HTTPException(409, "This email was already sent or is being sent.")
    return {"ok": True}


@app.post("/api/drafts/{draft_id}/send")
async def send(draft_id: int, e: Edit):
    """Sends exactly one email, with exactly the text you had on screen. There is no send-all."""
    try:
        await deliver(draft_id, e)
    except (gmail.NotConnected, gmail.Rejected, gmail.Unknown) as err:
        raise HTTPException(502, str(err))
    return {"ok": True}


async def deliver(draft_id: int, e: Edit | None = None, approved_at: str | None = None):
    """Every email goes through here: with the text on screen, or with the text that was scheduled."""
    if not gmail.connected():
        raise HTTPException(400, "Connect Gmail in Setup first.")
    path = config.DATA / "resume.bin"
    if not path.exists():
        raise HTTPException(400, "Upload your resume first.")
    limit = db.prefs()["daily_limit"]
    con = sqlite3.connect(config.DB_PATH, timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN IMMEDIATE")             # checks and claim are one step, so a double click cannot send twice
        d = find_draft(con, draft_id)
        if d["status"] != "draft":
            raise HTTPException(409, "This email was already sent or is being sent.")
        if not e:
            if not approved_at or d["approved_at"] != approved_at:
                raise HTTPException(409, "You changed this email, so it wasn't sent. Schedule it again.")
            e = Edit(subject=d["subject"], body=d["body"])
        check_recipient(con, d["to_email"], d["kind"], draft_id)
        if sent_today(con) >= limit:
            raise HTTPException(429, f"You've reached your limit of {limit} emails in 24 hours.")
        first = con.execute("SELECT thread_id,message_id FROM drafts WHERE lower(to_email)=lower(?) AND kind='first' AND status='sent'",
                            (d["to_email"],)).fetchone() if d["kind"] == "followup" else None
        con.execute("UPDATE drafts SET status='sending', subject=?, body=?, error='', sent_at=? WHERE id=?",
                    (e.subject, e.body, db.now(), draft_id))
        con.execute("COMMIT")
    finally:
        con.close()                                # rolls back if a check failed

    def finish(status, error="", **kw):
        with db.connect() as c:
            c.execute("UPDATE drafts SET status=?, error=?, thread_id=?, message_id=?, sent_at=CASE WHEN ?='draft' THEN NULL ELSE sent_at END WHERE id=?",
                      (status, error, kw.get("thread"), kw.get("mid"), status, draft_id))
            if status == "sent":
                tracker.record(c, d["job_id"], ("Follow-up sent to " if d["kind"] == "followup" else "Email sent to ") + d["to_email"], "Email")
    try:
        raw, mid = gmail.build(d["to_email"], e.subject, e.body, (db.get("resume_name"), path.read_bytes()),
                               first["message_id"] if first else None)
        thread = await gmail.send(raw, first["thread_id"] if first else None)
    except (gmail.NotConnected, gmail.Rejected) as err:
        finish("draft", str(err))
        raise
    except BaseException as err:
        text = str(err) if isinstance(err, gmail.Unknown) else "Something went wrong while sending. Check your Gmail Sent folder."
        finish("unknown", text)
        if isinstance(err, Exception):
            raise gmail.Unknown(text)
        raise
    finish("sent", thread=thread, mid=mid)


@app.post("/api/drafts/{draft_id}/followup")
def followup(draft_id: int):
    with db.connect() as con:
        d = find_draft(con, draft_id)
        if d["status"] != "sent" or d["kind"] != "first":
            raise HTTPException(409, "Only a sent first email can have a follow-up.")
        if d["replied"]:
            raise HTTPException(409, "They already replied.")
        if datetime.fromisoformat(d["sent_at"]) > datetime.now(timezone.utc) - timedelta(days=config.FOLLOWUP_DAYS):
            raise HTTPException(409, f"Wait at least {config.FOLLOWUP_DAYS} days before following up.")
        check_recipient(con, d["to_email"], "followup")
        subject, body = drafts.compose_followup(db.get("profile") or {}, d)
        new = con.execute("INSERT INTO drafts(job_id,kind,to_email,subject,body,created_at) VALUES(?,'followup',?,?,?,?)",
                          (d["job_id"], d["to_email"], subject, body, db.now())).lastrowid
    return {"id": new}


@app.post("/api/drafts/{draft_id}/replied")
def replied(draft_id: int):
    with db.connect() as con:
        con.execute("UPDATE drafts SET replied=1-replied WHERE id=? AND status IN ('sent','unknown')", (draft_id,))
        d = find_draft(con, draft_id)
        row = con.execute("SELECT stage FROM applications WHERE job_id=?", (d["job_id"],)).fetchone()
        if d["replied"] and row and row[0] == "applied":
            tracker.move(con, d["job_id"], "replied")
    return {"ok": True}


@app.post("/api/drafts/{draft_id}/stop")
def stop(draft_id: int):
    """Never contact this address again. Also drops any unsent email to it."""
    with db.connect() as con:
        d = find_draft(con, draft_id)
        con.execute("INSERT OR IGNORE INTO suppressed VALUES(?,?)", (d["to_email"].lower(), db.now()))
        con.execute("UPDATE drafts SET status='discarded' WHERE lower(to_email)=lower(?) AND status='draft'", (d["to_email"],))
    return {"ok": True}


# ---------- help for Naukri, LinkedIn and other sites ----------
@app.get("/api/link")
def read_link(url: str):
    return alerts.from_link(url)


@app.post("/api/alert")
async def read_alert(file: UploadFile = File(...)):
    """Lists the jobs in an alert email. Nothing is saved until you pick them."""
    data = await file.read(MAX_RESUME + 1)
    if len(data) > MAX_RESUME:
        raise HTTPException(400, "This email is too large.")
    try:
        return await asyncio.to_thread(alerts.parse, data)
    except Exception:
        raise HTTPException(400, "This file could not be read as an email.")


class Description(BaseModel):
    description: str = Field(min_length=20, max_length=20000)


@app.put("/api/jobs/{job_id}/description")
def set_description(job_id: int, d: Description):
    with db.connect() as con:
        j = dict(find_job(con, job_id))
    if j["source"] != "Added by you":
        raise HTTPException(409, "Only jobs you added can be edited.")
    sources.save([{**j, "description": d.description.strip()}])
    return {"ok": True}


def need_profile():
    p = db.get("profile")
    if not p:
        raise HTTPException(400, "Upload your resume first.")
    return p


@app.get("/api/jobs/{job_id}/kit")
def job_kit(job_id: int, person: str = ""):
    p, a = need_profile(), db.get("answers", {})
    person = " ".join(person.split())[:60]
    month = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(timespec="seconds")
    with db.connect() as con:
        j = job_out(con, find_job(con, job_id), full=True)
        applied = has_applied(con, job_id)
        sent = [dict(r) for r in con.execute("SELECT person,profile_url,kind,sent_at FROM outreach WHERE job_id=?", (job_id,))]
        notes = con.execute("SELECT count(*) FROM outreach WHERE kind='note' AND sent_at>?", (month,)).fetchone()[0]
    matched = j["reasons"].get("matched", [])
    basics = [{"label": v, "field": k, "answer": a.get(k, "")} for k, v in kit.FIELDS.items()]
    return {"job": j, "applied": applied, "form": {**forms.find(j), "window": browser.available()}, "headline": kit.headline(p, matched, a), "proof": proof.for_job(p, matched), "tips": kit.resume_tips(p, j, j["reasons"]), "basics": basics,
            "note": kit.linkedin_note(p, j, matched, person, applied), "message": kit.linkedin_message(p, j, matched, person, applied),
            "note_limit": kit.NOTE_LIMIT, "notes_used": notes, "notes_per_month": kit.NOTES_PER_MONTH, "sent": sent}


@app.post("/api/jobs/{job_id}/fit")
async def job_fit(job_id: int):
    p = need_profile()
    with db.connect() as con:
        j = dict(find_job(con, job_id))
    line = await drafts.fit_line(p, j) if j["description"].strip() else ""
    return {"text": line}


def note_links():
    """Saves the GitHub link from your resume once, for forms and emails that ask for it. You can change or clear it in Setup."""
    path, a = config.DATA / "resume.bin", db.get("answers", {})
    if path.exists() and "github" not in a:
        try:
            db.put("answers", {**a, "github": "", **resume.work_links(db.get("resume_name") or "resume.pdf", path.read_bytes())})
        except Exception:
            logging.info("No links read from the resume")
    if path.exists() and db.get("profile") and db.get("resume_skills") is None:      # saved before the app kept this list
        try:
            proof.note_resume(resume.read_file(db.get("resume_name") or "resume.pdf", path.read_bytes()), db.get("profile"))
        except Exception:
            logging.info("The resume's own skills could not be read")


# ---------- application forms: filled in, never submitted ----------
class FormAt(BaseModel):
    url: str = Field("", max_length=2000)          # a link you pasted, instead of the job's own


@app.post("/api/jobs/{job_id}/form")
async def fill_form(job_id: int, f: FormAt):
    p, a, path = need_profile(), db.get("answers", {}), config.DATA / "resume.bin"
    with db.connect() as con:
        j = dict(find_job(con, job_id))
    at = forms.find({**j, "source": "", "url": f.url.strip(), "description": ""} if f.url.strip() else j)
    country = db.prefs().get("country") or ""
    if at["kind"] == "none":
        raise HTTPException(400, "This post has no form link. Open the post, copy the form's address and paste it here.")
    if at["kind"] == "blocked":
        raise HTTPException(400, "This site doesn't allow tools to fill in its forms. Use the answers below to copy and paste.")
    try:
        if at["kind"] == "google":
            return forms.google_fill(*await forms.google_form(at["url"]), p, a, country)
        if not path.exists():
            raise HTTPException(400, "Upload your resume first.")
        if run.run.on:
            raise HTTPException(409, "The app is going through your best matches in that window. Stop that first.")
        return await browser.window.open(at["url"], **filling(j))
    except (forms.CantRead, browser.Trouble) as e:
        raise HTTPException(409, str(e))
    except httpx.HTTPError:
        raise HTTPException(502, "Couldn't reach the form. Check your connection and try again.")


@app.post("/api/form/again")
async def fill_again():
    """Fills whatever page the form window shows now."""
    try:
        return await browser.window.again(**filling())
    except browser.Trouble as e:
        raise HTTPException(409, str(e))


fits: dict[int, asyncio.Task] = {}                # one line per job from the writing model, kept while the app is open


def fit_for(job) -> asyncio.Task:
    if job["id"] not in fits or fits[job["id"]].done() and (fits[job["id"]].cancelled() or fits[job["id"]].exception()):
        fits[job["id"]] = asyncio.create_task(drafts.fit_line(db.get("profile"), job))
    return fits[job["id"]]


def filling(job: dict | None = None) -> dict:
    """What the form window needs. With a job, it also drafts "Why us?" and "Something you built?"."""
    p, path = need_profile(), config.DATA / "resume.bin"
    out = {"profile": p, "answers": db.get("answers", {}), "country": db.prefs().get("country") or "",
           "resume": browser.resume_copy(db.get("resume_name"), path.read_bytes()) if path.exists() else None}
    if job:
        async def fit():
            return await asyncio.shield(fit_for(job)) if job["description"].strip() else ""
        out |= {"job": job, "fit": fit, "project": proof.line(json.loads(job["reasons"]).get("matched", []), p)}
    return out


def learn(found: list[dict], company: str) -> int:
    """Keeps what you typed into a form you sent, for the same question next time. Never the serious or one-company questions."""
    a, new = db.get("answers", {}), 0
    custom = a.get("custom") or []
    for x in found:
        q, v = " ".join(x["label"].split())[:300].strip(" *✱"), x["value"].strip()
        old = next((c for c in custom if c["q"].lower() == q.lower()), None)
        if not forms.learnable(q, v, company) or old and not old.get("learned") or not old and len(custom) >= 100:
            continue
        new += not old
        custom = [c for c in custom if c is not old] + [{"q": q, "a": v, "learned": True}]
    if new or custom != (a.get("custom") or []):
        db.put("answers", {**a, "custom": custom})
    return new


# ---------- one form after another ----------
class RunIds(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20)


class RunNext(BaseModel):
    how: Literal["sent", "skip"]


@app.get("/api/run")
async def run_state(plan: bool = False):
    s = run.run.state()
    return {**s, "window": browser.available(), "plan": await asyncio.to_thread(run.choose) if plan and not s["on"] and db.get("profile") else []}


@app.post("/api/run")
async def run_start(r: RunIds):
    need_profile()
    if run.run.on:
        raise HTTPException(409, "It's already running.")
    if not (config.DATA / "resume.bin").exists():
        raise HTTPException(400, "Upload your resume first.")
    if not browser.available():
        raise HTTPException(400, "This needs Google Chrome on a Mac.")
    items = [x for x in await asyncio.to_thread(run.choose, 40) if x["id"] in r.ids]
    if not items:
        raise HTTPException(400, "Those jobs are no longer waiting. Reload the page.")

    def job(i):
        with db.connect() as con:
            return dict(find_job(con, i))

    async def fill(i, following):
        j = job(i)
        done = await browser.window.open(forms.find(j)["url"], **filling(j))
        if following and (n := job(following))["description"].strip():
            fit_for(n)                             # written while you check this one
        return done

    async def again(i):
        return await browser.window.again(**filling(job(i)))
    run.run.start(items, fill, again, lambda i: set_status(i, Status(status="applied")), learn, lambda i: set_status(i, Status(status="skipped")))
    return run.run.state()


@app.post("/api/run/next")
async def run_next(n: RunNext):
    if not run.run.on:
        raise HTTPException(409, "Nothing is running.")
    run.run.cmd = n.how
    return {"ok": True}


@app.delete("/api/run")
async def run_stop():
    await run.run.stop()
    return run.run.state()


class Questions(BaseModel):
    text: str = Field(min_length=3, max_length=6000)


@app.post("/api/answers/match")
def match_answers(q: Questions):
    p, a = need_profile(), db.get("answers", {})
    return [kit.answer(x, p, a) for x in kit.split_questions(q.text)]


class Custom(BaseModel):
    q: str = Field(min_length=3, max_length=300)
    a: str = Field(min_length=1, max_length=2000)
    learned: bool = False                          # picked up from a form you sent


class Answers(BaseModel):
    notice_period: str = Field("", max_length=60)
    current_ctc: str = Field("", max_length=60)
    expected_ctc: str = Field("", max_length=60)
    city: str = Field("", max_length=60)
    github: str = Field("", max_length=200)
    portfolio: str = Field("", max_length=200)
    relocate: str = Field("", max_length=200)
    reason: str = Field("", max_length=600)
    work_auth: str = Field("", max_length=200)
    skill_years: dict[str, float] = Field(default_factory=dict, max_length=60)
    custom: list[Custom] = Field(default_factory=list, max_length=100)


@app.put("/api/answers")
def save_answers(a: Answers):
    d = a.model_dump()
    d["skill_years"] = {skills.canonical(k)[:40]: v for k, v in d["skill_years"].items() if k.strip() and 0 <= v <= 60}
    db.put("answers", d)
    return d


@app.post("/api/answers/custom")
def save_custom(c: Custom):
    a = db.get("answers", {})
    a["custom"] = ([x for x in a.get("custom", []) if x["q"].lower() != c.q.lower()] + [c.model_dump()])[-100:]
    db.put("answers", a)
    return {"ok": True}


class Outreach(BaseModel):
    person: str = Field(min_length=1, max_length=60)
    profile_url: str = Field(max_length=300)
    kind: str = Field(pattern="^(note|message)$")


@app.post("/api/jobs/{job_id}/outreach")
def record_outreach(job_id: int, o: Outreach):
    """You sent it yourself on LinkedIn; this only writes it down."""
    url = tracker.person_key(o.profile_url)
    if not url:
        raise HTTPException(400, "Paste the recruiter's profile link. It looks like linkedin.com/in/name.")
    with db.connect() as con:
        find_job(con, job_id)
        try:
            con.execute("INSERT INTO outreach(job_id,person,profile_url,kind,sent_at) VALUES(?,?,?,?,?)", (job_id, " ".join(o.person.split()), url, o.kind, db.now()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, f"You've already written to {o.person} on LinkedIn.")
        tracker.record(con, job_id, f"LinkedIn {'note' if o.kind == 'note' else 'message'} sent to {o.person}", "LinkedIn")
    return {"ok": True}


@app.get("/api/outreach")
def known_person(profile_url: str):
    with db.connect() as con:
        r = con.execute("SELECT o.person,o.sent_at,j.company,j.title FROM outreach o JOIN jobs j ON j.id=o.job_id WHERE o.profile_url=?",
                        (tracker.person_key(profile_url),)).fetchone()
    return dict(r) if r else {}


# ---------- tracker ----------
@app.get("/api/tracker")
def tracked():
    with db.connect() as con:
        rows = [dict(r) for r in con.execute(
            "SELECT a.*, j.title, j.company, j.url, j.source, j.location FROM applications a JOIN jobs j ON j.id=a.job_id "
            "ORDER BY a.follow_up_on IS NULL, a.follow_up_on, a.applied_at DESC")]
        for r in rows:
            r["site"] = kit.site(r["url"], r["source"])
            r["due"] = bool(r["follow_up_on"] and r["follow_up_on"] <= date.today().isoformat() and r["stage"] != "rejected")
            r["events"] = [dict(e) for e in con.execute("SELECT at,text FROM events WHERE job_id=? ORDER BY id DESC LIMIT 20", (r["job_id"],))]
    return rows


class Update(BaseModel):
    stage: str | None = None
    notes: str | None = Field(None, max_length=4000)
    follow_up_on: date | None = None


@app.patch("/api/tracker/{job_id}")
def update_tracked(job_id: int, u: Update):
    if u.stage is not None and u.stage not in tracker.STAGES:
        raise HTTPException(422, "Unknown stage.")
    with db.connect() as con:
        if not con.execute("SELECT 1 FROM applications WHERE job_id=?", (job_id,)).fetchone():
            raise HTTPException(404, "This job isn't in the tracker.")
        if u.stage:
            tracker.move(con, job_id, u.stage)
        if u.notes is not None:
            con.execute("UPDATE applications SET notes=? WHERE job_id=?", (u.notes, job_id))
        if "follow_up_on" in u.model_fields_set:
            con.execute("UPDATE applications SET follow_up_on=? WHERE job_id=?", (u.follow_up_on.isoformat() if u.follow_up_on else None, job_id))
    return {"ok": True}


# ---------- phone ----------
@app.get("/api/digest")
def digest(since: str = ""):
    """Everything the phone needs for its badges and notifications, in one small answer."""
    with db.connect() as con:
        rows = lambda q, *a: [dict(r) for r in con.execute(q, a)]
        strong = rows("SELECT id,title,company,score FROM jobs WHERE status='new' AND score>=? AND found_at>? ORDER BY score DESC", config.STRONG, since)
        waiting = rows("SELECT d.id,d.kind,j.title,j.company FROM drafts d JOIN jobs j ON j.id=d.job_id WHERE d.status='draft' AND d.approved_at IS NULL ORDER BY d.id DESC")
        due = rows("SELECT a.job_id id,j.title,j.company,a.stage FROM applications a JOIN jobs j ON j.id=a.job_id "
                   "WHERE a.follow_up_on<=? AND a.stage!='rejected' ORDER BY a.follow_up_on", date.today().isoformat())
        used = sent_today(con)
    return {"now": db.now(), "strong": len(strong), "best": strong[:3], "drafts": waiting, "due": due, "sent_today": used,
            "daily_limit": db.prefs()["daily_limit"], "gmail": gmail.connected(), "resume_name": db.get("resume_name"), "auto": schedule.settings()["auto"],
            "last_refresh": db.get("last_refresh")}


@app.get("/api/phone")
async def phone_status():
    await phone.link.settle()
    return phone.link.status()


@app.post("/api/phone/pair")
async def phone_pair():
    try:
        return await phone.link.offer()
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@app.delete("/api/phone/{phone_id}")
async def phone_forget(phone_id: str):
    await phone.link.forget(phone_id)
    return {"ok": True}


# ---------- gmail sign-in ----------
@app.post("/api/gmail/client")
async def gmail_client(file: UploadFile = File(...)):
    try:
        gmail.save_client(await file.read(20_000))
    except (ValueError, gmail.NotConnected) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/gmail/connect")
def gmail_connect():
    try:
        return {"url": gmail.auth_url()}
    except gmail.NotConnected as e:
        raise HTTPException(400, str(e))


@app.post("/api/gmail/disconnect")
async def gmail_disconnect():
    return {"ok": True, "revoked": await gmail.disconnect()}


@app.get("/oauth/callback")
async def callback(state: str = "", code: str = "", error: str = ""):
    try:
        if error or not code:
            raise gmail.NotConnected("Google sign-in was cancelled.")
        await gmail.finish(state, code)
        schedule.resume()
        msg = "Gmail is connected. You can close this tab and go back to the app."
    except gmail.NotConnected as e:
        msg = str(e)
    except gmail.httpx.HTTPError:
        msg = "Could not reach Google. Please try Connect Gmail again."
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><title>Job agent</title><body style='font:18px system-ui;margin:15vh auto;max-width:32rem'>"
                        f"<p>{msg}</p><p><a href='/'>Back to the app</a></p>")


ROOT = config.ROOT / "static"
app.mount("/static", StaticFiles(directory=ROOT), name="static")


@app.get("/")
def index():
    return FileResponse(ROOT / "index.html")
