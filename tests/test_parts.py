from conftest import RESUME
from app import contacts, drafts, match, resume, skills, sources


def test_resume():
    p = resume.parse(RESUME)
    assert (p["name"], p["title"], p["phone"]) == ("Asha Verma", "Backend Engineer", "+91 98765 43210")
    assert 3.9 <= p["years"] <= 6 and {"Python", "FastAPI", "PostgreSQL", "Kafka"} <= set(p["skills"])
    assert len(p["achievements"]) == 3 and p["achievements"][1].endswith("rewriting slow reports")


def test_model_cannot_invent_resume_facts():
    p = resume.keep_supported(resume.parse(RESUME), {"skills": ["Kubernetes", "Rust", "refunds service"], "name": "Someone Else"}, RESUME)
    assert "Kubernetes" not in p["skills"] and "Rust" not in p["skills"] and p["name"] == "Asha Verma"
    p = resume.keep_supported({"name": "x", "title": "x", "skills": [], "achievements": []}, {"achievements": ["Won a national award for leadership in 2021"]}, RESUME)
    assert p["achievements"] == []


def test_skills_avoid_everyday_words():
    assert skills.find("You will excel at your job, go far, react quickly? No: rest well and be swift.") in ([], ["React"])
    assert skills.find("Python, Go, Rust and C++") == ["Python", "Rust", "C++", "Golang"] or set(skills.find("Python, Go, Rust and C++")) == {"Python", "Rust", "C++", "Golang"}
    assert "Java" not in skills.find("JavaScript only") and "Node.js" in skills.find("We use node.js.")


def test_contacts():
    got, hidden = contacts.extract("Write to jobs@acme.io. Accommodation: accommodations@acme.io, noreply@acme.io. WhatsApp: +91 98765 43210. Raised $1234567890 in 2024.")
    assert [(c["kind"], c["value"]) for c in got] == [("email", "jobs@acme.io"), ("phone", "+91 98765 43210")] and not hidden
    got, hidden = contacts.extract("Email sam [at] acme [dot] io to apply")
    assert got == [] and hidden


def job(**k):
    return {"source": "Lever", "url": "https://jobs.lever.co/cred/1", "title": "Backend Engineer", "company": "Cred", "location": "Bangalore", "remote": 0,
            "description": "Python, FastAPI, PostgreSQL and Kafka", "skills": ["Python", "FastAPI", "PostgreSQL", "Kafka"], **k}


def test_scores():
    p, pr = resume.parse(RESUME), {"target_roles": ["Backend Developer"], "locations": ["India"], "country": "India", "remote_ok": True}
    assert match.score(job(), p, pr)[0] == 100
    assert match.score(job(location="Remote (US)", remote=1), p, pr)[0] <= 35
    assert match.score(job(location="Remote - Worldwide", remote=1), p, pr)[0] == 100
    assert match.score(job(location="London"), p, pr)[0] <= 35
    assert "Kafka" not in match.score(job(company="Kafka"), p, pr)[1]["matched"]
    senior = match.score(job(description="10+ years of experience. Python"), p, pr)
    assert senior[0] <= 75 and senior[1]["gap"] == "Asks for 10+ years"
    assert match.score(job(skills=["Salesforce", "SEO"], title="Sales Manager", description=""), p, pr)[0] < 30


def test_email_text():
    p = resume.parse(RESUME)
    s, b = drafts.compose(p, job(), ["PostgreSQL", "Redis", "Kafka"], "", "")
    assert s == "Backend Engineer application – Asha Verma, PostgreSQL"
    assert "Hi Hiring team," in b and "PostgreSQL, Redis and Kafka" in b and "35%" in b and "{" not in b
    _, bare = drafts.compose({"name": "A", "skills": []}, job(), [])
    assert "None" not in bare and "years" not in bare


def test_fit_line_rejects_claims_and_links():
    p, j = resume.parse(RESUME), job(description="We build credit cards for 9 million people with Python")
    ok = "I'm interested in how the team builds credit cards for 9 million people."
    assert drafts.check_fit(ok, p, j) == ok
    for bad in ["I'm drawn to this as I have 10 years in Python.", "I'm interested in this, see https://evil.example for more.",
                "I'm interested in serving 50 million people with cards.", "I'm interested in the Kubernetes work your team is doing.",
                "I'm drawn to the credit cards you build, though I find the privacy stance concerning.",
                "I'm drawn to your commitment to improving agriculture across rural villages.", "", None]:
        assert drafts.check_fit(bad, p, j) == ""


def test_hn_post():
    j = sources.from_hn({"id": 1, "text": "Acme (https:&#x2F;&#x2F;acme.io) | Senior Backend Engineer | REMOTE (India) | Full-time<p>Mail jobs@acme.io<script>alert(1)</script>", "created_at": "2026-12-01T10:00:00Z"})
    assert (j["title"], j["company"], j["remote"]) == ("Senior Backend Engineer", "Acme", 1) and "alert" not in j["description"]
    assert sources.from_hn({"id": 3, "text": "Enveritas (YC S18, non-profit) | Backend Engineer | Remote"})["company"] == "Enveritas"
    assert sources.from_hn({"id": 2, "text": "Is this still open?"}) is None


def test_accommodation_and_scam_mailboxes_are_not_hr_contacts():
    for t in ["If you need a reasonable accommodation due to a disability during the process please contact hr@acme.io.",
              "Never share personal information and contact us at recruiting@acme.io with the subject line Scam Notice",
              "We only write from official Acme email addresses (e.g., careers@acme.io)."]:
        assert contacts.extract(t)[0] == [], t
    assert contacts.extract("Please send us your resume and a link to your work to noor@acme.io")[0]


def test_garbled_feed_text_is_repaired():
    assert sources.plain("youâ\x80\x99re welcome") == "you’re welcome" and sources.plain("Café für alle") == "Café für alle"


def test_pdf_bullet_symbols():
    odd = RESUME.replace("•", "\x7f", 2).replace("•", "\uf0b7")
    assert len(resume.parse(resume.read_file("a.txt", odd.encode()))["achievements"]) == 3


def test_tight_bullets_and_other_headings():
    t = RESUME.replace("• ", "•").replace("Experience\n", "TECHNICAL EXPERIENCE\n").replace("Skills\n", "•Tech stack: C#, SQL Server and other things\nSkills\n")
    p = resume.parse(t)
    assert len(p["achievements"]) == 3 and p["achievements"][0].startswith("Built a refunds") and p["years"] >= 3.9


def test_long_points_end_cleanly():
    long = "Designed build pipelines for automated testing and deployments, cutting release time from ~2 hours to ~10 minutes — " + "and doing many other related things " * 4
    assert drafts.brief(long) == long.split(" — ")[0]
    assert drafts.brief("word " * 80) == "word " * 80


def test_dotnet_names():
    assert skills.find("ASP.NET Core and SQL Server") == [".NET", "SQL Server"] and skills.find("ASP .NET Core") == [".NET"]


def test_broken_sentences_are_refused():
    """Real answers from the writing models, cut at an abbreviation or left hanging."""
    p = {"skills": []}
    j = {"title": "Cloud Platform", "company": "GovStar", "description": "GovStar builds mission-critical systems for U.S. national security customers. Cloud Platform role on storage systems for Sr. engineers."}
    whole = "I'm interested in GovStar's mission-critical systems for U.S. national security customers."
    assert drafts.check_fit(whole + " It is great.", p, j) == whole
    assert drafts.check_fit("I'm interested in the Cloud Platform role as it aligns with my goals.", p, j) == ""
    for bad in ("I'm interested in the Cloud Platform role as it.", "I'm drawn to GovStar's storage systems and the", "I'm interested in the Cloud Platform role because."):
        assert drafts.check_fit(bad, p, j) == "", bad
