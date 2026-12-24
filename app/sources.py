"""Job sources that offer a public API. Naukri, LinkedIn and Work at a Startup are deliberately
absent: their rules forbid scraping, so those jobs are added by hand in the app."""
import asyncio
import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone
import httpx
from . import config, contacts, db, match, skills

log = logging.getLogger("sources")
AGENT = {"User-Agent": f"job-agent/{config.VERSION} (" + (f"+{config.SITE}" if config.SITE else "personal job search") + ")"}
HN = "https://hn.algolia.com/api/v1"


def _repair(m):
    try:
        return m[0].encode("latin-1").decode("utf-8")
    except UnicodeError:
        return m[0]


def plain(s: str | None) -> str:
    s = html.unescape(s or "")
    s = re.sub(r"[\u00c2-\u00f4][\u0080-\u00bf]{1,3}", _repair, s)      # some feeds are encoded twice
    if "&lt;" in s or re.search(r"&\w+;", s):
        s = html.unescape(s)
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<li[^>]*>", "\n• ", s)
    s = re.sub(r"(?i)<(?:/?p|br|/?div|/?h\d|/?ul|/?ol|/li)\b[^>]*>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"[ \t\u00a0]+", " ", s)
    return re.sub(r"\s*\n\s*(?:\n\s*)*", "\n", s).strip()[:20000]


def day(v) -> str | None:
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc).date().isoformat()
        return str(v)[:10] if v else None
    except (ValueError, OSError):
        return None


def job(source, ext, title, company, location, remote, url, description, posted):
    if not str(url).startswith(("https://", "http://")):
        return None
    return dict(source=source, external_id=str(ext), title=(title or "").strip()[:200], company=re.sub(r"\s+(?:job board|careers)$", "", (company or "").strip(), flags=re.I)[:120],
                location=(location or "").strip()[:200], remote=int(bool(remote)), url=url, description=description, posted_at=day(posted))


async def _json(c, url, **params):
    r = await c.get(url, params=params or None)
    r.raise_for_status()
    return r.json()


ROLE = re.compile(r"engineer|developer|designer|manager|scientist|analyst|lead|architect|founding|devops|sre|marketing|sales|product|"
                  r"researcher|head of|full.?stack|front.?end|back.?end|multiple|roles|positions", re.I)


def from_hn(item) -> dict | None:
    text = plain(item.get("text"))
    head = text.split("\n")[0][:300]
    parts = [p.strip() for p in head.split("|") if p.strip()]
    if len(parts) < 2:
        return None                                # not in the "Company | Role | Place" form
    role = next((p for p in parts[1:] if ROLE.search(p)), "")
    if not role:
        role = next((ln for ln in text.split("\n")[1:12] if ROLE.search(ln) and len(ln) < 80), "Open roles (see post)")
    place = " | ".join(p for p in parts[1:] if p != role and not p.startswith("http"))
    return job("Hacker News", item["id"], role.strip("• "), re.sub(r"\s*\([^)]*\)\s*$", "", re.sub(r"\s*\(?https?://\S+\)?", "", parts[0])) or parts[0], place,
               re.search(r"\bremote\b", head, re.I), f"https://news.ycombinator.com/item?id={item['id']}", text, item.get("created_at"))


async def hacker_news(c):
    found = await _json(c, f"{HN}/search_by_date", tags="story,author_whoishiring", hitsPerPage=6)
    thread = next(h for h in found["hits"] if "who is hiring" in h["title"].lower())
    data = await _json(c, f"{HN}/items/{thread['objectID']}")
    return [from_hn(x) for x in data["children"] if x.get("text")]


async def remotive(c):
    return [job("Remotive", j["id"], j["title"], j["company_name"], j.get("candidate_required_location"), True, j["url"],
                plain(j["description"]), j.get("publication_date")) for j in (await _json(c, "https://remotive.com/api/remote-jobs"))["jobs"]]


async def remote_ok(c):
    return [job("Remote OK", j["id"], html.unescape(j["position"]), html.unescape(j["company"]), j.get("location"), True, j["url"],
                plain(j["description"]), j.get("date")) for j in await _json(c, "https://remoteok.com/api") if "position" in j]


async def greenhouse(c, name):
    data = await _json(c, f"https://boards-api.greenhouse.io/v1/boards/{name}/jobs", content="true")
    return [job("Greenhouse", f"{name}:{j['id']}", j["title"], j.get("company_name") or name, (j.get("location") or {}).get("name"),
                "remote" in ((j.get("location") or {}).get("name") or "").lower(), j["absolute_url"], plain(j.get("content")),
                j.get("first_published") or j.get("updated_at")) for j in data["jobs"]]


async def lever(c, name):
    out = []
    for j in await _json(c, f"https://api.lever.co/v0/postings/{name}", mode="json"):
        lists = "\n".join(f"{x['text']}\n{plain(x['content'])}" for x in j.get("lists", []))
        cat = j.get("categories") or {}
        out.append(job("Lever", j["id"], j["text"], name.title(), ", ".join(cat.get("allLocations") or [cat.get("location") or ""]),
                       j.get("workplaceType") == "remote", j["hostedUrl"],
                       "\n".join([j.get("descriptionPlain") or "", lists, j.get("additionalPlain") or ""])[:20000], j.get("createdAt")))
    return out


async def ashby(c, name):
    data = await _json(c, f"https://api.ashbyhq.com/posting-api/job-board/{name}")
    return [job("Ashby", j["id"], j["title"], name.title(), ", ".join([j.get("location") or ""] + [s["location"] for s in j.get("secondaryLocations") or []]),
                j.get("isRemote"), j["jobUrl"], (j.get("descriptionPlain") or "")[:20000], j.get("publishedAt"))
            for j in data["jobs"] if j.get("isListed", True)]


BOARDS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


def save(items: list[dict]) -> int:
    """Insert new jobs and refresh known ones; your own status on a job is never overwritten."""
    profile, prefs, added = db.get("profile") or {}, db.prefs(), 0
    rows = []
    for j in items:
        if not j or not j["title"]:
            continue
        j["skills"] = skills.find(f"{j['title']}\n{j['description']}")
        found, hidden = contacts.extract(j["description"])
        score, why = match.score(j, profile, prefs)
        rows.append((j, found, hidden, score, why))
    with db.connect() as con:
        for j, found, hidden, score, why in rows:
            cur = con.execute("SELECT id FROM jobs WHERE source=? AND external_id=?", (j["source"], j["external_id"])).fetchone()
            vals = (j["title"], j["company"], j["location"], j["remote"], j["url"], j["description"], j["posted_at"],
                    json.dumps(j["skills"]), int(hidden), score, json.dumps(why))
            if cur:
                job_id = cur[0]
                con.execute("UPDATE jobs SET title=?,company=?,location=?,remote=?,url=?,description=?,posted_at=?,skills=?,"
                            "hidden_contact=?,score=?,reasons=? WHERE id=?", (*vals, job_id))
            else:
                job_id = con.execute("INSERT INTO jobs(title,company,location,remote,url,description,posted_at,skills,hidden_contact,"
                                     "score,reasons,source,external_id,found_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                     (*vals, j["source"], j["external_id"], db.now())).lastrowid
                added += 1
            for f in found:
                con.execute("INSERT OR IGNORE INTO contacts(job_id,kind,value,context,found_at) VALUES(?,?,?,?,?)",
                            (job_id, f["kind"], f["value"], f["context"], db.now()))
    return added


_lock = asyncio.Lock()
REMOTIVE_GAP = timedelta(hours=6)                  # they ask for at most four requests a day


def busy() -> bool:
    return _lock.locked()


def _remotive_due() -> bool:
    last = db.get("remotive_at")
    return not last or datetime.now(timezone.utc) - datetime.fromisoformat(last) > REMOTIVE_GAP


async def refresh() -> dict:
    if _lock.locked():
        return {"busy": True}
    async with _lock:
        gate = asyncio.Semaphore(6)
        async with httpx.AsyncClient(timeout=40, headers=AGENT, follow_redirects=True) as c:
            tasks = {"Hacker News": hacker_news(c), "Remote OK": remote_ok(c)}
            if _remotive_due():
                tasks["Remotive"] = remotive(c)
                db.put("remotive_at", db.now())
            for kind, names in db.prefs()["boards"].items():
                for n in names:
                    tasks[f"{kind}: {n}"] = BOARDS[kind](c, n)

            async def run(coro):
                async with gate:
                    return await coro
            results = await asyncio.gather(*(run(t) for t in tasks.values()), return_exceptions=True)
        good, failed = [], []
        for name, res in zip(tasks, results):
            if isinstance(res, BaseException):
                log.warning("%s failed: %r", name, res)
                failed.append(name)
            else:
                good += res
        added = await asyncio.to_thread(save, good)
        report = {"at": db.now(), "checked": len([g for g in good if g]), "added": added, "failed": failed}
        db.put("last_refresh", report)
        return report
