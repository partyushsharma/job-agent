"""Decides which jobs may be emailed without asking first, and in what order.

The points are a rule of thumb for "likely to answer", not a measured probability: a strong match, a recent post,
a real person's address, and a job you can actually take. A post that asks for anything extra is never sent
automatically, because a plain email would ignore what they asked for."""
import re
from datetime import datetime, timezone

BAR = 50                  # match score a job needs before it may be emailed automatically
FRESH = 30                # days; hiring posts older than this are usually filled
SHARED = re.compile(r"^(?:jobs?|careers?|hiring|hr|recruit\w*|talent|info|hello|hi|hey|contact|team|apply|work|join\w*|people|office|admin)\b", re.I)
FREE = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "protonmail.com", "proton.me"}
ROLE = re.compile(r"\b(?:engineers?|developers?|programmers?|architects?|scientists?|analysts?|sde|swe|devops|sre|consultants?|specialists?|administrators?|designers?|managers?|testers?)\b", re.I)
REGION = r"(?:the )?(?:US|USA|U\.S\.?|United States|America|UK|United Kingdom|EU|Europe|EEA|Canada|Australia|Germany|LATAM)"
CLOSED = re.compile(rf"\b{REGION}[ -](?:only|based|citizens?|persons?|residents?|work authori[sz]ation|timezones?|time zones?)|\b(?:based|located|reside|residing|live|living) in {REGION}\b|"
                    rf"authori[sz]ed to work in {REGION}|(?:no|without|not (?:able to )?(?:offer|provide|sponsor))\s+(?:\w+ ){{0,2}}(?:visa|sponsorship)|security clearance|citizenship", re.I)
LINK = "It asks for your GitHub or portfolio link."
ASKS = [(re.compile(p, re.I), why) for p, why in (
    (r"\b(?:LLMs?|AI (?:agents?|tools?|assistants?|bots?)|language models?|bots?)\b[^.\n]{0,40}\b(?:instructions?|ignore|must|should add|please (?:add|include|write))|\bif you(?:'re| are) an? (?:AI|LLM|bot)\b|write the sentence|LLM instruction", "It has a note aimed at AI tools."),
    (r"code sample|sample of|something (?:you(?:'ve| have)? )?(?:\w+ )?(?:built|shipped|made)|\bPR link\b|pull request|demo\b|loom|video|link to (?!your (?:github|portfolio))", "It asks for a link to something you built."),
    (r"github|portfolio", LINK),
    (r"subject|\btitled?\b|in the title", "It asks for a certain subject line."),
    (r"cover letter|short note|brief note|a note\b|a paragraph|few (?:words|lines|sentences)|two lines|tell us|why you|proposal|answers? (?:to|these)|introduction|explain|describe", "It asks you to write something."),
    (r"\bwith:|which role|the role|preferred|expected (?:salary|ctc)|salary expectation|notice period|availability|references", "It asks for extra details."))]
CHAT = re.compile(r"(?:questions?|more info\w*|information)\b[^.@]{0,60}$", re.I)
DEADLINE = re.compile(r"(?:apply by|applications? (?:close[sd]?|deadline)|deadline)\D{0,25}(\d{1,2}[ /.-](?:\d{1,2}[ /.-]\d{4}|[A-Za-z]{3,9}))", re.I)


def asks(text: str, email: str, linked: bool = False) -> str:
    """What the post wants beyond a resume, looking around the address and at every "apply" sentence.
    linked: the email will carry your GitHub or portfolio link, which settles that request."""
    if CHAT.search(text[: text.lower().find(email.lower())][-90:]) if email.lower() in text.lower() else False:
        return "The address is for questions, not applications."
    near = [text[max(0, m.start() - 160): m.end() + 420] for m in re.finditer(re.escape(email), text, re.I)]
    near += [m[0] for m in re.finditer(r"[^.\n]*\b(?:to apply|how to apply|send (?:us|me|your)|include|mention)\b[^\n]{0,260}", text, re.I)]
    near = re.sub(r"https?://\S+", " ", " ".join(near))
    if ASKS[0][0].search(text):
        return ASKS[0][1]
    return next((why for rx, why in ASKS[1:] if rx.search(near) and not (linked and why == LINK)), "")


def readable(job) -> bool:
    """Titles read from free-form posts can be scrambled, and the email quotes them."""
    t, c = " ".join(job["title"].split()), " ".join(job["company"].split())
    return bool(re.fullmatch(r"[A-Z][\w /&+,.()#'’–-]{3,79}", t) and ROLE.search(t) and re.fullmatch(r"[A-Z0-9][\w .,&'’-]{1,39}", c)
                and not ROLE.search(c) and not re.search(r"\b(?:hiring|seeking|remote|onsite|hybrid|full[- ]time|small company|stealth|roles?)\b", c, re.I))


def judge(job, why: dict, email: str, now: datetime | None = None, linked: bool = False) -> dict:
    """job: a row from jobs. why: its match reasons. Returns points, a short reason, and `no` or `ask` when it isn't automatic."""
    now, text = now or datetime.now(timezone.utc), f"{job['title']}\n{job['location']}\n{job['description']}"
    out = {"points": 0, "why": "", "no": "", "ask": ""}
    spot = why.get("location") or ""
    try:
        posted = datetime.fromisoformat((job["posted_at"] or job["found_at"]).replace("Z", "+00:00"))
        age = max(0, (now - (posted if posted.tzinfo else posted.replace(tzinfo=timezone.utc))).days)
    except ValueError:
        age = FRESH
    sure = spot in ("Location matches", "Remote, open to your country")
    if re.search(r"seeking work|looking for work|available for hire", text[:300], re.I):
        out["no"] = "It's from someone looking for work."
    elif not sure and not spot.startswith("Remote; check"):
        out["no"] = "You can't take this job from your location."
    elif not sure and CLOSED.search(text):
        out["no"] = "It's limited to people in other countries."
    elif age > FRESH:
        out["no"] = "The post is over a month old."
    elif job["score"] < BAR:
        out["no"] = f"Its match score is under {BAR}."
    elif DEADLINE.search(text):
        out["ask"] = "It has a closing date to check."
    elif not readable(job):
        out["ask"] = "Its title or company name needs checking."
    else:
        out["ask"] = asks(job["description"], email, linked)
    user, _, host = email.partition("@")
    person = not SHARED.match(user)
    out["points"] = round(.5 * job["score"] + 20 * max(0, 1 - age / FRESH) + (15 if person else 5) + (15 if sure else 5))
    out["why"] = ", ".join(x for x in (f"{job['score']}% match", "posted today" if age == 0 else f"posted {age} day{'s' if age != 1 else ''} ago", "a person's address" if person else "",
                                       "location fits" if sure else "remote, country not stated") if x)
    return out
