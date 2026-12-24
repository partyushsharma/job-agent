import asyncio, http.server, io, json, threading, zipfile
import httpx, pytest
from app import browser, db, drafts, forms, kit, main, match, proof, run, skills
from test_app import c, box, setup_job  # noqa: F401

PAGE = """Asha Verma
Skills
All
Industry Knowledge
Python (Programming Language)
Backend Engineer at Acme Payments
12 endorsements
Amazon Web Services (AWS)
Endorsed by 2 colleagues at Acme
Terraform
Teamwork
4 endorsements
Temporal Workflows
3 endorsements
Microsoft Office
People also viewed
Ravi Rao
Salesforce administrator, Kotlin
"""


def test_linkedin_page_gives_only_your_real_skills():
    got = proof.from_text(PAGE)
    assert {"Python", "AWS", "Terraform", "Temporal Workflows"} <= set(got)
    assert not {"Salesforce", "Kotlin", "Teamwork", "Microsoft Office", "Industry Knowledge", "All", "Backend Engineer at Acme Payments"} & set(got)


def test_linkedin_files():
    csv = "Name\nPython (Programming Language)\nKubernetes\nCommunication\nGraphQL\n".encode()
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f: f.writestr("Export/Skills.csv", csv); f.writestr("Connections.csv", "First Name\nRavi\n")
    want = ["Python", "Kubernetes", "GraphQL"]
    assert proof.read_linkedin("Skills.csv", csv) == want and proof.read_linkedin("export.zip", z.getvalue()) == want
    empty = io.BytesIO(); zipfile.ZipFile(empty, "w").close()
    for name, data in (("a.zip", empty.getvalue()), ("a.zip", b"nope"), ("Positions.csv", b"Company,Title\nAcme,Engineer\n")):
        with pytest.raises(ValueError): proof.read_linkedin(name, data)


def test_linkedin_skills_join_the_profile_and_can_leave_it(c):
    setup_job(c, 1); before = db.get("profile")["skills"]
    r = c.post("/api/linkedin/text", json={"text": PAGE}).json(); now = db.get("profile")["skills"]
    assert "Terraform" in r["added"] and "Python" not in r["added"] and now[:len(before)] == before and "Terraform" in now
    c.post("/api/linkedin/text", json={"text": PAGE}); assert db.get("profile")["skills"].count("Terraform") == 1
    p = db.get("profile"); keep = [s for s in p["skills"] if s != "Terraform"]        # taken out by hand: the next resume must not bring it back
    c.put("/api/profile", json={k: p.get(k) or "" for k in ("name", "title", "phone", "linkedin")} | {"years": p["years"], "skills": keep, "achievements": p["achievements"]})
    from conftest import RESUME
    c.post("/api/resume", files={"file": ("cv.txt", RESUME.encode())}); again = db.get("profile")["skills"]
    assert "Terraform" not in again and "Temporal Workflows" in again
    c.delete("/api/linkedin"); assert "Temporal Workflows" not in db.get("profile")["skills"] and set(before) <= set(db.get("profile")["skills"])
    assert c.post("/api/linkedin/text", json={"text": "nothing useful is written on this page at all"}).status_code == 400


README = "# Ledger\n\n[![CI](x.svg)](y)\n\n**A small ledger service that never loses a rupee.**\n\nBuilt with FastAPI and Kafka. FastAPI serves the API; FastAPI docs are included. We looked at MongoDB and rejected it.\n"


def github(repos=None, status=200):
    repos = [{"name": "ledger", "fork": False, "size": 9, "archived": False, "description": None, "pushed_at": "2026-12-01T00:00:00Z"}, {"name": "copied", "fork": True, "size": 9, "pushed_at": ""},
             {"name": "empty", "fork": False, "size": 0, "pushed_at": ""}] if repos is None else repos
    def site(r):
        assert r.url.host == "api.github.com" and "asha.verma" not in str(r.headers)
        p = r.url.path
        if p.endswith("/repos"): return httpx.Response(status, json=repos)
        if p.endswith("/readme"): return httpx.Response(200, text=README)
        if p.endswith("/languages"): return httpx.Response(200, json={"Python": 9000, "Shell": 10})
        if p.endswith("/pyproject.toml"): return httpx.Response(200, text='dependencies = ["fastapi", "redis>=5"]')
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(site))


def test_github_projects_show_only_what_they_use(c):
    setup_job(c, 1); g = asyncio.run(proof.read_github("https://github.com/asha", github()))
    assert [p["name"] for p in g["projects"]] == ["ledger"] and g["projects"][0]["about"] == "A small ledger service that never loses a rupee."
    assert {"Python", "FastAPI", "Redis"} <= set(g["projects"][0]["skills"]) and "MongoDB" not in g["projects"][0]["skills"]
    for bad, st in (("https://gitlab.com/asha", 200), ("https://github.com/asha", 404), ("https://github.com/asha", 403)):
        with pytest.raises(ValueError): asyncio.run(proof.read_github(bad, github(status=st)))
    p = db.get("profile")
    assert proof.line(["Python", "FastAPI", "AWS"], p) == "My project ledger uses Python and FastAPI: https://github.com/asha/ledger"
    assert proof.line(["Python"], p) == "" and proof.line(["Python", "FastAPI"], {**p, "skills": ["Python"]}) == ""      # one in common, or one you don't claim


def test_emails_carry_the_project_that_fits(c):
    setup_job(c, 1); asyncio.run(proof.read_github("https://github.com/asha", github()))
    with db.connect() as con: con.execute("UPDATE jobs SET reasons=? WHERE id=1", (json.dumps({"matched": ["Python", "FastAPI"], "missing": [], "location": "", "gap": ""}),))
    cid = c.get("/api/jobs/1").json()["contacts"][0]["id"]; c.post("/api/drafts", json={"contact_id": cid})
    assert "https://github.com/asha/ledger" in c.get("/api/drafts").json()[0]["body"]
    k = c.get("/api/jobs/1/kit").json()["proof"]; assert k[0]["project"]["name"] == "ledger" and {x["skill"] for x in k} == {"Python", "FastAPI"}


def test_doors_promise_what_really_happens(c):
    setup_job(c, 1); wants = ["Python", "Docker", "Kubernetes", "Terraform"]
    with db.connect() as con:
        con.execute("DELETE FROM contacts"); con.execute("DELETE FROM jobs")
        for i in range(6):
            con.execute("INSERT INTO jobs(source,external_id,url,title,company,location,remote,description,skills,found_at,score,reasons,status) VALUES('Greenhouse',?,?,?,?,'Remote - India',1,?,?,?,0,'{}','new')",
                        (f"a:{i}", f"https://x.dev/{i}", "Platform Specialist", f"Acme {i}", " ".join(wants), json.dumps(wants), db.now()))
    match.rescore_all(); good = lambda: c.get("/api/jobs?min_score=50").json()["total"]
    had, d = good(), c.get("/api/proof").json()["doors"]
    assert d and d[0]["jobs"] > 0
    r = c.post("/api/skills", json={"skills": [d[0]["skill"], "python"]}).json(); assert good() - had == d[0]["jobs"] == r["now"] - r["before"] and r["added"] == [d[0]["skill"]]


def test_likely_skills_are_suggested_not_added(c):
    setup_job(c, 1); c.post("/api/skills", json={"skills": ["RAG", "MERN"]}); s = {x["skill"]: x["why"] for x in c.get("/api/proof").json()["suggest"]}
    assert s["LLMs"] == "you list RAG" and s["React"] == "you list MERN" and "Python" not in s and "LLMs" not in db.get("profile")["skills"]
    proof.note_resume("Skills: Sentence\nTransformers and Python", {"skills": ["Sentence Transformers", "Python", "Kafka"]}); assert db.get("resume_skills") == ["Sentence Transformers", "Python"]


def test_learning_keeps_only_reusable_answers(c):
    setup_job(c, 1)
    n = main.learn([{"label": "How many years of Go experience do you have? *", "value": "2"}, {"label": "Why do you want to join Acme?", "value": "x"}, {"label": "Will you require visa sponsorship?", "value": "No"},
                    {"label": "What gender are you?", "value": "Woman"}, {"label": "Expected salary", "value": "20"}, {"label": "Referral email address", "value": "a@b.co"}, {"label": "Do you like Acme products?", "value": "Yes"}], "Acme")
    a = db.get("answers"); assert n == 1 and a["custom"] == [{"q": "How many years of Go experience do you have?", "a": "2", "learned": True}]
    p = db.get("profile"); ask = lambda q: kit.answer(q, p, a)["answer"]
    assert ask("How many years of Go experience do you have?") == "2" and ask("How many years of Rust experience do you have?") != "2"
    c.post("/api/answers/custom", json={"q": "How many years of Go experience do you have?", "a": "3"})
    assert main.learn([{"label": "How many years of Go experience do you have?", "value": "9"}], "Acme") == 0 and db.get("answers")["custom"][0]["a"] == "3"      # what you saved yourself wins


JOB = {"id": 1, "title": "Backend Engineer", "company": "Acme", "description": "We build payments.", "reasons": json.dumps({"matched": ["Python"]})}


def test_years_of_an_unknown_skill_are_not_your_total():
    p = {"title": "Backend Engineer", "years": 4.0, "skills": ["Python"]}; ask = lambda q: kit.answer(q, p, {})["answer"]
    for q in ("How many years of experience do you have?", "Total years of experience", "Total experience (in years)", "How many years of professional software engineering experience do you have?"): assert ask(q) == "4 years", q
    for q in ("How many years of Go experience do you have?", "How many years of Zig experience do you have?", "Years of people management experience", "How many years of relevant experience do you have?"): assert ask(q) == "", q


def test_open_questions_use_only_true_lines():
    p = {"name": "Asha Verma", "years": 4.0, "skills": ["Python"], "achievements": ["Built a refunds service in Python"]}; asked = []
    async def fit(): asked.append(1); return "I'm interested in Acme's payments work."
    async def none(): return ""
    say = lambda q, f=fit, pr="": asyncio.run(drafts.open_answer(q, p, JOB, f, pr))
    assert say("Why do you want to work at Acme?").startswith("I'm interested in Acme's payments work.") and say("Why do you want to work at Acme?", none) == ""
    asked.clear(); built = say("Tell us about a project you built", pr="My project ledger uses Python and FastAPI: https://github.com/asha/ledger")
    assert "refunds service" in built and "github.com/asha/ledger" in built and not asked
    for q in ("What is your greatest weakness?", "Do you require sponsorship?", "Expected salary"): assert say(q) == ""


FORM = """<!doctype html><title>Apply</title><h1>%s</h1><form action="/thanks"><label for=a>Full name *</label><input id=a required><label for=e>Email *</label><input id=e type=email required>
<label for=g>How many years of Go experience do you have? *</label><input id=g required><label for=k>Dialling region</label><div class=control><div class=single-value>+91</div><input id=k role=combobox></div><label for=w>Why do you want to join us?</label><textarea id=w></textarea><button id=go>Submit application</button></form>"""


@pytest.mark.skipif(not browser.available(), reason="needs Google Chrome")
def test_run_goes_from_form_to_form_and_never_submits(c, tmp_path, monkeypatch):
    setup_job(c, 1); monkeypatch.setattr(browser, "HEADLESS", True); monkeypatch.setattr(browser, "PROFILE", tmp_path / "b"); monkeypatch.setattr(browser, "OUTBOX", tmp_path / "o"); w = browser.Window(); monkeypatch.setattr(browser, "window", w)
    hits = []
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(s):
            hits.append(s.path); s.send_response(200); s.send_header("Content-Type", "text/html; charset=utf-8"); s.end_headers()
            s.wfile.write((b"<h1>Thank you for applying</h1>" if s.path.startswith("/thanks") else (FORM % s.path).encode()))
        def log_message(s, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    with db.connect() as con:
        con.execute("DELETE FROM contacts"); con.execute("DELETE FROM jobs")
        for i in (1, 2, 3):
            con.execute("INSERT INTO jobs(id,source,external_id,url,title,company,location,remote,description,skills,found_at,posted_at,score,reasons,status) VALUES(?,'Greenhouse',?,?,'Backend Engineer',?,'India',1,'We build payments. Please write in your own words: no AI answers.','[]',?,?,?,?,'new')",
                        (i, f"a:{i}", f"https://x.dev/{i}", f"Acme {i}", db.now(), db.now(), 90 - i, json.dumps({"matched": ["Python"]})))
    monkeypatch.setattr(forms, "find", lambda j: {"kind": "site", "url": f"http://127.0.0.1:{srv.server_port}/form{j['id']}"}); monkeypatch.setattr(run, "KNOWN", run.re.compile(r"127\.0\.0\.1"))
    monkeypatch.setattr(run, "run", run.Run()); monkeypatch.setattr(main.sources, "refresh", None)
    assert [x["id"] for x in run.choose()] == [1, 2, 3]
    async def until(what, seconds=30):
        for _ in range(seconds * 5):
            if what(): return
            await asyncio.sleep(.2)
        raise AssertionError((run.run.state(), hits))
    async def go():
        r = run.run
        try:
            await main.run_start(main.RunIds(ids=[1, 2, 3])); await until(lambda: r.items[0]["status"] == "yours")
            await asyncio.sleep(2.5); first = await w._js("[a.value, e.value, g.value, w.value, !!document.getElementById('job-agent-panel')]"); quiet = list(hits)
            await w._js("g.value = '2'"); await asyncio.sleep(1.5); await w._js("go.click()")                                              # the person presses Submit
            await until(lambda: r.items[1]["status"] == "yours"); second = await w._js("[a.value, g.value]")
            await main.run_next(main.RunNext(how="skip")); await until(lambda: r.items[2]["status"] == "yours")
            w.proc.terminate(); await until(lambda: not r.on)
            return first, quiet, second, r.state()
        finally: await r.stop(); await w.close()
    first, quiet, second, end = asyncio.run(go()); srv.shutdown()
    assert first == ["Asha Verma", "asha.verma@example.org", "", "", True] and not any("thanks" in h for h in quiet)      # they asked for no AI, so "why" stays empty
    assert second == ["Asha Verma", "2"] and end["learned"] == 1 and [x["q"] for x in db.get("answers")["custom"]] == ["How many years of Go experience do you have?"] and [x["status"] for x in end["items"]] == ["sent", "skipped", "waiting"] and "closed" in end["note"]
    with db.connect() as con: assert [r[0] for r in con.execute("SELECT status FROM jobs ORDER BY id")] == ["applied", "skipped", "new"] and con.execute("SELECT did_apply FROM applications WHERE job_id=1").fetchone()[0] == 1


def test_choosing_skips_companies_and_sites(c):
    setup_job(c, 1)
    with db.connect() as con:
        con.execute("DELETE FROM contacts"); con.execute("DELETE FROM jobs")
        for i, (co, src, url, st, sc) in enumerate([("Acme", "Greenhouse", "https://boards.greenhouse.io/acme/jobs/1", "new", 90), ("Acme", "Greenhouse", "https://boards.greenhouse.io/acme/jobs/2", "new", 80), ("Beta", "Added by you", "https://www.linkedin.com/jobs/view/3", "new", 90),
                                                    ("Gamma", "Lever", "https://jobs.lever.co/gamma/4", "new", 40), ("Delta", "Lever", "https://jobs.lever.co/delta/5", "new", 70), ("Echo", "Lever", "https://jobs.lever.co/echo/6", "applied", 99)]):
            con.execute("INSERT INTO jobs(source,external_id,url,title,company,location,remote,description,skills,found_at,posted_at,score,reasons,status) VALUES(?,?,?,'Engineer',?,'India',1,'','[]',?,?,?,'{}',?)", (src, f"{co.lower()}:{i}", url, co, db.now(), db.now(), sc, st))
    assert [x["company"] for x in run.choose()] == ["Acme", "Delta"]


def test_delete_everything_clears_the_new_data(c):
    setup_job(c, 1); c.post("/api/linkedin/text", json={"text": PAGE}); asyncio.run(proof.read_github("https://github.com/asha", github()))
    assert c.post("/api/erase", json={"confirm": "ERASE"}).status_code == 200
    assert not any(db.get(k) for k in ("linkedin", "github", "resume_skills", "answers", "profile")) and c.get("/api/run").json()["items"] == []
