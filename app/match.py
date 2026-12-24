"""Explainable scoring: 60 skills + 25 role + 15 place, minus an experience gap. No model needed."""
import json
import re
from . import db, skills

INDIA = {"bengaluru": ["bangalore"], "bangalore": ["bengaluru"], "gurugram": ["gurgaon"], "gurgaon": ["gurugram"],
         "delhi": ["new delhi", "ncr"], "mumbai": [], "pune": [], "hyderabad": [], "chennai": [], "noida": [], "kolkata": [],
         "ahmedabad": [], "jaipur": [], "kochi": [], "indore": [], "chandigarh": [], "coimbatore": []}
ELSEWHERE = re.compile(r"\b(?:US|USA|U\.S\.?|UK|EU|EEA|EMEA|LATAM|CA|NY|NYC|SF|PST|EST|CET)\b|(?i:\b(?:united states|united kingdom|america|americas|"
                       r"europe|european|canada|germany|france|spain|poland|netherlands|ireland|portugal|brazil|mexico|argentina|australia|"
                       r"singapore|japan|israel|switzerland|sweden|new york|san francisco|bay area|london|berlin|toronto|seattle|boston|austin)\b)")
WORLD = re.compile(r"worldwide|anywhere|global(?:ly)?\b|all countries|any country", re.I)
SAME = [(r"full[\s-]?stack", "fullstack"), (r"front[\s-]?end", "frontend"), (r"back[\s-]?end", "backend"),
        (r"\b(?:sde|swe)\b", "software engineer"), (r"\bdevelopers?\b|\bengineers\b", "engineer"), (r"\bml\b", "machine learning")]
FILLER = {"of", "and", "the", "a", "senior", "junior", "sr", "jr", "i", "ii", "iii", "lead", "staff"}
NEEDS = re.compile(r"(\d{1,2})\s*(?:\+|-|–|to)?\s*(?:\d{1,2})?\s*\+?\s*(?:years|yrs)\b[^.\n]{0,60}(?:experience|exp\b)|"
                   r"experience[^.\n]{0,25}?(\d{1,2})\s*\+?\s*(?:years|yrs)", re.I)


def words(s):
    s = s.lower()
    for a, b in SAME:
        s = re.sub(a, b, s)
    return set(re.findall(r"[a-z0-9+#.]+", s)) - FILLER


def place(job, prefs) -> tuple[float, str]:
    loc, country = job["location"], (prefs.get("country") or "").lower()
    low = loc.lower()
    names = set()
    for p in prefs.get("locations") or []:
        p = p.lower().strip()
        names |= {p, *INDIA.get(p, [])}
        if p == "india":
            names |= set(INDIA)
    if any(n and re.search(rf"\b{re.escape(n)}\b", low) for n in names):
        return 1.0, "Location matches"
    if job["remote"] and prefs.get("remote_ok"):
        if WORLD.search(loc) or (country and country in low):
            return 1.0, "Remote, open to your country"
        if ELSEWHERE.search(loc):
            return 0.0, "Remote, but limited to other regions"
        return 0.6, "Remote; check that your country is allowed"
    return 0.0, "Not in your locations"


def score(job, profile, prefs) -> tuple[int, dict]:
    mine = profile.get("skills") or []
    if not mine:
        return 0, {"note": "Upload your resume to see match scores"}
    # MongoDB's own posts name MongoDB everywhere; that is the employer, not a requirement.
    wanted, text = [s for s in job["skills"] if s.lower() != job["company"].lower()], f"{job['title']}\n{job['description']}".lower()
    vocab = {s.lower() for s in wanted}
    for s in mine:
        if s.lower() not in vocab and s not in skills.VOCAB and skills.mentions(text, s):
            wanted.append(s)
    have = {s.lower() for s in mine}
    matched = [s for s in wanted if s.lower() in have]
    # Long posts list everything they have ever used, so eight matches is full marks;
    # a post naming fewer than four skills cannot earn full marks on one lucky hit.
    skill_part = min(1.0, len(matched) / min(max(len(wanted), 4), 8))
    roles = prefs.get("target_roles") or ([profile["title"]] if profile.get("title") else [])
    title = words(job["title"])
    role_part = max((len(words(r) & title) / len(words(r)) for r in roles if words(r)), default=0)
    if role_part < 1 and job["source"] == "Hacker News":   # one post often lists several roles
        body = words(job["description"][:1500])
        role_part = max([role_part] + [0.7 for r in roles if words(r) and words(r) <= body])
    loc_part, loc_note = place(job, prefs)
    total = 60 * skill_part + 25 * role_part + 15 * loc_part
    m, yrs, gap = NEEDS.search(job["description"]), profile.get("years"), ""
    need = int(m[1] or m[2]) if m else None
    if need and need <= 20 and yrs is not None and need - yrs > 1:
        total -= min(30, 8 * (need - yrs))
        gap = f"Asks for {need}+ years"
    if yrs is not None and yrs < 7 and re.search(r"\b(?:staff|principal|director|head of|vp|vice president)\b", job["title"], re.I):
        total -= 15
        gap = gap or "Title suggests a more senior role"
    if loc_part == 0:
        total = min(total, 35)                     # cannot take the job, so never a strong match
    return max(0, round(total)), {"matched": matched[:12], "missing": [s for s in wanted if s.lower() not in have][:8],
                                  "location": loc_note, "gap": gap}


def rescore_all():
    profile, prefs = db.get("profile") or {}, db.prefs()
    with db.connect() as con:
        rows = con.execute("SELECT id,source,title,company,location,remote,description,skills FROM jobs").fetchall()
    out = []
    for r in rows:
        j = dict(r)
        j["skills"] = json.loads(j["skills"])
        s, why = score(j, profile, prefs)
        out.append((s, json.dumps(why), j["id"]))
    with db.connect() as con:
        con.executemany("UPDATE jobs SET score=?, reasons=? WHERE id=?", out)
