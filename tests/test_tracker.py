import json, sqlite3
from datetime import date, timedelta
from test_app import TEXT, box, c, setup_job   # noqa: F401  (fixtures)
from app import config, db


def add(c, **k):
    return c.post("/api/jobs", json={"title": "Backend Engineer", "company": "Acme", "url": "https://www.linkedin.com/jobs/view/1234567/", **k}).json()


def test_applied_then_undo(c):
    setup_job(c)
    j = add(c)
    assert j["needs_description"] and j["site"] == "LinkedIn"
    c.post(f"/api/jobs/{j['id']}/status", json={"status": "applied"})
    c.post(f"/api/jobs/{j['id']}/status", json={"status": "applied"})
    [t] = c.get("/api/tracker").json()
    assert t["stage"] == "applied" and len(t["events"]) == 1 and t["follow_up_on"] == (date.today() + timedelta(days=7)).isoformat()
    c.post(f"/api/jobs/{j['id']}/status", json={"status": "new"})
    assert c.get("/api/tracker").json() == []


def test_outreach_once_per_person(c):
    setup_job(c)
    a, b = add(c), add(c, url="https://x.io/2", company="Beta")
    o = {"person": "Priya Nair", "profile_url": "https://in.linkedin.com/in/Priya-N/?trk=1", "kind": "note"}
    assert c.post(f"/api/jobs/{a['id']}/outreach", json=o).status_code == 200
    assert c.post(f"/api/jobs/{b['id']}/outreach", json={**o, "profile_url": "https://www.linkedin.com/in/priya-n"}).status_code == 409
    assert c.post(f"/api/jobs/{b['id']}/outreach", json={**o, "profile_url": "https://evil.io/linkedin.com/in/a"}).status_code == 400
    assert [t["job_id"] for t in c.get("/api/tracker").json()] == [a["id"]]          # the failed ones left nothing behind
    k = c.get(f"/api/jobs/{a['id']}/kit?person=Priya").json()
    assert k["notes_used"] == 1 and k["sent"][0]["person"] == "Priya Nair"
    assert c.post(f"/api/jobs/{a['id']}/status", json={"status": "new"}).status_code == 409


def test_stage_and_reminders(c):
    setup_job(c)
    j = add(c); u = f"/api/tracker/{j['id']}"
    assert c.patch(u, json={"stage": "offer"}).status_code == 404
    c.post(f"/api/jobs/{j['id']}/status", json={"status": "applied"})
    c.patch(u, json={"follow_up_on": "2026-01-01"})
    assert c.get("/api/state").json()["counts"]["due"] == 1
    c.patch(u, json={"notes": "Spoke to HR"})
    assert c.get("/api/tracker").json()[0]["due"]                                    # notes leave the reminder alone
    c.patch(u, json={"stage": "interview"})
    t = c.get("/api/tracker").json()[0]
    assert (t["stage"], t["follow_up_on"], t["notes"], t["due"]) == ("interview", None, "Spoke to HR", False)
    assert c.patch(u, json={"stage": "nope"}).status_code == 422


def test_email_goes_to_tracker(c, box):
    [cid] = setup_job(c)
    d = c.post("/api/drafts", json={"contact_id": cid}).json()["id"]
    assert c.get("/api/tracker").json() == []
    c.post(f"/api/drafts/{d}/send", json=TEXT)
    assert c.get("/api/tracker").json()[0]["events"][0]["text"] == "Email sent to jobs@acme0.io"
    c.post(f"/api/drafts/{d}/replied")
    assert c.get("/api/tracker").json()[0]["stage"] == "replied"


def test_description_added_later_and_kept(c):
    setup_job(c)
    j = add(c)
    c.put(f"/api/jobs/{j['id']}/description", json={"description": "We need Python, FastAPI, PostgreSQL and Kafka."})
    again = add(c, url="https://www.linkedin.com/comm/jobs/view/1234567?trk=x")      # same job from an alert
    assert again["id"] == j["id"] and not again["needs_description"] and again["score"] > j["score"]


def test_answers_saved(c):
    setup_job(c)
    assert c.put("/api/answers", json={"notice_period": "30 days", "skill_years": {"python": 4}}).json()["skill_years"] == {"Python": 4}
    c.post("/api/answers/custom", json={"q": "Do you have a laptop?", "a": "Yes"})
    r = c.post("/api/answers/match", json={"text": "1. Notice period?\n2. Do you have a laptop?\n3. Blood group?"}).json()
    assert [(x["answer"], x["status"]) for x in r] == [("30 days", "ready"), ("Yes", "ready"), ("", "yours")]


def test_phase1_database_upgrades(c):
    setup_job(c)
    with db.connect() as con:
        for t in ("events", "outreach", "applications"):
            con.execute(f"DROP TABLE {t}")
        con.execute("UPDATE jobs SET status='applied'")
    db.init(); db.init()
    assert len(c.get("/api/tracker").json()) == 1 and c.get("/api/state").json()["profile"]["name"] == "Asha Verma"


def test_messages_only_say_applied_when_true(c):
    setup_job(c)
    j = add(c); kit = lambda: c.get(f"/api/jobs/{j['id']}/kit").json()
    c.post(f"/api/jobs/{j['id']}/outreach", json={"person": "Priya", "profile_url": "https://www.linkedin.com/in/priya", "kind": "note"})
    k = kit()
    assert not k["applied"] and "applied" not in k["note"] + k["message"]
    c.post(f"/api/jobs/{j['id']}/status", json={"status": "applied"})
    k = kit()
    assert k["applied"] and "I applied for" in k["note"] and "on LinkedIn" in k["message"]
    assert len(c.get("/api/tracker").json()[0]["events"]) == 2
