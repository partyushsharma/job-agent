"""What changes when other people install the app: sealed sign-in, delete everything, model download, start at sign-in."""
import asyncio, json, plistlib, socket, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
import httpx
import pytest
import desktop
from app import autostart, config, db, gmail, llm, main, phone, sources, vault
from test_app import TEXT, box, c, setup_job  # noqa: F401

TOK = {"access_token": "acc-SECRET", "refresh_token": "ref-SECRET", "expires_in": 3600, "expires_at": time.time() + 3000}


class Store(dict):
    """Stands in for Keychain or Credential Manager."""
    deny = False
    asked = 0
    def get_password(self, *k):
        self.asked += 1
        if self.deny: raise RuntimeError("denied")
        return self.get(k)
    def set_password(self, a, b, v):
        if self.deny: raise RuntimeError("denied")
        self[a, b] = v
    def delete_password(self, *k): del self[k]


@pytest.fixture
def store(monkeypatch):
    s = Store()
    monkeypatch.setattr(config, "SEAL", True)
    monkeypatch.setattr(vault, "_store", lambda: s)
    monkeypatch.setattr(vault, "_cached", None)
    monkeypatch.setattr(vault, "_refused", False)
    return s


@pytest.fixture
def google(monkeypatch):
    """Records what would be sent to Google. Nothing leaves this computer."""
    calls, reply = [], {"status": 200}
    def handle(req):
        calls.append((str(req.url), req.content.decode()))
        if reply["status"] == 0: raise httpx.ConnectError("offline")
        return httpx.Response(reply["status"], json={})
    real = httpx.AsyncClient
    monkeypatch.setattr(gmail.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handle)))
    return calls, reply


def test_sign_in_is_sealed_on_disk(c, store):
    vault.write(config.TOKEN_PATH, TOK)
    raw = config.TOKEN_PATH.read_text()
    assert "SECRET" not in raw and set(json.loads(raw)) == {"sealed"} and config.TOKEN_PATH.stat().st_mode & 0o777 == 0o600
    assert vault.read(config.TOKEN_PATH) == TOK and gmail.connected()
    vault._cached = None; store.clear()                                  # the folder copied to another computer
    assert vault.read(config.TOKEN_PATH) is None and not gmail.connected()


def test_plain_sign_in_from_before_still_opens(c, store):
    config.TOKEN_PATH.write_text(json.dumps(TOK))
    assert gmail.connected() and store.asked == 0


def test_refused_password_store_is_asked_once(c, store):
    vault.write(config.TOKEN_PATH, TOK)
    vault._cached, store.deny, store.asked = None, True, 0
    for _ in range(4): assert not c.get("/api/state").json()["gmail"]["connected"]
    assert store.asked == 1
    with pytest.raises(gmail.NotConnected, match="password store"): gmail._save(config.TOKEN_PATH, TOK)


def test_disconnect_tells_google(c, google):
    calls, reply = google
    vault.write(config.TOKEN_PATH, TOK)
    assert c.post("/api/gmail/disconnect").json() == {"ok": True, "revoked": True}
    assert calls == [("https://oauth2.googleapis.com/revoke", "token=ref-SECRET")] and not config.TOKEN_PATH.exists()
    vault.write(config.TOKEN_PATH, TOK); reply["status"] = 0
    assert c.post("/api/gmail/disconnect").json()["revoked"] is False and not config.TOKEN_PATH.exists()   # gone here even when offline


def test_erase_leaves_nothing(c, box, google, store):
    calls, _ = google
    [cid] = setup_job(c)
    d = c.post("/api/drafts", json={"contact_id": cid}).json()["id"]
    assert c.post(f"/api/drafts/{d}/send", json=TEXT).status_code == 200
    db.put("phones", {"ab": {"name": "P", "key": "k", "paired_at": "", "last_seen": ""}})
    vault.write(config.TOKEN_PATH, TOK); vault.write(config.CLIENT_PATH, {"client_id": "x", "client_secret": "y"})
    (config.DATA / "app-before-x.db").write_bytes(b"asha old copy"); (config.DATA / "app.log").write_bytes(b"asha log")
    assert c.post("/api/erase", json={}).status_code == 422 and c.post("/api/erase", json={"confirm": "yes"}).status_code == 422
    assert db.get("profile")
    assert c.post("/api/erase", json={"confirm": "ERASE"}).json() == {"ok": True, "revoked": True}
    assert [u for u, _ in calls if 'google' in u] == ["https://oauth2.googleapis.com/revoke"] and not store
    s = c.get("/api/state").json()
    assert s["profile"] is None and s["resume_name"] is None and not s["welcomed"] and set(s["counts"].values()) == {0} and s["gmail"]["own_key"] is False
    left = {p.name: p.read_bytes().lower() for p in config.DATA.glob("*")}
    assert set(left) <= {"app.db", "app.db-wal", "app.db-shm", "app.log"}
    for name, raw in left.items():
        for word in (b"asha", b"acme0", b"backend engineer", b"secret"): assert word not in raw, (name, word)
    assert setup_job(c) and c.get("/api/state").json()["profile"]["name"]                       # and it works again from the start


def test_erase_waits_for_an_email_being_sent(c, box):
    [cid] = setup_job(c)
    d = c.post("/api/drafts", json={"contact_id": cid}).json()["id"]
    with db.connect() as con: con.execute("UPDATE drafts SET status='sending' WHERE id=?", (d,))
    assert c.post("/api/erase", json={"confirm": "ERASE"}).status_code == 409 and db.get("profile")


def test_a_phone_cannot_erase_or_change_settings():
    for m, p in [("POST", "/api/erase"), ("PUT", "/api/autostart"), ("POST", "/api/model/download"), ("POST", "/api/gmail/disconnect"), ("POST", "/api/welcome"), ("GET", "/api/state")]:
        assert not phone.allowed(m, p), p


def test_welcome_and_steps(c):
    s = c.get("/api/state").json()
    assert not s["welcomed"] and not s["steps_hidden"] and s["app"]["autostart"] is None and s["app"]["version"] == config.VERSION
    c.post("/api/welcome"); c.post("/api/steps/hide")
    s = c.get("/api/state").json()
    assert s["welcomed"] and s["steps_hidden"]


class FakeOllama(BaseHTTPRequestHandler):
    models, lines, asked = [], [], []
    def log_message(self, *a): pass
    def _out(self, body): self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self): self._out(json.dumps({"data": [{"id": m} for m in self.models] or None}).encode())
    def do_POST(self):
        self.asked.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        if '"success"' in "".join(self.lines): self.models.append(config.LLM_MODEL)
        self._out("\n".join(self.lines).encode())


@pytest.fixture
def ollama(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), FakeOllama); threading.Thread(target=srv.serve_forever, daemon=True).start()
    FakeOllama.models, FakeOllama.asked = [], []
    base = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setattr(config, "OLLAMA", base); monkeypatch.setattr(config, "LLM_BASE_URL", base + "/v1")
    yield FakeOllama
    srv.shutdown()


def test_model_download(c, ollama):
    ollama.lines = ['{"status":"pulling manifest"}', '{"status":"x","digest":"a","total":100,"completed":40}', '{"status":"x","digest":"b","total":50}',
                    '{"status":"x","digest":"a","total":100,"completed":100}', '{"status":"x","digest":"b","total":50,"completed":50}', '{"status":"success"}']
    assert c.get("/api/state").json()["model"]["state"] == "missing"
    assert c.post("/api/model/download").status_code == 200
    for _ in range(100):
        m = c.get("/api/state").json()["model"]
        if not m["pull"]["on"]: break
        time.sleep(.02)
    assert m["state"] == "ready" and m["pull"] == {"on": False, "done": 150, "total": 150, "error": ""} and ollama.asked == [("/api/pull", {"model": config.LLM_MODEL})]


def test_model_download_that_fails_says_so(ollama):
    ollama.lines = ['{"error":"no space left on device"}']
    asyncio.run(llm.pull())
    assert "free space" in llm.pulling["error"] and not llm.pulling["on"]


def test_model_states(c, monkeypatch):
    monkeypatch.setattr(config, "OLLAMA", "http://127.0.0.1:9")
    assert c.get("/api/state").json()["model"]["state"] == "stopped"
    monkeypatch.setattr(config, "OLLAMA", "")
    assert c.get("/api/state").json()["model"]["state"] == "other" and c.post("/api/model/download").status_code == 400


def test_default_model_may_be_used_by_anyone():
    assert config.LLM_MODEL != "qwen2.5:3b"                              # research licence only


def test_start_at_sign_in_on_a_mac(c, monkeypatch, tmp_path):
    p = tmp_path / "LaunchAgents/x.plist"
    monkeypatch.setattr(autostart, "PLIST", p); monkeypatch.setattr(autostart.sys, "platform", "darwin")
    assert c.put("/api/autostart", json={"on": True}).json() == {"on": False} and not p.exists()        # this folder isn't the installed app
    monkeypatch.setattr(config, "PACKAGED", True)
    monkeypatch.setattr(autostart.sys, "executable", "/private/var/folders/x/AppTranslocation/1/d/Job Agent.app/Contents/MacOS/Job Agent")
    assert "Applications" in c.put("/api/autostart", json={"on": True}).json()["detail"] and not p.exists()
    exe = "/Applications/Job Agent.app/Contents/MacOS/Job Agent"
    monkeypatch.setattr(autostart.sys, "executable", exe)
    assert c.put("/api/autostart", json={"on": True}).json() == {"on": True}
    assert plistlib.loads(p.read_bytes())["ProgramArguments"] == [exe, "--quiet"]
    assert c.put("/api/autostart", json={"on": False}).json() == {"on": False} and not p.exists()


def test_remotive_is_asked_at_most_every_six_hours(c):
    assert sources._remotive_due()
    db.put("remotive_at", db.now())
    assert not sources._remotive_due()
    db.put("remotive_at", "2026-01-01T00:00:00+00:00")
    assert sources._remotive_due()


def test_second_copy_finds_the_first(monkeypatch):
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); quiet = s.getsockname()[1]
    monkeypatch.delenv("PORT", raising=False); monkeypatch.setattr(desktop, "PORTS", (quiet,))
    assert desktop.choose() == (quiet, False)
    class App(BaseHTTPRequestHandler):
        body = b'{"app":"job-agent"}'
        def log_message(self, *a): pass
        def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(self.body)
    srv = HTTPServer(("127.0.0.1", 0), App); threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(desktop, "PORTS", (quiet, srv.server_port))
    assert desktop.choose() == (srv.server_port, True)                   # a running copy wins over a free port
    App.body = b"another program"
    assert desktop.choose() == (quiet, False)
    monkeypatch.setattr(desktop, "PORTS", (srv.server_port,))
    with pytest.raises(SystemExit): desktop.choose()
    srv.shutdown()
