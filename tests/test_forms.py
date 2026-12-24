import asyncio, http.server, json, threading
from urllib.parse import parse_qs, urlsplit
import httpx, pytest
from app import browser, config, db, forms, resume
from test_app import c, box, setup_job  # noqa: F401

P = {"name": "Asha Verma", "email": "asha.verma@example.org", "phone": "+91 98765 43210", "linkedin": "linkedin.com/in/asha", "title": "Backend Engineer", "years": 4.0, "skills": ["Python", "FastAPI"], "achievements": ["Built a refunds service"]}
A = {"github": "https://github.com/asha", "city": "Bengaluru", "expected_ctc": "18 LPA", "work_auth": "Yes, Indian citizen", "relocate": "Yes, to Pune", "custom": [{"q": "What is your favourite database?", "a": "PostgreSQL"}]}
YN = ["Yes", "No"]


def v(q, options=(), a=A):
    return forms.value(q, list(options), P, a, "India")["value"]


def test_fields_get_the_right_answer():
    for q, want in {"First Name *": "Asha", "Last name": "Verma", "Item 1: What is your Full Name?": "Asha Verma", "Preferred Name*": "Asha", "Email ✱": P["email"], "Mobile number": P["phone"], "LinkedIn URL": "https://linkedin.com/in/asha",
                    "GitHub": A["github"], "Website": A["github"], "Location (City)": "Bengaluru", "Item 7: What city/location are you primarily working from?": "Bengaluru", "Expected CTC": "18 LPA", "What is your favourite database?": "PostgreSQL"}.items():
        assert v(q) == want, q
    assert v("Total years of experience", ["0-2 years", "3-5 years", "6+ years"]) == "3-5 years" and v("Total years of experience", ["2-4", "4-6"]) == ""
    assert v("Country", ["United States", "India"]) == "India" and v("Are you authorized to work in India?", YN) == "Yes" and v("Are you willing to relocate to Pune?", YN) == "Yes"


def test_serious_questions_are_left_to_you():
    for q in ("Will you now or in the future require visa sponsorship?", "Do you need an H-1B?", "Are you authorized to work in the United States?", "Are you legally authorized to work?", "Willing to relocate to London?", "Which location would you prefer?", "Gender", "Race / Ethnicity",
              "Do you have a disability?", "Veteran status", "I agree to the privacy policy", "Signature", "PAN number", "Date of birth", "Have you worked at Acme before?", "Were you referred by an employee?", "Hiring manager email", "Company name", "Emergency contact phone"):
        assert v(q, YN) == "" and v(q) == "", q
    assert v("Anything else", ["I agree to the terms"]) == ""
    saved = {**A, "custom": [{"q": "Will you require visa sponsorship?", "a": "No"}]}
    assert v("Will you require visa sponsorship?", YN, saved) == "No"


def test_finding_the_form():
    j = lambda **k: forms.find({"source": "Added by you", "url": "https://acme.dev/jobs/1", "description": "", "external_id": "x", **k})
    assert j(description="Apply: https://forms.gle/abc123.")  == {"kind": "google", "url": "https://forms.gle/abc123"}
    assert j(source="Greenhouse", url="https://www.acme.com/careers?gh_jid=7", external_id="acme:7")["url"] == "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=7"
    assert j(source="Lever", url="https://jobs.lever.co/acme/1")["url"].endswith("/acme/1/apply") and j(source="Ashby", url="https://jobs.ashbyhq.com/acme/1")["url"].endswith("/1/application")
    assert j(source="Hacker News", url="https://news.ycombinator.com/item?id=1", description="Email us")["kind"] == "none"
    for u in ("https://www.linkedin.com/jobs/view/1", "https://www.naukri.com/job-1", "https://in.indeed.com/viewjob"):
        assert j(url=u)["kind"] == "blocked"


FORM = [None, [None, [[1, "Full name", None, 0, [[101, None, 1]]], [2, "Which role?", None, 2, [[102, [["Backend"], ["Frontend"]], 1]]], [3, "About you", None, 8, None], [4, "Years of experience", None, 3, [[104, [["1-2"], ["3-5"]], 1]]],
                      [5, "Upload your CV", None, 13, [[105, None, 1]]], [6, "Notes", None, 1, [[106]]], [7, "Do you require sponsorship?", None, 2, [[107, [["Yes"], ["No"]], 1]]]], None, None, None, None, None, None, "Apply to Acme", None, [None, 0, None, 2, None, None, 3]], None]


def google(handler):
    return asyncio.run(forms.google_form("https://forms.gle/abc", httpx.AsyncClient(transport=httpx.MockTransport(handler))))


def test_google_form_link_holds_only_known_answers():
    def site(r):
        if r.url.host == "forms.gle": return httpx.Response(302, headers={"location": "https://docs.google.com/forms/d/e/XYZ/viewform?usp=send_form"})
        return httpx.Response(200, text=f"<script>var FB_PUBLIC_LOAD_DATA_ = {json.dumps(FORM)};</script>")
    r = forms.google_fill(*google(site), P, A, "India"); q = parse_qs(urlsplit(r["link"]).query)
    assert r["link"].startswith("https://docs.google.com/forms/d/e/XYZ/viewform?") and q == {"usp": ["pp_url"], "emailAddress": [P["email"]], "entry.101": ["Asha Verma"], "entry.104": ["3-5"]}
    assert {x["label"] for x in r["left"]} == {"Which role?", "Upload your CV", "Notes", "Do you require sponsorship?"}


def test_google_form_never_leaves_google():
    seen = []
    def site(r):
        seen.append(r.url.host); return httpx.Response(302, headers={"location": "https://accounts.google.com/signin" if r.url.host == "docs.google.com" else "https://docs.google.com/forms/d/e/X/viewform"})
    with pytest.raises(forms.CantRead, match="sign in"): google(site)
    assert seen == ["forms.gle", "docs.google.com"]
    with pytest.raises(forms.CantRead): google(lambda r: httpx.Response(302, headers={"location": "http://127.0.0.1:8765/api/state"}))


PAGE = """<!doctype html><title>Apply</title><form onsubmit="window.sent=1;return false">
<label for=a>Full name *</label><input id=a required><label>Email<input name=e type=email></label><label for=p>Phone</label><input id=p value="already typed">
<div><label for=r>Resume/CV *</label><input id=r type=file></div><div><label for=cl>Cover letter</label><input id=cl type=file></div>
<label for=c>Country</label><select id=c><option value="">Choose</option><option value=us>United States</option><option value=in>India</option></select>
<fieldset><legend>Are you willing to relocate to Pune?</legend><label><input type=radio name=m value=1>Yes</label><label><input type=radio name=m value=0>No</label></fieldset>
<fieldset><legend>Will you require visa sponsorship?</legend><label><input type=radio name=s value=1>Yes</label><label><input type=radio name=s value=0>No</label></fieldset>
<label><input type=checkbox id=ok required>I agree to the privacy policy</label><label for=why>Why do you want to join?</label><textarea id=why></textarea>
<input style="display:none" id=trap><button onclick="window.sent=1">Submit application</button></form>"""


@pytest.mark.skipif(not browser.available(), reason="needs Google Chrome")
def test_fills_a_company_form_and_never_submits(tmp_path, monkeypatch):
    monkeypatch.setattr(browser, "HEADLESS", True); monkeypatch.setattr(browser, "PROFILE", tmp_path / "b")
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(s): s.send_response(200); s.send_header("Content-Type", "text/html; charset=utf-8"); s.end_headers(); s.wfile.write(PAGE.encode())
        def log_message(s, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    cv = tmp_path / "Asha CV.pdf"; cv.write_bytes(b"%PDF-1.4 sample")
    async def go():
        w = browser.Window()
        try:
            r = await w.open(f"http://127.0.0.1:{srv.server_port}/", profile=P, answers=A, country="India", resume=cv)
            now = await w._js("({a: a.value, e: document.querySelector('[name=e]').value, p: p.value, cv: r.files[0]?.name, cl: cl.files.length, c: c.value, m: document.querySelector('[name=m]:checked')?.value, s: document.querySelector('[name=s]:checked')?.value ?? null, ok: ok.checked, trap: trap.value, why: why.value, sent: window.sent ?? 0})")
            again = await w.again(profile=P, answers=A, country="India", resume=cv)
            return r, now, again, w.proc
        finally: await w.close()
    r, now, again, _ = asyncio.run(go()); srv.shutdown()
    assert now == {"a": "Asha Verma", "e": P["email"], "p": "already typed", "cv": "Asha CV.pdf", "cl": 0, "c": "in", "m": "1", "s": None, "ok": False, "trap": "", "why": "", "sent": 0}
    assert {x["label"] for x in r["left"] if x["required"]} >= {"I agree to the privacy policy"} and any("sponsorship" in x["label"] for x in r["left"]) and again["filled"] == []


def test_form_window_refuses_sites_that_forbid_it():
    for u in ("https://www.linkedin.com/jobs", "https://www.naukri.com/x", "file:///etc/passwd", "http://acme.dev/form", "javascript:alert(1)"):
        with pytest.raises(browser.Trouble): asyncio.run(browser.Window().open(u))


def test_form_route_and_saved_github(c, monkeypatch):
    setup_job(c, 1)
    assert c.get("/api/jobs/1/kit").json()["form"]["kind"] in ("google", "site", "none")
    assert c.post("/api/jobs/1/form", json={"url": "https://www.naukri.com/job"}).status_code == 400
    assert resume.work_links("cv.txt", b"Asha Verma, Backend Engineer. Code at github.com/asha-verma and more words so that the file is long enough to read properly here.") == {"github": "https://github.com/asha-verma"}
    a = c.get("/api/state").json()["answers"]; c.put("/api/answers", json={"github": "https://github.com/asha"}); assert c.get("/api/state").json()["answers"]["github"] == "https://github.com/asha"


def test_delete_everything_clears_the_form_window(c):
    browser.OUTBOX.mkdir(parents=True, exist_ok=True); (browser.OUTBOX / "cv.pdf").write_bytes(b"x"); browser.PROFILE.mkdir(parents=True, exist_ok=True)
    assert c.post("/api/erase", json={"confirm": "ERASE"}).status_code == 200 and not browser.OUTBOX.exists() and not browser.PROFILE.exists()
