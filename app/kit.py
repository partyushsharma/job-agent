"""Ready-to-paste text for sites the app must not automate (Naukri, LinkedIn and others).
Everything comes from the resume or from answers the person saved. Nothing is guessed:
a question without a known answer is handed back to them."""
import re
from urllib.parse import urlsplit
from . import drafts, skills

NOTE_LIMIT = 200          # LinkedIn's free-account limit for a note on a connection request
NOTES_PER_MONTH = 5       # free accounts, per LinkedIn Help
HEADLINE_LIMIT = 250      # Naukri resume headline

FIELDS = {"notice_period": "Notice period", "current_ctc": "Current CTC", "expected_ctc": "Expected CTC", "city": "Current city",
          "github": "GitHub link", "portfolio": "Portfolio or website",
          "relocate": "Willing to relocate", "reason": "Reason for changing jobs", "work_auth": "Work permit or visa status"}


def site(url: str, source: str = "Added by you") -> str:
    if source != "Added by you":
        return source
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    for name, dom in (("Naukri", "naukri.com"), ("LinkedIn", "linkedin.com"), ("Work at a Startup", "workatastartup.com"), ("Indeed", "indeed.com")):
        if host == dom or host.endswith("." + dom):
            return name
    return host or "the site"


def years_text(y) -> str:
    n = int(y or 0)
    return f"{n} year{'s' if n != 1 else ''}" if n >= 1 else ""


def _role(job) -> str:
    many = len(job["title"]) > 80 or re.search(r"\broles\b|see post|multiple|positions", job["title"], re.I)
    return "" if many else job["title"].strip()


def linkedin_note(profile, job, matched, person="", applied=False) -> str:
    """The fullest version that fits the limit; never cut mid-sentence."""
    first = person.split()[0] if person.split() else ""
    hi, role, co = f"Hi {first}, " if first else "Hi, ", _role(job), job["company"]
    title, yrs = profile.get("title") or "", years_text(profile.get("years"))
    doing = "I applied for" if applied else "I'm interested in"
    target = f"the {role} role at {co}" if role else f"a role at {co}"
    article = "an" if title[:1].lower() in "aeiou" else "a"
    about = [f" I'm {article} {title} ({', '.join([yrs] * bool(yrs) + matched[:n])})." for n in (3, 2, 1) if title and (yrs or matched)]
    about += [f" I'm {article} {title}."] if title else []
    for a in about + [""]:
        for end in (" I'd be glad to connect.", ""):
            text = f"{hi}{doing} {target}.{a}{end}"
            if len(text) <= NOTE_LIMIT:
                return text
    return f"{hi}{doing} a role at {co}."[:NOTE_LIMIT]


def linkedin_message(profile, job, matched, person="", applied=False) -> str:
    first = person.split()[0] if person.split() else ""
    role, co = _role(job), job["company"]
    lines = [f"Hi {first}," if first else "Hi,",
             ("I applied for " if applied else "I'm interested in ") + (f"the {role} role" if role else "a role") + f" at {co}"
             + (f" on {site(job['url'], job['source'])}." if applied else ".")]
    yrs, top = years_text(profile.get("years")), drafts.join(matched[:3])
    if top:
        lines.append((f"I have {yrs} of experience and work with {top}. " if yrs else f"I work with {top}. ") + drafts.achievement_line(profile, matched))
    lines.append("Are you the right person to speak to about this role? I'm happy to send my resume.")
    lines.append(f"Thanks,\n{profile.get('name', '')}".rstrip())
    return "\n\n".join(l.strip() for l in lines)


def headline(profile, matched, answers) -> str:
    rest = [s for s in profile.get("skills", []) if s not in matched]
    picked, base = [], [x for x in (profile.get("title"), years_text(profile.get("years")) and years_text(profile.get("years")) + " experience") if x]
    notice = answers.get("notice_period", "")
    tail = ["Immediate joiner"] if re.search(r"\bimmediate|^0\b", notice, re.I) else [f"Notice period: {notice}"] if notice else []
    for s in (matched + rest)[:8]:
        if len(" | ".join(base + [", ".join(picked + [s])] + tail)) <= min(HEADLINE_LIMIT, 160):
            picked.append(s)
    return " | ".join(base + ([", ".join(picked)] if picked else []) + tail)[:HEADLINE_LIMIT]


def resume_tips(profile, job, reasons) -> dict:
    want = {s.lower() for s in reasons.get("matched", [])}
    items = profile.get("achievements") or []
    hits = [(len({s.lower() for s in skills.find(a)} & want), -i, a) for i, a in enumerate(items)]
    return {"lead_with": reasons.get("matched", []), "bullets": [a for n, _, a in sorted(hits, reverse=True) if n][:3],
            "missing": reasons.get("missing", [])}


# A question that fits more than one of these is left to the person.
QUESTIONS = [
    ("expected_ctc", r"expect\w*[^?]{0,25}(?:ctc|salary|compensation|package|lpa|pay)|(?:ctc|salary|compensation|package)[^?]{0,20}expect"),
    ("current_ctc", r"(?:current|present|last|existing)[^?]{0,20}(?:ctc|salary|compensation|package)"),
    ("notice_period", r"notice period|how soon|when can you (?:join|start)|(?:join|start) (?:date|immediately)|immediate joiner|last working day|\blwd\b|availab\w+ to (?:join|start)"),
    ("relocate", r"relocat|willing to (?:move|work (?:from|in|at))|comfortable (?:with|working)[^?]{0,30}(?:office|onsite|location|hybrid)|ready to (?:move|work from)"),
    ("work_auth", r"work (?:permit|authori[sz]ation|visa)|authori[sz]ed to work|sponsorship|\bvisa\b"),
    ("reason", r"reason for (?:change|leaving|job change|looking)|why (?:are you|do you want to) (?:leav|look|chang|switch)"),
    ("city", r"current (?:location|city)|where (?:are you|do you) (?:based|located|live|currently)|which city|present location"),
]
ABOUT = r"tell (?:us|me) about yourself|about yourself|introduce yourself|describe yourself|brief (?:intro|summary)"
SAVED = "Your saved answer"
STOP = set("a an the is are you your do does have has in of to for and or with what how many much any we our please this that be on at as it can will would".split())


def _key(q):
    return set(re.findall(r"[a-z0-9+#.]+", q.lower())) - STOP


def _saved(question, custom):
    want, best = _key(question), (0, None)
    for c in custom:
        have = _key(c["q"])
        if want and have:
            near = len(want & have) / len(want | have)
            if near == 1 or near >= 0.75 and not c.get("learned"):      # picked up from a form: only for that same question
                best = max(best, (near, c["a"]), key=lambda x: x[0])
    return best[1] if best[0] >= 0.75 else None


WHOLE = set("total overall professional work working full time fulltime industry paid career experience experiences years year yrs exp number no how many much have had do you your the of in so far to date i my is are what please enter".split())


def _whole_career(q, profile) -> bool:
    """Whether a question about years means all of them. "Years of Go experience" doesn't, even when the app doesn't know what Go is."""
    ok = WHOLE | (set("software development developer engineering engineer".split()) if re.search(r"engineer|developer", profile.get("title") or "", re.I) else set())
    return not set(re.findall(r"[a-z0-9+#.]+[a-z0-9+#]|[a-z]", re.sub(r"\(.*?\)", " ", q.lower()))) - ok


def answer(question, profile, answers) -> dict:
    """status: ready | yours (the person must answer). `why` explains either one."""
    q = question.strip()
    out = lambda text, why: {"question": q, "answer": text, "status": "ready", "why": why}
    yours = lambda why, field=None: {"question": q, "answer": "", "status": "yours", "why": why, "field": field}
    saved = _saved(q, answers.get("custom") or [])
    if saved:
        return out(saved, SAVED)
    asked = [m for m in re.split(r"[?\n]", q) if m.strip()]
    if len(asked) > 1:
        return yours("This asks more than one thing.")
    hits = [field for field, rx in QUESTIONS if re.search(rx, q, re.I)]
    if len(hits) > 1:
        return yours("This asks more than one thing.")
    if hits:
        field = hits[0]
        if answers.get(field):
            return out(answers[field], f"From Setup: {FIELDS[field]}")
        return yours(f"Add “{FIELDS[field]}” in Setup to fill this next time.", field)
    if re.search(ABOUT, q, re.I):
        top, yrs = drafts.join((profile.get("skills") or [])[:4]), years_text(profile.get("years"))
        title = profile.get("title") or ""
        article = "an" if title[:1].lower() in "aeiou" else "a"
        parts = [f"I'm {article} {title}" + (f" with {yrs} of experience." if yrs else ".") if title else "", f"I work with {top}." if top else "",
                 drafts.achievement_line(profile, [])]
        return out(" ".join(p for p in parts if p), "From your resume")
    asks_years = re.search(r"how (?:many|much)[^?]{0,20}(?:years|yrs|experience)|(?:years|yrs)[^?]{0,15}experience|experience[^?]{0,20}(?:years|yrs)|total experience", q, re.I)
    found = skills.find(q) or [s for s in profile.get("skills", []) if skills.mentions(q.lower(), s)]
    if len(found) > 1:
        return yours("This asks about more than one skill.")
    if found:
        s, mine = found[0], {x.lower() for x in profile.get("skills", [])}
        yrs = {k.lower(): v for k, v in (answers.get("skill_years") or {}).items()}.get(s.lower())
        if yrs is not None and (asks_years or re.search(r"experience", q, re.I)):
            n = f"{yrs:g} year{'s' if yrs != 1 else ''}"
            return out(n if asks_years else f"Yes, {n}.", "From Setup: years per skill")
        if asks_years:
            return yours(f"Add your years of {s} in Setup to fill this next time.", "skill_years")
        if s.lower() in mine and re.match(r"\s*(?:do|have|are) you\b[^?]{0,60}(?:experience|worked|used|know|familiar|proficient|hands)", q, re.I) \
                and not re.search(r"\d|certif|rate|scale|expert|lead|led|manage", q, re.I):
            return out(f"Yes, I work with {s}.", f"{s} is in your resume")
        return yours(f"{s} isn't in your resume, so this one is yours to answer." if s.lower() not in mine else "Your resume doesn't answer this exactly.")
    if asks_years and _whole_career(q, profile) and profile.get("years") is not None:
        return out(f"{profile['years']:g} years", "From your resume")
    return yours("Your resume and saved answers don't cover this.")


def split_questions(text) -> list[str]:
    qs = [re.sub(r"^\s*(?:[•●*·-]|Q?\d+[.):])\s*", "", ln).strip() for ln in text.splitlines()]
    return [q for q in dict.fromkeys(qs) if len(q) > 5][:25]
