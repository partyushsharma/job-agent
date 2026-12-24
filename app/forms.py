"""Fills in application forms and stops there. Nothing in this app presses Submit: you read the form and send it.

Google Forms: the form's public page lists its questions, and Google accepts answers in the link (its "pre-filled link"),
so you open an already filled form in your own browser. Company sites: see browser.py, which uses the same answers."""
import json
import re
from urllib.parse import urlencode, urljoin, urlsplit
import httpx
from . import kit

# Always left to you: these are personal, legal or secret, whatever you may have saved.
NEVER = re.compile(r"gender|\bsex\b|sexual|\brace\b|racial|ethnic|disab|veteran|pronoun|religio|caste\b|marital|transgender|lgbt|date of birth|\bdob\b|\bage\b|aadha+r|\bpan\b|passport|"
                   r"social security|\bssn\b|national id|bank|account number|password|passcode|\botp\b|signature|sign here|certif(?:y|ication that)|\bagree\b|consent|acknowledg|"
                   r"privacy (?:policy|notice)|terms|criminal|convict|background check|captcha|not a robot|emergency contact|\breferr(?:ed|al|er)", re.I)
# Their rules forbid tools that act on the page, so the app never opens these in its own window.
OFF_LIMITS = ("linkedin.com", "naukri.com", "indeed.com", "workatastartup.com", "glassdoor.com", "glassdoor.co.in")
GOOGLE = re.compile(r"https?://(?:docs\.google\.com/forms/[^\s)\"'<>\]]+|forms\.gle/[A-Za-z0-9]+)")
SITES = re.compile(r"https?://[^\s)\"'<>\]]*(?:greenhouse\.io|lever\.co|ashbyhq\.com|workable\.com|breezy\.hr|smartrecruiters\.com|recruitee\.com|teamtailor\.com|bamboohr\.com)/[^\s)\"'<>\]]+")
SPONSOR = re.compile(r"sponsor|\bvisa\b|\bh-?1b\b|immigration", re.I)
PERMIT = re.compile(r"authori[sz]ed|authori[sz]ation|eligible to work|right to work|legally|work permit", re.I)


# Answers that are only right for one company, or that change: never picked up for next time.
ONCE = re.compile(r"\bwhy\b|\bhow did you|hear about|\bthis (?:role|job|position|company|team|opportunity)|\b(?:our|us|we)\b|cover letter|message|additional|anything else|proud|project|start date|"
                  r"interview|deadline|today|\bdate\b|salary|compensation|\bctc\b|notice", re.I)


def learnable(question: str, answer: str, company: str = "") -> bool:
    """Whether what you typed in a form may be offered again for the same question elsewhere."""
    q, a = " ".join((question or "").split()), (answer or "").strip()
    return bool(5 < len(q) <= 200 and 0 < len(a) <= 300 and "@" not in a and not NEVER.search(q) and not SPONSOR.search(q) and not PERMIT.search(q) and not ONCE.search(q)
                and not (company and company.lower() in q.lower()))


def off_limits(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in OFF_LIMITS)


def find(job) -> dict:
    """Where this job's form is. kind: google | site | blocked."""
    text = f"{job['url']} {job['description']}"
    if m := GOOGLE.search(text):
        return {"kind": "google", "url": m[0].rstrip(".,")}
    url, src = job["url"], job["source"]
    if src == "Greenhouse" and "greenhouse.io" not in (urlsplit(url).hostname or ""):      # the company's own page hides the same form in a frame
        board, _, num = job["external_id"].partition(":")
        url = f"https://job-boards.greenhouse.io/embed/job_app?for={board}&token={num}"
    elif src == "Hacker News":
        m = SITES.search(job["description"]) or re.search(r"https?://[^\s)\"'<>\]]*(?:career|jobs?|apply|join)[^\s)\"'<>\]]*", job["description"], re.I)
        url = m[0].rstrip(".,") if m else ""
    host = urlsplit(url).hostname or ""
    if host == "jobs.lever.co" or host == "jobs.eu.lever.co":
        url = url.split("?")[0].rstrip("/").removesuffix("/apply") + "/apply"
    elif host == "jobs.ashbyhq.com":
        url = url.split("?")[0].rstrip("/").removesuffix("/application") + "/application"
    if not url.startswith(("https://", "http://")):
        return {"kind": "none", "url": ""}
    return {"kind": "blocked" if off_limits(url) else "site", "url": url}


# ---------- what goes in a field ----------
def _pick(options, answer: str) -> str | None:
    """The one option that means the same as the answer, or None."""
    clean = lambda s: re.sub(r"[^a-z0-9+#]+", " ", s.lower()).strip()
    a = clean(answer)
    if not a:
        return None
    same = [o for o in options if clean(o) == a]
    if not same and a.split()[0] in ("yes", "no"):         # "Yes, to Bengaluru or Pune"
        same = [o for o in options if clean(o).split()[:1] == a.split()[:1]]
    if not same and len(a) > 2:
        same = [o for o in options if re.search(rf"\b{re.escape(a)}\b", clean(o))]
    return same[0] if len(same) == 1 else None


def _range(options, n: float) -> str | None:
    """The option whose range of years holds n: "2-4 years", "5+", "Less than 1"."""
    hits = []
    for o in options:
        v = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", o)]
        if len(v) == 2 and v[0] <= n <= v[1] or len(v) == 1 and (re.search(r"\+|more|over|above", o, re.I) and n >= v[0] or re.search(r"less|under|below|up to", o, re.I) and n < v[0]
                                                                or re.fullmatch(r"\D*\d+(?:\.\d+)?\s*(?:years?|yrs?)?\s*", o) and n == v[0]):
            hits.append(o)
    return hits[0] if len(hits) == 1 else None      # 3 sits in both "1-3" and "3-5": yours to choose


def value(label: str, options: list[str], profile, answers, country="") -> dict:
    """{"value", "why"} when the resume or a saved answer settles it, else {"value": "", "why": what is needed}."""
    q = " ".join(re.sub(r"[*✱]|\((?:optional|required)\)", " ", label or "").split()).strip(" :")
    q = re.sub(r"^(?:item|question|q)?\s*\d+(?:\s*part\s+\w)?\s*[:.)]\s*", "", q, flags=re.I)
    yours = lambda why: {"value": "", "why": why}
    if not q:
        return yours("The form doesn't name this field.")
    if NEVER.search(q) or len(options) == 1 and NEVER.search(options[0]):
        return yours("Personal or legal, so it's always left to you.")
    name = (profile.get("name") or "").split()
    low = q.lower()
    fixed = [
        (r"first name|given name|forename|preferred name|nickname", name[0] if name else ""), (r"middle name", ""), (r"last name|surname|family name", name[-1] if len(name) > 1 else ""),
        (r"^(?:your |full |legal |candidate(?:'s)? |applicant(?:'s)? |complete |what is your )*(?:full |legal )?name\b", " ".join(name)),
        (r"^(?!.*(?:company|manager|recruiter)).{0,45}\be-?mail\b", profile.get("email")), (r"^(?!.*country code).{0,30}\b(?:phone|mobile|contact number|whats ?app|telephone)\b", profile.get("phone")),
        (r"linked ?in", profile.get("linkedin")), (r"git ?hub", answers.get("github")),
        (r"portfolio|personal (?:web ?site|page|site)|^(?:your )?web ?site|other (?:web ?site|link)", answers.get("portfolio") or answers.get("github")),
        (r"^(?:your |current )?country\b(?! code)|which country|country of residence", country),
        (r"^(?:your |current |candidate |what |which )*(?:location|city)\b(?!.*\b(?:prefer|willing|relocat|office))", answers.get("city")), (r"^current (?:job )?title|^(?:your )?current (?:role|position|designation)", profile.get("title")),
    ]
    if len(q) <= 90:
        for rx, v in fixed:
            if re.search(rx, low):
                if not v:
                    return yours("Not in your resume or Setup.")
                if options:
                    got = _pick(options, v)
                    return {"value": got, "why": "From your details"} if got else yours("None of the choices matches your details exactly.")
                if re.search(r"linked ?in|git ?hub|portfolio|web ?site", low) and not str(v).startswith("http"):
                    v = "https://" + v
                return {"value": v, "why": "From your details"}
    a = kit.answer(q, profile, answers)
    if a["why"] != kit.SAVED and re.search(r"(?:worked|employed|interviewed|applied) (?:at|for|with|by|here)|(?:hear|learn|find out|know) about|stay up to date|alerts?\b|if (?:you answered|yes|other)|employee", q, re.I):
        return yours("Only you can answer this.")
    if a["why"] != kit.SAVED:                      # a "yes" saved for one question can be a wrong, serious "yes" to another
        if SPONSOR.search(q):
            return yours("Visa and sponsorship questions are always left to you, unless you saved an answer to this exact question.")
        if PERMIT.search(q) and not (country and re.search(rf"\b{re.escape(country)}\b", q, re.I)):
            return yours("Whether you may work there is yours to answer.")
        spot = re.search(r"\b(?:to|in|from|at|near)\s+(?:the\s+|our\s+)?([A-Z]\w+)", q)
        if a["why"].endswith(kit.FIELDS["relocate"]) and spot and spot[1].lower() not in a["answer"].lower():
            return yours(f"Your saved answer doesn't mention {spot[1]}.")
    if a["status"] != "ready":
        return yours(a["why"])
    if not options:
        return {"value": a["answer"], "why": a["why"]}
    n = re.match(r"\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?)", a["answer"])
    got = _pick(options, a["answer"]) or (_range(options, float(n[1])) if n else None)
    return {"value": got, "why": a["why"]} if got else yours(f"Your saved answer is “{a['answer'][:60]}”, but no single choice matches it.")


# ---------- Google Forms ----------
class CantRead(Exception):
    pass


def _google_ok(url) -> bool:
    u = urlsplit(url)
    return u.scheme == "https" and (u.hostname == "forms.gle" or u.hostname == "docs.google.com" and u.path.startswith("/forms/"))


async def google_form(url: str, client: httpx.AsyncClient | None = None) -> tuple[str, list]:
    """Returns the form's address and its raw question list. Only ever contacts Google's form pages."""
    url = re.sub(r"^http:", "https:", url)
    async with client or httpx.AsyncClient(timeout=20) as c:
        for _ in range(5):
            if not _google_ok(url):
                raise CantRead("This form asks you to sign in first, so the app can't read its questions.")
            r = await c.get(url)
            if not r.is_redirect:
                break
            url = urljoin(url, r.headers["location"])
    m = re.search(r"FB_PUBLIC_LOAD_DATA_ = (.*?);\s*</script>", r.text, re.S) if r.status_code == 200 else None
    if not m:
        raise CantRead("The app couldn't read this form. It may be closed, or need you to sign in.")
    try:
        return re.sub(r"/(?:viewform|closedform|formResponse|edit).*$", "", url.split("?")[0]) + "/viewform", json.loads(m[1])
    except ValueError:
        raise CantRead("The app couldn't read this form's questions.")


def google_fill(url: str, data: list, profile, answers, country="") -> dict:
    """The pre-filled link, plus what was filled and what is left."""
    info, params, filled, left = data[1], [("usp", "pp_url")], [], []
    if len(info) > 10 and isinstance(info[10], list) and len(info[10]) > 6 and info[10][6] in (2, 3) and profile.get("email"):
        params.append(("emailAddress", profile["email"]))
        filled.append({"label": "Email", "value": profile["email"], "why": "From your details"})
    for q in info[1] or []:
        label, kind, rows = " ".join((q[1] or "").split()), q[3], q[4] if len(q) > 4 and q[4] else []
        if not rows or kind in (6, 8, 11, 12):     # headings, pages, pictures, videos
            continue
        need = any(len(r) > 2 and r[2] for r in rows)
        if kind == 13:
            left.append({"label": label, "why": "Attach your resume here. Google asks you to sign in for this.", "required": need})
            continue
        if kind in (7, 9, 10) or len(rows) > 1 or kind == 5:      # grids, dates, times and scales
            left.append({"label": label, "why": "This one is yours to choose.", "required": need})
            continue
        options = [o[0] for o in (rows[0][1] if len(rows[0]) > 1 and rows[0][1] else []) if o and o[0]]
        v = value(label, options, profile, answers, country)
        if not v["value"] and not options and re.search(r"resume|\bcv\b", label, re.I):
            v["why"] = "It wants a link to your resume, such as one from Google Drive."
        if v["value"]:
            params.append((f"entry.{rows[0][0]}", v["value"]))
            filled.append({"label": label, "value": v["value"], "why": v["why"]})
        else:
            left.append({"label": label, "why": v["why"], "required": need})
    return {"kind": "google", "url": url, "link": url + "?" + urlencode(params), "title": info[8] or "", "filled": filled, "left": left}
