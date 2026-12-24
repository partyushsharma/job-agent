"""Turns a job alert email you already received into a list of jobs. Reads the email only;
the links inside are never opened by the app."""
import email
import re
from email import policy
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlsplit
from .sources import ROLE

CTA = re.compile(r"^(?:view|see|apply|unsubscribe|manage|settings|help|privacy|terms|download|login|sign|update|search|more|click|know|edit|all jobs|easy apply)\b", re.I)


class _Links(HTMLParser):
    """Text with each link's address kept beside its words."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.href, self.skip = [], None, 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self.skip += 1
        elif tag == "a":
            self.href = dict(attrs).get("href") or ""
            self.items.append([self.href, ""])
        elif tag in ("td", "tr", "p", "div", "br", "table", "li", "h1", "h2", "h3") and not self.href:
            self.items.append([None, ""])

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self.skip = max(0, self.skip - 1)
        elif tag == "a":
            self.href = None
            self.items.append([None, ""])

    def handle_data(self, data):
        if self.skip:
            return
        if not self.items:
            self.items.append([None, ""])
        self.items[-1][1] += data


def clean_url(url: str) -> str:
    """Drops tracking details. Returns '' for anything that is not a normal web link."""
    url = (url or "").strip()
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    m = re.search(r"linkedin\.com$", p.hostname) and re.search(r"/jobs/view/(?:[^/?]*?-)?(\d{6,})", p.path)
    if m:
        return f"https://www.linkedin.com/jobs/view/{m[1]}/"
    if p.hostname.endswith("linkedin.com"):
        job = parse_qs(p.query).get("currentJobId", [""])[0]
        if job.isdigit():
            return f"https://www.linkedin.com/jobs/view/{job}/"
    if re.search(r"(?:^|\.)naukri\.com$", p.hostname) and "job-listings" in p.path:
        return f"https://www.naukri.com{p.path}"
    return url


def is_job(url: str) -> bool:
    return bool(re.search(r"linkedin\.com/jobs/view/\d|naukri\.com/job-listings-", url))


def from_link(url: str) -> dict:
    """What the address itself says. Naukri puts title, city and experience in it."""
    url = clean_url(url)
    out = {"url": url, "title": "", "company": "", "location": ""}
    m = re.search(r"naukri\.com/job-listings-(.+?)(?:-(\d+)-to-(\d+)-years)?-(\d{6,})$", url.rstrip("/"))
    if m:
        out["title"] = unquote(m[1]).replace("-", " ").strip().title()
    return out


def parse(data: bytes) -> list[dict]:
    text = data.decode("utf-8", "replace")
    if re.search(rb"(?im)^(?:from|subject|mime-version|received|delivered-to):", data[:8000]):
        body = email.message_from_bytes(data, policy=policy.default).get_body(("html", "plain"))
        text = body.get_content() if body else ""
    if not re.search(r"<a\s", text, re.I):
        text = re.sub(r"(https?://[^\s<>\")]+)", r'<a href="\1">\1</a><br>', text.replace("\n", "<br>"))
    p = _Links()
    p.feed(text[:3_000_000])
    items = [(h, re.sub(r"\s+", " ", t).strip(" \u200c\u00a0·|-")) for h, t in p.items]
    items = [(h, t) for h, t in items if t or h]
    out = {}
    for i, (href, words) in enumerate(items):
        if href is None:
            continue
        url = clean_url(href)
        sure = is_job(url)
        named = words and not words.startswith("http") and not CTA.match(words) and 4 <= len(words) <= 120
        if not url or not (sure or (named and ROLE.search(words) and re.search(r"(?:naukri|linkedin|indeed)\.", href))):
            continue
        near = []
        for h, t in items[i + 1: i + 9]:
            if h and is_job(clean_url(h)) and clean_url(h) != url:
                break
            if h and clean_url(h) == url:
                continue                           # another link to this same job, not its company
            if t and not t.startswith("http") and not CTA.match(t) and len(t) < 90 and t != words:
                near.append(t)
        job = {"url": url, "title": words if named else "", "company": "", "location": ""}
        if near:                                   # "Acme · Bengaluru (Hybrid)" or two separate lines
            parts = [x.strip() for x in re.split(r"\s+[·|]\s+", near[0], maxsplit=1)]
            job["company"] = parts[0]
            job["location"] = parts[1] if len(parts) > 1 else near[1] if len(near) > 1 else ""
        if not named and sure:
            job["title"] = from_link(url)["title"]
        old = out.get(url)
        if not old:
            out[url] = job
        else:                                      # the same job is often linked from its logo, title and button
            for k in ("title", "company", "location"):
                old[k] = old[k] or job[k]
    return list(out.values())[:60]
