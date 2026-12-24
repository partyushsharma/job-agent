"""The link to your phone, over home Wi-Fi.

The main app stays on 127.0.0.1. A second, tiny listener opens on the network only while a phone is
paired or being paired. It accepts one thing: messages sealed with a key that only that phone holds
(NaCl secretbox, so nobody else on the Wi-Fi can read, change or make them). What is inside is then
checked against a short list of allowed actions.
"""
import asyncio
import base64
import contextlib
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import time
from urllib.parse import urlsplit
import httpx
import nacl.exceptions
import nacl.secret
import nacl.utils
import segno
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from . import config, db

log = logging.getLogger("phone")
PORT = int(os.getenv("PHONE_PORT") or config.PORT + 2)
HOST = os.getenv("PHONE_HOST") or "0.0.0.0"
PAIR_SECONDS = 300
CLOCK_SLACK = 120
MAX_BODY = 1_500_000
PREFIX = "JOBAGENT1:"

ID = r"/\d{1,12}"
ALLOWED = [(m, re.compile(p)) for m, p in [
    ("GET", r"/api/(?:digest|jobs|drafts|tracker|outreach)"), ("GET", rf"/api/jobs{ID}(?:/kit)?"),
    ("POST", r"/api/(?:jobs|drafts|refresh|answers/match)"), ("POST", rf"/api/jobs{ID}/(?:status|outreach|fit)"),
    ("POST", rf"/api/drafts{ID}/(?:send|followup|replied|stop)"),
    ("PUT", rf"/api/drafts{ID}"), ("PUT", rf"/api/jobs{ID}/description"),
    ("DELETE", rf"/api/drafts{ID}"), ("PATCH", rf"/api/tracker{ID}")]]


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def allowed(method, path) -> bool:
    p = urlsplit(path)
    return not p.scheme and not p.netloc and any(m == method and rx.fullmatch(p.path) for m, rx in ALLOWED)


def seal(key: bytes, data: dict) -> dict:
    box = nacl.secret.SecretBox(key).encrypt(json.dumps(data).encode())
    return {"n": b64(box.nonce), "c": b64(box.ciphertext)}


def unseal(key: bytes, msg: dict) -> dict:
    out = json.loads(nacl.secret.SecretBox(key).decrypt(base64.b64decode(msg["c"], validate=True), base64.b64decode(msg["n"], validate=True)))
    if not isinstance(out, dict):
        raise ValueError
    return out


def addresses() -> list[str]:
    """Where the phone can find this computer. The name keeps working when the number changes."""
    if HOST != "0.0.0.0":
        return [f"http://{HOST}:{PORT}"]
    out = []
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("10.255.255.255", 1))           # sends nothing; only asks which address would be used
        if ipaddress.ip_address(s.getsockname()[0]).is_private:
            out.append(f"http://{s.getsockname()[0]}:{PORT}")
    name = socket.gethostname().removesuffix(".local")
    if re.fullmatch(r"[A-Za-z0-9-]{1,63}", name):
        out.append(f"http://{name}.local:{PORT}")
    return out


class _Server(uvicorn.Server):
    def capture_signals(self):                     # Ctrl-C belongs to the main server
        return contextlib.nullcontext()


class Link:
    def __init__(self):
        self.api = None                            # the main app; set at startup
        self.pending = None                        # {id, key, expires}
        self.seen: dict[str, float] = {}
        self.started = 0.0
        self.server = self.task = None
        self.error = ""
        self.gate = Starlette(routes=[Route("/p", self.receive, methods=["POST"]), Route("/p", self.hello, methods=["GET"])])

    # ---------- on and off ----------
    @property
    def running(self) -> bool:
        return bool(self.task and not self.task.done())

    async def start(self):
        if self.running:
            return
        self.error, sock = "", socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            # On Windows, REUSEADDR would let another program share the port and listen in.
            sock.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
            sock.bind((HOST, PORT))
        except OSError:
            sock.close()
            self.error = f"Port {PORT} is in use by another program."
            raise RuntimeError(self.error)
        self.started = time.time()
        self.server = _Server(uvicorn.Config(self.gate, log_level="warning", lifespan="off", access_log=False, timeout_graceful_shutdown=2))
        self.task = asyncio.create_task(self.server.serve(sockets=[sock]))

    async def stop(self):
        if self.running:
            self.server.should_exit = True
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.task, 5)
        self.server = self.task = None

    async def settle(self):
        """Close the listener as soon as nothing needs it."""
        if self.pending and self.pending["expires"] < time.time():
            self.pending = None
        if not self.pending and not db.get("phones"):
            await self.stop()

    # ---------- pairing ----------
    async def offer(self) -> dict:
        await self.start()
        key = nacl.utils.random(32)
        self.pending = {"id": secrets.token_hex(8), "key": key, "expires": time.time() + PAIR_SECONDS}
        code = PREFIX + base64.urlsafe_b64encode(json.dumps(
            {"u": addresses(), "d": self.pending["id"], "k": b64(key), "e": int(self.pending["expires"])}, separators=(",", ":")).encode()).decode()
        asyncio.get_running_loop().call_later(PAIR_SECONDS + 1, lambda: asyncio.ensure_future(self.settle()))
        return {"code": code, "id": self.pending["id"], "seconds": PAIR_SECONDS,
                "matrix": ["".join("1" if c else "0" for c in row) for row in segno.make(code, error="l", micro=False).matrix]}

    def _pair(self, body) -> dict:
        """The code on screen works once: the phone replaces its key with one that was never shown."""
        key = base64.b64decode(body["key"], validate=True)
        if len(key) != 32:
            raise ValueError
        phones = db.get("phones") or {}
        phones[self.pending["id"]] = {"name": re.sub(r"[^\w .()-]", "", str(body.get("name") or ""))[:40] or "Phone", "key": b64(key), "paired_at": db.now(), "last_seen": db.now()}
        db.put("phones", phones)
        self.pending = None
        return {"computer": socket.gethostname().removesuffix(".local")}

    async def forget(self, phone_id):
        phones = db.get("phones") or {}
        phones.pop(phone_id, None)
        db.put("phones", phones)
        await self.settle()

    async def forget_all(self):
        self.pending = None
        db.put("phones", {})
        await self.settle()

    def status(self) -> dict:
        return {"running": self.running, "error": self.error, "addresses": addresses() if self.running else [],
                "phones": [{"id": i, **{k: p[k] for k in ("name", "paired_at", "last_seen")}} for i, p in (db.get("phones") or {}).items()]}

    # ---------- messages ----------
    async def hello(self, _):
        return PlainTextResponse("job-agent")      # lets the phone find the right address; says nothing else

    async def receive(self, request):
        no = JSONResponse({}, 403)                 # one answer for every bad message, so it teaches nothing
        try:
            if not ipaddress.ip_address(request.client.host).is_private:
                return no
            raw = b""
            async for chunk in request.stream():
                raw += chunk
                if len(raw) > MAX_BODY:
                    return no
            msg = json.loads(raw)
            device, pairing = str(msg["d"]), False
            phones = db.get("phones") or {}
            if device in phones:
                key = base64.b64decode(phones[device]["key"])
            elif self.pending and secrets.compare_digest(device, self.pending["id"]) and self.pending["expires"] > time.time():
                key, pairing = self.pending["key"], True
            else:
                return no
            ask = unseal(key, msg)
            if ask["k"] != "ask" or not re.fullmatch(r"[0-9a-f]{32}", ask["id"]):
                return no
            sent = float(ask["t"])
        except (ValueError, KeyError, TypeError, nacl.exceptions.CryptoError):
            return no
        reply = lambda status, body: JSONResponse(seal(key, {"k": "reply", "id": ask["id"], "s": status, "b": body}))
        # A recorded message cannot be played back: old ones fail on time, recent ones on their id.
        now = time.time()
        if abs(now - sent) > CLOCK_SLACK or sent < self.started - 1:
            return reply(425, {"now": now})
        self.seen = {i: t for i, t in self.seen.items() if t > now - 2 * CLOCK_SLACK - 5}
        if ask["id"] in self.seen:
            return no
        self.seen[ask["id"]] = now
        if pairing:
            try:
                return reply(200, self._pair(ask["b"])) if ask.get("m") == "PAIR" else no
            except (ValueError, KeyError, TypeError):
                return no
        phones[device]["last_seen"] = db.now()
        db.put("phones", phones)
        method, path = str(ask.get("m")), str(ask.get("p"))
        if not allowed(method, path):
            return reply(403, {"detail": "This can only be done on your computer."})
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.api), base_url=f"http://127.0.0.1:{config.PORT}",
                                         headers={"X-Job-Agent": "1"}, timeout=None) as c:
                r = await c.request(method, path, json=ask.get("b"))
            return reply(r.status_code, r.json())
        except Exception:
            log.exception("phone request failed")
            return reply(500, {"detail": "Something went wrong on your computer."})


link = Link()
