import asyncio, base64, email, json
from concurrent.futures import ThreadPoolExecutor
from email import policy
import pytest
from fastapi.testclient import TestClient
from conftest import RESUME
from app import config, db, gmail, main, sources

H = {"X-Job-Agent": "1"}


@pytest.fixture
def c(monkeypatch):
    for f in config.DATA.glob("*"):
        f.unlink()
    async def no_refresh(): return {}
    monkeypatch.setattr(sources, "refresh", no_refresh)
    with TestClient(main.app, base_url="http://127.0.0.1:8765", headers=H) as client:
        yield client


@pytest.fixture
def box(monkeypatch):
    config.TOKEN_PATH.parent.mkdir(exist_ok=True)
    sent = []
    async def fake(raw, thread_id=None):
        await asyncio.sleep(.05)
        sent.append((email.message_from_bytes(raw, policy=policy.default), thread_id))
        return "thread-1"
    monkeypatch.setattr(gmail, "send", fake)
    monkeypatch.setattr(gmail, "connected", lambda: True)
    return sent


def setup_job(c, n=1, addr=None):
    assert c.post("/api/resume", files={"file": ("cv.txt", RESUME.encode())}).status_code == 200
    ids = []
    for i in range(n):
        j = c.post("/api/jobs", json={"title": "Backend Engineer", "company": f"Acme{i}", "location": "Pune", "url": f"https://acme{i}.io/j",
                                      "description": f"Python and PostgreSQL role. Write to {addr or f'jobs@acme{i}.io'}"}).json()
        ids.append(j["contacts"][0]["id"])
    return ids


TEXT = {"subject": "Hello there", "body": "This is the exact text that was approved."}


def test_send_once_with_resume(c, box):
    [cid] = setup_job(c)
    d = c.post("/api/drafts", json={"contact_id": cid}).json()["id"]
    assert box == []                                                     # writing a draft never sends
    with ThreadPoolExecutor(5) as ex:
        codes = list(ex.map(lambda _: c.post(f"/api/drafts/{d}/send", json=TEXT).status_code, range(5)))
    assert sorted(codes) == [200, 409, 409, 409, 409] and len(box) == 1
    m = box[0][0]
    assert m["To"] == "jobs@acme0.io" and m.get_body().get_content().strip() == TEXT["body"]
    assert next(m.iter_attachments()).get_filename() == "cv.txt"
    assert c.post("/api/drafts", json={"contact_id": cid}).status_code == 409


def test_one_email_per_address(c, box):
    a, b = setup_job(c, 2, "hr@same.io")
    assert c.post("/api/drafts", json={"contact_id": a}).status_code == 200
    assert c.post("/api/drafts", json={"contact_id": b}).status_code == 409


def test_daily_limit_and_stop(c, box):
    ids = setup_job(c, 3)
    p = c.get("/api/state").json()["prefs"]
    assert c.put("/api/prefs", json={**p, "daily_limit": 500}).status_code == 422
    c.put("/api/prefs", json={**p, "daily_limit": 1})
    ds = [c.post("/api/drafts", json={"contact_id": i}).json()["id"] for i in ids]
    assert [c.post(f"/api/drafts/{d}/send", json=TEXT).status_code for d in ds[:2]] == [200, 429]
    c.post(f"/api/drafts/{ds[2]}/stop")
    assert c.post(f"/api/drafts/{ds[2]}/send", json=TEXT).status_code == 409
    assert c.post("/api/drafts", json={"contact_id": ids[2]}).status_code == 409 and len(box) == 1


def test_followup_waits_then_threads(c, box):
    [cid] = setup_job(c)
    d = c.post("/api/drafts", json={"contact_id": cid}).json()["id"]
    c.post(f"/api/drafts/{d}/send", json=TEXT)
    assert c.post(f"/api/drafts/{d}/followup").status_code == 409
    with db.connect() as con:
        con.execute("UPDATE drafts SET sent_at='2026-01-01T00:00:00+00:00'")
    f = c.post(f"/api/drafts/{d}/followup").json()["id"]
    assert c.post(f"/api/drafts/{f}/send", json=TEXT).status_code == 200
    assert box[1][1] == "thread-1" and box[1][0]["In-Reply-To"] == box[0][0]["Message-ID"]
    assert c.post(f"/api/drafts/{d}/followup").status_code == 409


@pytest.mark.parametrize("err,status", [(gmail.Rejected("no"), "draft"), (gmail.Unknown("maybe"), "unknown"), (RuntimeError("x"), "unknown")])
def test_failed_send(c, box, monkeypatch, err, status):
    [cid] = setup_job(c)
    d = c.post("/api/drafts", json={"contact_id": cid}).json()["id"]
    async def fail(*a): raise err
    monkeypatch.setattr(gmail, "send", fail)
    assert c.post(f"/api/drafts/{d}/send", json=TEXT).status_code == 502
    assert c.get("/api/drafts").json()[0]["status"] == status


def test_other_sites_are_blocked(c):
    assert c.post("/api/refresh", headers={"X-Job-Agent": ""}).status_code == 403
    assert c.get("/api/state", headers={"host": "evil.example"}).status_code == 400
    assert "not valid" in c.get("/oauth/callback?state=x&code=y").text or "no longer valid" in c.get("/oauth/callback?state=x&code=y").text


def test_header_injection_and_bad_files(c, box):
    raw, _ = gmail.build("a@b.io", "Hi\r\nBcc: x@y.io", "body", None)
    assert email.message_from_bytes(raw)["Bcc"] is None
    assert c.post("/api/resume", files={"file": ("x.exe", b"MZ" * 200)}).status_code == 400
    assert c.post("/api/resume", files={"file": ("x.pdf", b"not a pdf" * 50)}).status_code == 400


def test_status_survives_refresh(c):
    setup_job(c)
    j = c.get("/api/jobs").json()["jobs"][0]
    c.post(f"/api/jobs/{j['id']}/status", json={"status": "skipped"})
    setup_job(c)
    assert c.get("/api/jobs").json()["total"] == 0


KEY = {"installed": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "GOCSPX-test_only", "token_uri": "https://evil.example/token"}}


@pytest.fixture
def no_env(monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "")


def key_file(c, doc):
    return c.post("/api/gmail/client", files={"file": ("client_secret.json", doc if isinstance(doc, bytes) else json.dumps(doc).encode())})


def test_google_key_file_then_sign_in(c, no_env, monkeypatch):
    from urllib.parse import parse_qs, urlparse
    assert c.post("/api/gmail/connect").status_code == 400
    assert key_file(c, KEY).status_code == 200
    assert config.CLIENT_PATH.stat().st_mode & 0o777 == 0o600
    assert "GOCSPX" not in c.get("/api/state").text and c.get("/api/state").json()["gmail"] == {"configured": True, "connected": False, "until": None, "own_key": True}
    url = urlparse(c.post("/api/gmail/connect").json()["url"]); q = parse_qs(url.query)
    assert url.netloc == "accounts.google.com" and q["client_id"] == [KEY["installed"]["client_id"]] and q["scope"] == [gmail.SCOPE]
    calls = []
    async def token(self, u, data=None, **_):
        calls.append((u, data))
        return gmail.httpx.Response(200, json={"access_token": "a", "refresh_token": "r", "expires_in": 3600, "scope": gmail.SCOPE})
    monkeypatch.setattr(gmail.httpx.AsyncClient, "post", token)
    assert "no longer valid" in c.get("/oauth/callback", params={"state": "wrong", "code": "x"}).text and not calls
    assert "Gmail is connected" in c.get("/oauth/callback", params={"state": q["state"][0], "code": "x"}).text
    assert calls[0][0] == "https://oauth2.googleapis.com/token"          # never an address taken from the file
    assert calls[0][1]["client_secret"] == KEY["installed"]["client_secret"] and gmail.connected()
    assert key_file(c, KEY).status_code == 200 and gmail.connected()     # same key: still signed in
    other = {"installed": {**KEY["installed"], "client_id": "456-def.apps.googleusercontent.com"}}
    assert key_file(c, other).status_code == 200 and not gmail.connected()


@pytest.mark.parametrize("doc,says", [(b"not json", "isn't a Google key"), (b"\xff\xfe", "isn't a Google key"), (b"[1]", "no Google client"), (b"7", "isn't a Google key"), (b'{"installed": 3}', "no Google client"),
    ({"web": KEY["installed"]}, "Desktop app"), ({"installed": {**KEY["installed"], "client_id": "x"}}, "no Google client"), ({"installed": {"client_id": "1-a.apps.googleusercontent.com"}}, "no Google client")])
def test_wrong_key_files_are_explained(c, no_env, doc, says):
    r = key_file(c, doc)
    assert r.status_code == 400 and says in r.json()["detail"] and not gmail.configured()
