"""Your skills and what backs them up: your resume, your own LinkedIn export, and your public GitHub projects.

LinkedIn doesn't let software read profiles, so you bring those skills in yourself, once (its data export, its PDF, or a
copy of your skills page). GitHub does allow it, so public projects are read from its official API."""
import csv
import io
import json
import re
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
import httpx
from . import db, drafts, match, resume, skills

# True of everyone, or too broad to match a job on. They would lift the score of jobs that don't fit.
VAGUE = re.compile(r"communication|team ?(?:work|building|management|player)|leadership|problem[- ]solving|critical thinking|time management|adaptability|creativity|collaborat\w+|interpersonal|"
                   r"presentation|public speaking|negotiation|decision[- ]making|analytical|organi[sz]ation(?:al)? skills|attention to detail|mentoring|coaching|customer service|"
                   r"(?:microsoft|ms) (?:office|word)|powerpoint|typing|english|hindi|languages?|programming|coding|software|engineering|(?:web|software|application|mobile|back[- ]?end|front[- ]?end|full[- ]?stack)"
                   r"(?: web)? (?:development|engineering|design|applications?)|computer science|databases?|data|research|management|training|development|technology|internet|algorithms|object[- ]oriented.*|\W*", re.I)
STOP = re.compile(r"^\s*(?:people (?:also viewed|you may know)|more profiles for you|you might like|explore (?:premium|collaborative).*|promoted|who your viewers.*)\s*$", re.I | re.M)
LANGUAGES = {"Python", "Java", "JavaScript", "TypeScript", "C++", "C#", "C", "R", "Golang", "Rust", "Swift", "Kotlin", "Scala", "Ruby", "PHP", "Perl", "Dart", "Solidity", "HTML", "CSS"}
PROCESS = {"Recruitment", "Payroll"}            # posts say these about their own hiring
# Someone who lists the first has almost surely used the second. Only ever suggested, never added by the app.
IMPLIES = {"RAG": ["LLMs", "Generative AI"], "LangChain": ["LLMs", "Generative AI"], "MERN": ["React", "Node.js", "MongoDB"], "Next.js": ["React"], "Django": ["Python"], "FastAPI": ["Python"],
           "Spring Boot": ["Java"], ".NET": ["C#"], "Angular": ["TypeScript"], "Kubernetes": ["Docker"], "SQL Server": ["SQL"], "PostgreSQL": ["SQL"], "MySQL": ["SQL"]}
FROM_CSHARP = {".NET", "Blazor", "Entity Framework"}


# ---------- LinkedIn ----------
def tidy(name: str) -> str:
    """LinkedIn's "Python (Programming Language)" and "Amazon Web Services (AWS)" in the app's own words. Empty when too vague to use."""
    name = " ".join(name.split())[:60]
    m = re.fullmatch(r"(.+?)\s*\(([^)]+)\)", name)
    for s in [name, *(m.groups() if m else ())]:
        if skills.known(s):
            return skills.canonical(s)
    s = m[1] if m else name
    return "" if len(s) < 2 or VAGUE.fullmatch(s) else s


def from_text(text: str) -> list[str]:
    """A copied skills page or a profile saved as PDF. Unknown names count only where LinkedIn shows one above its endorsements."""
    if m := STOP.search(text):                     # other people's profiles start here
        text = text[:m.start()]
    lines = [ln.strip(" •·") for ln in text.splitlines() if ln.strip()]
    found = [tidy(ln) for i, ln in enumerate(lines) if len(ln) <= 60 and (skills.known(ln) or skills.known(re.sub(r"\s*\([^)]*\)$", "", ln))
             or i + 1 < len(lines) and not re.search(r"\bat\b|experience|\d", ln) and re.match(r"(?:\d+ endorsement|endorsed by|passed linkedin)", lines[i + 1], re.I))]
    return list(dict.fromkeys(s for s in found + skills.find(text) if s))


def read_linkedin(name: str, data: bytes) -> list[str]:
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "zip":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            info = next((i for i in z.infolist() if i.filename.rsplit("/", 1)[-1].lower() == "skills.csv"), None)
            if not info or info.file_size > 2_000_000:
                raise ValueError("There's no Skills.csv in this file. On LinkedIn, ask for the copy that includes your profile or skills.")
            data, ext = z.read(info), "csv"
        except (zipfile.BadZipFile, RuntimeError):
            raise ValueError("This file couldn't be opened. Download it from LinkedIn again.")
    if ext == "csv":
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", "replace"))))
        col = next((i for i, h in enumerate(rows[0]) if h.strip().lower() in ("name", "skill", "skill name")), None) if rows else None
        if col is None:
            raise ValueError("This isn't LinkedIn's Skills.csv.")
        found = [tidy(r[col]) for r in rows[1:200] if len(r) > col]
    else:
        found = from_text(resume.read_file(name, data))
    return list(dict.fromkeys(s for s in found if s))


def note_resume(text: str, profile: dict):
    """Remembers which skills your resume itself names, so the list can say where each one comes from."""
    found, low, solid = {s.lower() for s in skills.find(text)}, text.lower(), "".join(text.lower().split())      # names can break across lines
    db.put("resume_skills", [s for s in profile["skills"] if s.lower() in found or skills.mentions(low, s) or len(s) > 5 and "".join(s.lower().split()) in solid])


def absorb(profile: dict, linkedin: dict | None) -> dict:
    """Adds your LinkedIn skills to the profile everything else uses. Remembers which ones, so they can be taken out again."""
    if linkedin:
        have = {s.lower() for s in profile["skills"]}
        linkedin["added"] = [s for s in linkedin["skills"] if s.lower() not in have][:max(0, 100 - len(have))]
        profile["skills"] = profile["skills"] + linkedin["added"]
        db.put("linkedin", linkedin)
    return profile


# ---------- GitHub ----------
def handle(url: str) -> str:
    m = re.match(r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))(?:/|$)", (url or "").strip(), re.I)
    return m[1] if m else ""


def about(readme: str, description: str = "") -> str:
    """The project's own one-line description."""
    for ln in [description or "", *readme.splitlines()]:
        s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", ln).strip()
        if re.match(r"[#|<>`=\-!\[]|\s*$", s):
            continue
        s = re.sub(r"[*_`]+", "", s).strip()
        if len(s) >= 25:
            return s if len(s) <= 180 else s[:180].rsplit(" ", 1)[0] + "…"
    return ""


def uses(readme: str, manifest: str, languages: list[str]) -> list[str]:
    """What a project really uses. A README also names things it rejected, so one passing mention isn't enough."""
    langs = [skills.canonical(x) for x in languages]
    solid = set(langs) | set(skills.find(manifest.replace("-", " ").replace("_", " "))) | set(skills.find(manifest))
    out = [s for s in skills.find(readme) if s in solid or len(re.findall(re.escape(s), readme, re.I)) >= 3]
    return list(dict.fromkeys(s for s in langs + out + sorted(solid) if skills.known(s) and (s not in LANGUAGES or s in langs) and (s not in FROM_CSHARP or "C#" in langs)))


async def read_github(url: str, client: httpx.AsyncClient | None = None) -> dict:
    user = handle(url)
    if not user:
        raise ValueError("Save your GitHub link in Setup first. It looks like github.com/yourname.")
    c = client or httpx.AsyncClient(timeout=20, headers={"User-Agent": "job-agent", "Accept": "application/vnd.github+json"})
    raw = {"Accept": "application/vnd.github.raw+json"}

    async def text(path):
        r = await c.get("https://api.github.com" + path, headers=raw)
        return r.text[:60_000] if r.status_code == 200 else ""
    try:
        r = await c.get(f"https://api.github.com/users/{user}/repos", params={"per_page": 100, "sort": "pushed"})
        if r.status_code == 404:
            raise ValueError("There's no GitHub profile at that link.")
        if r.status_code in (403, 429):
            raise ValueError("GitHub is busy with other requests from this connection. Try again in an hour.")
        r.raise_for_status()
        projects = []
        for x in [x for x in r.json() if not x["fork"] and not x.get("archived") and x["size"] > 0 and x["name"].lower() != user.lower()][:8]:
            at = f"/repos/{user}/{x['name']}"
            readme = await text(at + "/readme")
            if not readme:                         # nothing there that would convince anyone
                continue
            lr = await c.get("https://api.github.com" + at + "/languages")
            sizes = lr.json() if lr.status_code == 200 else {}
            langs = [k for k, v in sizes.items() if v >= .05 * sum(sizes.values())]
            names = {"Python": ["pyproject.toml", "requirements.txt"], "JavaScript": ["package.json"], "TypeScript": ["package.json"]}.get((langs or [""])[0], [])
            manifest = ""
            for n in names:
                manifest = manifest or await text(f"{at}/contents/{n}")
            projects.append({"name": x["name"], "url": f"https://github.com/{user}/{x['name']}", "about": about(readme, x.get("description")), "skills": uses(readme, manifest, langs)[:30], "pushed": x["pushed_at"]})
    except httpx.HTTPError:
        raise ValueError("Couldn't reach GitHub. Check your connection and try again.")
    finally:
        if not client:
            await c.aclose()
    out = {"user": user, "projects": projects, "at": db.now()}
    db.put("github", out)
    return out


async def keep_fresh():
    """Reads your projects again once a week, and when the saved link changes."""
    url, had = (db.get("answers") or {}).get("github"), db.get("github") or {}
    if not handle(url):
        return
    if had.get("user", "").lower() == handle(url).lower() and datetime.fromisoformat(had["at"]) > datetime.now(timezone.utc) - timedelta(days=7):
        return
    try:
        await read_github(url)
    except ValueError:
        pass


def project_for(matched: list[str], profile: dict) -> tuple[dict, list[str]] | None:
    """Your project that shows the most of what this job wants. Two skills in common at least, and only skills you claim yourself."""
    mine, best = {s.lower() for s in profile.get("skills", [])}, None
    for p in (db.get("github") or {}).get("projects", []):
        has = {s.lower() for s in p["skills"]}
        hit = [s for s in matched if s.lower() in has and s.lower() in mine]
        if len(hit) >= 2 and (not best or len(hit) > len(best[1])):
            best = (p, hit)
    return best


def line(matched: list[str], profile: dict) -> str:
    p = project_for(matched, profile)
    return f"My project {p[0]['name']} uses {drafts.join(p[1][:3])}: {p[0]['url']}" if p else ""


# ---------- what to show ----------
def skill_map(profile: dict) -> list[dict]:
    li, gh = db.get("linkedin") or {}, db.get("github") or {}
    on_li, on_cv = {s.lower() for s in li.get("skills", [])}, {s.lower() for s in db.get("resume_skills") or []}
    out = []
    for s in profile.get("skills", []):
        low, p = s.lower(), next((p for p in gh.get("projects", []) if s.lower() in {x.lower() for x in p["skills"]}), None)
        line = next((a for a in profile.get("achievements", []) if skills.mentions(a.lower(), s) or s in skills.find(a)), "")
        out.append({"skill": s, "from": [n for n, yes in (("Resume", low in on_cv), ("LinkedIn", low in on_li), ("GitHub", bool(p))) if yes] or ["Added by you"],
                    "project": {"name": p["name"], "url": p["url"]} if p else None, "work": line})
    return out


def for_job(profile: dict, matched: list[str]) -> list[dict]:
    """What this job asks for that you have, the best-proven first."""
    have = {x["skill"].lower(): x for x in skill_map(profile)}
    return sorted((have[s.lower()] for s in matched if s.lower() in have), key=lambda x: -(2 * bool(x["project"]) + bool(x["work"])))


def openings(profile: dict, prefs: dict) -> list[dict]:
    """Jobs you could take that fall short only on skills."""
    with db.connect() as con:
        rows = con.execute("SELECT id,source,title,company,location,remote,description,skills,score,reasons FROM jobs WHERE status='new' AND score BETWEEN 20 AND 49").fetchall()
    out = []
    for r in rows:
        why = json.loads(r["reasons"])
        if why.get("missing") and not re.match(r"Not in|Remote, but", why.get("location", "")):
            out.append({**dict(r), "skills": json.loads(r["skills"]), "missing": why["missing"]})
    return out


def doors(profile: dict, prefs: dict, rows: list[dict], only: list[str] | None = None) -> list[dict]:
    """For each skill you don't list: how many real jobs would become strong matches (50 or more) if you did."""
    counts = Counter(s for r in rows for s in r["missing"])
    want = {s.lower() for s in only} if only is not None else None
    out = []
    for s, _ in counts.most_common(60 if only else 20):
        if want is not None and s.lower() not in want or s in PROCESS:
            continue
        more = {**profile, "skills": profile["skills"] + [s]}
        hit = [r for r in rows if s in r["missing"] and match.score(r, more, prefs)[0] >= 50]
        if hit:
            out.append({"skill": s, "jobs": len(hit), "companies": list(dict.fromkeys(r["company"] for r in hit))[:3]})
    return sorted(out, key=lambda x: -x["jobs"])


def overview(profile: dict, prefs: dict) -> dict:
    li, gh, have = db.get("linkedin"), db.get("github"), {s.lower() for s in profile.get("skills", [])}
    rows, seen = openings(profile, prefs), {}
    for p in (gh or {}).get("projects", []):
        for s in p["skills"]:
            if s.lower() not in have:
                seen.setdefault(s, f"used in {p['name']}")
    for s in profile.get("skills", []):
        for more in IMPLIES.get(s, []):
            if more.lower() not in have:
                seen.setdefault(more, f"you list {s}")
    gain = {d["skill"]: d["jobs"] for d in doors(profile, prefs, rows, list(seen))} if seen else {}
    return {"skills": skill_map(profile), "linkedin": li, "github": gh, "doors": [d for d in doors(profile, prefs, rows) if d["skill"] not in seen][:5],
            "suggest": sorted(({"skill": s, "why": n, "jobs": gain.get(s, 0)} for s, n in seen.items()), key=lambda x: -x["jobs"])}
