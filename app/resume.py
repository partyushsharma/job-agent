"""Resume file -> profile. The model may suggest facts, but only ones found in the resume are kept."""
import io
import re
from datetime import date
from . import llm, skills

HEADS = {
    "experience": r"(?:work |professional |relevant |technical |industry )?experience|employment(?: history)?|work history|internships?",
    "skills": r"(?:technical |key |core )?skills(?: (?:&|and) \w+)?|technologies|tech stack|core competencies",
    "projects": r"(?:personal |key |academic )?projects",
    "education": r"education(?:al qualifications?)?|academics?",
    "summary": r"(?:professional |career )?summary|profile|objective|career objective|about(?: me)?",
    "other": r"certifications?|achievements?|awards?(?: .*)?|languages|interests|hobbies|publications|references|declaration",
}
_heads = [(k, re.compile(rf"^\W*(?:{p})\W*$", re.I)) for k, p in HEADS.items()]
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_when = r"(?:(?P<{0}m>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*'?|(?P<{0}n>\d{{1,2}})/)?(?P<{0}y>(?:19|20)\d\d)"
RANGE = re.compile(_when.format("a") + r"\s*(?:-|–|—|to|until)\s*(?:" + _when.format("b") + r"|(?P<now>present|current|now|till date|ongoing))", re.I)
BULLET = re.compile(r"^\s*(?:[•●▪◦‣○■➢✓]\s*|(?:[*·-]|\d+[.)])\s+)")
TITLE = re.compile(r"\b(engineer|developer|manager|analyst|designer|scientist|architect|consultant|lead|intern|executive|"
                   r"specialist|associate|administrator|accountant|recruiter|writer|marketer|tester|officer|sde|qa|devops)\b", re.I)


def read_file(name: str, data: bytes) -> str:
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "pdf":
        from pypdf import PdfReader
        import pypdfium2
        pdf = pypdfium2.PdfDocument(data)          # keeps the spaces around bold words, which pypdf drops
        try:
            text = "\n".join(pdf[i].get_textpage().get_text_range() for i in range(min(len(pdf), 12)))
        finally:
            pdf.close()
        # "LinkedIn: name" is often a link whose address only exists behind the text
        for page in PdfReader(io.BytesIO(data)).pages[:12]:
            for a in page.get("/Annots") or []:
                uri = str((a.get_object().get("/A") or {}).get("/URI", ""))
                if re.match(r"https?://(?:[\w-]+\.)?linkedin\.com/in/", uri, re.I) and uri not in text:
                    text += "\n" + uri
    elif ext == "docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        cells = [c.text for t in d.tables for r in t.rows for c in r.cells]
        text = "\n".join([("• " if "List" in (p.style.name or "") else "") + p.text for p in d.paragraphs] + cells)
    elif ext == "txt":
        text = data.decode("utf-8", "replace")
    else:
        raise ValueError("Please upload a PDF, DOCX or TXT file.")
    text = re.sub(r"[ \t\u00a0]+", " ", text.replace("\u200b", ""))
    # PDF bullet symbols often come out as control or private-use characters
    text = re.sub(r"(?m)^\s*(?:[\x01-\x08\x0e-\x1f\x7f\ue000-\uf8ff]|\(cid:\d+\))\s*", "• ", text)
    text = re.sub(r"[\x00-\x08\x0b\x0e-\x1f\x7f\ue000-\uf8ff]", "", text)
    if len(text.strip()) < 100:
        raise ValueError("I couldn't read any text in this file. If it is a scan, export it from Word or Google Docs as a PDF.")
    return text[:40000]


def work_links(name: str, data: bytes) -> dict:
    """The GitHub profile and first other personal site a resume links to, read from its text and its clickable links."""
    found = re.findall(r"https?://[^\s)>\]|,]+|(?:www\.)?github\.com/[\w-]+", read_file(name, data))
    if name.lower().endswith(".pdf"):
        from pypdf import PdfReader
        found += [str((a.get_object().get("/A") or {}).get("/URI", "")) for page in PdfReader(io.BytesIO(data)).pages[:12] for a in page.get("/Annots") or []]
    hub = next((m[1] for u in found if (m := re.search(r"github\.com/([\w-]+)", u, re.I))), "")
    return {"github": f"https://github.com/{hub}"} if hub else {}


def _sections(lines):
    out, cur = {"top": []}, "top"
    for ln in lines:
        hit = next((k for k, rx in _heads if len(ln) < 45 and rx.match(ln)), None)
        if hit:
            cur = hit
            out.setdefault(cur, [])
        else:
            out[cur].append(ln)
    return out


def _years(lines) -> float | None:
    today, months = date.today(), set()
    for m in RANGE.finditer("\n".join(lines)):
        def at(p, default):
            y = int(m[p + "y"])
            mo = MONTHS.get((m[p + "m"] or "")[:3].lower()) or int(m[p + "n"] or 0) or default
            return y * 12 + min(mo, 12) - 1
        start = at("a", 1)
        end = today.year * 12 + today.month - 1 if m["now"] else at("b", 1)
        if start <= end and end - start < 600:
            months.update(range(start, end + 1))   # a set, so overlapping jobs count once
    return round(len(months) / 12, 1) if months else None


def _bullets(lines):
    out = []
    for ln in lines:
        if BULLET.match(ln):
            out.append(BULLET.sub("", ln).strip())
        elif out and ln.strip() and (ln.strip()[0].islower() or not re.search(r"[.!?]$", out[-1])) \
                and not RANGE.search(ln) and not (TITLE.search(ln) and len(ln) < 70):
            out[-1] += " " + ln.strip()            # wrapped line
    return [b.rstrip(" .").replace("∼", "~") for b in out if 25 <= len(b) <= 450 and not re.match(r"(?:tech(?:nology)? stack|technologies|tools|environment)\s*:", b, re.I)]


def parse(text: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    sec = _sections(lines)
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]*\w", text)
    phone = next((m[0].strip() for ln in lines[:15] for m in re.finditer(r"(?<![\w/])\+?\(?\d[\d ().-]{8,17}\d(?!\w)", ln)
                  if 10 <= len(re.sub(r"\D", "", m[0])) <= 13), "")
    link = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w%-]+", text, re.I)
    name = next((l for l in sec["top"][:4] if re.fullmatch(r"[A-Za-z][A-Za-z.'\- ]{2,45}", l) and not TITLE.search(l)
                 and l.lower() not in ("resume", "curriculum vitae", "cv")), "")
    exp = sec.get("experience", [])
    title = next((l for l in sec["top"][:6] if l != name and TITLE.search(l) and len(l) < 70), "") \
        or next((l for l in exp if TITLE.search(l) and len(l) < 100 and not BULLET.match(l)), "")
    title = re.split(r"\s*[|,–—@]\s*|\s+-\s+|\s+at\s+", RANGE.sub("", title))[0].strip(" |-–()")
    stated = re.search(r"(\d{1,2}(?:\.\d)?)\+?\s*(?:years|yrs)", " ".join(sec["top"] + sec.get("summary", [])), re.I)
    return {
        "name": name.title() if name.isupper() else name, "title": title,
        "email": email[0] if email else "", "phone": phone,
        "linkedin": link[0] if link else "",
        "years": float(stated[1]) if stated else _years(exp),
        "skills": skills.find(text),
        "achievements": (_bullets(exp) + _bullets(sec.get("projects", [])))[:20],
    }


def _norm(s):
    return re.sub(r"[^a-z0-9+#%]+", " ", s.lower()).strip()


def keep_supported(profile: dict, extra: dict, text: str) -> dict:
    """Merge model output, dropping anything that is not literally in the resume."""
    hay = f" {_norm(text)} "
    inside = lambda s: isinstance(s, str) and _norm(s) and f" {_norm(s)} " in hay
    for key in ("name", "title"):
        if not profile[key] and inside(extra.get(key)) and len(extra[key]) < 70:
            profile[key] = extra[key].strip()
    have = {s.lower() for s in profile["skills"]}
    for s in extra.get("skills") or []:
        if inside(s) and len(s) < 35 and len(s.split()) <= 4 and skills.canonical(s).lower() not in have:
            profile["skills"].append(skills.canonical(s))
            have.add(skills.canonical(s).lower())
    if not profile["achievements"]:
        profile["achievements"] = [a.strip().rstrip(".") for a in extra.get("achievements") or []
                                   if inside(a) and 25 <= len(a) <= 320][:10]
    return profile


async def build_profile(text: str) -> dict:
    profile = parse(text)
    extra = await llm.chat_json(
        "Extract facts from a resume. Copy words exactly as written; never add or guess. Reply with JSON: "
        '{"name": str, "title": str (current job title), "skills": [str] (tools, technologies and professional skills only), '
        '"achievements": [str] (up to 6 full sentences or bullets copied word for word)}',
        text[:7000], max_tokens=700)
    return keep_supported(profile, extra, text)
