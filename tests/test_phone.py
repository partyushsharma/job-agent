import asyncio, json, secrets, time
import nacl.utils, pytest
from starlette.testclient import TestClient as Raw
from test_app import TEXT, box, c, setup_job   # noqa: F401
from app import config, db, main, phone


@pytest.fixture
def p(c, monkeypatch):
    """The phone's end, wired straight to the gate: no network port is opened in tests."""
    link = phone.link
    link.api, link.pending, link.seen, link.started = main.app, None, {}, time.time() - 60
    async def nothing(): pass
    monkeypatch.setattr(link, "start", nothing)
    monkeypatch.setattr(link, "stop", nothing)
    return Phone(Raw(link.gate, client=("192.168.1.20", 5000)), c)


class Phone:
    def __init__(self, net, computer):
        self.net, self.computer, self.id, self.key = net, computer, None, None

    def offer(self):
        code = self.computer.post("/api/phone/pair").json()["code"]
        o = json.loads(phone.base64.urlsafe_b64decode(code.removeprefix(phone.PREFIX)))
        return o, phone.base64.b64decode(o["k"])

    def raw(self, key, device, t=None, ask=None, **k):
        ask = ask or secrets.token_hex(16)
        return self.net.post("/p", content=json.dumps({"d": device, **phone.seal(key, {"k": "ask", "id": ask, "t": t or time.time(), **k})})), ask

    def pair(self):
        o, key = self.offer()
        self.id, self.key = o["d"], nacl.utils.random(32)
        r, _ = self.raw(key, self.id, m="PAIR", b={"name": "Pixel<b>", "key": phone.b64(self.key)})
        assert r.status_code == 200
        return o, key

    def ask(self, m, path, b=None, **k):
        r, ask = self.raw(self.key, self.id, m=m, p=path, b=b, **k)
        assert r.status_code == 200, r.text
        out = phone.unseal(self.key, r.json())
        assert out["id"] == ask and out["k"] == "reply"
        return out["s"], out["b"]


def test_pair_and_use(p, c, box):
    [cid] = setup_job(c)
    o, screen_key = p.pair()
    assert p.ask("GET", "/api/digest")[1]["drafts"] == []
    s, d = p.ask("POST", "/api/drafts", {"contact_id": cid})
    assert s == 200 and p.ask("POST", f"/api/drafts/{d['id']}/send", TEXT)[0] == 200 and len(box) == 1
    assert p.ask("POST", f"/api/drafts/{d['id']}/send", TEXT)[0] == 409 and len(box) == 1
    st = c.get("/api/phone").json()
    assert st["phones"][0]["name"] == "Pixelb" and "key" not in json.dumps(st)
    # the key that was on screen is dead, and so is the code
    assert p.raw(screen_key, o["d"], m="GET", p="/api/digest")[0].status_code == 403
    assert p.raw(screen_key, o["d"], m="PAIR", b={"key": phone.b64(p.key)})[0].status_code == 403


def test_strangers_learn_nothing(p, c):
    setup_job(c); p.pair()
    bad = [p.raw(nacl.utils.random(32), p.id, m="GET", p="/api/digest")[0], p.raw(p.key, "0" * 16, m="GET", p="/api/digest")[0],
           p.net.post("/p", content=b"hello"), p.net.post("/p", content=b"[]"), p.net.post("/p", content=json.dumps({"d": p.id, "n": "x", "c": "x"})),
           p.net.post("/p", content=b"x" * (phone.MAX_BODY + 1))]
    assert {(r.status_code, r.text) for r in bad} == {(403, "{}")}
    assert p.net.get("/api/state").status_code == 404 and p.net.get("/").status_code == 404
    outside = Raw(phone.link.gate, client=("8.8.8.8", 1))
    assert outside.post("/p", content=b"{}").status_code == 403


def test_recorded_messages_cannot_be_replayed(p, c):
    setup_job(c); p.pair()
    body = json.dumps({"d": p.id, **phone.seal(p.key, {"k": "ask", "id": secrets.token_hex(16), "t": time.time(), "m": "GET", "p": "/api/digest"})})
    assert [p.net.post("/p", content=body).status_code for _ in range(2)] == [200, 403]
    s, b = p.ask("GET", "/api/digest", t=time.time() - 3600)
    assert s == 425 and abs(b["now"] - time.time()) < 5
    phone.link.started = time.time() + 30                       # restarted since the message was made
    assert p.ask("GET", "/api/digest")[0] == 425


@pytest.mark.parametrize("m,path", [("PUT", "/api/schedule"), ("POST", "/api/drafts/1/schedule"), ("DELETE", "/api/drafts/1/schedule"), ("POST", "/api/gmail/client"), ("POST", "/api/gmail/connect"), ("POST", "/api/gmail/disconnect"), ("POST", "/api/phone/pair"), ("PUT", "/api/profile"),
    ("PUT", "/api/prefs"), ("GET", "/api/state"), ("POST", "/api/resume"), ("GET", "http://evil.example/api/jobs"), ("GET", "//evil.example/api/jobs"),
    ("GET", "/api/jobs/../state"), ("GET", "/api/jobs/%2e%2e/state"), ("DELETE", "/api/contacts/1"), ("PUT", "/api/answers"), ("GET", "/")])
def test_phone_cannot_touch_settings(p, c, m, path):
    p.pair()
    assert p.ask(m, path)[0] == 403


def test_code_expires_and_phone_can_be_removed(p, c):
    setup_job(c)
    o, key = p.offer()
    phone.link.pending["expires"] = time.time() - 1
    assert p.raw(key, o["d"], m="PAIR", b={"key": phone.b64(b"x" * 32)})[0].status_code == 403
    p.pair()
    c.delete(f"/api/phone/{p.id}")
    assert p.raw(p.key, p.id, m="GET", p="/api/digest")[0].status_code == 403


def test_listener_opens_only_when_needed(c, monkeypatch):
    import httpx, socket
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]      # a free one, so a running copy can't get in the way
    monkeypatch.setattr(phone, "HOST", "127.0.0.1"); monkeypatch.setattr(phone, "PORT", port)
    up = lambda: httpx.get(f"http://127.0.0.1:{port}/p", timeout=2).text
    phone.link.pending = None
    assert not c.get("/api/phone").json()["running"]
    with pytest.raises(httpx.ConnectError): up()
    c.post("/api/phone/pair")
    for _ in range(40):
        try: assert up() == "job-agent"; break
        except httpx.ConnectError: time.sleep(.05)
    else: raise AssertionError("never opened")
    phone.link.pending["expires"] = 0
    assert not c.get("/api/phone").json()["running"]
    with pytest.raises(httpx.ConnectError): up()


def test_auto_draft_never_sends_or_repeats(c, box):
    setup_job(c, 7)
    with db.connect() as con: con.execute("UPDATE jobs SET score=80"); con.execute("UPDATE jobs SET score=69 WHERE id=1")
    asyncio.run(main.auto_draft())
    ds = c.get("/api/drafts").json()
    assert len(ds) == 5 and box == [] and all(d["status"] == "draft" and d["score"] == 80 for d in ds)
    c.delete(f"/api/drafts/{ds[0]['id']}")
    asyncio.run(main.auto_draft())
    now = c.get("/api/drafts").json()
    assert ds[0]["job_id"] not in [d["job_id"] for d in now] and len(now) == 5     # the last job was added; the discarded one was not
    p = c.get("/api/state").json()["prefs"]
    c.put("/api/prefs", json={**p, "auto_draft": False})
    with db.connect() as con: con.execute("DELETE FROM drafts")
    asyncio.run(main.auto_draft())
    assert c.get("/api/drafts").json() == []


def test_digest(c):
    setup_job(c)
    with db.connect() as con: con.execute("UPDATE jobs SET score=90, found_at='2026-12-20T00:00:00+00:00'")
    assert c.get("/api/digest?since=2026-12-19").json()["strong"] == 1 and c.get("/api/digest", params={"since": "2026-12-21"}).json()["strong"] == 0
