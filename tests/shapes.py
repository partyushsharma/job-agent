"""Prints what the real server answers to each call the phone makes. The phone app's sample mode is tested against it."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import RESUME
from fastapi.testclient import TestClient
from app import db, gmail, main, sources


async def nothing(*a, **k): return {"added": 0, "failed": [], "checked": 0, "at": db.now()}
async def sent(*a, **k): return "thread"


def run():
    sources.refresh, gmail.send, gmail.connected = nothing, sent, lambda: True
    out = {}
    with TestClient(main.app, base_url="http://127.0.0.1:8765", headers={"X-Job-Agent": "1"}) as c:
        def call(name, m, p, b=None):
            r = c.request(m, p, json=b)
            assert r.status_code == 200, (p, r.text)
            out[name] = r.json()
            return out[name]
        c.post("/api/resume", files={"file": ("cv.txt", RESUME.encode())})
        jobs = [c.post("/api/jobs", json={"title": "Backend Engineer", "company": f"Acme{i}", "location": "Pune", "url": f"https://acme{i}.io/j", "description": f"Python role. Write to jobs@acme{i}.io or call +91 98765 43210"}).json() for i in range(3)]
        ids = [next(x["id"] for x in j["contacts"] if x["kind"] == "email") for j in jobs]
        d = call("POST draft", "POST", "/api/drafts", {"contact_id": ids[0]})["id"]
        call("POST draft", "POST", "/api/drafts", {"contact_id": ids[1]})
        text = {"subject": "Hello there", "body": "This is the text that was approved."}
        call("PUT draft", "PUT", f"/api/drafts/{d}", text)
        call("send", "POST", f"/api/drafts/{d}/send", text)
        call("status", "POST", f"/api/jobs/{jobs[2]['id']}/status", {"status": "applied"})
        call("outreach saved", "POST", f"/api/jobs/{jobs[2]['id']}/outreach", {"person": "Priya", "profile_url": "https://www.linkedin.com/in/priya-sample", "kind": "note"})
        call("description", "PUT", f"/api/jobs/{jobs[2]['id']}/description", {"description": "Python and FastAPI role, five years. " * 4})
        call("track", "PATCH", f"/api/tracker/{jobs[2]['id']}", {"notes": "x"})
        call("answers", "POST", "/api/answers/match", {"text": "What is your notice period?\nHow many years of Python?"})
        call("POST job", "POST", "/api/jobs", {"title": "SDE", "company": "Other", "location": "", "url": "https://other.io/j", "description": ""})
        call("refresh", "POST", "/api/refresh")
        call("jobs", "GET", "/api/jobs?limit=40&contact=false&q=")
        call("drafts", "GET", "/api/drafts")
        call("tracker", "GET", "/api/tracker")
        call("digest", "GET", "/api/digest?since=2020")
        call("job", "GET", f"/api/jobs/{jobs[0]['id']}")
        call("kit", "GET", f"/api/jobs/{jobs[2]['id']}/kit?person=Priya")
        call("outreach", "GET", "/api/outreach?profile_url=https://www.linkedin.com/in/priya-sample")
        call("outreach none", "GET", "/api/outreach?profile_url=https://www.linkedin.com/in/nobody-here")
        call("replied", "POST", f"/api/drafts/{d}/replied")
        call("stop", "POST", f"/api/drafts/{d}/stop")
    return out


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)
    print(json.dumps(run()))
