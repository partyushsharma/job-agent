import pytest
from conftest import RESUME
from app import alerts, kit, resume

P = resume.parse(RESUME)
A = {"notice_period": "30 days", "current_ctc": "12 LPA", "expected_ctc": "18 LPA", "city": "Pune", "relocate": "Yes, to Bengaluru",
     "skill_years": {"Python": 4}, "custom": [{"q": "Do you have a valid passport?", "a": "Yes"}]}
JOB = {"title": "Backend Engineer", "company": "Acme", "url": "https://www.naukri.com/x", "source": "Added by you", "description": "Python"}


@pytest.mark.parametrize("q,a", [
    ("What is your current CTC?", "12 LPA"), ("Current annual salary (in lakhs)", "12 LPA"), ("What is your expected CTC?", "18 LPA"),
    ("What salary are you expecting?", "18 LPA"), ("What is your notice period?", "30 days"), ("How soon can you join?", "30 days"),
    ("Are you willing to relocate to Bengaluru?", "Yes, to Bengaluru"), ("What is your current location?", "Pune"),
    ("How many years of experience do you have in Python?", "4 years"), ("Do you have experience in Kafka?", "Yes, I work with Kafka."),
    ("Do you have a valid passport?", "Yes"), ("How many years of total experience do you have?", f"{P['years']:g} years")])
def test_known_answers(q, a):
    r = kit.answer(q, P, A)
    assert (r["status"], r["answer"]) == ("ready", a)


@pytest.mark.parametrize("q", [
    "Do you have experience in Kubernetes?", "How many years of experience do you have in Django?", "Do you have 10 years of experience in Python and Kafka?",
    "Have you led a team of 5?", "Are you a certified AWS architect?", "What is your current CTC and notice period?\nWhy?", "Do you have a PAN card?",
    "How many years of experience do you have in team management?", "Do you have 8+ years of Kafka experience?", "What is your father's name?"])
def test_unknown_answers_are_handed_back(q):
    r = kit.answer(q, P, A)
    assert r["status"] == "yours" and r["answer"] == "", r


def test_blank_setup_never_fills():
    for q in ["What is your current CTC?", "Notice period?", "Are you authorized to work in India?"]:
        assert kit.answer(q, P, {})["status"] == "yours"


def test_two_fields_in_one_question():
    assert kit.answer("What are your current CTC and expected CTC?", P, A)["status"] == "yours"


def test_linkedin_text():
    for title, co, who in [("Backend Engineer", "Acme", "Priya Nair"), ("Senior Staff Software Engineer, Identity and AI Platform", "A Very Long Company Name Private Limited", "Venkatanarasimha"), ("x" * 79, "y" * 119, "z" * 60)]:
        n = kit.linkedin_note(P, {**JOB, "title": title, "company": co}, ["Python", "PostgreSQL", "Kafka"], who)
        assert len(n) <= 200 and "None" not in n
    n = kit.linkedin_note(P, JOB, ["Python"], "Priya Nair")
    assert n.startswith("Hi Priya, I'm interested in the Backend Engineer role at Acme.") and "applied" not in n
    assert "I applied for" in kit.linkedin_note(P, JOB, [], "", applied=True)
    assert "on Naukri" in kit.linkedin_message(P, JOB, ["Python"], "", applied=True)


def test_headline():
    h = kit.headline(P, ["Kafka"], A)
    assert len(h) <= 250 and h.startswith("Backend Engineer | 4 years experience | Kafka") and h.endswith("Notice period: 30 days")
    assert kit.headline({"skills": []}, [], {}) == ""


def test_site_names_are_exact():
    assert kit.site("https://www.naukri.com/a") == "Naukri" and kit.site("https://naukri.com.evil.io/a") == "naukri.com.evil.io"


LINKEDIN = b"""From: jobalerts@example.org\r\nSubject: jobs\r\nMIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n
<style>a{}</style><table><tr><td><a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trk=abc&midToken=zz"><img></a></td>
<td><a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trk=t">Backend Engineer</a><p>Acme &middot; Pune, India (Hybrid)</p><p>Easy Apply</p></td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/view/4099999999?x=1">Data Engineer</a><p>Beta</p><p>Remote</p></td></tr></table>
<a href="https://www.linkedin.com/comm/jobs/search?x=1">See all jobs</a><a href="javascript:alert(1)">Lead Engineer</a><a href="https://www.linkedin.com/unsub">Unsubscribe</a>"""


def test_alert_email():
    got = alerts.parse(LINKEDIN)
    assert got == [{"url": "https://www.linkedin.com/jobs/view/4012345678/", "title": "Backend Engineer", "company": "Acme", "location": "Pune, India (Hybrid)"},
                   {"url": "https://www.linkedin.com/jobs/view/4099999999/", "title": "Data Engineer", "company": "Beta", "location": "Remote"}]


def test_alert_pasted_text_and_naukri_link():
    u = "https://www.naukri.com/job-listings-java-developer-acme-pune-3-to-5-years-221224001234?src=alert&sid=1"
    [j] = alerts.parse(f"New jobs for you\n{u}\nThanks".encode())
    assert j["url"] == u.split("?")[0] and j["title"] == "Java Developer Acme Pune"
    assert alerts.parse(b"hello, nothing here") == [] and alerts.parse(b"") == [] and alerts.from_link("nonsense")["title"] == ""
